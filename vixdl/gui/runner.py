"""Esecuzione della CLI come sottoprocesso e lettura del suo output."""

import codecs
import os
import re
import signal
import subprocess
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
CLI_PREFIX = [sys.executable, "-u", "-m", "vixdl.cli"]
# il sottoprocesso trova il pacchetto qualunque sia la cartella corrente (che resta quella dell'utente
# per i percorsi relativi di --output)
CLI_ENV = {**os.environ, "PYTHONPATH": os.pathsep.join(filter(None, [str(PROJECT_ROOT), os.environ.get("PYTHONPATH")]))}

PROGRESS = re.compile(r"\[dl\]\s+(\d+)/(\d+) segmenti\s+(.*)")
ENCODE = re.compile(r"\[enc\]\s+(\d+)%\s*(.*)")


def run_cli(args, timeout):
    return subprocess.run(
        CLI_PREFIX + args,
        capture_output=True,
        text=True,
        stdin=subprocess.DEVNULL,
        timeout=timeout,
        env=CLI_ENV,
    )


def start_cli(cmd):
    return subprocess.Popen(
        cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        stdin=subprocess.DEVNULL,
        start_new_session=True,
        env=CLI_ENV,
    )


def fetch_languages(url):
    """Lingue audio disponibili: ([(lingua, episodi, totale)], errore)."""
    try:
        res = run_cli([url, "--languages"], timeout=120)
    except (OSError, subprocess.SubprocessError) as exc:
        return [], str(exc)
    rows = [line.split("\t") for line in res.stdout.splitlines() if line.count("\t") == 2]
    if rows:
        return rows, None
    return [], (res.stderr.strip().splitlines() or ["Nessuna lingua trovata."])[-1]


def format_languages(rows):
    return ", ".join(f"{lang} {n}/{total}" for lang, n, total in rows)


def fetch_related(url):
    """Anime correlati: ([(anno, tipo, url, titolo)], errore)."""
    try:
        res = run_cli([url, "--related"], timeout=60)
        rows = [line.split("\t") for line in res.stdout.splitlines() if line.count("\t") == 3]
        error = None if rows else (res.stderr.strip().splitlines() or ["Nessun anime correlato trovato."])[-1]
    except (OSError, subprocess.SubprocessError) as exc:
        rows, error = [], str(exc)
    return rows, error


def count_episodes(cmds):
    """Esegue ogni comando con --list per conoscere il numero totale di episodi (0 se qualcosa fallisce)."""
    total = 0
    for cmd in cmds:
        try:
            res = subprocess.run(
                cmd + ["--list"],
                capture_output=True,
                text=True,
                stdin=subprocess.DEVNULL,
                timeout=120,
                env=CLI_ENV,
            )
        except (OSError, subprocess.SubprocessError):
            return 0
        lines = [line for line in res.stdout.splitlines() if line.strip()]
        if res.returncode != 0 or not lines:
            return 0
        total += len(lines)
    return total


def read_output(proc, lines):
    """Divide l'output in righe e le mette in coda; '\\r' indica una riga di avanzamento che verra' sostituita.

    Alla fine mette (None, codice di uscita).
    """
    buf = ""
    decoder = codecs.getincrementaldecoder("utf-8")("replace")
    while True:
        chunk = os.read(proc.stdout.fileno(), 4096)
        if not chunk:
            break
        buf += decoder.decode(chunk)
        while True:
            positions = [p for p in (buf.find("\r"), buf.find("\n")) if p >= 0]
            if not positions:
                break
            p = min(positions)
            lines.put((buf[:p], buf[p] == "\r"))
            buf = buf[p + 1 :]
    if buf:
        lines.put((buf, False))
    lines.put((None, proc.wait()))


def kill(proc):
    try:
        os.killpg(proc.pid, signal.SIGTERM)
    except ProcessLookupError:
        pass
