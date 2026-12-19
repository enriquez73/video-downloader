"""Master playlist HLS: filtro di tracce audio, sottotitoli e qualita'."""

import re

ATTR_RE = re.compile(r'([A-Z0-9-]+)=("[^"]*"|[^,]*)')


def parse_attrs(line):
    return {k: v.strip('"') for k, v in ATTR_RE.findall(line.split(":", 1)[1])}


def build_local_master(master_text, quality, subs_filter, audio_filter=None):
    """Master ridotto: tracce audio e sottotitoli filtrati, una sola variante video.

    Restituisce (testo, audio, subs) con audio/subs come liste di attributi nell'ordine di output.
    """
    lines = master_text.splitlines()
    audio, subs, variants = [], [], []
    for i, line in enumerate(lines):
        if line.startswith("#EXT-X-MEDIA:"):
            attrs = parse_attrs(line)
            if attrs.get("TYPE") == "AUDIO":
                lang = attrs.get("LANGUAGE", "").split("-")[-1]
                if audio_filter is None or lang in audio_filter:
                    audio.append((line, attrs))
            elif attrs.get("TYPE") == "SUBTITLES":
                lang = attrs.get("LANGUAGE", "").split("-")[-1]
                if subs_filter is None or lang in subs_filter:
                    subs.append((line, attrs))
        elif line.startswith("#EXT-X-STREAM-INF:"):
            variants.append((parse_attrs(line), line, lines[i + 1]))
    if not variants:
        raise RuntimeError("nessuna variante video nella master playlist")
    if audio_filter is not None and not audio:
        raise RuntimeError(f"nessuna traccia audio nelle lingue richieste ({','.join(sorted(audio_filter))})")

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
