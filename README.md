# video-downloader (vix-dl)

Scarica serie TV, film e anime da **StreamingCommunity** e **AnimeUnity** (player vixcloud) in file **MKV
multilingua**: tutte le tracce audio e i sottotitoli scelti in un unico file, senza ricodificare il video
(salvo i video problematici, vedi [Ricodifica](#ricodifica)).

Due modi d'uso:

- `vix-dl.py`: riga di comando
- `vix-dl-gui.py`: interfaccia grafica (Tkinter) che compone il comando e mostra l'avanzamento

## Requisiti

- Python 3.10 o successivo, solo libreria standard (nessun `pip install`)
- `ffmpeg` e `ffprobe` nel `PATH`
- per la GUI: Tkinter (su Debian/Ubuntu `sudo apt install python3-tk`)

```bash
sudo apt install ffmpeg python3-tk
git clone git@github.com:enriquez73/video-downloader.git
cd video-downloader
./vix-dl.py --help
```

Su Windows servono le stesse cose (Tkinter è incluso nell'installer di Python); gli script si avviano con
`python`:

```powershell
python vix-dl.py --help
python vix-dl-gui.py
```

## Riga di comando

```text
vix-dl.py URL [opzioni]
```

`URL` è la pagina del titolo, per esempio `https://<dominio>/it/titles/5431-house-of-the-dragon` per
StreamingCommunity oppure `https://<dominio>/anime/7133-claymore` per AnimeUnity.

### Esempi

```bash
# Tutte le stagioni e gli episodi di una serie (o il film)
./vix-dl.py https://.../it/titles/12824-spider-man-brand-new-day

# Solo elencare stagioni ed episodi, senza scaricare
./vix-dl.py URL --list

# Stagione 1, episodi da 1 a 3
./vix-dl.py URL -s 1 -e 1-3

# Stagione 2 a 720p con tutti i sottotitoli
./vix-dl.py URL -s 2 -q 720p --subs all

# Solo le tracce audio italiana e inglese
./vix-dl.py URL --audio-langs ita,eng

# Riscaricare un episodio già presente
./vix-dl.py URL -e 2 --overwrite

# Usare un altro titolo e un altro numero di stagione per cartelle e nomi file
./vix-dl.py URL --title "Nome Serie" --season-number 2 -s 1

# Anime: episodi 1-3 con audio italiano
./vix-dl.py https://.../anime/7133-claymore -e 1-3 --audio ita
```

### Opzioni

| Opzione | Descrizione | Default |
|---|---|---|
| `-s`, `--seasons` | Stagioni, es. `1,3-4` o `2-` (ignorato per AnimeUnity) | tutte |
| `-e`, `--episodes` | Episodi, es. `1-3` o `1,5-` | tutti |
| `-o`, `--output DIR` | Cartella di output (vedi [Dove finiscono i file](#dove-finiscono-i-file)) | `/mnt/nas326/Multimedia` (Windows: `\\nas326\Multimedia`) |
| `-q`, `--quality` | `best` oppure un'altezza, es. `720p` | `best` |
| `--subs LANGS` | Lingue dei sottotitoli (ISO 639-2, separate da virgola), `all` o `none` | `ita,eng` |
| `--audio-langs LANGS` | Lingue delle tracce audio da includere, oppure `all` | `all` |
| `-j`, `--jobs N` | Segmenti scaricati in parallelo | `8` |
| `--retries N` | Tentativi per episodio in caso di errore | `3` |
| `--title TITLE` | Titolo da usare per cartelle e nomi file al posto di quello del sito | |
| `--season-number N` | Numero di stagione per cartelle e nomi file (richiede una sola stagione) | |
| `--overwrite` | Riscarica i file esistenti (il vecchio resta finché il nuovo non è completo) | |
| `--list` | Elenca stagioni ed episodi senza scaricare | |
| `--reencode auto\|never` | Ricodifica i video problematici per i client Plex/TV (vedi [Ricodifica](#ricodifica)) | `auto` |
| `-h`, `--help` | Mostra l'aiuto completo | |

Solo per AnimeUnity:

| Opzione | Descrizione | Default |
|---|---|---|
| `--audio LANG` | Lingua audio preferita (`jpn` o `ita`); se manca si usa la prima disponibile | `jpn` |
| `--require-audio` | Salta gli episodi in cui la lingua di `--audio` non c'è | |
| `--include-hidden` | Include anche i video che il sito marca come nascosti | |
| `--movie` | Tratta l'anime (un solo episodio) come film; automatico per i Movie con un solo episodio | |
| `--languages` | Elenca le lingue audio disponibili e in quanti episodi | |
| `--related` | Elenca gli anime correlati (anno, tipo, URL, titolo) | |

Il codice di uscita è `0` se tutti gli episodi sono stati scaricati o erano già presenti, `1` se almeno
uno è fallito, `2` per un errore nelle opzioni.

### Dove finiscono i file

Le cartelle seguono la struttura che si aspettano Plex, Sonarr e Radarr:

```text
<output>/<Titolo>/S01/<Titolo>-S01E01.mkv      serie e anime
<output>/Movies/<Titolo>/<Titolo>.mkv          film, con la cartella predefinita
<output>/<Titolo>/<Titolo>.mkv                 film, con un'altra cartella (es. -o .../Horror)
```

La sottocartella `Movies/` viene aggiunta solo con la cartella di output predefinita, che è la radice
della libreria; una cartella scelta a mano (per esempio un genere) contiene già direttamente i film.

I file già presenti vengono saltati (a meno di `--overwrite`). Durante il download i segmenti stanno in
una cartella nascosta accanto al file (`.<nome>.<risoluzione>.dl`): se il download si interrompe, il
tentativo successivo riparte dai segmenti già scaricati. Il file viene scritto come `.part` e rinominato
solo quando è completo e della durata attesa.

### Ricodifica

Alcuni anime 4:3 sono distribuiti a 1920x1440, oltre il livello H.264 4.1 che quasi tutti i client
Plex/TV decodificano in hardware, e vanno a scatti. Con `--reencode auto` (default) questi video vengono
ricodificati in H.264 entro 1920x1080 mantenendo le proporzioni; audio e sottotitoli restano invariati.

Vengono ricodificati, senza cambiare dimensioni, anche i video che usano più frame di riferimento di quanti ne
ammetta il livello H.264 dichiarato (per esempio 1080p livello 4.0 con 5 riferimenti invece di 4): su alcuni
decoder hardware, come quello della Fire TV Stick, possono andare a scatti.

La ricodifica richiede tempo di CPU. `--reencode never` lascia sempre il video originale.

Per correggere i file già scaricati c'è `fix-refs.py`, che sostituisce ogni originale solo dopo aver verificato
la nuova versione (`--dry-run` elenca soltanto, `--backup` conserva l'originale):

```bash
python3 fix-refs.py /mnt/nas326/Multimedia/Anime/DanMachi --dry-run
```

## Interfaccia grafica

```bash
./vix-dl-gui.py
```

- **URL**: uno per riga. Più URL insieme sono pensati per i film: le impostazioni valgono per tutti.
- I campi corrispondono alle opzioni della riga di comando (passa il mouse sui campi per un suggerimento).
- **Elenca episodi** mostra cosa verrebbe scaricato; **Scarica** avvia il download; **Ferma** lo
  interrompe.
- **Verifica lingue** (AnimeUnity) mostra le lingue audio disponibili e aggiorna la scelta dell'audio.
- **Anime correlati...** (AnimeUnity) elenca stagioni, film e OVA collegati: si possono selezionare,
  assegnare un numero di stagione a ciascuno e scaricarli tutti con lo stesso titolo.
- Le barre mostrano l'avanzamento dell'episodio corrente e, con più episodi, quello complessivo.

La GUI esegue la riga di comando come sottoprocesso, quindi il risultato è identico.

## Log su Grafana (Loki)

Durante i download (non con `--list`, `--languages` e `--related`) l'output viene anche inviato a
[Loki](https://grafana.com/oss/loki/) in background. Se Loki non risponde il download continua: si perdono
solo i log.

- indirizzo predefinito: `LOKI_URL` in `vixdl/config.py`
- per cambiarlo: variabile d'ambiente `VIXDL_LOKI_URL=https://.../loki/api/v1/push`
- per disattivare l'invio: `VIXDL_LOKI_URL=` (vuota)

Etichette: `service_name` (`vix-dl` per la riga di comando, `vix-dl-gui` per la GUI), `host`, `level`
(`info`, `warning`, `error`). Metadati: `run_id` (una esecuzione), `url`, `job` (l'episodio in corso),
`gui_session` (le esecuzioni lanciate da una stessa finestra della GUI). Alla fine di ogni esecuzione
c'è una riga con `event="summary"` e i conteggi `done`, `skipped`, `failed`.

Esempi di query LogQL:

```logql
{service_name="vix-dl", level="error"}
{service_name="vix-dl"} | event="summary"
{service_name=~"vix-dl.*"} | gui_session="<id>" or run_id="<id>"
```

### Dashboard

`grafana/vix-dl.json` è una dashboard pronta (episodi scaricati, falliti, dati e velocità, errori, log)
che usa una sorgente dati Loki con uid `loki`. Dopo una modifica a `grafana/make_dashboard.py`:

```bash
python3 grafana/make_dashboard.py
```

e copia il JSON nella cartella di provisioning delle dashboard di Grafana, oppure importalo da
*Dashboards → New → Import*.

## Struttura del codice

```text
vix-dl.py, vix-dl-gui.py   punti d'ingresso
fix-refs.py                corregge i file già scaricati con troppi frame di riferimento
vixdl/cli/                 opzioni, orchestrazione dei download e riepilogo
vixdl/gui/                 finestra Tkinter e lancio della CLI
vixdl/sites/               StreamingCommunity, AnimeUnity, player vixcloud
vixdl/hls/                 playlist HLS e download parallelo dei segmenti
vixdl/media/               ffmpeg: unione delle tracce e ricodifica
vixdl/loki.py              invio dei log a Loki
vixdl/config.py            costanti (cartella di output, timeout, Loki)
grafana/                   dashboard Grafana
```
