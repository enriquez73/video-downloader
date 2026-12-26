"""Finestra principale."""

import queue
import threading
import traceback
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
from tkinter import font as tkfont

from .. import loki
from ..config import DEFAULT_OUTPUT
from .commands import build_cmds
from .related_dialog import RelatedDialog
from .runner import (
    CLI_ENV,
    CLI_PREFIX,
    ENCODE,
    PROGRESS,
    count_episodes,
    fetch_languages,
    fetch_related,
    format_languages,
    kill,
    read_output,
    start_cli,
)
from .tooltip import tooltip


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        if loki.setup(service="vix-dl-gui", tee=False):
            # le CLI lanciate da qui riportano lo stesso id (gui_session) nelle loro righe
            CLI_ENV["VIXDL_GUI_SESSION"] = loki.run_id()
            loki.event("GUI avviata", event="start")
        self.title("vix-dl")
        self.minsize(760, 560)
        # con font scalati (HiDPI) l'altezza fissa delle righe del Treeview fa sovrapporre il testo
        linespace = tkfont.nametofont("TkDefaultFont").metrics("linespace")
        ttk.Style(self).configure("Treeview", rowheight=linespace + 6)
        self.proc = None
        self.pending = []
        self.lines = queue.Queue()
        self.related = queue.Queue()
        self.callbacks = queue.Queue()
        self.counted = queue.Queue()
        self.counting = False
        self.stopped = False
        self.transient = False
        self.ep_total = 0
        self.ep_done = 0

        self.vars = {
            "seasons": tk.StringVar(),
            "episodes": tk.StringVar(),
            "output": tk.StringVar(value=str(DEFAULT_OUTPUT)),
            "quality": tk.StringVar(value="best"),
            "subs": tk.StringVar(value="ita,eng"),
            "audio": tk.StringVar(value="jpn"),
            "jobs": tk.StringVar(value="8"),
            "retries": tk.StringVar(value="3"),
            "title": tk.StringVar(),
            "season_number": tk.StringVar(),
            "movie": tk.BooleanVar(value=False),
            "overwrite": tk.BooleanVar(value=False),
            "reencode": tk.BooleanVar(value=True),
            "require_audio": tk.BooleanVar(value=False),
            "include_hidden": tk.BooleanVar(value=False),
        }
        self.build_form()
        self.build_progress()
        self.build_log()
        self.after(100, self.pump)
        self.protocol("WM_DELETE_WINDOW", self.on_close)

    def build_form(self):
        form = ttk.Frame(self, padding=10)
        form.pack(fill="x")
        form.columnconfigure(1, weight=1)
        form.columnconfigure(3, weight=1)

        def field(row, col, label, key, width=None, hint=None):
            ttk.Label(form, text=label).grid(
                row=row, column=col, sticky="w", padx=(0, 6), pady=3
            )
            entry = ttk.Entry(form, textvariable=self.vars[key], width=width)
            entry.grid(row=row, column=col + 1, sticky="ew", padx=(0, 12), pady=3)
            if hint:
                tooltip(entry, hint)
            return entry

        ttk.Label(form, text="URL").grid(
            row=0, column=0, sticky="nw", padx=(0, 6), pady=3
        )
        urls = ttk.Frame(form)
        urls.grid(row=0, column=1, columnspan=3, sticky="ew", pady=3)
        urls.columnconfigure(0, weight=1)
        self.urls = tk.Text(urls, height=4, wrap="none", undo=True)
        url_scroll = ttk.Scrollbar(urls, command=self.urls.yview)
        self.urls.configure(yscrollcommand=url_scroll.set)
        self.urls.grid(row=0, column=0, sticky="ew")
        url_scroll.grid(row=0, column=1, sticky="ns")
        tooltip(
            self.urls,
            "un URL per riga; con piu' URL (solo film) le impostazioni valgono per tutti",
        )
        self.urls.focus_set()

        field(1, 0, "Stagioni", "seasons", hint="es. 1,3-4 oppure 2- (vuoto = tutte)")
        field(1, 2, "Episodi", "episodes", hint="es. 1-3 oppure 1,5- (vuoto = tutti)")

        ttk.Label(form, text="Cartella").grid(
            row=2, column=0, sticky="w", padx=(0, 6), pady=3
        )
        out = ttk.Frame(form)
        out.grid(row=2, column=1, columnspan=3, sticky="ew", pady=3)
        out.columnconfigure(0, weight=1)
        ttk.Entry(out, textvariable=self.vars["output"]).grid(
            row=0, column=0, sticky="ew"
        )
        ttk.Button(out, text="Sfoglia...", command=self.browse).grid(
            row=0, column=1, padx=(6, 0)
        )

        ttk.Label(form, text="Qualita'").grid(
            row=3, column=0, sticky="w", padx=(0, 6), pady=3
        )
        ttk.Combobox(
            form,
            textvariable=self.vars["quality"],
            values=["best", "1080p", "720p", "480p"],
        ).grid(row=3, column=1, sticky="ew", padx=(0, 12), pady=3)
        field(
            3,
            2,
            "Sottotitoli",
            "subs",
            hint="lingue ISO 639-2 separate da virgola, 'all' o 'none'",
        )

        field(
            4,
            0,
            "Titolo",
            "title",
            hint="sostituisce il titolo del sito in cartelle e nomi file",
        )
        field(
            4,
            2,
            "N. stagione",
            "season_number",
            hint="numero di stagione per cartelle e nomi file (una sola stagione)",
        )

        field(5, 0, "Download paralleli", "jobs", width=6)
        field(5, 2, "Tentativi", "retries", width=6)

        checks = ttk.Frame(form)
        checks.grid(row=6, column=0, columnspan=4, sticky="w", pady=(6, 0))
        ttk.Checkbutton(
            checks, text="Sovrascrivi file esistenti", variable=self.vars["overwrite"]
        ).pack(side="left")
        movie = ttk.Checkbutton(
            checks,
            text="Anime con un solo episodio: salva come film (senza SxxEyy)",
            variable=self.vars["movie"],
        )
        movie.pack(side="left", padx=(16, 0))
        ttk.Label(checks, text="Audio AnimeUnity").pack(side="left", padx=(16, 6))
        self.audio_box = ttk.Combobox(
            checks, textvariable=self.vars["audio"], values=["jpn", "ita"], width=5
        )
        self.audio_box.pack(side="left")
        self.btn_langs = ttk.Button(
            checks, text="Verifica lingue", command=self.check_languages
        )
        self.btn_langs.pack(side="left", padx=(6, 0))
        tooltip(
            movie,
            "gli anime di tipo Movie con un solo episodio sono gia' riconosciuti come film",
        )

        reencode = ttk.Checkbutton(
            form,
            text="Ricodifica i video problematici (evita gli scatti su Plex)",
            variable=self.vars["reencode"],
        )
        reencode.grid(row=7, column=0, columnspan=4, sticky="w", pady=(6, 0))
        tooltip(
            reencode,
            "es. anime 4:3 a 1920x1440: il video viene ridotto a 1440x1080 in H.264;\n"
            "oppure 1080p con troppi frame di riferimento per il livello dichiarato.\n"
            "Audio e sottotitoli restano invariati. Richiede tempo di CPU.",
        )

        require_audio = ttk.Checkbutton(
            form,
            text="Salta episodi se l'audio richiesto non disponibile",
            variable=self.vars["require_audio"],
        )
        require_audio.grid(row=8, column=0, columnspan=4, sticky="w", pady=(6, 0))
        tooltip(
            require_audio,
            "Se abilitato, gli episodi senza l'audio richiesto vengono saltati.\n"
            "Utile quando il sito ha dati incompleti (es. solo alcuni episodi con ITA).",
        )

        include_hidden = ttk.Checkbutton(
            form,
            text="Includi video marcati come nascosti",
            variable=self.vars["include_hidden"],
        )
        include_hidden.grid(row=9, column=0, columnspan=4, sticky="w", pady=(6, 0))
        tooltip(
            include_hidden,
            "Se abilitato, include anche i video marcati come is_hidden.\n"
            "Utile quando l'audio richiesto è disponibile ma marcato come nascosto.",
        )

        buttons = ttk.Frame(form)
        buttons.grid(row=10, column=0, columnspan=4, sticky="e", pady=(10, 0))
        self.btn_related = ttk.Button(
            buttons, text="Anime correlati...", command=self.fetch_related
        )
        self.btn_list = ttk.Button(
            buttons, text="Elenca episodi", command=lambda: self.start(list_only=True)
        )
        self.btn_go = ttk.Button(
            buttons, text="Scarica", command=lambda: self.start(list_only=False)
        )
        self.btn_stop = ttk.Button(
            buttons, text="Ferma", command=self.stop, state="disabled"
        )
        for b in (self.btn_related, self.btn_list, self.btn_go, self.btn_stop):
            b.pack(side="left", padx=(6, 0))

    def build_progress(self):
        frame = ttk.Frame(self, padding=(10, 0, 10, 8))
        frame.pack(fill="x")
        self.overall = ttk.Frame(frame)
        self.overall_bar = ttk.Progressbar(self.overall, maximum=1)
        self.overall_bar.pack(fill="x")
        self.overall_status = tk.StringVar()
        ttk.Label(self.overall, textvariable=self.overall_status).pack(
            anchor="w", pady=(3, 6)
        )
        self.bar = ttk.Progressbar(frame, maximum=100)
        self.bar.pack(fill="x")
        self.status = tk.StringVar()
        ttk.Label(frame, textvariable=self.status).pack(anchor="w", pady=(3, 0))

    def set_progress(self, done, total, details):
        self.bar.stop()
        self.bar.configure(mode="determinate", maximum=max(total, 1), value=done)
        pct = 100 * done // max(total, 1)
        self.status.set(f"{pct}%  -  {done}/{total} segmenti  -  {details.strip()}")

    def set_overall(self, fraction=0.0):
        """Avanzamento complessivo in episodi; fraction e' la parte gia' scaricata dell'episodio corrente."""
        if self.ep_total < 2:
            self.overall.pack_forget()
            return
        if not self.overall.winfo_ismapped():
            self.overall.pack(fill="x", before=self.bar)
        value = min(self.ep_done + fraction, self.ep_total)
        self.overall_bar.configure(maximum=self.ep_total, value=value)
        self.overall_status.set(
            f"Complessivo: {100 * value / self.ep_total:.0f}%  -  {self.ep_done}/{self.ep_total} episodi"
        )

    def reset_progress(self, text=""):
        self.bar.stop()
        self.bar.configure(mode="determinate", value=0)
        self.status.set(text)

    def build_log(self):
        frame = ttk.Frame(self, padding=(10, 0, 10, 10))
        frame.pack(fill="both", expand=True)
        self.log = tk.Text(
            frame, height=14, wrap="word", state="disabled", font="TkFixedFont"
        )
        scroll = ttk.Scrollbar(frame, command=self.log.yview)
        self.log.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y")
        self.log.pack(side="left", fill="both", expand=True)
        self.log.tag_configure("err", foreground="#b00020")

    def browse(self):
        chosen = filedialog.askdirectory(
            initialdir=self.vars["output"].get() or str(DEFAULT_OUTPUT)
        )
        if chosen:
            self.vars["output"].set(chosen)

    def form_values(self):
        return {
            k: var.get().strip() if isinstance(var.get(), str) else var.get()
            for k, var in self.vars.items()
        }

    def urls_list(self):
        return [
            line.strip()
            for line in self.urls.get("1.0", "end").splitlines()
            if line.strip()
        ]

    def build_cmds(self, list_only, plan=None):
        return build_cmds(self.form_values(), self.urls_list(), list_only, plan)

    def start(self, list_only, plan=None):
        if self.proc:
            return
        try:
            self.pending = self.build_cmds(list_only, plan)
        except ValueError as exc:
            self.warn(str(exc))
            return
        loki.event(f"{'elenco episodi' if list_only else 'download'} avviato: {len(self.pending)} comandi",
                   event="list" if list_only else "download", commands=len(self.pending),
                   from_related=bool(plan))
        self.total = len(self.pending)
        self.ep_total = self.ep_done = 0
        self.set_overall()
        self.stopped = False
        self.set_running(True)
        if list_only:
            self.next_job()
            return
        self.counting = True
        self.status.set("Conteggio episodi...")
        threading.Thread(
            target=self.count_episodes, args=(list(self.pending),), daemon=True
        ).start()

    def count_episodes(self, cmds):
        """Conta gli episodi di tutti i comandi in un thread e mette il totale in coda."""
        total = count_episodes(cmds)
        loki.event(f"episodi da scaricare: {total}", event="count", episodes=total)
        self.counted.put(total)

    def fetch_related(self):
        urls = self.urls_list()
        if len(urls) != 1 or "animeunity" not in urls[0]:
            self.warn("Inserisci un solo URL di AnimeUnity.")
            return
        loki.event("ricerca anime correlati", event="related", url=urls[0])
        self.btn_related.configure(state="disabled")
        self.status.set("Ricerca anime correlati...")

        def work():
            self.related.put(fetch_related(urls[0]))

        threading.Thread(target=work, daemon=True).start()

    def check_languages(self):
        urls = self.urls_list()
        if len(urls) != 1 or "animeunity" not in urls[0]:
            self.warn("Inserisci un solo URL di AnimeUnity.")
            return
        loki.event("verifica lingue", event="languages", url=urls[0])
        self.btn_langs.configure(state="disabled")
        self.status.set("Verifica lingue...")

        def work():
            result = fetch_languages(urls[0])
            self.callbacks.put(lambda: self.show_languages(*result))

        threading.Thread(target=work, daemon=True).start()

    def show_languages(self, rows, error):
        self.btn_langs.configure(state="normal")
        self.status.set("")
        if error:
            self.warn(error)
            return
        loki.event(f"lingue: {format_languages(rows)}", event="languages_result")
        self.audio_box.configure(values=[lang for lang, _, _ in rows])
        messagebox.showinfo(
            "vix-dl", "Lingue audio disponibili (episodi):\n" + format_languages(rows)
        )

    def show_related(self, rows, error):
        self.btn_related.configure(state="normal")
        self.status.set("")
        if error:
            self.warn(error)
            return
        loki.event(f"anime correlati trovati: {len(rows)}", event="related_result", count=len(rows))
        RelatedDialog(self, rows)

    def next_job(self):
        cmd = self.pending.pop(0)
        if self.total > 1:
            self.write(
                f"== URL {self.total - len(self.pending)}/{self.total} ==\n", False
            )
        line = "$ vix-dl " + " ".join(f'"{c}"' if " " in c else c for c in cmd[len(CLI_PREFIX) :])
        self.write(line + "\n", False)
        loki.event(line, event="command", url=cmd[len(CLI_PREFIX)])
        try:
            self.proc = start_cli(cmd)
        except OSError as exc:
            self.error(str(exc))
            self.pending.clear()
            self.set_running(False)
            return
        threading.Thread(target=read_output, args=(self.proc, self.lines), daemon=True).start()

    def pump(self):
        try:
            while True:
                self.callbacks.get_nowait()()
        except queue.Empty:
            pass
        try:
            while True:
                self.show_related(*self.related.get_nowait())
        except queue.Empty:
            pass
        try:
            while True:
                total = self.counted.get_nowait()
                if self.counting:
                    self.counting = False
                    self.status.set("")
                    self.ep_total = total
                    self.set_overall()
                    self.next_job()
        except queue.Empty:
            pass
        try:
            while True:
                text, flag = self.lines.get_nowait()
                if text is None:
                    self.finished(flag)
                else:
                    self.write_line(text, flag)
        except queue.Empty:
            pass
        self.after(100, self.pump)

    def write_line(self, text, transient):
        match = PROGRESS.search(text)
        if match:
            self.set_progress(int(match.group(1)), int(match.group(2)), match.group(3))
            self.set_overall(int(match.group(1)) / max(int(match.group(2)), 1))
            return
        match = ENCODE.search(text)
        if match:
            pct = int(match.group(1))
            self.bar.stop()
            self.bar.configure(mode="determinate", maximum=100, value=pct)
            self.status.set(f"Ricodifica video: {pct}%  -  {match.group(2).strip()}")
            return
        if text.startswith(("[ ok ]", "[skip]", "[FAIL]")):
            self.ep_done += 1
            self.set_overall()
        if text.startswith("[mux]"):
            self.status.set("Unione delle tracce in corso...")
            self.bar.configure(mode="indeterminate")
            self.bar.start(15)
        elif text.startswith("[....]"):
            self.reset_progress(text[6:].strip())
        if not text.strip() and not transient:
            self.transient = False
            return
        tag = "err" if text.startswith(("[FAIL]", "[retry]")) else None
        self.write(text + "\n", transient, tag)

    def write(self, text, transient, tag=None):
        self.log.configure(state="normal")
        if self.transient:
            self.log.delete("end-2l", "end-1c")
        self.log.insert("end", text, tag)
        self.log.configure(state="disabled")
        self.log.see("end")
        self.transient = transient

    def finished(self, code):
        self.proc = None
        self.transient = False
        self.reset_progress()
        self.write(f"-- terminato (codice {code}) --\n", False)
        level = "info" if code == 0 else "warning" if self.stopped else "error"
        loki.event(f"terminato (codice {code})", level, event="exit", code=code, stopped=self.stopped)
        if self.pending:
            self.next_job()
        else:
            self.set_running(False)

    def set_running(self, running):
        self.btn_related.configure(state="disabled" if running else "normal")
        self.btn_list.configure(state="disabled" if running else "normal")
        self.btn_go.configure(state="disabled" if running else "normal")
        self.btn_stop.configure(state="normal" if running else "disabled")

    def stop(self):
        loki.event("fermato dall'utente", "warning", event="stop")
        self.stopped = True
        self.pending.clear()
        if self.counting:
            self.counting = False
            self.status.set("")
            self.set_running(False)
        if self.proc:
            kill(self.proc)

    def on_close(self):
        if self.proc:
            if not messagebox.askyesno(
                "vix-dl", "Un download e' in corso. Fermarlo e uscire?"
            ):
                return
            loki.event("chiusura con download in corso: fermato", "warning", event="stop")
            self.pending.clear()
            kill(self.proc)
        loki.event("GUI chiusa", event="close")
        self.destroy()

    def warn(self, text):
        loki.event(text, "warning", event="dialog")
        messagebox.showwarning("vix-dl", text)

    def error(self, text):
        loki.event(text, "error", event="dialog")
        messagebox.showerror("vix-dl", text)

    def report_callback_exception(self, exc, val, tb):
        """Eccezioni nei callback di Tk: le stampa come prima e le manda a Loki con il traceback."""
        loki.event("".join(traceback.format_exception(exc, val, tb)).rstrip(), "error", event="exception")
        super().report_callback_exception(exc, val, tb)
