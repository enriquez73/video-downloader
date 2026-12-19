#!/usr/bin/env python3
"""Interfaccia grafica (Tkinter) per vix-dl: compone la riga di comando e ne mostra l'output."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from vixdl.gui.app import App

if __name__ == "__main__":
    App().mainloop()
