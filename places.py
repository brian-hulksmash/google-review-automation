"""Constrained public-link resolution and stable Google Maps CID identity."""
import re
from urllib.parse import urlsplit, parse_qs, unquote, urljoin
import requests

ALLOWED_HOSTS = {"www.google.com", "maps.google.com", "google.com",
                 "maps.app.goo.gl", "goo.gl"}

def validate_url(url):
    if not isinstance(url, str) or len(url) > 8192:
        raise ValueError("Invalid Google Maps URL.")
    try:
        p = urlsplit(url.strip())
        valid_port = p.port in (None, 443)
    except ValueError:
        raise ValueError("Invalid URL.") from None
    if (p.scheme != "https" or p.hostname not in ALLOWED_HOSTS
            or p.username or p.password or not valid_port):
        raise ValueError("Use an HTTPS Google Maps listing or Maps share link.")
    if p.hostname in {"www.google.com","google.com","maps.google.com"} and not p.path.startswith("/maps"):
        raise ValueError("Use the listing's Google Maps URL.")
    if p.hostname == "goo.gl" and not p.path.startswith("/maps"):
        raise ValueError("Only Maps short links are accepted.")
    return p.geturl()

def extract_cid(url):
    url = validate_url(url)
    query = parse_qs(urlsplit(url).query)
    for key in ("cid", "ludocid"):
        value = query.get(key, [""])[0]
        if re.fullmatch(r"[0-9]{1,20}", value) and 0 < int(value) < 2**64:
            return str(int(value))
    match = re.search(r"0x[0-9a-f]+:0x([0-9a-f]+)", unquote(url), re.I)
    if match and 0 < int(match[1],16) < 2**64:
        return str(int(match[1],16))
    return None

def resolve_listing(url, client=None):
    url = validate_url(url)
    own = client is None
    client = client or requests.Session()
    if own: client.trust_env = False
    try:
        for _ in range(5):
            cid = extract_cid(url)
            if cid: return cid, "https://www.google.com/maps?cid=" + cid + "&hl=en"
            with client.get(url, allow_redirects=False, timeout=(5,10), stream=True) as response:
                if response.is_redirect:
                    url = validate_url(urljoin(url, response.headers["Location"]))
                    continue
                response.raise_for_status()
                break
    finally:
        if own: client.close()
    raise ValueError("Open this link in Maps, then copy the full business listing URL from the address bar. A stable listing ID is required.")
