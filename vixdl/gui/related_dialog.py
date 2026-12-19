"""Finestra di scelta degli anime correlati."""

import re
import threading
import tkinter as tk
from tkinter import messagebox, simpledialog, ttk
from tkinter import font as tkfont

from .runner import fetch_languages, format_languages


class RelatedDialog(tk.Toplevel):
    """Scelta degli anime correlati: le stagioni si numerano per anno di uscita tra quelli selezionati.
    I film (tipo Movie) non hanno stagione: vengono salvati come film, senza SxxEyy."""

    def __init__(self, app, rows):
        super().__init__(app)
        self.app = app
        self.rows = rows
        self.overrides = {}
        self.audio_overrides = {}
        self.title("Anime correlati")
        self.minsize(720, 380)
        self.transient(app)

        ttk.Label(
            self,
            padding=(10, 8),
            wraplength=700,
            text=(
                "Seleziona gli anime da scaricare (Ctrl/Maiusc per piu' voci). Il piu' vecchio tra i selezionati "
                "sara' la stagione 1, ogni successivo +1 (i Movie sono film e non hanno stagione). "
                "Tasto destro su una voce per modificare manualmente la stagione. "
                "L'audio si sceglie per le voci selezionate (di default quello della finestra principale); "
                "'Verifica lingue' mostra cosa e' disponibile."
            ),
        ).pack(fill="x")

        frame = ttk.Frame(self, padding=(10, 0))
        frame.pack(fill="both", expand=True)
        self.tree = ttk.Treeview(
            frame,
            columns=("season", "year", "kind", "audio", "langs", "title"),
            show="headings",
            selectmode="extended",
        )
        for col, text, width in (
            ("season", "Stagione", 70),
            ("year", "Anno", 55),
            ("kind", "Tipo", 60),
            ("audio", "Audio", 55),
            ("langs", "Disponibili (episodi)", 150),
            ("title", "Titolo", 280),
        ):
            self.tree.heading(col, text=text)
            width = max(width, tkfont.nametofont("TkHeadingFont").measure(text) + 16)
            self.tree.column(col, width=width, stretch=col == "title")
        scroll = ttk.Scrollbar(frame, command=self.tree.yview)
        self.tree.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y")
        self.tree.pack(side="left", fill="both", expand=True)
        for i, (year, kind, _, name) in enumerate(rows):
            self.tree.insert("", "end", iid=str(i), values=("", year, kind, "", "", name))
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
        self.btn_langs = ttk.Button(
            bottom, text="Verifica lingue", command=self.check_languages
        )
        self.btn_langs.pack(side="right")
        self.audio_var = tk.StringVar(value=app.vars["audio"].get().strip() or "jpn")
        self.audio_box = ttk.Combobox(
            bottom, textvariable=self.audio_var, values=["jpn", "ita"], width=5
        )
        self.audio_box.pack(side="right", padx=(0, 6))
        ttk.Label(bottom, text="Audio per le voci selezionate:").pack(side="right", padx=(12, 6))
        self.audio_box.bind("<<ComboboxSelected>>", lambda _: self.apply_audio())
        self.audio_box.bind("<Return>", lambda _: self.apply_audio())
        ttk.Button(bottom, text="Annulla", command=self.destroy).pack(side="right", padx=(0, 6))
        ttk.Button(bottom, text="Scarica", command=self.confirm).pack(
            side="right", padx=(0, 6)
        )
        self.grab_set()

    def check_languages(self):
        """Verifica le lingue delle voci selezionate (di tutte se nessuna e' selezionata)."""
        targets = [int(i) for i in self.tree.selection()] or list(range(len(self.rows)))
        self.btn_langs.configure(state="disabled")
        for i in targets:
            self.tree.set(str(i), "langs", "...")

        def work():
            for n, i in enumerate(targets):
                rows, error = fetch_languages(self.rows[i][2])
                text = format_languages(rows) if rows else (error or "")
                last = n == len(targets) - 1
                self.app.callbacks.put(lambda i=i, t=text, last=last: self.set_languages(i, t, last))

        threading.Thread(target=work, daemon=True).start()

    def set_languages(self, i, text, last):
        if not self.winfo_exists():
            return
        self.tree.set(str(i), "langs", text)
        found = {t.split()[0] for t in text.split(", ") if t[:1].isalpha() and len(t.split()) == 2}
        known = list(self.audio_box.cget("values"))
        self.audio_box.configure(values=known + sorted(found - set(known)))
        if last:
            self.btn_langs.configure(state="normal")

    def plan(self):
        chosen = sorted(
            (int(i) for i in self.tree.selection()),
            key=lambda i: (
                int(self.rows[i][0]) if self.rows[i][0].isdigit() else 9999,
                i,
            ),
        )
        return [
            (self.rows[i][2], self.season_of(i, chosen), self.audio_of(i)) for i in chosen
        ], chosen

    def audio_of(self, i):
        return self.audio_overrides.get(i, self.audio_var.get().strip() or self.app.vars["audio"].get().strip() or "jpn")

    def apply_audio(self):
        value = self.audio_var.get().strip()
        for i in self.tree.selection():
            self.audio_overrides[int(i)] = value
        self.refresh()

    def is_movie(self, i):
        return self.rows[i][1].lower() == "movie"

    def season_of(self, i, chosen):
        """None per i film; le altre voci sono numerate ignorando i film."""
        if self.is_movie(i):
            return None
        if i in self.overrides:
            return self.overrides[i]
        series = [j for j in chosen if not self.is_movie(j)]
        return series.index(i) + 1 if i in series else None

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
            if i not in chosen:
                self.tree.set(str(i), "season", "")
                self.tree.set(str(i), "audio", "")
                continue
            self.tree.set(str(i), "audio", self.audio_of(i))
            season = self.season_of(i, chosen)
            self.tree.set(str(i), "season", "Film" if season is None else f"S{season:02d}")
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
        seasons = [s for _, s, _ in plan if s is not None]
        if len(set(seasons)) != len(seasons) and not messagebox.askyesno(
            "vix-dl",
            "Ci sono stagioni duplicate: gli episodi potrebbero sovrascriversi. Continuare?",
            parent=self,
        ):
            return
        self.app.vars["title"].set(title)
        self.destroy()
        self.app.start(False, plan)
