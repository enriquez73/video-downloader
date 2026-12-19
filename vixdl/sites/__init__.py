"""Siti supportati."""

import urllib.parse

from .animeunity import AnimeUnity
from .base import Job, Site, UsageError
from .streamingcommunity import StreamingCommunity

__all__ = ["AnimeUnity", "Job", "Site", "StreamingCommunity", "UsageError", "site_for"]


def site_for(url):
    if "animeunity" in urllib.parse.urlparse(url).netloc:
        return AnimeUnity(url)
    return StreamingCommunity(url)
