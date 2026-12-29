"""Altitude of places, read in the elevation tiles of the 3D map (app.maps.tiles, layer "dem": disk cache).

For what comes without altitude: straight legs of a track, files without them.
"""

import math
import struct
import zlib
from array import array
from functools import lru_cache

from app.maps.tiles import get_layer_tile

ZOOM = 13  # about 13 m per pixel at 45° of latitude: the source data are not finer
FAR_ZOOM, FAR_M = 10, 15_000  # places spread over more than FAR_M: fewer tiles, about 100 m per pixel
SIZE = 256


def _paeth(a: int, b: int, c: int) -> int:
    pa, pb, pc = abs(b - c), abs(a - c), abs(a + b - 2 * c)
    return a if pa <= pb and pa <= pc else b if pb <= pc else c


def decode_png(data: bytes) -> tuple[int, int, int, bytes]:
    """(width, height, bytes per pixel, pixels) of an 8-bit RGB or RGBA PNG, not interlaced; ValueError otherwise."""
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        raise ValueError("not a PNG file")
    at, packed, head = 8, [], None
    while at < len(data):
        size, kind = struct.unpack(">I4s", data[at:at + 8])
        body = data[at + 8:at + 8 + size]
        if kind == b"IHDR":
            head = struct.unpack(">IIBBBBB", body)
        elif kind == b"IDAT":
            packed.append(body)
        at += 12 + size
    if head is None or head[2] != 8 or head[3] not in (2, 6) or head[6]:
        raise ValueError("PNG kind not read")
    width, height, bpp = head[0], head[1], 3 if head[3] == 2 else 4
    raw, stride = zlib.decompress(b"".join(packed)), width * bpp
    out, above = bytearray(), bytearray(stride)
    for y in range(height):
        start = y * (stride + 1)
        kind, row = raw[start], bytearray(raw[start + 1:start + 1 + stride])
        if kind == 1:
            for i in range(bpp, stride):
                row[i] = (row[i] + row[i - bpp]) & 255
        elif kind == 2:
            for i in range(stride):
                row[i] = (row[i] + above[i]) & 255
        elif kind == 3:
            for i in range(stride):
                row[i] = (row[i] + ((row[i - bpp] if i >= bpp else 0) + above[i]) // 2) & 255
        elif kind == 4:
            for i in range(stride):
                left, corner = (row[i - bpp], above[i - bpp]) if i >= bpp else (0, 0)
                row[i] = (row[i] + _paeth(left, above[i], corner)) & 255
        out += row
        above = row
    return width, height, bpp, bytes(out)


@lru_cache(maxsize=48)
def _heights(zoom: int, x: int, y: int) -> array:
    """Altitudes (m) of the pixels of a tile; LookupError without it (not kept: asked again next time)."""
    hit = get_layer_tile("dem", zoom, x, y)
    if hit is None:
        raise LookupError("no elevation tile")
    try:
        width, height, bpp, px = decode_png(hit[0])
    except (ValueError, struct.error, zlib.error) as e:
        raise LookupError("elevation tile not read") from e
    if (width, height) != (SIZE, SIZE):
        raise LookupError("elevation tile of another size")
    return array("f", (px[i] * 256 + px[i + 1] + px[i + 2] / 256 - 32768 for i in range(0, len(px), bpp)))


def _between_pixels(heights: array, x: float, y: float) -> float:
    """Altitude at a position of the tile (pixels), between the four nearest pixel centres."""
    x, y = (min(max(v - 0.5, 0), SIZE - 1.001) for v in (x, y))  # kept inside the tile: half a pixel at its edge
    c, r = int(x), int(y)
    u, v, at = x - c, y - r, r * SIZE + c
    top = heights[at] * (1 - u) + heights[at + 1] * u
    bottom = heights[at + SIZE] * (1 - u) + heights[at + SIZE + 1] * u
    return top * (1 - v) + bottom * v


def altitudes(places: list[tuple[float, float]], spread_m: float = 0, zoom: int | None = None) -> list[float | None]:
    """Altitude (m) of each place (latitude, longitude), spread over `spread_m` (or read at a given `zoom`); None where its
    tile is not available.
    After a tile that did not come, the next ones are not asked for (offline: one wait, not one per place)."""
    zoom = zoom or (FAR_ZOOM if spread_m > FAR_M else ZOOM)
    n, out, missing = 2**zoom * SIZE, [], False
    for lat, lng in places:
        s = math.sin(math.radians(min(max(lat, -85), 85)))
        x = (lng + 180) / 360 * n
        y = (0.5 - math.log((1 + s) / (1 - s)) / (4 * math.pi)) * n
        tx, ty = int(x // SIZE), int(y // SIZE)
        try:
            heights = None if missing else _heights(zoom, tx % 2**zoom, ty)
        except LookupError:
            heights, missing = None, True
        out.append(None if heights is None else round(_between_pixels(heights, x - tx * SIZE, y - ty * SIZE), 1))
    return out
