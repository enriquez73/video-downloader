"""Invio dei log a Loki (stack Grafana sul Raspberry).

Le righe scritte su stdout/stderr continuano ad apparire nel terminale (e nella GUI) come prima e in piu'
vengono spedite a Loki in background, a gruppi. Le righe di avanzamento terminate da '\\r' non vengono
spedite, tranne l'ultima prima del '\\n' (il totale finale). Se Loki non risponde il download prosegue:
si perdono solo i log.

Disattivabile con VIXDL_LOKI_URL="" (vuota); un altro indirizzo si imposta con la stessa variabile.
"""

import atexit
import json
import os
import queue
import socket
import sys
import threading
import time
import urllib.request
import uuid

from .config import LOKI_URL

SERVICE = "vix-dl"
FLUSH_INTERVAL = 2.0
PUSH_TIMEOUT = 10
PUSH_ATTEMPTS = 2  # un nuovo invio non crea doppioni: Loki scarta le righe identiche
EXIT_TIMEOUT = 5.0


def level_of(line, is_err):
    if line.startswith("[FAIL]") or line.startswith("Traceback") or line.startswith("Errore"):
        return "error"
    if line.startswith(("[retry]", "[warn]")):
        return "warning"
    if is_err and line.startswith("  ") and not line.startswith("  +"):
        return "error"  # righe di traceback
    return "info"


class LokiShipper:
    def __init__(self, url, labels, metadata):
        self.url = url
        self.labels = labels
        self.metadata = metadata
        self.queue = queue.Queue()
        self.stop = threading.Event()
        self.warned = False
        self.thread = threading.Thread(target=self._run, name="loki", daemon=True)
        self.thread.start()

    def log(self, line, level="info", **fields):
        meta = {**self.metadata, **{k: str(v) for k, v in fields.items() if v is not None}}
        self.queue.put((time.time_ns(), level, line, meta))

    def _drain(self):
        items = []
        while True:
            try:
                items.append(self.queue.get_nowait())
            except queue.Empty:
                return items

    def _push(self, items, attempts=PUSH_ATTEMPTS):
        streams = {}
        for ts, level, line, meta in items:
            streams.setdefault(level, []).append([str(ts), line, meta])
        body = {"streams": [{"stream": {**self.labels, "level": lvl}, "values": vals}
                            for lvl, vals in streams.items()]}
        req = urllib.request.Request(self.url, data=json.dumps(body).encode(),
                                     headers={"Content-Type": "application/json"}, method="POST")
        for attempt in range(attempts):
            try:
                with urllib.request.urlopen(req, timeout=PUSH_TIMEOUT):
                    return
            except Exception as exc:  # i log non devono mai interrompere il download
                error = exc
        if not self.warned:
            self.warned = True
            if sys.__stderr__:  # None con pythonw.exe
                sys.__stderr__.write(f"[loki] invio dei log non riuscito ({error}); il download continua\n")

    def _run(self):
        while not self.stop.wait(FLUSH_INTERVAL):
            items = self._drain()
            if items:
                self._push(items)

    def close(self):
        self.stop.set()
        self.thread.join(EXIT_TIMEOUT)
        items = self._drain()
        if items:
            self._push(items, attempts=1)


class TeeStream:
    """Inoltra tutto allo stream originale e manda a Loki le righe complete."""

    def __init__(self, stream, shipper, is_err):
        self.stream = stream
        self.shipper = shipper
        self.is_err = is_err
        self.buf = ""

    def write(self, text):
        self.stream.write(text)
        self.buf += text
        while True:
            positions = [p for p in (self.buf.find("\r"), self.buf.find("\n")) if p >= 0]
            if not positions:
                break
            p = min(positions)
            line, sep = self.buf[:p], self.buf[p]
            self.buf = self.buf[p + 1:]
            # l'avanzamento e' scritto come "\r[dl] ...": i pezzi chiusi da '\r' sono aggiornamenti
            # superati, quello chiuso da '\n' e' l'ultimo (il totale finale) o una riga normale
            if sep == "\n" and line.strip():
                self.shipper.log(line.rstrip(), level_of(line, self.is_err))
        return len(text)

    def flush(self):
        self.stream.flush()

    def __getattr__(self, name):
        return getattr(self.stream, name)


_shipper = None


def setup(service=SERVICE, tee=True, **metadata):
    """Avvia l'invio a Loki e ritorna lo shipper (None se disattivato).

    tee: manda a Loki anche quello che viene scritto su stdout/stderr (la CLI); la GUI usa solo event().
    Una CLI lanciata dalla GUI riceve VIXDL_GUI_SESSION e lo aggiunge come gui_session a ogni riga.
    """
    global _shipper
    url = os.environ.get("VIXDL_LOKI_URL", LOKI_URL)
    if not url or _shipper:
        return _shipper
    labels = {"service_name": service, "host": socket.gethostname()}
    metadata.setdefault("gui_session", os.environ.get("VIXDL_GUI_SESSION"))
    meta = {"run_id": uuid.uuid4().hex[:12], **{k: str(v) for k, v in metadata.items() if v is not None}}
    _shipper = LokiShipper(url, labels, meta)
    if tee:
        if sys.stdout:
            sys.stdout = TeeStream(sys.stdout, _shipper, is_err=False)
        if sys.stderr:
            sys.stderr = TeeStream(sys.stderr, _shipper, is_err=True)
    atexit.register(_shipper.close)
    return _shipper


def run_id():
    return _shipper.metadata["run_id"] if _shipper else None


def context(**fields):
    """Aggiunge (o toglie, con None) campi strutturati a tutte le righe successive, es. job=S01E02."""
    if _shipper:
        meta = {**_shipper.metadata, **{k: str(v) for k, v in fields.items()}}
        _shipper.metadata = {k: v for k, v in meta.items() if fields.get(k, v) is not None}


def event(line, level="info", **fields):
    """Evento con campi strutturati (structured metadata), senza stamparlo."""
    if _shipper:
        _shipper.log(line, level, **fields)
