#!/usr/bin/env python3
"""Scarica serie TV, film e anime da StreamingCommunity e AnimeUnity (player vixcloud) in MKV multilingua.

Esempi:
  vixcloud-series-dl.py https://.../it/titles/12824-spider-man-brand-new-day
  vixcloud-series-dl.py URL --list
  vixcloud-series-dl.py URL -s 1 -e 1-3
  vixcloud-series-dl.py URL -s 2 --subs all -q 720p
  vixcloud-series-dl.py URL -e 2 --overwrite
  vixcloud-series-dl.py URL --title "Nome Serie" --season-number 2 -s 1
  vixcloud-series-dl.py https://www.animeunity.so/anime/2527-the-promised-neverland-ita -e 1-3
"""

import argparse
import concurrent.futures as cf
import hashlib
import html
import http.client
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import urllib.parse
import urllib.request
from pathlib import Path

UA = "Mozilla/5.0 (X11; Linux x86_64; rv:130.0) Gecko/20100101 Firefox/130.0"
ATTR_RE = re.compile(r'([A-Z0-9-]+)=("[^"]*"|[^,]*)')
SEGMENT_TIMEOUT = 20
SEGMENT_RETRIES = 5



def http_get(url, referer=None, extra=None):
    headers = {"User-Agent": UA, "Accept-Language": "it,en-US;q=0.9,en;q=0.8"}
    if referer:
        headers["Referer"] = referer
    headers.update(extra or {})
    req = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(req, timeout=30) as resp:
        return resp.read().decode("utf-8", "replace")


def parse_range(text, available):
    """'1,3-5' -> {1,3,4,5}; '1,5-' -> {1} + tutti da 5 in poi; None -> tutti."""
    if not text:
        return set(available)
    out = set()
    for part in text.split(","):
        lo, sep, hi = part.strip().partition("-")
        if sep and not hi:
            out.update(n for n in available if n >= int(lo))
        else:
            out.update(range(int(lo), int(hi or lo) + 1))
    return out


def inertia_props(page_html):
    m = re.search(r'data-page="([^"]*)"', page_html)
    if not m:
        raise RuntimeError("data-page non trovato: URL non valido?")
    page = json.loads(html.unescape(m.group(1)))
    return page["props"], page.get("version", "")


def fetch_season(title_url, number, version):
    raw = http_get(
        f"{title_url}/season-{number}",
        extra={"X-Inertia": "true", "X-Inertia-Version": version},
    )
    return json.loads(raw)["props"]["loadedSeason"]["episodes"]


def iframe_embed_url(base, locale, title_id, episode_id=None):
    query = f"?episode_id={episode_id}" if episode_id else ""
    page = http_get(f"{base}/{locale}/iframe/{title_id}{query}", referer=base + "/")
    m = re.search(r'<iframe[^>]+src="([^"]+)"', page)
    if not m:
        raise RuntimeError("iframe del player non trovato")
    return html.unescape(m.group(1))


def animeunity_embed_url(base, episode_id):
    return http_get(f"{base}/embed-url/{episode_id}", referer=base + "/").strip()


def embed_master_url(base, embed_url):
    embed = http_get(embed_url, referer=base + "/")
    m = re.search(r"window\.masterPlaylist\s*=\s*\{\s*params:\s*\{(.*?)\}\s*,\s*url:\s*'([^']+)'", embed, re.S)
    if not m:
        raise RuntimeError("masterPlaylist non trovata nella pagina embed")
    url = m.group(2)
    params = {k: v for k, v in re.findall(r"'(\w+)':\s*'([^']*)'", m.group(1)) if v}

    # Il player replica lang/scz dell'embed e chiede FHD se consentito.
    embed_q = dict(urllib.parse.parse_qsl(urllib.parse.urlparse(embed_url).query))
    for key in ("scz", "lang"):
        if key in embed_q:
            params[key] = embed_q[key]
    if re.search(r"window\.canPlayFHD\s*=\s*true", embed):
        params["h"] = "1"

    # Per i film l'url contiene gia' una query (?b=1) da preservare.
    split = urllib.parse.urlparse(url)
    params = {**dict(urllib.parse.parse_qsl(split.query)), **params}
    return split._replace(query=urllib.parse.urlencode(params)).geturl(), embed_url


