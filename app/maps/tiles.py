"""Proxy + disk cache of base map tiles.

The embedded browser (WebView) no longer calls the tile servers directly: it
went through the broken IPv6 of some networks and got refused / throttled. Here the
requests leave from Python (IPv4 forced in app.config), with an identified User-Agent,
and each tile is downloaded only once: already seen areas remain available offline.
"""

from pathlib import Path

import requests

from app.config import DATA_DIR

TILE_CACHE_DIR = DATA_DIR / "tiles"
USER_AGENT = "TrainingApp/1.0 (local personal application)"
MAX_ZOOM = 19

# Order of preference. A tile missing from the first is requested from the next: a
# slightly mixed background is better than a grey square. Keyless servers only:
# CARTO and Esri now return an "API key required" image (with HTTP 200, hence
# undetectable as an error). The OSM usage policy requires an identified User-Agent
# and no bulk download: respected here (dedicated UA + permanent cache).
PROVIDERS = [
    ("osm", "https://tile.openstreetmap.org/{z}/{x}/{y}.png", ""),
    ("opentopomap", "https://{s}.tile.opentopomap.org/{z}/{x}/{y}.png", "abc"),
]

_session = requests.Session()
_session.headers["User-Agent"] = USER_AGENT


def _cache_path(provider: str, z: int, x: int, y: int) -> Path:
    return TILE_CACHE_DIR / provider / str(z) / str(x) / f"{y}.png"


def get_tile(z: int, x: int, y: int) -> bytes | None:
    """Tile z/x/y: disk cache first, otherwise first provider that responds (and
    caching); None out of bounds or if none responds."""
    if not (0 <= z <= MAX_ZOOM and 0 <= x < 2**z and 0 <= y < 2**z):
        return None

    for name, _, _ in PROVIDERS:
        path = _cache_path(name, z, x, y)
        if path.exists():
            return path.read_bytes()

    for name, url, subdomains in PROVIDERS:
        s = subdomains[(x + y) % len(subdomains)] if subdomains else ""
        try:
            r = _session.get(url.format(s=s, z=z, x=x, y=y), timeout=8)
        except requests.RequestException:
            continue
        if r.status_code == 200 and r.headers.get("content-type", "").startswith("image/"):
            path = _cache_path(name, z, x, y)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(r.content)
            return r.content
    return None
