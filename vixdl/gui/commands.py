"""Composizione delle righe di comando della CLI dai valori del form (senza dipendenze da Tk)."""

from .runner import CLI_PREFIX


def without_option(args, flag):
    out = list(args)
    if flag in out:
        i = out.index(flag)
        del out[i : i + 2]
    return out


def build_cmds(v, urls, list_only, plan=None):
    """v: valori del form; plan: [(url, numero_stagione o None per i film, lingua audio)] dagli anime correlati;
    il titolo e' unico per tutte le stagioni."""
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
        ("--audio", "audio"),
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
    if v["require_audio"]:
        common.append("--require-audio")
    if v["include_hidden"]:
        common.append("--include-hidden")
    if not v["reencode"]:
        common += ["--reencode", "never"]
    if list_only:
        common.append("--list")
    if plan:
        # con serie e film insieme il titolo unico varrebbe solo per le serie: i film usano il titolo del sito
        only_movies = all(season is None for _, season, _ in plan)
        cmds = []
        for url, season, audio in plan:
            cmd = CLI_PREFIX + [url]
            if season is None and not only_movies:
                cmd += without_option(without_option(common, "--title"), "--audio")
            else:
                cmd += without_option(common, "--audio")
            if season is not None:
                cmd += ["--season-number", str(season)]
            if audio:
                cmd += ["--audio", audio]
            cmds.append(cmd)
        return cmds
    if v["movie"]:
        common.append("--movie")
    return [CLI_PREFIX + [url] + common for url in urls]
