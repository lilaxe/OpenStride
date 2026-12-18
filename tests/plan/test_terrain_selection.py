"""Means-aware selection (2.0.0, V2-4.2): a workout is drawn on a day only if the day's means allow it (terrain
profile); the default profile (nature trails every day) changes nothing."""

import json
from datetime import date, timedelta

import pytest

from app.plan import overrides
from app.plan import terrain as pt
from app.plan.generator import build_plan
from app.terrain.profile import clean, default_profile

TODAY = date(2026, 12, 14)  # a Monday
WEEKDAYS = ("flat", "stairs", "treadmill")
PARIS = clean({"days": {**{str(d): list(WEEKDAYS) for d in range(5)}, "5": ["nature"], "6": ["nature"]},
               "stairs_height_m": 36, "treadmill": {"incline_max_pct": 15}, "road_hills": False})[0]
FLAT_WEEK = clean({"days": {**{str(d): ["flat"] for d in range(5)}, "5": ["nature"], "6": ["nature"]}})[0]


def _plan(goal="trail-l", terrain=None, **extra):
    race = ({"event_date": str(TODAY + timedelta(weeks=24)), "distance_km": 70, "elevation_gain_m": 4000, "elevation_loss_m": 4000,
             "name": "Trail", "kind": "trail"} if goal.startswith("trail") else
            {"event_date": str(TODAY + timedelta(weeks=16)), "distance_km": 10, "name": "10K"})
    return build_plan(today=TODAY, race=race, goal=goal, level="intermediate", runs_per_week=5, start_km=50, vdot=48,
                      strength=False, longest_recent_run_km=25, terrain_profile=terrain, **extra)


def _drawn(plan):
    """(date, session) of every quality workout and of each of its alternatives."""
    for w in plan["weeks"]:
        for d in w["days"]:
            for s in d["sessions"]:
                if s.get("kind") == "Q":
                    yield d["date"], s
                    for a in s.get("alternatives") or []:
                        if a.get("kind") == "Q":
                            yield d["date"], a


def test_requirements_of_the_workouts():
    """Hills and uphill work need a slope, stair reps stairs or a stair machine, downhill reps a real descent,
    downhill stairs stairs; flat workouts need nothing."""
    assert pt.requires({"id": "uphill-short:10x45", "domain": "trail_uphill"}) == pt.SLOPE
    assert pt.requires({"id": "stair-reps:8x60", "domain": "trail_stairs"}) == pt.STAIRS_UP
    assert pt.requires({"id": "downhill-reps:6x90", "domain": "trail_descent"}) == pt.DESCENT
    assert pt.requires({"id": "downhill-stairs:4x300", "domain": "trail_descent"}) == pt.STAIRS_DOWN
    assert pt.requires({"id": "hill-sprints", "blocks": [{"intensity": "easy"}, {"intensity": "hill"}]}) == pt.SLOPE
    assert pt.requires({"id": "sub-time:5x360", "domain": "subthreshold"}) == ()
    assert pt.requires({"id": "stair-reps:9x60"}) == pt.STAIRS_UP  # an alternative: id only
    assert pt.requires({"id": "hills-short"}) == pt.SLOPE
    assert pt.allows({"id": "stair-reps:8x60", "domain": "trail_stairs"}, frozenset({"stair_machine"}))
    assert not pt.allows({"id": "downhill-reps:6x90", "domain": "trail_descent"}, frozenset({"treadmill"}))


@pytest.mark.parametrize("goal", ["trail-l", "10k"])
def test_default_profile_changes_nothing(goal):
    """Nature trails every day (the default) gives the plan built without any profile, without a terrain entry."""
    a, b = _plan(goal), _plan(goal, default_profile())
    assert json.dumps(a, sort_keys=True, default=str) == json.dumps(b, sort_keys=True, default=str)
    assert "terrain" not in b["meta"]


@pytest.mark.parametrize("profile", [PARIS, FLAT_WEEK], ids=["paris", "flat-weekdays"])
def test_no_workout_needs_means_its_day_lacks(profile):
    """Paris (weekdays: flat, stairs, treadmill) and flat weekdays: every quality workout and alternative can be run
    with its day's means; the profile is kept in the plan."""
    plan = _plan(terrain=profile)
    bad = [(day, s["id"]) for day, s in _drawn(plan) if not pt.allows(s, pt.day_means(profile, day))]
    assert not bad, bad[:5]
    assert plan["meta"]["terrain"] == profile


def test_paris_weekdays_keep_trail_work_on_stairs_and_treadmill():
    """Weekdays with stairs and a treadmill still carry trail work (stairs, uphill on the treadmill); flat weekdays
    carry none and keep their quality workouts (threshold instead)."""
    weekday = [s for day, s in _drawn(_plan(terrain=PARIS)) if date.fromisoformat(day).weekday() < 5]
    assert any(s.get("category") == "Hills" for s in weekday)
    flat = [s for day, s in _drawn(_plan(terrain=FLAT_WEEK)) if date.fromisoformat(day).weekday() < 5]
    assert flat and not any(pt.requires(s) for s in flat)


def test_workout_added_by_hand_follows_the_day_means():
    """A quality workout added on a flat weekday (no settings) is drawn among the workouts that day allows."""
    ctx = {"vdot": 48, "goal": "trail-l", "level": "intermediate", "road": None, "race_intensity": None,
           "race_key": None, "terrain": FLAT_WEEK}
    week = {"phase": "specific", "target_km": 60, "quality_vdot": 48}
    s = overrides.build_session("Q", {"kind": "Q"}, week, [], ctx, "2026-12-15")
    assert not pt.requires(s)
