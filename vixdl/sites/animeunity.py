"""AnimeUnity: anime."""

import json
import sys

from ..naming import episode_label, episode_number, parse_range, safe_name
from ..net import http_get
from .base import Job, Site, UsageError
from .inertia import inertia_props


def animeunity_embed_url(base, anime, video_id):
    props, _ = inertia_props(http_get(f"{base}/anime/{anime['id']}-{anime['slug']}/{video_id}", referer=base + "/"))
    return props["embedUrl"]


def animeunity_related(props, base):
    """Anime correlati dalle props della pagina: [(anno, tipo, url, titolo)]; include la pagina stessa."""
    related = []
    for item in props.get("relatedAnimes") or []:
        kind = item.get("type") or ""
        related.append((str(item.get("year") or ""), "Movie" if kind == "movie" else kind.upper(),
                        f"{base}/anime/{item['id']}-{item['slug']}", item["title"]))
    return related


def animeunity_episodes(base, props):
    """Elenco episodi: la pagina contiene il primo blocco, gli altri arrivano dall'API (blocchi da tab_size)."""
    loaded = props["loadedEpisodes"]
    episodes = list(loaded["episodes"])
    anime_id = props["anime"]["id"]
    start = loaded["start"] + loaded["tab_size"]
    while start < loaded["offset"] + loaded["total"]:
        data = json.loads(http_get(
            f"{base}/api/anime/{anime_id}/episodes?start={start}",
            referer=base + "/", extra={"Accept": "application/json"}))
        if not data["episodes"]:
            break
        episodes += data["episodes"]
        start += loaded["tab_size"]
    return episodes


def pick_video(episode, audio, require_audio=False, include_hidden=False):
    """Video dell'episodio nella lingua richiesta, altrimenti il primo disponibile (o None se require_audio)."""
    videos = [v for v in episode.get("videos") or [] if include_hidden or not v.get("is_hidden")]
    video = next((v for v in videos if v["language"] == audio), None)
    if video is None:
        if require_audio:
            return None
        if videos:
            available = [v.get("language", "?") for v in videos]
            video = videos[0]
            fallback_lang = video.get("language", "unknown")
            ep_num = episode.get("number", "?")
            print(f"[warn] episodio {ep_num}: audio '{audio}' non disponibile (disponibili: {', '.join(available)}), uso '{fallback_lang}'", file=sys.stderr)
    return video


class AnimeUnity(Site):
    def __init__(self, url):
        super().__init__(url)
        # /anime/<id>-<slug>[/<video_id>]: i dati dell'anime sono nelle props Inertia (data-page).
        self.page_url = "/".join(self.title_url.split("/")[:5])
        self._props = None

    def check_args(self, args):
        pass

    @property
    def props(self):
        if self._props is None:
            self._props, _ = inertia_props(http_get(self.page_url, referer=self.base + "/"))
        return self._props

    @property
    def anime_data(self):
        return self.props["anime"]

    def related(self):
        return animeunity_related(self.props, self.base)

    def languages(self, include_hidden):
        """Per ogni episodio le lingue dei video; ritorna (lingue per episodio, {lingua: episodi}, totale episodi)."""
        episodes = animeunity_episodes(self.base, self.props)
        per_episode, counts = [], {}
        for ep in episodes:
            vids = [v for v in ep.get("videos") or [] if include_hidden or not v.get("is_hidden")]
            langs = sorted({v["language"] for v in vids})
            for lang in langs:
                counts[lang] = counts.get(lang, 0) + 1
            per_episode.append(langs)
        return per_episode, counts, len(episodes)

    def jobs(self, args, output_dir, title_override):
        anime = self.anime_data
        self.show = show = title_override or safe_name(anime["title"])
        season_out = args.season_number if args.season_number is not None else 1
        episodes = animeunity_episodes(self.base, self.props)
        numbers = [episode_number(ep) for ep in episodes]
        wanted = parse_range(args.episodes, numbers)
        self.is_movie = len(episodes) == 1 and (args.movie or anime.get("type") == "movie")
        if args.movie and len(episodes) != 1:
            raise UsageError("--movie richiede un anime con un solo episodio")
        jobs = []
        for ep, number in zip(episodes, numbers):
            if number not in wanted:
                continue
            video = pick_video(ep, args.audio, args.require_audio, args.include_hidden)
            if not video:
                print(f"[skip] episodio {number}: nessun video disponibile", file=sys.stderr)
                continue
            if self.is_movie:
                jobs.append(Job(show, "", video["id"], self.movie_dir(output_dir) / f"{show}.mkv"))
                continue
            label = f"S{season_out:02d}{episode_label(number)}"
            out = output_dir / show / f"S{season_out:02d}" / f"{show}-{label}.mkv"
            jobs.append(Job(label, "", video["id"], out))
        return jobs

    def embed_url(self, job):
        return animeunity_embed_url(self.base, self.anime_data, job.episode_id)
