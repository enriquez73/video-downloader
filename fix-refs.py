#!/usr/bin/env python3
"""Ricodifica "in place" i video H.264 che usano piu' frame di riferimento di quanti ne ammetta il livello dichiarato.

Questi file (es. 1080p livello 4.0 con 5 riferimenti invece di 4) possono andare a scatti sui decoder
hardware, come quello della Fire TV Stick. Si ricodifica solo il video; audio, sottotitoli, capitoli e
allegati sono copiati. La nuova versione viene scritta accanto all'originale e lo sostituisce solo dopo le
verifiche: se qualcosa va storto, o si interrompe con Ctrl+C, l'originale resta intatto. Rilanciando lo
script i file gia' corretti vengono saltati.

Esempi:
  fix-refs.py Z:/Anime/DanMachi --dry-run
  fix-refs.py Z:/Anime/DanMachi/S01/DanMachi-S01E01.mkv --backup
  fix-refs.py Z:/Anime/DanMachi
"""

import argparse
import concurrent.futures as cf
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from vixdl.cli.main import setup_output
from vixdl.media.ffmpeg import MAX_DPB_MBS, MAX_REFS, h264_info, too_many_refs

EXTENSIONS = {".mkv"}
TARGET_LEVEL = 41
MAX_FRAME_MBS = 8192  # fotogramma massimo del livello 4.1


def media_info(path):
    """(durata, tipi degli stream, numero di fotogrammi video)."""
    res = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration:stream=codec_type", "-of", "json", str(path)],
        capture_output=True, encoding="utf-8", errors="replace", check=True)
    data = json.loads(res.stdout)
    res = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "v:0", "-count_packets",
         "-show_entries", "stream=nb_read_packets", "-of", "json", str(path)],
        capture_output=True, encoding="utf-8", errors="replace", check=True)
    frames = int(json.loads(res.stdout)["streams"][0]["nb_read_packets"])
    return float(data["format"]["duration"]), [s["codec_type"] for s in data["streams"]], frames


def encode(src, dst, refs, duration, args):
    cmd = [
        "ffmpeg", "-nostdin", "-loglevel", "error", "-nostats", "-progress", "pipe:1", "-i", str(src),
        "-map", "0", "-c", "copy",
        "-c:v:0", "libx264", "-preset", args.preset, "-crf", str(args.crf), "-refs:v:0", str(refs),
        "-profile:v:0", "high", "-level:v:0", "4.1", "-pix_fmt:v:0", "yuv420p",
        "-maxrate:v:0", "20M", "-bufsize:v:0", "25M",
        "-f", "matroska", "-y", str(dst),
    ]
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, encoding="utf-8", errors="replace")
    speed = "?"
    try:
        for line in proc.stdout:
            key, _, value = line.strip().partition("=")
            if key == "speed":
                speed = value.strip()
            elif key == "out_time_us" and value.isdigit():
                pct = min(int(value) / 1e6 / duration * 100, 100)
                sys.stderr.write(f"\r[enc] {pct:.0f}%  velocita' {speed}   ")
                sys.stderr.flush()
        if proc.wait():
            raise RuntimeError(f"ffmpeg terminato con codice {proc.returncode}")
    finally:
        if proc.poll() is None:
            proc.kill()
            proc.wait()
        sys.stderr.write("\n")


def verify(src_info, dst):
    duration, streams, frames = src_info
    new_duration, new_streams, new_frames = media_info(dst)
    if new_streams != streams:
        raise RuntimeError(f"tracce diverse: {new_streams} invece di {streams}")
    if new_frames != frames:
        raise RuntimeError(f"fotogrammi diversi: {new_frames} invece di {frames}")
    if abs(new_duration - duration) > 1:
        raise RuntimeError(f"durata diversa: {new_duration:.1f}s invece di {duration:.1f}s")
    info = h264_info(dst)
    if not info or too_many_refs(info):
        raise RuntimeError("il nuovo file non rispetta il limite dei riferimenti")


