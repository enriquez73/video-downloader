"""Pagine Inertia.js: i dati stanno nell'attributo data-page."""

import html
import json
import re


def inertia_props(page_html):
    m = re.search(r'data-page="([^"]*)"', page_html)
    if not m:
        raise RuntimeError("data-page non trovato: URL non valido?")
    page = json.loads(html.unescape(m.group(1)))
    return page["props"], page.get("version", "")
