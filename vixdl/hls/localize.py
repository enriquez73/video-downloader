"""Riscrive le playlist HLS con percorsi locali e accoda i download dei segmenti."""

import hashlib
import re
import urllib.parse
from pathlib import Path

from ..net import http_get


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
    (workdir / f"{name}.m3u8").write_text("\n".join(out) + "\n", encoding="utf-8", newline="\n")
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
