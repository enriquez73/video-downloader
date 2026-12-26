"""Wrapper di ffprobe/ffmpeg: durata, dimensioni, ricodifica."""

import re
import subprocess
import sys

from ..config import MAX_HEIGHT, MAX_WIDTH, REENCODE_CRF, REENCODE_PRESET

# Memoria del decoder in macroblocchi (MaxDpbMbs, H.264 tabella A-1) per livello.
MAX_DPB_MBS = {9: 396, 10: 396, 11: 900, 12: 2376, 13: 2376, 20: 2376, 21: 4752, 22: 8100, 30: 8100,
               31: 18000, 32: 20480, 40: 32768, 41: 32768, 42: 34816, 50: 110400, 51: 184320, 52: 184320}
MAX_REFS = 4  # il massimo a 1080p per i livelli 4.0 e 4.1


def media_duration(path):
    res = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)],
        capture_output=True, text=True)
    try:
        return float(res.stdout.strip())
    except ValueError:
        return None


def video_size(path):
    """(larghezza, altezza) del primo stream video, o None."""
    res = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height",
         "-of", "csv=p=0:s=x", str(path)],
        capture_output=True, text=True)
    try:
        w, h = (int(x) for x in res.stdout.strip().split("x")[:2])
        return w, h
    except ValueError:
        return None


def h264_info(path):
    """Intestazione H.264 (SPS) del primo video: dict con mbs, level, refs, allowed; None se non e' H.264."""
    res = subprocess.run(
        ["ffmpeg", "-nostdin", "-hide_banner", "-v", "trace", "-i", str(path), "-map", "0:v:0", "-c", "copy",
         "-frames:v", "1", "-bsf:v", "trace_headers", "-f", "null", "-"],
        capture_output=True, encoding="utf-8", errors="replace")

    def field(name):
        m = re.search(rf"\b{name}\s+[01]+ = (\d+)", res.stderr)
        return int(m.group(1)) if m else None

    level, refs = field("level_idc"), field("max_num_ref_frames")
    width, height = field("pic_width_in_mbs_minus1"), field("pic_height_in_map_units_minus1")
    if None in (level, refs, width, height):
        if res.returncode:
            raise RuntimeError("file non leggibile: " + (res.stderr.strip().splitlines() or ["?"])[-1])
        return None
    progressive = field("frame_mbs_only_flag") != 0
    mbs = (width + 1) * (height + 1) * (1 if progressive else 2)
    allowed = min(MAX_DPB_MBS[level] // mbs, 16) if level in MAX_DPB_MBS else 16
    return {"mbs": mbs, "level": level, "refs": refs, "allowed": allowed, "progressive": progressive}


def too_many_refs(info):
    """True se il video usa piu' frame di riferimento di quanti ne ammetta il livello dichiarato.

    Es. 1080p livello 4.0 con 5 riferimenti invece di 4: i decoder hardware possono andare a scatti.
    """
    return bool(info) and info["refs"] > info["allowed"]


def compat_size(size):
    """Dimensioni ridotte per stare in MAX_WIDTH x MAX_HEIGHT (stesso aspetto), o None se gia' compatibile.

    Alcuni flussi (es. vecchi anime 4:3 a 1920x1440) superano il livello H.264 4.x dichiarato:
    i decoder hardware dei client Plex li riproducono a scatti.
    """
    if not size:
        return None
    w, h = size
    if w <= MAX_WIDTH and h <= MAX_HEIGHT:
        return None
    ratio = min(MAX_WIDTH / w, MAX_HEIGHT / h)
    return int(w * ratio) // 2 * 2, int(h * ratio) // 2 * 2


def reencode_video(src, dst, size, duration):
    """Ricodifica solo il video (H.264 High@4.1, ridimensionato se size non e' None); il resto e' copiato."""
    scale = ["-vf", f"scale={size[0]}:{size[1]}:flags=lanczos"] if size else []
    cmd = [
        "ffmpeg", "-nostdin", "-loglevel", "error", "-nostats", "-progress", "pipe:1",
        "-i", str(src), "-map", "0", "-c", "copy",
        "-c:v", "libx264", "-preset", REENCODE_PRESET, "-crf", str(REENCODE_CRF),
        "-profile:v", "high", "-level:v", "4.1", "-pix_fmt", "yuv420p",
        "-refs", str(MAX_REFS), *scale,
        "-f", "matroska", "-y", str(dst),
    ]
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, text=True)
    try:
        speed = ""
        for line in proc.stdout:
            key, _, value = line.strip().partition("=")
            if key == "speed":
                speed = value
            elif key == "out_time_us" and value.isdigit() and duration:
                pct = min(int(value) / 1e6 / duration * 100, 100)
                sys.stderr.write(f"\r[enc] {pct:.0f}%  velocita' {speed or '?'}   ")
                sys.stderr.flush()
        if proc.wait():
            raise subprocess.CalledProcessError(proc.returncode, cmd)
    except BaseException:
        proc.kill()
        proc.wait()
        raise
    sys.stderr.write("\n")



def mux_hls(master, audio, subs, part):
    """Unisce le tracce della master locale in un MKV (copia, sottotitoli in SRT) con lingue e titoli."""
    cmd = [
        "ffmpeg", "-nostdin", "-loglevel", "error",
        "-protocol_whitelist", "file,crypto,data",
        "-allowed_extensions", "ALL", "-extension_picky", "0",
        "-i", str(master),
        "-map", "0:v", "-map", "0:a", "-map", "0:s?", "-c:v", "copy", "-c:a", "copy", "-c:s", "srt",
    ]
    for i, a in enumerate(audio):
        cmd += [f"-metadata:s:a:{i}", f"language={a.get('LANGUAGE', 'und')}",
                f"-metadata:s:a:{i}", f"title={a.get('NAME', '')}"]
    for i, s in enumerate(subs):
        cmd += [f"-metadata:s:s:{i}", f"language={s.get('LANGUAGE', 'und').split('-')[-1]}",
                f"-metadata:s:s:{i}", f"title={s.get('NAME', '')}"]
    cmd += ["-f", "matroska", "-y", str(part)]
    print("[mux] ...", file=sys.stderr)
    subprocess.run(cmd, check=True)