def parse_attrs(line):
    return {k: v.strip('"') for k, v in ATTR_RE.findall(line.split(":", 1)[1])}


def build_local_master(master_text, quality, subs_filter):
    """Master ridotto: tutte le tracce audio, sottotitoli filtrati, una sola variante video.

    Restituisce (testo, audio, subs) con audio/subs come liste di attributi nell'ordine di output.
    """
    lines = master_text.splitlines()
    audio, subs, variants = [], [], []
    for i, line in enumerate(lines):
        if line.startswith("#EXT-X-MEDIA:"):
            attrs = parse_attrs(line)
            if attrs.get("TYPE") == "AUDIO":
                audio.append((line, attrs))
            elif attrs.get("TYPE") == "SUBTITLES":
                lang = attrs.get("LANGUAGE", "").split("-")[-1]
                if subs_filter is None or lang in subs_filter:
                    subs.append((line, attrs))
        elif line.startswith("#EXT-X-STREAM-INF:"):
            variants.append((parse_attrs(line), line, lines[i + 1]))
    if not variants:
        raise RuntimeError("nessuna variante video nella master playlist")

    if quality == "best":
        attrs, inf, uri = max(variants, key=lambda v: int(v[0].get("BANDWIDTH", 0)))
    else:
        wanted = [v for v in variants if v[0].get("RESOLUTION", "").endswith("x" + quality.rstrip("p"))]
        if not wanted:
            have = ", ".join(v[0].get("RESOLUTION", "?") for v in variants)
            raise RuntimeError(f"qualita' {quality} non disponibile ({have})")
        attrs, inf, uri = wanted[0]

    if not subs:
        inf = re.sub(r',SUBTITLES="[^"]*"', "", inf)
    out = ["#EXTM3U"] + [l for l, _ in audio] + [l for l, _ in subs] + [inf, uri]
    return "\n".join(out) + "\n", [a for _, a in audio], [s for _, s in subs]


def media_duration(path):
    res = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)],
        capture_output=True, text=True)
    try:
        return float(res.stdout.strip())
    except ValueError:
        return None


def fetch_bytes(url):
    """Scarica un segmento con timeout e nuovi tentativi (backoff esponenziale)."""
    last = None
    for attempt in range(SEGMENT_RETRIES):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=SEGMENT_TIMEOUT) as resp:
                return resp.read()
        except (OSError, http.client.HTTPException) as exc:
            last = exc
            if attempt < SEGMENT_RETRIES - 1:
                time.sleep(min(2 ** attempt, 10))
    raise RuntimeError(f"download fallito dopo {SEGMENT_RETRIES} tentativi: {url.split('?')[0]} ({last})")


def playlist_key(url):
    """Nome stabile della playlist (senza token), cosi' i segmenti gia' scaricati si riusano."""
    parts = urllib.parse.urlparse(url)
    query = sorted((k, v) for k, v in urllib.parse.parse_qsl(parts.query) if k in ("type", "rendition"))
    return "p" + hashlib.sha1(f"{parts.path}?{query}".encode()).hexdigest()[:10]


def localize_playlist(url, text, workdir, tasks):
    """Riscrive una playlist media con percorsi locali; accoda i download. Ritorna (nome file, durata)."""
    name = playlist_key(url)
    (workdir / name).mkdir(parents=True, exist_ok=True)
    out, duration, n = [], 0.0, 0
    for line in text.splitlines():
        if line.startswith("#EXT-X-BYTERANGE"):
            raise RuntimeError("playlist con byte-range non supportata")
        if line.startswith("#EXTINF:"):
            duration += float(line[8:].split(",")[0])
        m = re.search(r'URI="([^"]+)"', line)
        if line.startswith(("#EXT-X-KEY:", "#EXT-X-MAP:")) and m:
            rel = f"{name}/aux{n}.bin"
            tasks.append((urllib.parse.urljoin(url, m.group(1)), workdir / rel))
            line = line[:m.start(1)] + rel + line[m.end(1):]
            n += 1
        elif line and not line.startswith("#"):
            rel = f"{name}/{n:05d}{Path(urllib.parse.urlparse(line).path).suffix}"
            tasks.append((urllib.parse.urljoin(url, line), workdir / rel))
            line = rel
            n += 1
        out.append(line)
    (workdir / f"{name}.m3u8").write_text("\n".join(out) + "\n")
    return f"{name}.m3u8", duration


