"""Altitude of places read in the elevation tiles (app.maps.altitude): PNG decoding, position, missing tiles."""

import struct
import zlib

import pytest

from app.maps import altitude


def _png(rows, filters, bpp=3):
    """PNG of `rows` (lists of bytes), each row written with its filter (0 to 4)."""
    def chunk(kind, body):
        return struct.pack(">I", len(body)) + kind + body + struct.pack(">I", zlib.crc32(kind + body))

    width = len(rows[0]) // bpp
    raw, above = b"", [0] * len(rows[0])
    for row, kind in zip(rows, filters):
        out = []
        for i, v in enumerate(row):
            left, corner = (row[i - bpp], above[i - bpp]) if i >= bpp else (0, 0)
            guess = (0, left, above[i], (left + above[i]) // 2, altitude._paeth(left, above[i], corner))[kind]
            out.append((v - guess) & 255)
        raw, above = raw + bytes([kind, *out]), row
    head = struct.pack(">IIBBBBB", width, len(rows), 8, 2 if bpp == 3 else 6, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", head) + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b"")


@pytest.mark.parametrize("bpp", [3, 4])
def test_png_filters(bpp):
    """The five row filters of the format give back the pixels, with or without transparency."""
    rows = [[(7 * x * y + 31 * x + 13 * y) % 256 for x in range(6 * bpp)] for y in range(5)]
    width, height, size, pixels = altitude.decode_png(_png(rows, [0, 1, 2, 3, 4], bpp))
    assert (width, height, size) == (6, 5, bpp) and pixels == bytes(v for row in rows for v in row)


def test_other_image_is_refused():
    """A file that is not a PNG is refused, not read as altitudes."""
    with pytest.raises(ValueError):
        altitude.decode_png(b"\xff\xd8\xff\xe0 a photo")


@pytest.fixture
def tiles(monkeypatch):
    """Elevation tiles at 1000 m, plus 1 m per pixel to the east; `missing`: none is available."""
    state = {"asked": [], "missing": False}

    def tile(layer, zoom, x, y):
        state["asked"].append((zoom, x, y))
        if state["missing"]:
            return None
        heights = [32768 + 1000 + px for px in range(256)]
        row = [v for h in heights for v in (h >> 8, h & 255, 0)]
        return _png([row] * 256, [1] * 256), "image/png", True

    monkeypatch.setattr(altitude, "get_layer_tile", tile)
    altitude._heights.cache_clear()
    yield state
    altitude._heights.cache_clear()


def test_altitude_between_pixels(tiles):
    """The altitude follows the position inside the tile, and a tile is read once."""
    west, east = -180 + 360 * 100 / 2**13, -180 + 360 * 101 / 2**13  # longitudes of the edges of the tile 100
    quarter, half = west + (east - west) / 4, (west + east) / 2
    assert altitude.altitudes([(45.0, quarter), (45.0, half)]) == [pytest.approx(1063.5, abs=0.1), pytest.approx(1127.5, abs=0.1)]
    assert len(tiles["asked"]) == 1


def test_far_places_use_wide_tiles(tiles):
    """Places spread over tens of km are read at a lower zoom: a few tiles instead of dozens."""
    altitude.altitudes([(45.0, 6.0), (45.0, 6.5)], spread_m=40_000)
    assert {zoom for zoom, _, _ in tiles["asked"]} == {altitude.FAR_ZOOM}


def test_offline_waits_once(tiles):
    """Without a tile the altitude is unknown, and the next tiles are not waited for."""
    tiles["missing"] = True
    assert altitude.altitudes([(45.0, 6.0 + i / 10) for i in range(8)]) == [None] * 8
    assert len(tiles["asked"]) == 1
