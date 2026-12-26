"""Download di un singolo episodio: master HLS -> segmenti locali -> MKV."""

import re
import shutil
import sys

from .config import MAX_HEIGHT, MAX_WIDTH
from .hls.downloader import download_all
from .hls.localize import localize_master
from .hls.master import build_local_master
from .media.ffmpeg import (
    compat_size,
    h264_info,
    media_duration,
    mux_hls,
    reencode_video,
    too_many_refs,
    video_size,
)
from .net import http_get


def download(master_url, referer, out_path, quality, subs_filter, jobs, audio_filter=None, reencode="auto"):
    master_text = http_get(master_url, referer=referer)
    if not master_text.startswith("#EXTM3U"):
        raise RuntimeError("la risposta non e' una playlist HLS")
    local, audio, subs = build_local_master(master_text, quality, subs_filter, audio_filter)

    # La cartella di lavoro resta in caso di errore: un nuovo tentativo riparte dai segmenti gia' scaricati.
    resolution = re.search(r"RESOLUTION=(\d+x\d+)", local)
    workdir = out_path.parent / f".{out_path.stem}.{resolution.group(1) if resolution else 'dl'}.dl"
    workdir.mkdir(parents=True, exist_ok=True)
    local, tasks, expected = localize_master(local, referer, workdir)
    (workdir / "master.m3u8").write_text(local, encoding="utf-8", newline="\n")
    download_all(tasks, jobs)

    part = out_path.with_name(out_path.name + ".part")
    try:
        mux_hls(workdir / "master.m3u8", audio, subs, part)
        actual = media_duration(part)
        if expected and actual is not None and actual < expected - max(5, expected * 0.01):
            shutil.rmtree(workdir, ignore_errors=True)
            raise RuntimeError(f"file incompleto: durata {actual:.0f}s su {expected:.0f}s attesi")
        target = reason = None
        if reencode == "auto":
            size = video_size(part)
            target = compat_size(size)
            info = None
            if not target:
                try:
                    info = h264_info(part)
                except RuntimeError as exc:  # un controllo fallito non deve far perdere il download
                    print(f"[warn] frame di riferimento non verificati: {exc}", file=sys.stderr)
            if target:
                reason = (f"{size[0]}x{size[1]} -> {target[0]}x{target[1]} "
                          f"(oltre {MAX_WIDTH}x{MAX_HEIGHT}, a scatti su molti client)")
            elif too_many_refs(info) and info["progressive"]:
                reason = (f"({info['refs']} frame di riferimento, massimo {info['allowed']} per il livello "
                          f"{info['level'] / 10}: a scatti su alcuni client)")
        if reason:
            print(f"[enc] ricodifica video {reason}", file=sys.stderr)
            fixed = out_path.with_name(out_path.name + ".enc.part")
            try:
                reencode_video(part, fixed, target, actual or expected)
                fixed.replace(part)
            finally:
                fixed.unlink(missing_ok=True)
        part.replace(out_path)  # rename() su Windows fallisce se il file esiste (--overwrite)
    except BaseException:
        part.unlink(missing_ok=True)
        raise
    shutil.rmtree(workdir, ignore_errors=True)
