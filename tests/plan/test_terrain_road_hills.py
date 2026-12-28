"""Days without a place to climb: no hill workout and no D+ there, in any plan type; the long run goes where the climbs are."""

from datetime import date, timedelta

import pytest

from app.plan import terrain as pt
from app.plan.generator import build_plan
from app.terrain.profile import clean

TODAY = date(2026, 12, 14)
FLAT = clean({"days": {str(d): [] for d in range(7)}})[0]
TREADMILL_TUESDAY = clean({"days": {str(d): ["treadmill"] if d == 1 else [] for d in range(7)}, "treadmill": {"incline_max_pct": 12}})[0]
DIST = {"5k": 5, "10k": 10, "half": 21.1, "marathon": 42.2}
HILL = (pt.SLOPE, pt.TRAILS_OR_HILLS, pt.DESCENT)


def _plan(goal, profile, maintenance=False, strength=False):
    race = None if maintenance else {"event_date": str(TODAY + timedelta(weeks=16)), "name": "x",
                                     "distance_km": DIST.get(goal, 70),
                                     **({"elevation_gain_m": 3000, "elevation_loss_m": 3000} if goal.startswith("trail") else {})}
    kwargs = {"maintenance_weeks": 8} if maintenance else {}
    return build_plan(today=TODAY, race=race, goal=goal, level="advanced", runs_per_week=5, start_km=50, vdot=52,
                      strength=strength, longest_recent_run_km=20, terrain_profile=profile, **kwargs)


def _drawn(plan):
    for w in plan["weeks"]:
        for d in w["days"]:
            for s in d["sessions"]:
                if s.get("kind") == "Q":
                    yield d["date"], s
                    yield from ((d["date"], a) for a in s.get("alternatives") or [] if a.get("kind") == "Q")


@pytest.mark.parametrize("goal,maintenance", [("5k", False), ("10k", False), ("half", False), ("marathon", False),
                                              ("10k", True)], ids=["5k", "10k", "half", "marathon", "maintenance"])
def test_no_hill_session_in_road_plans(goal, maintenance):
    """Road goals and maintenance on flat ground: no hill, uphill or hilly workout, alternatives included."""
    plan = _plan(goal, FLAT, maintenance)
    hills = [(day, s["id"]) for day, s in _drawn(plan) if pt.requires(s) in HILL]
    assert not hills, hills[:5]


def test_road_plan_hills_only_on_the_treadmill():
    """With a treadmill on Tuesday, a road plan may place hill work on Tuesdays only."""
    plan = _plan("10k", TREADMILL_TUESDAY)
    hills = [day for day, s in _drawn(plan) if pt.requires(s) in HILL]
    assert all(date.fromisoformat(d).weekday() == 1 for d in hills)


def _gains(plan, profile):
    """{(kind, weekday): most D+ placed}, taper left out (its long runs are dated from the race)."""
    out = {}
    for w in (w for w in plan["weeks"] if w["phase"] != "taper"):
        for d in w["days"]:
            day = date.fromisoformat(d["date"]).weekday()
            for s in d["sessions"]:
                if s["kind"] != "R":
                    out[s["kind"], day] = max(out.get((s["kind"], day), 0), pt.session_gain(s, day, profile))
    return out


def test_flat_ground_gives_no_d_plus_and_strength_instead():
    """A trail plan without any place to climb places no D+, long runs included, and adds climbing circuits."""
    plan = _plan("trail-m", FLAT, strength=True)
    assert not any(_gains(plan, FLAT).values())
    assert plan["urban"]["circuits"] > 0


def test_a_hill_to_repeat_only_serves_long_runs_and_workouts():
    """Hill on Wednesday and Saturday: the long run goes to Saturday within ten climbs of 40 m; easy runs and the other days
    climb nothing."""
    profile = clean({"days": {str(d): ["road_hills"] if d in (2, 5) else [] for d in range(7)}})[0]
    gains = _gains(_plan("trail-m", profile), profile)
    assert 0 < gains["L", 5] <= 400
    assert all(day in (2, 5) and kind != "E" for (kind, day), m in gains.items() if m)


def test_stairs_do_not_move_the_long_run():
    """Stairs from Monday to Friday, nothing at the weekend: the long run stays at the weekend, on the flat."""
    profile = clean({"days": {str(d): ["stairs"] if d < 5 else [] for d in range(7)}})[0]
    gains = _gains(_plan("trail-m", profile), profile)
    assert {day for kind, day in gains if kind == "L"} <= {5, 6} and gains["Q", 1] > 0


def test_day_places_and_their_climb():
    """The means of a day are its places; its longest climb is the best of the outdoor ones, unknown when one is not told."""
    profile = clean({"days": {"0": ["road_hills", "nature"], "1": ["road_hills"], "2": ["stairs"]}, "climb_m": {"nature": 200, "road_hills": 60}})[0]
    assert [pt.nearby_climb(profile, pt.day_means(profile, TODAY + timedelta(days=d))) for d in range(3)] == [200, 60, None]
    assert pt.nearby_climb({**profile, "climb_m": {"nature": None, "road_hills": 60}}, pt.day_means(profile, TODAY)) is None
    assert pt.day_means(pt.default_profile(), TODAY) is None
