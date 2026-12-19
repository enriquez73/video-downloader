#!/usr/bin/env python3
"""Scarica serie TV, film e anime da StreamingCommunity e AnimeUnity (player vixcloud) in MKV multilingua.

Esempi:
  vix-dl.py https://.../it/titles/12824-spider-man-brand-new-day
  vix-dl.py URL --list
  vix-dl.py URL -s 1 -e 1-3
  vix-dl.py URL -s 2 --subs all -q 720p
  vix-dl.py URL -e 2 --overwrite
  vix-dl.py URL --title "Nome Serie" --season-number 2 -s 1
  vix-dl.py https://www.animeunity.cx/anime/7133-claymore -e 1-3 --audio ita
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from vixdl.cli.main import main

if __name__ == "__main__":
    main()
