"""Alternatives of a quality workout / long run and their swap (app.plan.alternatives, app.plan.overrides)."""

import copy
from datetime import date, timedelta

import pytest

from app.plan import overrides as ov
from app.plan.generator import build_plan

TODAY = date(2026, 11, 30)


@pytest.fixture(scope="module")
def plan():
    race = {"event_date": (TODAY + timedelta(weeks=18, days=5)).isoformat(), "name": "x", "distance_km": 42.195}
    return build_plan(today=TODAY, race=race, goal="marathon", level="advanced", runs_per_week=5, start_km=50,
                      vdot=50, target_vdot=None, prior_km=50, capacity_km=60, longest_recent_run_km=20,
                      max_week_km=None, quality_delta=0, test_races=False, adjust=0)


def _first(plan, kind):
    """(date, workout) of the first workout of `kind` carrying alternatives."""
    return next((d["date"], s) for w in plan["weeks"] for d in w["days"] for s in d["sessions"]
                if s["kind"] == kind and s.get("alternatives"))


def _main(plan, day):
    return next(s for w in plan["weeks"] for d in w["days"] if d["date"] == day for s in d["sessions"])


def test_quality_alternatives_fartlek_then_variants_of_a_similar_size():
    """A quality workout offers a fartlek / mixed workout first, then other structures close to the same work target."""
    race = {"event_date": (TODAY + timedelta(weeks=18, days=5)).isoformat(), "name": "x", "distance_km": 10.0}
    p = build_plan(today=TODAY, race=race, goal="10k", level="advanced", runs_per_week=5, start_km=50, vdot=50,
                   target_vdot=None, prior_km=50, capacity_km=60, longest_recent_run_km=20, max_week_km=None,
                   quality_delta=0, test_races=False, adjust=0)
    qs = [s for w in p["weeks"] for d in w["days"] for s in d["sessions"] if s["kind"] == "Q" and s.get("alternatives")]
    assert len(qs) >= 10
    for s in qs:
        alts = s["alternatives"]
        assert 1 <= len(alts) <= 3 and alts[0]["label"] == "Fartlek / mixed"
        assert all(a["id"] != s["id"] and a["swap"]["workout_id"] == a["id"] for a in alts)
        target = s["selection"]["target"]
        if s["selection"]["metric"] == "Work km" and target is not None:  # one target for the day, whatever the workout
            assert {a["selection"]["target"] for a in alts} == {target}
        assert all(abs(a["selection"]["value"] - a["selection"]["target"]) <= 1.6 for a in alts if a["label"] == "Variant")
    assert sum(len(s["alternatives"]) == 3 for s in qs) >= len(qs) / 2


def test_long_run_alternatives_same_distance_other_formats(plan):
    """A long run offers the same distance in other formats, never its own."""
    _, s = _first(plan, "L")
    alts = s["alternatives"]
    assert 2 <= len(alts) <= 3
    assert all(a["total_km"] == s["total_km"] and a["swap"]["kind"] == "L" for a in alts)
    assert s["long_spec"]["variant"] not in {a["swap"]["long_variant"] for a in alts}


def test_swap_puts_the_alternative_in_place_and_offers_the_plan_back(plan):
    """Swapping a quality workout (dosed variant included) and a long run; the planned workout becomes an alternative."""
    ctx = ov.context({"plan": plan, "race": {"event_date": (TODAY + timedelta(weeks=18, days=5)).isoformat(),
                                              "distance_km": 42.195}})
    for kind in ("Q", "L"):
        day, s = _first(plan, kind)
        chosen = s["alternatives"][-1]
        assert ov.edit_problem(day, chosen["swap"], set(), None, TODAY) in (None, "day outside the plan")
        shown = copy.deepcopy(plan)
        ov.apply(shown, {"days": {day: chosen["swap"]}}, ctx, TODAY)
        main = _main(shown, day)
        assert main["name"] == chosen["name"] and main["total_km"] == pytest.approx(chosen["total_km"], abs=0.1)
        back = main["alternatives"][0]
        assert back["original"] and back["name"] == s["name"]
        assert chosen["id"] not in {a["id"] for a in main["alternatives"]}
        if kind == "L":  # full spec: the adaptation to perceived effort rebuilds the run from it
            assert main["long_spec"]["variant"] == chosen["swap"]["long_variant"]
            assert main["long_spec"]["km"] == s["total_km"]


def test_swap_values_are_checked():
    """A dosed variant id is a valid quality workout; an unknown long run format is refused."""
    day = (TODAY + timedelta(days=3)).isoformat()
    dates = {day}
    assert ov.edit_problem(day, {"kind": "Q", "workout_id": "thr-time:4x480"}, dates, None, TODAY) is None
    assert ov.edit_problem(day, {"kind": "Q", "workout_id": "thr-time:nope"}, dates, None, TODAY)
    assert ov.edit_problem(day, {"kind": "L", "long_variant": "sprint"}, dates, None, TODAY)
    assert ov.edit_problem(day, {"kind": "L", "long_variant": "progressive_aerobic"}, dates, None, TODAY) is None


def test_every_quality_workout_and_long_run_says_why_it_was_picked(plan):
    """Each quality workout, long run and alternative carries its selection metric and rules (workout detail)."""
    sessions = [s for w in plan["weeks"] for d in w["days"] for s in d["sessions"] if s["kind"] in ("Q", "L")]
    for s in sessions + [a for s in sessions for a in s.get("alternatives", [])]:
        sel = s["selection"]
        assert sel["metric"] and sel["value"] > 0 and sel["rules"]
    qs = [s for s in sessions if s["kind"] == "Q" and s["selection"]["target"] is not None]
    assert qs and all(s["selection"]["metric"] in ("Work km", "Km at marathon pace") for s in qs)
