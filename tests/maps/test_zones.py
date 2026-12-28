"""Zones of the saved maps (app.maps.zones): what the tile cache holds, by place and by map."""

import pytest

from app.maps import tiles, zones


@pytest.fixture
def cache(tmp_path, monkeypatch):
    """Cache with Paris on two maps, Chamonix on one, and a view of Europe."""
    monkeypatch.setattr(tiles, "TILE_CACHE_DIR", tmp_path)
    for path, size in (("osm/12/2074/1409.png", 100), ("layer-osm/12/2074/1409", 50), ("layer-ign-plan/13/4149/2818", 30), ("layer-ign-plan/13/4149/2819.none", 0),
                       ("layer-ign-plan/12/2126/1458", 20), ("osm/5/16/11.png", 7)):
        file = tmp_path / path
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_bytes(b"x" * size)
    return tmp_path


def test_zone_is_named_after_its_south_west_corner():
    """Same names as the files of BRouter, on both sides of the equator and of Greenwich."""
    assert [zones.zone_of(*p) for p in ((48.86, 2.35), (47.2, -1.55), (-21.1, 55.5), (45.0, 5.0))] == ["E0_N45", "W5_N45", "E55_S25", "E5_N45"]


def test_kept_images_by_zone_and_by_map(cache):
    """The two folders of the standard map make one; far views belong to no zone; the empty mark of a missing tile counts for nothing."""
    kept = zones.kept()
    assert kept["zones"] == {"E0_N45": {"osm": 150, "ign-plan": 30}, "E5_N45": {"ign-plan": 20}} and kept["world"] == 7
    assert len(kept["cells"]["osm"]) == 1 and len(kept["cells"]["ign-plan"]) == 2
    west, south, east, north = kept["cells"]["osm"][0]
    assert west < 2.35 < east and south < 48.86 < north


def test_deleting_one_map_of_one_zone_leaves_the_others(cache):
    """The IGN plan of Paris goes; its standard map and the IGN plan of Chamonix stay."""
    zones.delete("E0_N45", "ign-plan")
    assert zones.kept()["zones"] == {"E0_N45": {"osm": 150}, "E5_N45": {"ign-plan": 20}}
    zones.delete("E0_N45", "osm")
    assert zones.kept()["zones"] == {"E5_N45": {"ign-plan": 20}}


def test_no_cache_yet(tmp_path, monkeypatch):
    """Nothing kept: empty lists, no error."""
    monkeypatch.setattr(tiles, "TILE_CACHE_DIR", tmp_path / "none")
    assert zones.kept() == {"zones": {}, "world": 0, "cells": {}}


def test_file_that_is_not_a_tile_hides_no_tile(cache):
    """Files left by the system in a folder of tiles are neither counted nor deleted."""
    stray = cache / "osm/12/2074/.DS_Store"
    stray.write_bytes(b"x" * 9)
    assert zones.kept()["zones"]["E0_N45"]["osm"] == 150
    zones.delete("E0_N45", "osm")
    assert stray.exists() and "osm" not in zones.kept()["zones"]["E0_N45"]
