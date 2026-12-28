"""Zones of 5° by 5°, and what the tile cache (app.maps.tiles) holds in each one, map by map. They are the squares of the road data
(app.tracks.road_data): one place, one list of what is kept for it. The images of the whole world and of continents (zoom
WORLD_ZOOM at most) belong to no zone."""

import math
import os
from collections import defaultdict
from pathlib import Path

from app.maps import tiles

ZONE_DEG = 5
WORLD_ZOOM = 8  # up to it, the map of the zones itself shows them (offline_maps.js)
CELL_ZOOM = 11  # drawn on the map of the zones: 13 km at 48° N
MAPS = {"osm": "osm", "opentopomap": "topo"}  # folders of the flat map; the others are "layer-<map>"


def zone_of(lat: float, lng: float) -> str:
    """Name of the zone of a position, that of its south-west corner: "E0_N45"."""
    x, y = (math.floor(v / ZONE_DEG) * ZONE_DEG for v in (lng, lat))
    return f"{'W' if x < 0 else 'E'}{abs(x)}_{'S' if y < 0 else 'N'}{abs(y)}"


def _map_of(folder: str) -> str:
    return MAPS.get(folder) or folder.removeprefix("layer-")


def _degrees(n: int, x: float, y: float) -> tuple[float, float]:
    """(latitude, longitude) of a position of the tile grid, n tiles wide."""
    return math.degrees(math.atan(math.sinh(math.pi * (1 - 2 * y / n)))), x / n * 360 - 180


def _files():
    """(map, zoom, x, y, bytes, path) of each file kept."""
    def files(path):
        try:
            return list(os.scandir(path))
        except OSError:  # no cache yet, or a folder deleted meanwhile
            return []

    def folders(path):
        return [e for e in files(path) if e.is_dir(follow_symlinks=False)]

    for source in folders(tiles.TILE_CACHE_DIR):
        for zoom in folders(source.path):
            for column in folders(zoom.path):
                for f in files(column.path):
                    try:
                        yield _map_of(source.name), int(zoom.name), int(column.name), int(f.name.split(".")[0]), f.stat().st_size, f.path
                    except (OSError, ValueError):  # deleted meanwhile, or not a tile
                        continue


def _zone(z: int, x: int, y: int) -> str | None:
    return zone_of(*_degrees(2**z, x + 0.5, y + 0.5)) if z > WORLD_ZOOM else None


def kept() -> dict:
    """{"zones": {name: {map: bytes}}, "world": bytes, "cells": {map: [[west, south, east, north], ...]}}."""
    zones, world, cells = defaultdict(lambda: defaultdict(int)), 0, defaultdict(set)
    for kind, z, x, y, size, _ in _files():
        zone = _zone(z, x, y)
        if zone is None:
            world += size
            continue
        zones[zone][kind] += size
        if size and z >= CELL_ZOOM:
            cells[kind].add((x >> (z - CELL_ZOOM), y >> (z - CELL_ZOOM)))
    n = 2**CELL_ZOOM

    def box(x, y):
        north, west = _degrees(n, x, y)
        south, east = _degrees(n, x + 1, y + 1)
        return [round(v, 4) for v in (west, south, east, north)]
    return {"zones": {name: found for name, maps in zones.items() if (found := {k: v for k, v in maps.items() if v})}, "world": world,
            "cells": {kind: [box(*c) for c in sorted(some)] for kind, some in cells.items()}}


def delete(zone: str, kind: str) -> None:
    """Deletes the images of one map in one zone; one in use stays."""
    for found, z, x, y, _, path in _files():
        if found == kind and _zone(z, x, y) == zone:
            try:
                Path(path).unlink()
            except OSError:
                continue
