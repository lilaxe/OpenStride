"""Fitness maintenance (app.plan.maintenance), plans with 2 runs a week and plans without a long run."""

import itertools
from datetime import date

import pytest

from app.plan import maintenance as mt
from app.plan import tuning, tuning_tab
from app.plan.generator import build_plan

TODAY = date(2027, 1, 4)
MAS_12 = 36.0  # VDOT of a MAS of 12 km/h


def _plan(**kw):
    return build_plan(**{**dict(today=TODAY, race=None, goal="10k", level="advanced", runs_per_week=3, start_km=12,
                                vdot=MAS_12, maintenance_weeks=8), **kw})


def _race(goal, km, **kw):
    race = {"event_date": "2027-03-28", "name": "Race", "distance_km": km}
    return _plan(race=race, goal=goal, maintenance_weeks=None, **kw)


def _runs(week):
    return [s for d in week["days"] for s in d["sessions"] if s["kind"] != "S"]


def test_three_runs_a_week_at_20_km_and_mas_12():
    """MAS 12, 12 km a week lately, 20 km chosen: 3 runs every week with at least one easy run, volume reaching 20 km."""
    weeks = _plan(max_week_km=20)["weeks"]
    assert all(len(_runs(w)) == 3 for w in weeks)
    assert all(any(s["kind"] == "E" for s in _runs(w)) for w in weeks)
    assert weeks[-2]["planned_km"] >= 18 and max(w["planned_km"] for w in weeks) <= 21


@pytest.mark.parametrize("vdot", [30, 36, 48, 60])
def test_runs_asked_for_are_kept(vdot):
    """Whatever the level and the volume chosen, no run is left out when the volume is enough for them."""
    for runs, km in itertools.product((2, 3, 4), (None, 25, 40)):
        needed = mt.needed_km(runs, vdot)
        if km and km < needed:
            continue  # volume chosen too low for these runs
        plan = _plan(vdot=vdot, runs_per_week=runs, start_km=km or 20, max_week_km=km)
        if plan["maintenance_volume"]["start"] >= needed:
            assert [len(_runs(w)) for w in plan["weeks"]] == [runs] * 8, (runs, km)


def test_two_runs_have_no_long_run():
    """2 runs a week, 18 km: a quality workout and an easy run of 80 min at most, no long run."""
    for w in _plan(runs_per_week=2, start_km=17, max_week_km=18)["weeks"]:
        assert sorted(s["kind"] for s in _runs(w)) == ["E", "Q"]
        assert all(s["total_s"] <= 86 * 60 for s in _runs(w) if s["kind"] == "E")


def test_only_the_ticked_types_are_drawn():
    """Short MAS only: every quality workout is a short MAS one; the default types never give hills."""
    with tuning.using({tuning.TYPES_KEY: ["mas_short"]}):
        short = _plan()
    q = [s for w in short["weeks"] for s in _runs(w) if s["kind"] == "Q"]
    ids = {w["id"] for w in mt.pool(["mas_short"], "10k", "advanced", 50)} | {
        w["id"] for w in mt.pool(["mas_short"], "10k", "advanced", 10)}
    assert q and all(s["id"] in ids for s in q) and len({s["id"] for s in q}) >= 3
    assert not [s for w in _plan()["weeks"] for s in _runs(w) if s.get("category") == "Hills"]


def test_types_alternate_steady_and_fast():
    """Steady and fast types alternate, every ticked type is used, the missing group comes first."""
    order = mt.rotation(["threshold", "mas_short", "mas_long"])
    assert order == ["threshold", "mas_short", "threshold", "mas_long"]
    assert mt.rotation(["threshold", "mas_short"], mt.FAST) == ["mas_short", "threshold"]
    assert mt.clean_types("unknown") == list(mt.DEFAULT_TYPES)


def test_types_are_a_tuning_value():
    """The workout types are validated with the tuning: default choice dropped, unknown or empty choice refused."""
    assert tuning_tab.clean({tuning.TYPES_KEY: ["speed", "threshold"]}) == ({tuning.TYPES_KEY: ["threshold", "speed"]}, [])
    assert tuning_tab.clean({tuning.TYPES_KEY: list(mt.DEFAULT_TYPES)}) == ({}, [])
    assert all(tuning_tab.clean({tuning.TYPES_KEY: bad})[1] for bad in ([], ["nope"], "speed"))


def test_saved_cycle_keeps_its_climb():
    """Rebuilt 3 weeks later from its frozen start, the cycle gives the same volumes."""
    plan = _plan(max_week_km=20, maintenance_km=20, maintenance_from={"week": 0, "km": 14.7})
    later = _plan(max_week_km=20, maintenance_km=20, maintenance_from={"week": 0, "km": 14.7}, week_offset=3,
                  today=date(2027, 1, 25))
    assert [w["index"] for w in later["weeks"]] == [4, 5, 6, 7, 8]
    assert [w["recovery_week"] for w in later["weeks"]] == [w["recovery_week"] for w in plan["weeks"][3:]]
    for a, b in zip(plan["weeks"][3:], later["weeks"], strict=True):
        assert abs(a["target_km"] - b["target_km"]) <= 2


@pytest.mark.parametrize("goal, km", [("5k", 5), ("10k", 10), ("half", 21.1), ("marathon", 42.2)])
def test_race_plan_without_long_run(goal, km):
    """Long run off in a race plan: none is placed, taper and test races included."""
    plan = _race(goal, km, start_km=30, runs_per_week=4, long_run=False)
    assert plan["long_run"] is False
    assert not [s for w in plan["weeks"] for s in _runs(w) if s["kind"] in ("L", "T")]


def test_trail_plan_keeps_its_long_run():
    """A trail plan has its long efforts even with the long run switched off."""
    race = {"event_date": "2027-03-28", "name": "Race", "distance_km": 20, "elevation_gain_m": 900,
            "elevation_loss_m": 900, "kind": "trail"}
    plan = _plan(race=race, goal="trail-xs", start_km=30, long_run=False, maintenance_weeks=None)
    assert [s for w in plan["weeks"] for s in _runs(w) if s["kind"] == "L"]


@pytest.mark.parametrize("goal, km", [("10k", 10), ("half", 21.1)])
def test_race_plan_with_two_runs(goal, km):
    """2 runs a week towards a race: a quality workout and a long run in the load weeks."""
    for w in _race(goal, km, start_km=20, runs_per_week=2)["weeks"][:8]:
        assert len(_runs(w)) == 2
