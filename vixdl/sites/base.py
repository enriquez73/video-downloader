"""Interfaccia comune dei siti supportati."""

import os
import urllib.parse
from dataclasses import dataclass
from pathlib import Path

from ..config import DEFAULT_OUTPUT

# Cartella dei film nella libreria predefinita: Movies/<titolo>/<titolo>.mkv, la struttura che Radarr si
# aspetta. Con un'altra cartella di output (es. .../Horror) il film va direttamente in <output>/<titolo>/.
MOVIES_DIR = "Movies"


class UsageError(Exception):
    """Combinazione di opzioni non valida per il sito: la CLI la mostra come errore d'uso."""


@dataclass
class Job:
    label: str
    name: str
    episode_id: object  # None per i film di StreamingCommunity
    out: Path


def is_default_output(output_dir):
    default = Path(os.path.abspath(DEFAULT_OUTPUT))
    if output_dir == default:
        return True
    if os.name != "nt":
        return False
    # su Windows la stessa cartella puo' essere indicata anche con la lettera di unita' (Z:)
    try:
        return os.path.samefile(output_dir, default)
    except OSError:
        return False


class Site:
    """Un sito: elenca i job (episodi/film) e sa ottenere l'URL embed di ciascuno."""

    def __init__(self, url):
        parsed = urllib.parse.urlparse(url)
        self.base = f"{parsed.scheme}://{parsed.netloc}"
        self.locale = parsed.path.strip("/").split("/")[0]
        self.title_url = url.split("?")[0].rstrip("/")
        self.show = None
        self.is_movie = False

    def movie_dir(self, output_dir):
        root = output_dir / MOVIES_DIR if is_default_output(output_dir) else output_dir
        return root / self.show

    def dest(self, output_dir):
        """Cartella di destinazione del titolo (per i film quella che contiene il file)."""
        return self.movie_dir(output_dir) if self.is_movie else output_dir / self.show

    def check_args(self, args):
        if args.languages:
            raise UsageError("--languages funziona solo con AnimeUnity")
        if args.related:
            raise UsageError("--related funziona solo con AnimeUnity")

    def jobs(self, args, output_dir, title_override):
        """Elenco dei Job; imposta anche self.show e self.is_movie."""
        raise NotImplementedError

    def embed_url(self, job):
        raise NotImplementedError
