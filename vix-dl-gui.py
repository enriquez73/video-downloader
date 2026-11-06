#!/usr/bin/env python3
"""Interfaccia grafica (Tkinter) per vix-dl.py: compone la riga di comando e ne mostra l'output."""

import codecs
import os
import queue
import re
import signal
import subprocess
import sys
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, simpledialog, ttk

CLI = Path(__file__).resolve().with_name("vix-dl.py")
PROGRESS = re.compile(r"\[dl\]\s+(\d+)/(\d+) segmenti\s+(.*)")
DEFAULT_OUTPUT = Path(
    os.environ.get(
        "VIX_DL_OUTPUT",
        str(Path.home() / "Videos") if os.name == "nt" else "/mnt/nas326/Multimedia",
    )
)


class RelatedDialog(tk.Toplevel):
    """Scelta degli anime correlati: le stagioni si numerano per anno di uscita tra quelli selezionati.
    I film (tipo Movie) non hanno stagione: vengono salvati come film, senza SxxEyy."""

    def __init__(self, app, rows):
        super().__init__(app)
        self.app = app
        self.rows = rows
        self.overrides = {}
        self.title("Anime correlati")
        self.minsize(720, 380)
        self.transient(app)

        ttk.Label(
            self,
            padding=(10, 8),
            wraplength=700,
            text=(
                "Seleziona gli anime da scaricare (Ctrl/Maiusc per piu' voci). Il piu' vecchio tra i selezionati "
                "sara' la stagione 1, ogni successivo +1 (i Movie sono film e non hanno stagione). Scegli una sola versione (originale o ITA) per stagione. "
                "Tasto destro su una voce per modificare manualmente la stagione."
            ),
        ).pack(fill="x")

        frame = ttk.Frame(self, padding=(10, 0))
        frame.pack(fill="both", expand=True)
        self.tree = ttk.Treeview(
            frame,
            columns=("season", "year", "kind", "title"),
            show="headings",
            selectmode="extended",
        )
        for col, text, width in (
            ("season", "Stagione", 70),
            ("year", "Anno", 55),
            ("kind", "Tipo", 60),
            ("title", "Titolo", 480),
        ):
            self.tree.heading(col, text=text)
            self.tree.column(col, width=width, stretch=col == "title")
        scroll = ttk.Scrollbar(frame, command=self.tree.yview)
        self.tree.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y")
        self.tree.pack(side="left", fill="both", expand=True)
        for i, (year, kind, _, name) in enumerate(rows):
            self.tree.insert("", "end", iid=str(i), values=("", year, kind, name))
        self.tree.bind("<<TreeviewSelect>>", lambda _: self.refresh())
        # il tasto destro non altera la selezione multipla
        self.tree.bind("<Button-3>", self.edit_season)

        bottom = ttk.Frame(self, padding=10)
        bottom.pack(fill="x")
        ttk.Label(bottom, text="Titolo e cartella:").pack(side="left")
        self.title_var = tk.StringVar(value=app.vars["title"].get().strip())
        ttk.Entry(bottom, textvariable=self.title_var).pack(
            side="left", fill="x", expand=True, padx=6
        )
        ttk.Button(bottom, text="Annulla", command=self.destroy).pack(side="right")
        ttk.Button(bottom, text="Scarica", command=self.confirm).pack(
            side="right", padx=(0, 6)
        )
        self.grab_set()

    def plan(self):
        chosen = sorted(
            (int(i) for i in self.tree.selection()),
            key=lambda i: (
                int(self.rows[i][0]) if self.rows[i][0].isdigit() else 9999,
                i,
            ),
        )
        return [(self.rows[i][2], self.season_of(i, chosen)) for i in chosen], chosen

    def is_movie(self, i):
        return self.rows[i][1].lower() == "movie"

    def season_of(self, i, chosen):
        """None per i film; le altre voci sono numerate ignorando i film."""
        if self.is_movie(i):
            return None
        series = [j for j in chosen if not self.is_movie(j)]
        return self.overrides.get(i, series.index(i) + 1)

    def edit_season(self, event):
        row = self.tree.identify_row(event.y)
        if not row:
            return
        i = int(row)
        if self.is_movie(i):
            messagebox.showinfo("vix-dl", "I film non hanno una stagione.", parent=self)
            return
        if i not in self.plan()[1]:
            self.tree.selection_add(row)
        _, chosen = self.plan()
        value = simpledialog.askstring(
            "Stagione",
            f"Numero di stagione per:\n{self.rows[i][3]}\n(vuoto = automatico)",
            initialvalue=str(self.season_of(i, chosen)),
            parent=self,
        )
        if value is None:
            return
        value = value.strip().lstrip("sS")
        if not value:
            self.overrides.pop(i, None)
        elif value.isdigit() and int(value) > 0:
            self.overrides[i] = int(value)
        else:
            messagebox.showwarning("vix-dl", "Numero di stagione non valido.", parent=self)
            return
        self.refresh()

    def refresh(self):
        _, chosen = self.plan()
        for i in range(len(self.rows)):
            season = self.season_of(i, chosen)
            self.tree.set(
                str(i),
                "season",
                "" if i not in chosen else "Film" if season is None else f"S{season:02d}",
            )
        if not self.title_var.get().strip() and chosen:
            self.title_var.set(re.sub(r"\s*\(ITA\)$", "", self.rows[chosen[0]][3]))

    def confirm(self):
        plan, _ = self.plan()
        if not plan:
            messagebox.showwarning("vix-dl", "Seleziona almeno un anime.", parent=self)
            return
        title = self.title_var.get().strip()
        if not title:
            messagebox.showwarning("vix-dl", "Inserisci un titolo.", parent=self)
            return
        seasons = [s for _, s in plan if s is not None]
        if len(set(seasons)) != len(seasons) and not messagebox.askyesno(
            "vix-dl",
            "Ci sono stagioni duplicate: gli episodi potrebbero sovrascriversi. Continuare?",
            parent=self,
        ):
            return
        self.app.vars["title"].set(title)
        self.destroy()
        self.app.start(False, plan)


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("vix-dl")
        self.minsize(760, 560)
        self.proc = None
        self.pending = []
        self.lines = queue.Queue()
        self.related = queue.Queue()
        self.counted = queue.Queue()
        self.counting = False
        self.transient = False
        self.ep_total = 0
        self.ep_done = 0

        self.vars = {
            "seasons": tk.StringVar(),
            "episodes": tk.StringVar(),
            "output": tk.StringVar(value=str(DEFAULT_OUTPUT)),
            "quality": tk.StringVar(value="best"),
            "subs": tk.StringVar(value="ita,eng"),
            "jobs": tk.StringVar(value="8"),
            "retries": tk.StringVar(value="3"),
            "title": tk.StringVar(),
            "season_number": tk.StringVar(),
            "movie": tk.BooleanVar(value=False),
            "overwrite": tk.BooleanVar(value=False),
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
                self.tooltip(entry, hint)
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
        self.tooltip(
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
        self.tooltip(
            movie,
            "gli anime di tipo Movie con un solo episodio sono gia' riconosciuti come film",
        )

        buttons = ttk.Frame(form)
        buttons.grid(row=7, column=0, columnspan=4, sticky="e", pady=(10, 0))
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

    def tooltip(self, widget, text):
        tip = {}

        def show(_):
            tw = tk.Toplevel(widget)
            tw.wm_overrideredirect(True)
            tw.wm_geometry(
                f"+{widget.winfo_rootx()}+{widget.winfo_rooty() + widget.winfo_height() + 2}"
            )
            tk.Label(
                tw,
                text=text,
                background="#ffffe0",
                relief="solid",
                borderwidth=1,
                padx=4,
            ).pack()
            tip["w"] = tw

        def hide(_):
            if "w" in tip:
                tip.pop("w").destroy()

        widget.bind("<Enter>", show)
        widget.bind("<Leave>", hide)

    def browse(self):
        chosen = filedialog.askdirectory(
            initialdir=self.vars["output"].get() or str(DEFAULT_OUTPUT)
        )
        if chosen:
            self.vars["output"].set(chosen)

    def build_cmds(self, list_only, plan=None):
        """plan: [(url, numero_stagione o None per i film)] dagli anime correlati; il titolo e' unico per tutte le stagioni."""
        v = {
            k: var.get().strip() if isinstance(var.get(), str) else var.get()
            for k, var in self.vars.items()
        }
        urls = [
            line.strip()
            for line in self.urls.get("1.0", "end").splitlines()
            if line.strip()
        ]
        if not urls and not plan:
            raise ValueError("Inserisci almeno un URL.")
        for key, label in (
            ("jobs", "Download paralleli"),
            ("retries", "Tentativi"),
            ("season_number", "N. stagione"),
        ):
            if v[key] and not v[key].isdigit():
                raise ValueError(f"{label}: serve un numero intero.")
        if plan:
            if v["episodes"] or v["season_number"]:
                raise ValueError(
                    "Con le stagioni da anime correlati lascia vuoti Episodi e N. stagione."
                )
        elif len(urls) > 1 and (
            v["title"] or v["season_number"] or v["seasons"] or v["episodes"]
        ):
            raise ValueError(
                "Con piu' URL (solo film) lascia vuoti Stagioni, Episodi, Titolo e N. stagione."
            )

        options = [
            ("-s", "seasons"),
            ("-e", "episodes"),
            ("-o", "output"),
            ("-q", "quality"),
            ("--subs", "subs"),
            ("-j", "jobs"),
            ("--retries", "retries"),
            ("--title", "title"),
            ("--season-number", "season_number"),
        ]
        common = []
        for flag, key in options:
            if v[key]:
                common += [flag, v[key]]
        if v["overwrite"]:
            common.append("--overwrite")
        if list_only:
            common.append("--list")
        if plan:
            # con serie e film insieme il titolo unico varrebbe solo per le serie: i film usano il titolo del sito
            only_movies = all(season is None for _, season in plan)
            cmds = []
            for url, season in plan:
                cmd = [sys.executable, "-u", str(CLI), url]
                if season is None and not only_movies:
                    cmd += self.without_title(common)
                else:
                    cmd += common
                if season is not None:
                    cmd += ["--season-number", str(season)]
                cmds.append(cmd)
            return cmds
        if v["movie"]:
            common.append("--movie")
        return [[sys.executable, "-u", str(CLI), url] + common for url in urls]

    @staticmethod
    def without_title(args):
        out = list(args)
        if "--title" in out:
            i = out.index("--title")
            del out[i : i + 2]
        return out

    def start(self, list_only, plan=None):
        if self.proc:
            return
        try:
            self.pending = self.build_cmds(list_only, plan)
        except ValueError as exc:
            messagebox.showwarning("vix-dl", str(exc))
            return
        self.total = len(self.pending)
        self.ep_total = self.ep_done = 0
        self.set_overall()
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
        """Esegue ogni comando con --list per conoscere il numero totale di episodi."""
        total = 0
        for cmd in cmds:
            try:
                res = subprocess.run(
                    cmd + ["--list"],
                    capture_output=True,
                    text=True,
                    stdin=subprocess.DEVNULL,
                    timeout=120,
                )
            except (OSError, subprocess.SubprocessError):
                total = 0
                break
            lines = [line for line in res.stdout.splitlines() if line.strip()]
            if res.returncode != 0 or not lines:
                total = 0
                break
            total += len(lines)
        self.counted.put(total)

    def fetch_related(self):
        urls = [
            line.strip()
            for line in self.urls.get("1.0", "end").splitlines()
            if line.strip()
        ]
        if len(urls) != 1 or "animeunity" not in urls[0]:
            messagebox.showwarning("vix-dl", "Inserisci un solo URL di AnimeUnity.")
            return
        self.btn_related.configure(state="disabled")
        self.status.set("Ricerca anime correlati...")

        def work():
            try:
                res = subprocess.run(
                    [sys.executable, "-u", str(CLI), urls[0], "--related"],
                    capture_output=True,
                    text=True,
                    stdin=subprocess.DEVNULL,
                    timeout=60,
                )
                rows = [
                    line.split("\t")
                    for line in res.stdout.splitlines()
                    if line.count("\t") == 3
                ]
                error = (
                    None
                    if rows
                    else (
                        res.stderr.strip().splitlines()
                        or ["Nessun anime correlato trovato."]
                    )[-1]
                )
            except (OSError, subprocess.SubprocessError) as exc:
                rows, error = [], str(exc)
            self.related.put((rows, error))

        threading.Thread(target=work, daemon=True).start()

    def show_related(self, rows, error):
        self.btn_related.configure(state="normal")
        self.status.set("")
        if error:
            messagebox.showwarning("vix-dl", error)
            return
        RelatedDialog(self, rows)

    def next_job(self):
        cmd = self.pending.pop(0)
        if self.total > 1:
            self.write(
                f"== URL {self.total - len(self.pending)}/{self.total} ==\n", False
            )
        self.write(
            "$ " + " ".join(f'"{c}"' if " " in c else c for c in cmd[2:]) + "\n", False
        )
        try:
            process_options = (
                {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP}
                if os.name == "nt"
                else {"start_new_session": True}
            )
            self.proc = subprocess.Popen(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                stdin=subprocess.DEVNULL,
                **process_options,
            )
        except OSError as exc:
            messagebox.showerror("vix-dl", str(exc))
            self.pending.clear()
            self.set_running(False)
            return
        threading.Thread(target=self.reader, args=(self.proc,), daemon=True).start()

    def reader(self, proc):
        """Divide l'output in righe; '\\r' indica una riga di avanzamento che verra' sostituita."""
        buf = ""
        decoder = codecs.getincrementaldecoder("utf-8")("replace")
        while True:
            chunk = os.read(proc.stdout.fileno(), 4096)
            if not chunk:
                break
            buf += decoder.decode(chunk)
            while True:
                positions = [p for p in (buf.find("\r"), buf.find("\n")) if p >= 0]
                if not positions:
                    break
                p = min(positions)
                self.lines.put((buf[:p], buf[p] == "\r"))
                buf = buf[p + 1 :]
        if buf:
            self.lines.put((buf, False))
        self.lines.put((None, proc.wait()))

    def pump(self):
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
        self.pending.clear()
        if self.counting:
            self.counting = False
            self.status.set("")
            self.set_running(False)
        if self.proc:
            self.kill(self.proc)

    @staticmethod
    def kill(proc):
        if os.name == "nt":
            try:
                proc.send_signal(signal.CTRL_BREAK_EVENT)
            except (OSError, ValueError):
                try:
                    proc.terminate()
                except OSError:
                    pass
        else:
            try:
                os.killpg(proc.pid, signal.SIGTERM)
            except ProcessLookupError:
                pass

    def on_close(self):
        if self.proc:
            if not messagebox.askyesno(
                "vix-dl", "Un download e' in corso. Fermarlo e uscire?"
            ):
                return
            self.pending.clear()
            self.kill(self.proc)
        self.destroy()


if __name__ == "__main__":
    App().mainloop()
