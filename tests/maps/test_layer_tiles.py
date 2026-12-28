"""Named layers of the 3D map (app.maps.tiles.get_layer_tile): cache, retry, blank tiles, fallback."""

import pytest
import requests

from app.maps import tiles


class _Resp:
    def __init__(self, status=200, content=b"x" * 5000, ctype="image/png"):
        self.status_code = status
        self.content = content
        self.headers = {"content-type": ctype}


@pytest.fixture
def server(tmp_path, monkeypatch):
    """Fake tile servers: `answers` maps a URL fragment to the list of successive answers."""
    monkeypatch.setattr(tiles, "TILE_CACHE_DIR", tmp_path)
    calls, answers = [], {}

    def get(url, timeout):
        calls.append(url)
        for key, seq in answers.items():
            if key in url:
                a = seq.pop(0) if len(seq) > 1 else seq[0]
                if isinstance(a, Exception):
                    raise a
                return a
        raise requests.ConnectionError("no route")

    monkeypatch.setattr(tiles._session, "get", get)
    return calls, answers


def test_downloaded_once_then_from_disk(server):
    """A tile is downloaded once, then read from the disk cache."""
    calls, answers = server
    answers["terrarium"] = [_Resp()]
    assert tiles.get_layer_tile("dem", 10, 1, 2) == (b"x" * 5000, "image/png", True)
    assert tiles.get_layer_tile("dem", 10, 1, 2)[2] is True
    assert len(calls) == 1


def test_dropped_connection_is_tried_again(server):
    """A dropped connection is tried a second time."""
    calls, answers = server
    answers["opentopomap"] = [requests.ConnectionError("reset"), _Resp()]
    assert tiles.get_layer_tile("topo", 8, 3, 4) is not None
    assert len(calls) == 2


def test_out_of_coverage_uses_the_fallback_without_caching_it_as_ign(server, tmp_path):
    """IGN without tile (404): the OSM tile instead, one request only, not cached as IGN; absence remembered."""
    calls, answers = server
    answers["geopf"] = [_Resp(404, b"<xml/>", "text/xml")]
    answers["openstreetmap"] = [_Resp(content=b"osm" * 2000)]
    data, media, own = tiles.get_layer_tile("ign-plan", 12, 5, 6)
    assert (data, own) == (b"osm" * 2000, False)
    assert sum("geopf" in u for u in calls) == 1  # a 404 is not tried twice
    assert not (tmp_path / "layer-ign-plan" / "12" / "5" / "6").exists()
    # the absence is remembered: next view goes straight to the cached fallback, no request
    calls.clear()
    assert tiles.get_layer_tile("ign-plan", 12, 5, 6)[2] is False
    assert calls == []


def test_blank_aerial_tile_counts_as_missing(server, tmp_path):
    """A plain white IGN aerial tile counts as missing, downloaded or already cached."""
    _, answers = server
    answers["geopf"] = [_Resp(content=b"w" * 1651, ctype="image/jpeg")]
    answers["opentopomap"] = [_Resp(content=b"t" * 9000)]
    assert tiles.get_layer_tile("ign-ortho", 13, 7, 8)[2] is False
    # a blank tile cached by an earlier version is ignored too
    path = tmp_path / "layer-ign-ortho" / "13" / "7" / "9"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"w" * 1651)
    assert tiles.get_layer_tile("ign-ortho", 13, 7, 9)[2] is False


@pytest.mark.parametrize("layer, z, x, y", [("nope", 1, 0, 0), ("dem", 16, 0, 0), ("topo", 3, 8, 0), ("osm", -1, 0, 0)])
def test_unknown_layer_or_out_of_bounds(server, layer, z, x, y):
    """Unknown layer, zoom past the layer maximum or tile outside the grid: no request."""
    calls, _ = server
    assert tiles.get_layer_tile(layer, z, x, y) is None
    assert calls == []


def test_no_server_answers(server):
    """No server answers: no tile."""
    assert tiles.get_layer_tile("pistes", 10, 1, 1) is None


def test_cache_is_measured_and_cleared(server):
    """Size of the tiles kept, then none after clearing; the next view downloads the tile again. A disk that refuses the file
    still gives the tile to the map."""
    calls, answers = server
    answers["terrarium"] = [_Resp()]
    assert tiles.cache_bytes() == 0
    tiles.get_layer_tile("dem", 5, 16, 11)
    assert tiles.cache_bytes() == 5000 and len(calls) == 1
    tiles.clear_cache()
    assert tiles.cache_bytes() == 0 and tiles.get_layer_tile("dem", 5, 16, 11)[2] and len(calls) == 2
    tiles.clear_cache()
    tiles.TILE_CACHE_DIR.write_bytes(b"")  # a file in place of the folder: nothing can be written
    assert tiles.get_layer_tile("dem", 5, 16, 11)[0] == b"x" * 5000