def localize_master(local_master, referer, workdir):
    """Scarica le playlist del master ridotto e le sostituisce con copie locali.

    Ritorna (testo master, lista download, durata video attesa).
    """
    tasks, expected, out = [], None, []
    lines = local_master.splitlines()
    for i, line in enumerate(lines):
        is_variant = i > 0 and lines[i - 1].startswith("#EXT-X-STREAM-INF:")
        m = re.search(r'URI="([^"]+)"', line)
        if line.startswith("#EXT-X-MEDIA:") and m:
            uri = m.group(1)
        elif is_variant:
            uri = line
        else:
            out.append(line)
            continue
        rel, duration = localize_playlist(uri, http_get(uri, referer=referer), workdir, tasks)
        if is_variant:
            expected = duration
            line = rel
        else:
            line = line[:m.start(1)] + rel + line[m.end(1):]
        out.append(line)
    return "\n".join(out) + "\n", tasks, expected


def fetch_to(url, path, stats):
    if path.exists():
        stats.add(path.stat().st_size, cached=True)
        return
    data = fetch_bytes(url)
    tmp = path.with_name(path.name + ".part")
    tmp.write_bytes(data)
    tmp.rename(path)
    stats.add(len(data))


class Stats:
    def __init__(self, total):
        self.total, self.done, self.cached, self.size = total, 0, 0, 0
        self.start = time.monotonic()
        self.lock = threading.Lock()

    def add(self, size, cached=False):
        with self.lock:
            self.done += 1
            self.cached += cached
            if not cached:
                self.size += size

    def line(self):
        with self.lock:
            speed = self.size / max(time.monotonic() - self.start, 0.1) / 1e6
            note = f" ({self.cached} gia' presenti)" if self.cached else ""
            return (f"\r[dl] {self.done}/{self.total} segmenti  {self.size / 1e6:.0f} MB  "
                    f"{speed:.1f} MB/s{note}   ")


def download_all(tasks, jobs):
    stats = Stats(len(tasks))
    ex = cf.ThreadPoolExecutor(max_workers=jobs)
    try:
        pending = {ex.submit(fetch_to, url, path, stats) for url, path in tasks}
        while pending:
            done, pending = cf.wait(pending, timeout=0.5, return_when=cf.FIRST_EXCEPTION)
            sys.stderr.write(stats.line())
            sys.stderr.flush()
            for fut in done:
                fut.result()
    except BaseException:
        ex.shutdown(wait=False, cancel_futures=True)
        raise
    ex.shutdown()
    sys.stderr.write("\n")


def download(master_url, referer, out_path, quality, subs_filter, jobs):
    master_text = http_get(master_url, referer=referer)
    if not master_text.startswith("#EXTM3U"):
        raise RuntimeError("la risposta non e' una playlist HLS")
    local, audio, subs = build_local_master(master_text, quality, subs_filter)

    # La cartella di lavoro resta in caso di errore: un nuovo tentativo riparte dai segmenti gia' scaricati.
    resolution = re.search(r"RESOLUTION=(\d+x\d+)", local)
    workdir = out_path.parent / f".{out_path.stem}.{resolution.group(1) if resolution else 'dl'}.dl"
    workdir.mkdir(parents=True, exist_ok=True)
    local, tasks, expected = localize_master(local, referer, workdir)
    (workdir / "master.m3u8").write_text(local)
    download_all(tasks, jobs)

    cmd = [
        "ffmpeg", "-nostdin", "-loglevel", "error",
        "-protocol_whitelist", "file,crypto,data",
        "-allowed_extensions", "ALL", "-extension_picky", "0",
        "-i", str(workdir / "master.m3u8"),
        "-map", "0:v", "-map", "0:a", "-map", "0:s?", "-c:v", "copy", "-c:a", "copy", "-c:s", "srt",
    ]
    part = out_path.with_name(out_path.name + ".part")
    try:
        for i, a in enumerate(audio):
            cmd += [f"-metadata:s:a:{i}", f"language={a.get('LANGUAGE', 'und')}",
                    f"-metadata:s:a:{i}", f"title={a.get('NAME', '')}"]
        for i, s in enumerate(subs):
            cmd += [f"-metadata:s:s:{i}", f"language={s.get('LANGUAGE', 'und').split('-')[-1]}",
                    f"-metadata:s:s:{i}", f"title={s.get('NAME', '')}"]
        cmd += ["-f", "matroska", "-y", str(part)]
        print("[mux] ...", file=sys.stderr)
        subprocess.run(cmd, check=True)
        actual = media_duration(part)
        if expected and actual is not None and actual < expected - max(5, expected * 0.01):
            shutil.rmtree(workdir, ignore_errors=True)
            raise RuntimeError(f"file incompleto: durata {actual:.0f}s su {expected:.0f}s attesi")
        part.rename(out_path)
    except BaseException:
        part.unlink(missing_ok=True)
        raise
    shutil.rmtree(workdir, ignore_errors=True)


