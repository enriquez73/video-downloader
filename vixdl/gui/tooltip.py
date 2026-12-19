"""Suggerimenti al passaggio del mouse."""

import tkinter as tk


def tooltip(widget, text):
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
