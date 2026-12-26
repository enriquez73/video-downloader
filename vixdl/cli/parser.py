"""Argomenti e testo d'aiuto della riga di comando."""

import argparse
import sys
from pathlib import Path

from ..config import DEFAULT_OUTPUT, MAX_HEIGHT, MAX_WIDTH


def show_usage():
    prog = Path(sys.argv[0]).name
    print(f"""Uso: {prog} URL [-s SEASONS] [-e EPISODES] [-o OUTPUT] [-q QUALITY] [--subs LANGS]
     {' ' * len(prog)} [-j JOBS] [--retries N] [--title TITLE] [--season-number N]
     {' ' * len(prog)} [--movie] [--overwrite] [--list] [--related] [--audio LANG] [--audio-langs LANGS]
     {' ' * len(prog)} [--languages] [--reencode auto|never]

Scarica serie TV, film e anime da StreamingCommunity e AnimeUnity (player
vixcloud) in MKV multilingua, senza ricodifica (salvo video problematici per
i client Plex/TV, vedi --reencode).

Argomenti:
  URL                   Pagina del titolo (https://.../it/titles/5431-house-of-the-dragon)
                        o dell'anime (https://www.animeunity.cx/anime/7133-claymore)

Opzioni:
  -s, --seasons SEASONS Serie: stagioni, es. 1,3-4 o 2- (default: tutte;
                        ignorato per AnimeUnity)
  -e, --episodes EPS    Serie: episodi, es. 1-3 o 1,5- (default: tutti)
  -o, --output DIR      Cartella di output. I film vanno in DIR/<titolo>/<titolo>.mkv,
                        tranne con la cartella predefinita, dove vanno in Movies/
                        default: {DEFAULT_OUTPUT}
  -q, --quality Q       best oppure altezza, es. 720p
                        default: best
  --subs LANGS          Lingue sottotitoli (ISO 639-2, virgola), 'all' o 'none'
                        default: ita,eng
  --audio-langs LANGS   Lingue delle tracce audio da includere nel file (ISO 639-2,
                        virgola) oppure 'all'; non e' --audio, che sceglie il video
                        di AnimeUnity
                        default: all
  -j, --jobs N          Download di segmenti in parallelo
                        default: 8
  --retries N           Tentativi per episodio in caso di errore
                        default: 3
  --title TITLE         Usa questo titolo per cartelle e nomi file al posto di
                        quello del sito
  --season-number N     Usa questo numero di stagione per cartelle e nomi file
                        (richiede una sola stagione)
  --movie               Solo AnimeUnity: tratta l'anime (un solo episodio) come film,
                        senza SxxEyy (salvato come i film di StreamingCommunity,
                        vedi --output). Automatico per gli anime
                        di tipo Movie con un solo episodio
  --overwrite           Riscarica e sovrascrive i file gia' esistenti (il vecchio
                        file resta finche' il nuovo non e' completo)
  --list                Elenca stagioni ed episodi senza scaricare
  --related             Solo AnimeUnity: elenca gli anime correlati (anno, tipo, URL,
                        titolo separati da tab) senza scaricare
  --audio LANG          Solo AnimeUnity: lingua audio preferita (jpn o ita); se
                        manca si usa la prima disponibile
                        default: jpn
  --languages           Solo AnimeUnity: elenca le lingue audio disponibili (lingua,
                        episodi con quella lingua, episodi totali separati da tab)
  --reencode MODE       auto: se il video supera {MAX_WIDTH}x{MAX_HEIGHT} (es. anime 4:3 a
                        1920x1440, che su Plex vanno a scatti) lo ricodifica in H.264
                        entro quel limite, mantenendo le proporzioni. Lo ricodifica anche
                        se usa piu' frame di riferimento di quanti ne ammetta il livello
                        H.264 dichiarato (scatti su alcuni client, es. Fire TV); audio e
                        sottotitoli restano invariati. never: mai
                        default: auto
  -h, --help            Mostra questo aiuto

Esempi:
  {prog} https://.../it/titles/12824-spider-man-brand-new-day
  {prog} URL --list
  {prog} URL -s 1 -e 1-3
  {prog} URL -s 2 --subs all -q 720p
  {prog} URL --audio-langs ita,eng
  {prog} URL -e 2 --overwrite
  {prog} URL --title "Nome Serie" --season-number 2 -s 1
  {prog} https://www.animeunity.cx/anime/7133-claymore -e 1-3 --audio ita""")


def build_parser():
    ap = argparse.ArgumentParser(add_help=False)
    ap.error = lambda message: (print(f"Errore: {message}\n", file=sys.stderr), show_usage(), sys.exit(2))
    ap.add_argument("-h", "--help", action="store_true")
    ap.add_argument("url", nargs="?")
    ap.add_argument("-s", "--seasons")
    ap.add_argument("-e", "--episodes")
    ap.add_argument("-o", "--output", default=str(DEFAULT_OUTPUT))
    ap.add_argument("-q", "--quality", default="best")
    ap.add_argument("--subs", default="ita,eng")
    ap.add_argument("-j", "--jobs", type=int, default=8)
    ap.add_argument("--retries", type=int, default=3)
    ap.add_argument("--title")
    ap.add_argument("--season-number", type=int)
    ap.add_argument("--movie", action="store_true")
    ap.add_argument("--overwrite", action="store_true")
    ap.add_argument("--list", action="store_true")
    ap.add_argument("--related", action="store_true")
    ap.add_argument("--languages", action="store_true")
    ap.add_argument("--audio-langs", default="all")
    ap.add_argument("--reencode", choices=("auto", "never"), default="auto")
    ap.add_argument("--audio", default="jpn", help="AnimeUnity: lingua audio preferita (jpn, ita)")
    ap.add_argument("--require-audio", action="store_true", help="AnimeUnity: salta episodi se l'audio richiesto non è disponibile")
    ap.add_argument("--include-hidden", action="store_true", help="AnimeUnity: include i video marcati come nascosti")
    return ap