def animeunity_related(page, page_url):
    """Anime correlati dalla pagina: [(anno, tipo, url, titolo)]; la voce attiva e' la pagina stessa."""
    related = []
    for block in page.split('class="related-item')[1:]:
        title = re.search(r'related-anime-title">(.*?)</strong>', block, re.S)
        info = re.search(r'related-info[^>]*>\s*(.*?)\s*</div>', block, re.S)
        if not title or not info:
            continue
        href = re.search(r'<a href="([^"]+)"', block)
        kind, _, year = html.unescape(info.group(1)).partition(" - ")
        related.append((year.strip(), kind.strip(), href.group(1) if href else page_url,
                        html.unescape(title.group(1)).strip()))
    return related


def animeunity_episodes(base, anime):
    """Elenco episodi (info_api e' paginata a blocchi di 120)."""
    episodes = []
    # Per gli anime in corso il conteggio nella pagina puo' essere 0: il totale affidabile e' nella risposta API.
    total = int(anime["episodes_count"] or 0)
    start = 1
    while start <= max(total, 1):
        data = json.loads(http_get(
            f"{base}/info_api/{anime['id']}/0?start_range={start}&end_range={start + 119}",
            referer=base + "/"))
        total = max(total, int(data.get("episodes_count") or 0))
        episodes += data["episodes"]
        start += 120
    return episodes


def episode_number(raw):
    value = float(raw)
    return int(value) if value.is_integer() else value


def episode_label(number):
    return f"E{number:02d}" if isinstance(number, int) else f"E{number}"


def safe_name(text):
    name = re.sub(r'[\\/*?"<>|]', "_", text.replace(": ", " - ")).replace(":", "_").strip()
    name = re.sub(r"\s+-\s+", "-", name)
    return re.sub(r"\s+", "_", name)


DEFAULT_OUTPUT = Path(
    os.environ.get(
        "VIX_DL_OUTPUT",
        str(Path.home() / "Videos") if os.name == "nt" else "/mnt/nas326/Multimedia",
    )
)



