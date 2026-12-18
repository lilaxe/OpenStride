""""Hill sessions on road hills" off (2.0.0, V2-4.6): no road hill session in any plan type (road goals, maintenance,
trail); hill work then only goes to a treadmill in a road plan, and to trails, stairs or a treadmill in a trail plan.
The owner's preference (no hill workouts) holds with this single switch."""

from datetime import date, timedelta

import pytest

from app.plan import terrain as pt
from app.plan.generator import build_plan
from app.terrain.profile import clean

TODAY = date(2026, 12, 14)
NO_ROAD_HILLS = clean({"road_hills": False})[0]  # default days (trails every day), road hills refused
TREADMILL_TUESDAY = clean({"road_hills": False, "days": {"1": ["flat", "treadmill"]},
                           "treadmill": {"incline_max_pct": 12}})[0]
DIST = {"5k": 5, "10k": 10, "half": 21.1, "marathon": 42.2}
HILL = (pt.SLOPE, pt.TRAILS_OR_HILLS, pt.DESCENT)


def _plan(goal, profile, maintenance=False):
    race = None if maintenance else {"event_date": str(TODAY + timedelta(weeks=16)), "name": "x",
                                     "distance_km": DIST.get(goal, 70),
                                     **({"elevation_gain_m": 3000, "elevation_loss_m": 3000} if goal.startswith("trail") else {})}
    kwargs = {"maintenance_weeks": 8} if maintenance else {}
    return build_plan(today=TODAY, race=race, goal=goal, level="advanced", runs_per_week=5, start_km=50, vdot=52,
                      strength=False, longest_recent_run_km=20, terrain_profile=profile, **kwargs)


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
    """Road goals and maintenance with road hills refused: no hill, uphill or hilly workout, alternatives included."""
    plan = _plan(goal, NO_ROAD_HILLS, maintenance)
    hills = [(day, s["id"]) for day, s in _drawn(plan) if pt.requires(s) in HILL]
    assert not hills, hills[:5]


def test_road_plan_hills_only_on_the_treadmill():
    """With a treadmill on Tuesday, a road plan may place hill work on Tuesdays only."""
    plan = _plan("10k", TREADMILL_TUESDAY)
    hills = [day for day, s in _drawn(plan) if pt.requires(s) in HILL]
    assert all(date.fromisoformat(d).weekday() == 1 for d in hills)


def test_trail_plan_keeps_trail_climbs_but_never_road_hills():
    """A trail plan with road hills refused keeps its climbs on trails and never names a road hill as its means."""
    plan = _plan("trail-m", NO_ROAD_HILLS)
    means = {s.get("means") for _, s in _drawn(plan)}
    assert "road_hills" not in means and "nature" in means


def test_day_means_drop_road_hills():
    """Road hills are no means when refused; a road plan does not run hill work on trails either."""
    profile = clean({"road_hills": False, "days": {"0": ["road_hills", "nature", "flat"]}})[0]
    assert pt.day_means(profile, TODAY) == frozenset({"nature", "flat"})
    assert pt.day_means(profile, TODAY, road=True) == frozenset({"flat"})
