"""Richieste HTTP."""

import http.client
import time
import urllib.request

from .config import SEGMENT_RETRIES, SEGMENT_TIMEOUT, UA


def http_get(url, referer=None, extra=None):
    headers = {"User-Agent": UA, "Accept-Language": "it,en-US;q=0.9,en;q=0.8"}
    if referer:
        headers["Referer"] = referer
    headers.update(extra or {})
    req = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(req, timeout=30) as resp:
        return resp.read().decode("utf-8", "replace")


def fetch_bytes(url):
    """Scarica un segmento con timeout e nuovi tentativi (backoff esponenziale)."""
    last = None
    for attempt in range(SEGMENT_RETRIES):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=SEGMENT_TIMEOUT) as resp:
                return resp.read()
        except (OSError, http.client.HTTPException) as exc:
            last = exc
            if attempt < SEGMENT_RETRIES - 1:
                time.sleep(min(2 ** attempt, 10))
    raise RuntimeError(f"download fallito dopo {SEGMENT_RETRIES} tentativi: {url.split('?')[0]} ({last})")
