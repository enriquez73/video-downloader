"""Interfaccia comune dei siti supportati."""

import urllib.parse
from dataclasses import dataclass
from pathlib import Path


# Cartella dei film: Movies/<titolo>/<titolo>.mkv, la struttura che Radarr si aspetta.
MOVIES_DIR = "Movies"


class UsageError(Exception):
    """Combinazione di opzioni non valida per il sito: la CLI la mostra come errore d'uso."""


@dataclass
class Job:
    label: str
    name: str
    episode_id: object  # None per i film di StreamingCommunity
    out: Path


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
        return output_dir / MOVIES_DIR / self.show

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
