"""Intervalli di episodi, numerazione e nomi di file."""

import os
import re

# Nomi di periferica che Windows non accetta come file o cartella.
WINDOWS_RESERVED = re.compile(r"(con|prn|aux|nul|com[1-9]|lpt[1-9])(\..*)?", re.I)


def parse_range(text, available):
    """'1,3-5' -> {1,3,4,5}; '1,5-' -> {1} + tutti da 5 in poi; None -> tutti."""
    if not text:
        return set(available)
    out = set()
    for part in text.split(","):
        lo, sep, hi = part.strip().partition("-")
        if sep and not hi:
            out.update(n for n in available if n >= int(lo))
        else:
            out.update(range(int(lo), int(hi or lo) + 1))
    return out


def episode_number(episode):
    try:
        value = float(episode["number"])
    except ValueError:
        value = episode["seq_number_start"]
    return int(value) if value.is_integer() else value


def episode_label(number):
    return f"E{number:02d}" if isinstance(number, int) else f"E{number}"


def safe_name(text):
    name = re.sub(r'[\\/*?"<>|]', "_", text.replace(": ", " - ")).replace(":", "_").strip()
    name = re.sub(r"\s+-\s+", "-", name)
    name = re.sub(r"\s+", "_", name)
    if os.name == "nt" and WINDOWS_RESERVED.fullmatch(name):
        name = "_" + name
    return name
