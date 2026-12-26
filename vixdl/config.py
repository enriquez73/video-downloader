"""Costanti condivise tra CLI e GUI."""

import os
from pathlib import Path

UA = "Mozilla/5.0 (X11; Linux x86_64; rv:130.0) Gecko/20100101 Firefox/130.0"
SEGMENT_TIMEOUT = 20
SEGMENT_RETRIES = 5
# Oltre queste dimensioni il video viene ridotto e ricodificato (--reencode auto): e' il massimo
# del livello H.264 4.1 supportato da quasi tutti i client Plex/TV.
MAX_WIDTH, MAX_HEIGHT = 1920, 1080
REENCODE_PRESET = "medium"
REENCODE_CRF = 23

# DEFAULT_OUTPUT = Path.home() / "Videos"
DEFAULT_OUTPUT = Path(r"\\nas326\Multimedia" if os.name == "nt" else "/mnt/nas326/Multimedia")

# Loki dello stack Grafana sul Raspberry (vedi vixdl/loki.py); la variabile d'ambiente
# VIXDL_LOKI_URL la sostituisce, vuota disattiva l'invio.
LOKI_URL = "https://loki.home.arpa/loki/api/v1/push"
