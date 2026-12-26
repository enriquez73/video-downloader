"""Download di un singolo episodio: master HLS -> segmenti locali -> MKV."""

import re
import shutil
import sys

from .config import MAX_HEIGHT, MAX_WIDTH
from .hls.downloader import download_all
from .hls.localize import localize_master
from .hls.master import build_local_master
from .media.ffmpeg import compat_size, media_duration, mux_hls, reencode_video, video_size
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
        size = video_size(part)
        target = compat_size(size) if reencode == "auto" else None
        if target:
            print(f"[enc] ricodifica video {size[0]}x{size[1]} -> {target[0]}x{target[1]} "
                  f"(oltre {MAX_WIDTH}x{MAX_HEIGHT}, a scatti su molti client)", file=sys.stderr)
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
