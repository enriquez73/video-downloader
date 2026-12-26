"""Orchestrazione della CLI: opzioni -> job -> download con tentativi -> riepilogo."""

import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

from .. import loki
from ..download import download
from ..naming import safe_name
from ..sites import UsageError, site_for
from ..sites.vixcloud import embed_master_url
from .parser import build_parser, show_usage


def print_languages(site, include_hidden):
    per_episode, counts, total = site.languages(include_hidden)
    for i, langs in enumerate(per_episode, 1):
        print(f"[ep{i:2d}] {', '.join(langs)}" if langs else f"[ep{i:2d}] NESSUN VIDEO")
    print()
    for lang, count in sorted(counts.items(), key=lambda kv: -kv[1]):
        print(f"{lang}\t{count}\t{total}")


def download_job(site, job, args, subs_filter, audio_filter):
    """Scarica un job con i tentativi richiesti; ritorna True se riuscito."""
    for attempt in range(1, max(args.retries, 1) + 1):
        try:
            # Ogni tentativo richiede un nuovo embed, quindi un token fresco.
            master_url, embed_url = embed_master_url(site.base, site.embed_url(job))
            download(master_url, embed_url, job.out, args.quality, subs_filter, args.jobs, audio_filter,
                     args.reencode)
            print(f"[ ok ] {job.out}")
            return True
        except (RuntimeError, OSError, subprocess.CalledProcessError) as exc:
            if attempt >= args.retries:
                print(f"[FAIL] {job.label}: {exc}", file=sys.stderr)
                return False
            print(f"[retry] {job.label} (tentativo {attempt}/{args.retries}): {exc}", file=sys.stderr)
            time.sleep(5 * attempt)
    return False


def setup_output():
    """Se l'output e' rediretto Windows usa cp1252 e CRLF: forza UTF-8 e LF, attesi dalla GUI."""
    for stream in (sys.stdout, sys.stderr):
        if stream and not stream.isatty():
            stream.reconfigure(encoding="utf-8", newline="\n")


def main():
    setup_output()
    ap = build_parser()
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
    audio_filter = None if args.audio_langs == "all" else set(args.audio_langs.split(","))

    site = site_for(args.url)
    try:
        site.check_args(args)
        if args.related:
            for year, kind, url, name in site.related():
                print(f"{year}\t{kind}\t{url}\t{name}")
            return
        if args.languages:
            print_languages(site, args.include_hidden)
            return
        jobs = site.jobs(args, output_dir, title_override)
    except UsageError as exc:
        ap.error(str(exc))

    if args.list:
        for job in jobs:
            print(f"{job.label}  {job.name}".rstrip())
        return

    dest = site.dest(output_dir)
    # solo i download veri vanno a Loki: --list/--languages/--related (usati spesso dalla GUI) no
    loki.setup(url=args.url)
    missing = [tool for tool in ("ffmpeg", "ffprobe") if not shutil.which(tool)]
    if missing:
        print(f"Errore: non trovato nel PATH: {', '.join(missing)}", file=sys.stderr)
        sys.exit(1)
    print(f"Cartella di destinazione: {dest}")

    done, skipped, failed = [], [], []
    for job in jobs:
        if job.out.exists() and not args.overwrite:
            print(f"[skip] {job.label}: {job.out} esiste gia'")
            skipped.append(job.out)
            continue
        job.out.parent.mkdir(parents=True, exist_ok=True)
        loki.context(job=job.label)
        print(f"[....] {job.label} {job.name}".rstrip())
        if download_job(site, job, args, subs_filter, audio_filter):
            done.append(job.out)
        else:
            failed.append(job.label)

    loki.context(job=None)
    print(f"\nRiepilogo: {len(done)} scaricati, {len(skipped)} gia' presenti, {len(failed)} falliti")
    for out in done:
        print(f"  + {out.relative_to(dest)}")
    for label in failed:
        print(f"  ! {label}")
    print(f"Cartella di destinazione: {dest}")
    loki.event(f"fine: {len(done)} scaricati, {len(skipped)} gia' presenti, {len(failed)} falliti",
               "error" if failed else "info", event="summary", done=len(done), skipped=len(skipped),
               failed=len(failed), dest=dest)

    sys.exit(1 if failed else 0)
