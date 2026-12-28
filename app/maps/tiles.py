"""Proxy + disk cache of base map tiles.

Two uses: the 2D map (`get_tile`: OSM, then OpenTopoMap where OSM has no tile) and the named layers of the
3D map and of the Map tab (`get_layer_tile`: one source each, LAYERS: backgrounds, elevation, ski pistes, waymarked
trails, steep slopes).

The embedded browser (WebView) no longer calls the tile servers directly: it
went through the broken IPv6 of some networks and got refused / throttled. Here the
requests leave from Python (IPv4 forced in app.config), with an identified User-Agent,
and each tile is downloaded only once: already seen areas remain available offline.
"""

import os
import shutil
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
# a map asks for dozens of tiles at once, one thread each (40 at most): their connections are kept, 10 by default
_session.mount("https://", requests.adapters.HTTPAdapter(pool_maxsize=40))
_session.headers["User-Agent"] = USER_AGENT


def _keep(path: Path, data: bytes) -> None:
    """Tile written in the cache; not when the disk is full or the cache is being cleared: the map only needs `data`."""
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    except OSError:
        pass


def cache_bytes() -> int:
    """Size of the tiles kept on disk (a third of a second for 20,000 files)."""
    total, folders = 0, [TILE_CACHE_DIR]
    while folders:
        try:
            for entry in os.scandir(folders.pop()):
                if entry.is_dir(follow_symlinks=False):
                    folders.append(entry.path)
                else:
                    total += entry.stat(follow_symlinks=False).st_size
        except OSError:  # no cache yet, or a folder deleted meanwhile
            continue
    return total


def clear_cache() -> None:
    """Delete the tiles kept on disk; one in use stays."""
    shutil.rmtree(TILE_CACHE_DIR, ignore_errors=True)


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
            _keep(path, r.content)
            return r.content
    return None


# Named layers of the 3D map (Overview, map3d.js): key -> (URL template, subdomains, max zoom, media type).
# Keyless sources only. IGN Géoplateforme (France, open licence Etalab 2.0) uses the WMTS row / column
# order ({y} = TILEROW, {x} = TILECOL). "dem": Terrarium elevation tiles (Mapzen / AWS open data,
# elevation = R * 256 + G + B / 256 - 32768 m), read by the map for the relief and the hill shading.
IGN_WMTS = ("https://data.geopf.fr/wmts?SERVICE=WMTS&REQUEST=GetTile&VERSION=1.0.0&LAYER={layer}&STYLE=normal"
            "&TILEMATRIXSET=PM&TILEMATRIX={z}&TILEROW={y}&TILECOL={x}&FORMAT={fmt}")
LAYERS = {
    "topo": ("https://{s}.tile.opentopomap.org/{z}/{x}/{y}.png", "abc", 17, "image/png"),
    "osm": ("https://tile.openstreetmap.org/{z}/{x}/{y}.png", "", 19, "image/png"),
    "ign-plan": (IGN_WMTS.replace("{layer}", "GEOGRAPHICALGRIDSYSTEMS.PLANIGNV2").replace("{fmt}", "image/png"),
                 "", 19, "image/png"),
    "ign-ortho": (IGN_WMTS.replace("{layer}", "ORTHOIMAGERY.ORTHOPHOTOS").replace("{fmt}", "image/jpeg"),
                  "", 19, "image/jpeg"),
    "pistes": ("https://tiles.opensnowmap.org/pistes/{z}/{x}/{y}.png", "", 18, "image/png"),
    "hiking": ("https://tile.waymarkedtrails.org/hiking/{z}/{x}/{y}.png", "", 18, "image/png"),
    "cycling": ("https://tile.waymarkedtrails.org/cycling/{z}/{x}/{y}.png", "", 18, "image/png"),
    "mtb": ("https://tile.waymarkedtrails.org/mtb/{z}/{x}/{y}.png", "", 18, "image/png"),
    "slopes": (IGN_WMTS.replace("{layer}", "GEOGRAPHICALGRIDSYSTEMS.SLOPES.MOUNTAIN").replace("{fmt}", "image/png"),
               "", 17, "image/png"),
    "dem": ("https://s3.amazonaws.com/elevation-tiles-prod/terrarium/{z}/{x}/{y}.png", "", 15, "image/png"),
}
# Layer served where a layer has no tile (IGN: France and overseas territories only): a background with
# no holes in it, slightly mixed at the borders.
LAYER_FALLBACK = {"ign-plan": "osm", "ign-ortho": "topo"}
# Outside its coverage the IGN aerial layer answers 200 with a plain white JPEG (≈ 1.6 kB; a photo tile,
# even of the sea, weighs more): below this size the tile is treated as missing.
BLANK_TILE_MAX_BYTES = {"ign-ortho": 2500}


def get_layer_tile(layer: str, z: int, x: int, y: int) -> tuple[bytes, str, bool] | None:
    """Tile z/x/y of a named layer (LAYERS): (data, media type, from the layer itself). Disk cache first,
    otherwise downloaded and cached; where the layer has none, the tile of its LAYER_FALLBACK (third item
    False). None for an unknown layer, out of bounds, beyond the layer's max zoom, or if no server answers."""
    spec = LAYERS.get(layer)
    if spec is None or not (0 <= z <= spec[2] and 0 <= x < 2**z and 0 <= y < 2**z):
        return None
    url, subdomains, _, media = spec
    path = TILE_CACHE_DIR / f"layer-{layer}" / str(z) / str(x) / str(y)
    # "<y>.none": the server has no tile there (outside its coverage, which does not move): straight to the
    # fallback, without a request at each view nor a wait when offline
    absent = path.with_name(f"{y}.none")
    blank_max = BLANK_TILE_MAX_BYTES.get(layer, 0)
    if absent.exists():
        return _fallback(layer, z, x, y)
    if path.exists() and path.stat().st_size > blank_max:
        return path.read_bytes(), media, True
    s = subdomains[(x + y) % len(subdomains)] if subdomains else ""
    # two attempts: a dropped connection would otherwise leave a hole until the map is reopened
    # (the map does not ask again for a tile that failed)
    for _ in range(2):
        try:
            r = _session.get(url.format(s=s, z=z, x=x, y=y), timeout=(4, 6))
        except requests.RequestException:
            continue
        blank = len(r.content) <= blank_max
        if r.status_code == 200 and r.headers.get("content-type", "").startswith("image/") and not blank:
            _keep(path, r.content)
            return r.content, media, True
        if r.status_code < 500:
            # no tile here (out of coverage, or blank): no second attempt; remembered when a fallback exists
            # (an absent tile of a layer without fallback, e.g. rate limiting, is asked again next time)
            if layer in LAYER_FALLBACK and (r.status_code == 404 or blank):
                _keep(absent, b"")
            break
    return _fallback(layer, z, x, y)


def _fallback(layer: str, z: int, x: int, y: int) -> tuple[bytes, str, bool] | None:
    """Tile of the fallback layer of `layer` (LAYER_FALLBACK), marked as not its own; None without one."""
    fallback = LAYER_FALLBACK.get(layer)
    hit = get_layer_tile(fallback, z, x, y) if fallback else None
    return (hit[0], hit[1], False) if hit else None