def show_usage():
    prog = Path(sys.argv[0]).name
    print(f"""Uso: {prog} URL [-s SEASONS] [-e EPISODES] [-o OUTPUT] [-q QUALITY] [--subs LANGS]
     {' ' * len(prog)} [-j JOBS] [--retries N] [--title TITLE] [--season-number N]
     {' ' * len(prog)} [--movie] [--overwrite] [--list] [--related]

Scarica serie TV, film e anime da StreamingCommunity e AnimeUnity (player
vixcloud) in MKV multilingua, senza ricodifica.

Argomenti:
  URL                   Pagina del titolo (https://.../it/titles/5431-house-of-the-dragon)
                        o dell'anime (https://www.animeunity.so/anime/2527-...)

Opzioni:
  -s, --seasons SEASONS Serie: stagioni, es. 1,3-4 o 2- (default: tutte;
                        ignorato per AnimeUnity)
  -e, --episodes EPS    Serie: episodi, es. 1-3 o 1,5- (default: tutti)
  -o, --output DIR      Cartella di output
                        default: {DEFAULT_OUTPUT}
  -q, --quality Q       best oppure altezza, es. 720p
                        default: best
  --subs LANGS          Lingue sottotitoli (ISO 639-2, virgola), 'all' o 'none'
                        default: ita,eng
  -j, --jobs N          Download di segmenti in parallelo
                        default: 8
  --retries N           Tentativi per episodio in caso di errore
                        default: 3
  --title TITLE         Usa questo titolo per cartelle e nomi file al posto di
                        quello del sito
  --season-number N     Usa questo numero di stagione per cartelle e nomi file
                        (richiede una sola stagione)
  --movie               Solo AnimeUnity: tratta l'anime (un solo episodio) come film,
                        senza SxxEyy. Automatico per gli anime di tipo Movie con un
                        solo episodio
  --overwrite           Riscarica e sovrascrive i file gia' esistenti (il vecchio
                        file resta finche' il nuovo non e' completo)
  --list                Elenca stagioni ed episodi senza scaricare
  --related             Solo AnimeUnity: elenca gli anime correlati (anno, tipo, URL,
                        titolo separati da tab) senza scaricare
  -h, --help            Mostra questo aiuto

Esempi:
  {prog} https://.../it/titles/12824-spider-man-brand-new-day
  {prog} URL --list
  {prog} URL -s 1 -e 1-3
  {prog} URL -s 2 --subs all -q 720p
  {prog} URL -e 2 --overwrite
  {prog} URL --title "Nome Serie" --season-number 2 -s 1
  {prog} https://www.animeunity.so/anime/2527-the-promised-neverland-ita -e 1-3""")