def fix(path, info, args):
    src_info = media_info(path)
    stat = path.stat()
    part = path.with_name(f".{path.name}.refs.part")  # stessa cartella: la sostituzione finale e' atomica
    try:
        encode(path, part, min(MAX_REFS, MAX_DPB_MBS[TARGET_LEVEL] // info["mbs"]), src_info[0], args)
        verify(src_info, part)
        now = path.stat()
        if (now.st_size, now.st_mtime_ns) != (stat.st_size, stat.st_mtime_ns):
            raise RuntimeError("l'originale e' cambiato durante la ricodifica")
        new_size = part.stat().st_size
        if os.name != "nt":
            shutil.copymode(path, part)
        if args.backup:
            backup = path.with_name(path.name + ".orig")
            if backup.exists():
                raise RuntimeError(f"esiste gia' {backup.name}")
            path.rename(backup)
            try:
                part.replace(path)
            except OSError:
                backup.rename(path)
                raise
        else:
            part.replace(path)
        return stat.st_size, new_size
    finally:
        part.unlink(missing_ok=True)


def find_files(paths):
    for p in paths:
        if p.is_dir():
            yield from sorted(f for f in p.rglob("*") if f.suffix.lower() in EXTENSIONS and not f.name.startswith("."))
        elif p.is_file() and p.suffix.lower() in EXTENSIONS:
            yield p
        else:
            sys.exit(f"Errore: non e' una cartella o un file .mkv: {p}")


def analyze(path):
    try:
        return h264_info(path)
    except (RuntimeError, OSError) as exc:
        return exc


def main():
    setup_output()
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("paths", nargs="+", type=Path, metavar="PERCORSO", help="file .mkv o cartelle (anche sottocartelle)")
    ap.add_argument("-n", "--dry-run", action="store_true", help="elenca i file da correggere senza modificarli")
    ap.add_argument("--backup", action="store_true", help="conserva l'originale come <nome>.mkv.orig")
    ap.add_argument("--crf", type=int, default=23, help="qualita' x264: piu' basso = migliore e piu' grande (default: 23)")
    ap.add_argument("--preset", default="medium", help="preset x264, es. fast o slow (default: medium)")
    args = ap.parse_args()

    missing = [tool for tool in ("ffmpeg", "ffprobe") if not shutil.which(tool)]
    if missing:
        sys.exit(f"Errore: non trovato nel PATH: {', '.join(missing)}")

    files = list(dict.fromkeys(find_files(args.paths)))
    print(f"Analisi di {len(files)} file...")
    with cf.ThreadPoolExecutor(6) as ex:
        infos = list(ex.map(analyze, files))

    todo, failed = [], []
    for path, info in zip(files, infos):
        if isinstance(info, Exception):
            print(f"[FAIL] {path}: {info}")
            failed.append(path)
        elif too_many_refs(info):
            note = f"livello {info['level'] / 10}, {info['refs']} riferimenti (max {info['allowed']})"
            if info["mbs"] > MAX_FRAME_MBS or not info["progressive"]:
                print(f"[skip] {path}: {note}, ma e' oltre 1080p o interlacciato: non gestito")
            else:
                print(f"[da correggere] {path}: {note}")
                todo.append((path, info))
    print(f"Da correggere: {len(todo)} su {len(files)}")
    if args.dry_run:
        sys.exit(1 if failed else 0)

    done = 0
    for i, (path, info) in enumerate(todo, 1):
        print(f"[{i}/{len(todo)}] {path}")
        try:
            old, new = fix(path, info, args)
            done += 1
            print(f"[ ok ] {old / 1e6:.0f} MB -> {new / 1e6:.0f} MB")
        except (RuntimeError, OSError, ValueError, KeyError, subprocess.CalledProcessError) as exc:
            failed.append(path)
            print(f"[FAIL] {path}: {exc} (originale intatto)", file=sys.stderr)
    print(f"\nRiepilogo: {done} corretti, {len(failed)} falliti")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        sys.exit("\nInterrotto: il file in corso non e' stato modificato.")
