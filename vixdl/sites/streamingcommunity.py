"""StreamingCommunity: serie TV e film."""

import html
import json
import re

from ..naming import parse_range, safe_name
from ..net import http_get
from .base import Job, Site, UsageError
from .inertia import inertia_props


def fetch_season(title_url, number, version):
    raw = http_get(
        f"{title_url}/season-{number}",
        extra={"X-Inertia": "true", "X-Inertia-Version": version},
    )
    return json.loads(raw)["props"]["loadedSeason"]["episodes"]


def iframe_embed_url(base, locale, title_id, episode_id=None):
    query = f"?episode_id={episode_id}" if episode_id else ""
    page = http_get(f"{base}/{locale}/iframe/{title_id}{query}", referer=base + "/")
    m = re.search(r'<iframe[^>]+src="([^"]+)"', page)
    if not m:
        raise RuntimeError("iframe del player non trovato")
    return html.unescape(m.group(1))


class StreamingCommunity(Site):
    def __init__(self, url):
        super().__init__(url)
        self.title = None

    def jobs(self, args, output_dir, title_override):
        props, version = inertia_props(http_get(self.title_url))
        self.title = title = props["title"]
        self.show = show = title_override or safe_name(title["name"])
        self.is_movie = title.get("type") == "movie"
        jobs = []
        if self.is_movie:
            jobs.append(Job(show, "", None, self.movie_dir(output_dir) / f"{show}.mkv"))
            return jobs
        seasons = {s["number"]: s for s in title["seasons"]}
        wanted_seasons = sorted(parse_range(args.seasons, seasons) & set(seasons))
        if args.season_number is not None and len(wanted_seasons) > 1:
            raise UsageError("--season-number richiede una sola stagione: usa -s per sceglierla")
        loaded = props["loadedSeason"]
        for sn in wanted_seasons:
            episodes = loaded["episodes"] if sn == loaded["number"] else fetch_season(self.title_url, sn, version)
            wanted = parse_range(args.episodes, [e["number"] for e in episodes])
            for ep in episodes:
                if ep["number"] in wanted:
                    out_sn = args.season_number if args.season_number is not None else sn
                    label = f"S{out_sn:02d}E{ep['number']:02d}"
                    out = output_dir / show / f"S{out_sn:02d}" / f"{show}-{label}.mkv"
                    jobs.append(Job(label, ep["name"], ep["id"], out))
        return jobs

    def embed_url(self, job):
        return iframe_embed_url(self.base, self.locale, self.title["id"], job.episode_id)
