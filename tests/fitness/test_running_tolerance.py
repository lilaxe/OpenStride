"""Running tolerance (app.fitness.running_tolerance): impact load of a run and weekly tolerance."""

import json
from types import SimpleNamespace

import pytest

from app.fitness import running_tolerance as rt


def _run(km, minutes, gain=0.0, loss=None):
    raw = json.dumps({"elevationLoss": loss}) if loss is not None else "{}"
    return SimpleNamespace(distance_m=km * 1000, moving_time_s=minutes * 60, total_elevation_gain=gain, raw_json=raw, elevation_choice=None)


def test_easy_flat_km_counts_one():
    """A flat run at the easy speed weighs its distance."""
    assert rt.impact_load(_run(10, 60), easy_kmh=10) == pytest.approx(10)


def test_faster_weighs_more_slower_less():
    """Faster than easy: more impact per km; slower (trail, walking): less."""
    easy = rt.impact_load(_run(10, 60), 10)
    assert rt.impact_load(_run(10, 40), 10) > easy > rt.impact_load(_run(10, 120), 10)


def test_descent_adds_impact():
    """The recorded descent adds DESCENT_KM_PER_100M per 100 m; without it, the elevation gain stands for it."""
    flat = rt.impact_load(_run(10, 60), 10)
    assert rt.impact_load(_run(10, 60, loss=500), 10) == pytest.approx(flat + 5 * rt.DESCENT_KM_PER_100M)
    assert rt.impact_load(_run(10, 60, gain=500), 10) == pytest.approx(flat + 5 * rt.DESCENT_KM_PER_100M)


def test_no_distance_no_load():
    """A run without distance (indoor, no GPS) carries no impact load."""
    assert rt.impact_load(_run(0, 30), 10) == 0


def test_steady_training_settles_at_the_chronic_factor():
    """Same load every week: the tolerance settles at CHRONIC_FACTOR × that load."""
    assert rt.tolerance_series([50.0] * 200)[-1] == pytest.approx(rt.CHRONIC_FACTOR * 50, rel=0.01)


def test_rise_and_fall_are_capped():
    """A sudden big week or a full stop moves the tolerance by at most +MAX_RISE / −MAX_FALL a week."""
    series = rt.tolerance_series([40.0] * 100 + [200.0] + [0.0] * 3)
    base = series[99]
    assert series[100] <= base * (1 + rt.MAX_RISE) + 1e-9
    for prev, cur in zip(series[100:], series[101:]):
        assert cur >= prev * (1 - rt.MAX_FALL) - 1e-9


def test_break_fades_slowly():
    """After a stop, the tolerance keeps a memory of the training for weeks."""
    series = rt.tolerance_series([60.0] * 100 + [0.0] * 8)
    assert series[-1] > 0.5 * series[99]