def main():
    ap = argparse.ArgumentParser(add_help=False)
    ap.error = lambda message: (print(f"Errore: {message}\n", file=sys.stderr), show_usage(), sys.exit(2))
    ap.add_argument("-h", "--help", action="store_true")
    ap.add_argument("url", nargs="?")
    ap.add_argument("-s", "--seasons")
    ap.add_argument("-e", "--episodes")
    ap.add_argument("-o", "--output", default=str(DEFAULT_OUTPUT))
    ap.add_argument("-q", "--quality", default="best")
    ap.add_argument("--subs", default="ita,eng")
    ap.add_argument("-j", "--jobs", type=int, default=8)
    ap.add_argument("--retries", type=int, default=3)
    ap.add_argument("--title")
    ap.add_argument("--season-number", type=int)
    ap.add_argument("--movie", action="store_true")
    ap.add_argument("--overwrite", action="store_true")
    ap.add_argument("--list", action="store_true")
    ap.add_argument("--related", action="store_true")
    args = ap.parse_args()

    if args.help:
        show_usage()
        sys.exit(0)
    if not args.url:
        show_usage()
        sys.exit(2)

    output_dir = Path(os.path.abspath(os.path.expanduser(args.output)))

    if args.season_number is not None and args.season_number < 0:
        ap.error("--season-number deve essere >= 0")
    title_override = safe_name(args.title.strip()) if args.title and args.title.strip() else None

    subs_filter = None if args.subs == "all" else set() if args.subs == "none" else set(args.subs.split(","))

    parsed = urllib.parse.urlparse(args.url)
    base = f"{parsed.scheme}://{parsed.netloc}"
    locale = parsed.path.strip("/").split("/")[0]
    title_url = args.url.split("?")[0].rstrip("/")
    anime_site = "animeunity" in parsed.netloc

    if args.related:
        if not anime_site:
            ap.error("--related funziona solo con AnimeUnity")
        page_url = "/".join(title_url.split("/")[:5])
        for year, kind, url, name in animeunity_related(http_get(page_url, referer=base + "/"), page_url):
            print(f"{year}\t{kind}\t{url}\t{name}")
        return

    # Ogni job: (etichetta, nome episodio, episode_id o None per i film, file di output)
    jobs = []
    anime_movie = False
    if anime_site:
        # /anime/<id>-<slug>[/<episode_id>]: la pagina contiene i dati dell'anime come attributo HTML.
        page = http_get("/".join(title_url.split("/")[:5]), referer=base + "/")
        m = re.search(r'<video-player\s+anime="([^"]*)"', page)
        if not m:
            raise RuntimeError("dati dell'anime non trovati: URL non valido?")
        anime = json.loads(html.unescape(m.group(1)))
        show = title_override or safe_name(anime.get("title_eng") or anime["title"])
        season_out = args.season_number if args.season_number is not None else 1
        episodes = animeunity_episodes(base, anime)
        numbers = [episode_number(ep["number"]) for ep in episodes]
        wanted = parse_range(args.episodes, numbers)
        anime_movie = len(episodes) == 1 and (args.movie or anime.get("type") == "Movie")
        if args.movie and len(episodes) != 1:
            ap.error("--movie richiede un anime con un solo episodio")
        for ep, number in zip(episodes, numbers):
            if number in wanted:
                if anime_movie:
                    jobs.append((show, "", ep["id"], output_dir / f"{show}.mkv"))
                    continue
                label = f"S{season_out:02d}{episode_label(number)}"
                out = output_dir / show / f"S{season_out:02d}" / f"{show}-{label}.mkv"
                jobs.append((label, "", ep["id"], out))
    else:
        props, version = inertia_props(http_get(title_url))
        title = props["title"]
        show = title_override or safe_name(title["name"])
        if title.get("type") == "movie":
            jobs.append((show, "", None, output_dir / f"{show}.mkv"))
        else:
            seasons = {s["number"]: s for s in title["seasons"]}
            wanted_seasons = sorted(parse_range(args.seasons, seasons) & set(seasons))
            if args.season_number is not None and len(wanted_seasons) > 1:
                ap.error("--season-number richiede una sola stagione: usa -s per sceglierla")
            loaded = props["loadedSeason"]
            for sn in wanted_seasons:
                episodes = loaded["episodes"] if sn == loaded["number"] else fetch_season(title_url, sn, version)
                wanted = parse_range(args.episodes, [e["number"] for e in episodes])
                for ep in episodes:
                    if ep["number"] in wanted:
                        out_sn = args.season_number if args.season_number is not None else sn
                        label = f"S{out_sn:02d}E{ep['number']:02d}"
                        out = output_dir / show / f"S{out_sn:02d}" / f"{show}-{label}.mkv"
                        jobs.append((label, ep["name"], ep["id"], out))

    if args.list:
        for label, name, _, _ in jobs:
            print(f"{label}  {name}".rstrip())
        return

    is_movie = anime_movie or (not anime_site and title.get("type") == "movie")
    dest = output_dir if is_movie else output_dir / show
    print(f"Cartella di destinazione: {dest}")

    done, skipped, failed = [], [], []
    for label, name, episode_id, out in jobs:
        if out.exists() and not args.overwrite:
            print(f"[skip] {label}: {out} esiste gia'")
            skipped.append(out)
            continue
        out.parent.mkdir(parents=True, exist_ok=True)
        print(f"[....] {label} {name}".rstrip())
        for attempt in range(1, max(args.retries, 1) + 1):
            try:
                # Ogni tentativo richiede un nuovo embed, quindi un token fresco.
                if anime_site:
                    embed_url = animeunity_embed_url(base, episode_id)
                else:
                    embed_url = iframe_embed_url(base, locale, title["id"], episode_id)
                master_url, embed_url = embed_master_url(base, embed_url)
                download(master_url, embed_url, out, args.quality, subs_filter, args.jobs)
                print(f"[ ok ] {out}")
                done.append(out)
                break
            except (RuntimeError, OSError, subprocess.CalledProcessError) as exc:
                if attempt >= args.retries:
                    failed.append(label)
                    print(f"[FAIL] {label}: {exc}", file=sys.stderr)
                else:
                    print(f"[retry] {label} (tentativo {attempt}/{args.retries}): {exc}", file=sys.stderr)
                    time.sleep(5 * attempt)

    print(f"\nRiepilogo: {len(done)} scaricati, {len(skipped)} gia' presenti, {len(failed)} falliti")
    for out in done:
        print(f"  + {out.relative_to(dest)}")
    for label in failed:
        print(f"  ! {label}")
    print(f"Cartella di destinazione: {dest}")

    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
