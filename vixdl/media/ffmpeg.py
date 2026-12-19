"""Wrapper di ffprobe/ffmpeg: durata, dimensioni, ricodifica."""

import subprocess
import sys

from ..config import MAX_HEIGHT, MAX_WIDTH, REENCODE_CRF, REENCODE_PRESET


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
    """Ricodifica solo il video (H.264 High@4.1 ridimensionato); audio e sottotitoli copiati."""
    w, h = size
    cmd = [
        "ffmpeg", "-nostdin", "-loglevel", "error", "-nostats", "-progress", "pipe:1",
        "-i", str(src), "-map", "0", "-c", "copy",
        "-c:v", "libx264", "-preset", REENCODE_PRESET, "-crf", str(REENCODE_CRF),
        "-profile:v", "high", "-level:v", "4.1", "-pix_fmt", "yuv420p",
        "-vf", f"scale={w}:{h}:flags=lanczos",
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
