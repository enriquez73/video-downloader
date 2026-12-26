"""Download parallelo dei segmenti con avanzamento su stderr."""

import concurrent.futures as cf
import sys
import threading
import time

from ..net import fetch_bytes


class Stats:
    def __init__(self, total):
        self.total, self.done, self.cached, self.size = total, 0, 0, 0
        self.start = time.monotonic()
        self.lock = threading.Lock()

    def add(self, size, cached=False):
        with self.lock:
            self.done += 1
            self.cached += cached
            if not cached:
                self.size += size

    def line(self):
        with self.lock:
            speed = self.size / max(time.monotonic() - self.start, 0.1) / 1e6
            note = f" ({self.cached} gia' presenti)" if self.cached else ""
            return (f"\r[dl] {self.done}/{self.total} segmenti  {self.size / 1e6:.0f} MB  "
                    f"{speed:.1f} MB/s{note}   ")


def fetch_to(url, path, stats):
    if path.exists():
        stats.add(path.stat().st_size, cached=True)
        return
    data = fetch_bytes(url)
    tmp = path.with_name(path.name + ".part")
    tmp.write_bytes(data)
    tmp.replace(path)
    stats.add(len(data))


def download_all(tasks, jobs):
    stats = Stats(len(tasks))
    ex = cf.ThreadPoolExecutor(max_workers=jobs)
    try:
        pending = {ex.submit(fetch_to, url, path, stats) for url, path in tasks}
        while pending:
            done, pending = cf.wait(pending, timeout=0.5, return_when=cf.FIRST_EXCEPTION)
            sys.stderr.write(stats.line())
            sys.stderr.flush()
            for fut in done:
                fut.result()
    except BaseException:
        ex.shutdown(wait=False, cancel_futures=True)
        raise
    ex.shutdown()
    sys.stderr.write("\n")
