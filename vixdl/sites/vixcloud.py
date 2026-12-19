"""Player vixcloud: dalla pagina embed all'URL della master playlist HLS."""

import re
import urllib.parse

from ..net import http_get


def embed_master_url(base, embed_url):
    embed = http_get(embed_url, referer=base + "/")
    m = re.search(r"window\.masterPlaylist\s*=\s*\{\s*params:\s*\{(.*?)\}\s*,\s*url:\s*'([^']+)'", embed, re.S)
    if not m:
        raise RuntimeError("masterPlaylist non trovata nella pagina embed")
    url = m.group(2)
    params = {k: v for k, v in re.findall(r"'(\w+)':\s*'([^']*)'", m.group(1)) if v}

    # Il player replica lang/scz dell'embed e chiede FHD se consentito.
    embed_q = dict(urllib.parse.parse_qsl(urllib.parse.urlparse(embed_url).query))
    for key in ("scz", "lang"):
        if key in embed_q:
            params[key] = embed_q[key]
    if re.search(r"window\.canPlayFHD\s*=\s*true", embed):
        params["h"] = "1"

    # Per i film l'url contiene gia' una query (?b=1) da preservare.
    split = urllib.parse.urlparse(url)
    params = {**dict(urllib.parse.parse_qsl(split.query)), **params}
    return split._replace(query=urllib.parse.urlencode(params)).geturl(), embed_url
