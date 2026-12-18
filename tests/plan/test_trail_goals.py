"""Trail goal (2.0.0, V2-3.1): a trail race is planned by its ITRA category (km-effort), within 170 km / 10,000 m D+;
the trail profile builds a whole plan (its own taper, no road test race, no race-pace work, easy long runs) while
the M3 tickets bring hours, long efforts in time and the trail structures."""

from datetime import date, timedelta

import pytest

from app.plan.estimate import success_estimate
from app.plan.generator import build_plan
from app.plan.goal_profile import goal_profile, table_goal
from app.plan.service import race_goal
from app.plan.trail_goals import TRAIL_GOALS, category_of, limit_problem

TODAY = date(2026, 12, 14)


def race(km, gain, weeks, name="Mountain trail", kind="trail"):
    return {"id": 1, "name": name, "event_date": (TODAY + timedelta(weeks=weeks, days=6)).isoformat(),
            "distance_km": km, "elevation_gain_m": gain, "target": None, "days_left": weeks * 7 + 6, "kind": kind}


def plan(goal, km, gain, weeks):
    return build_plan(today=TODAY, race=race(km, gain, weeks), goal=goal, level="advanced", runs_per_week=5,
                      start_km=50, vdot=50, longest_recent_run_km=24)


def test_category_from_km_effort():
    """70 km / 4,700 m is 117 km-effort: category L; the table covers XXS to XXL with a key per category."""
    assert category_of(70, 4700) == "L" and race_goal(race(70, 4700, 20)) == "trail-l"
    assert category_of(20, 300) == "XXS" and category_of(170, 10000) == "XXL"
    assert set(TRAIL_GOALS) == {f"trail-{c}" for c in ("xxs", "xs", "s", "m", "l", "xl", "xxl")}


def test_goal_of_a_race_by_kind():
    """Road by distance, a road race beyond 45 km as an ultra (category of its km-effort), triathlon without a plan;
    without a kind, a race climbing 15 m/km or named "trail" is a trail."""
    assert race_goal(race(42.195, 0, 20, "City marathon", "road")) == "marathon"
    assert race_goal(race(100, 0, 20, "100 km road", "road")) == "trail-m"
    assert race_goal(race(51.5, 0, 20, "Olympic triathlon", "other")) is None
    assert race_goal(race(25, 1000, 12, "Hill race", None)) == "trail-xs"


def test_limit_message_beyond_170_km_or_10000_m():
    """180 km or 10,500 m D+ is refused with the limit message; 170 km / 10,000 m is planned."""
    assert "170 km" in limit_problem(180, 9000)
    assert limit_problem(160, 10500)
    assert limit_problem(170, 10000) is None


def test_l_trail_builds_a_plan_with_its_own_taper():
    """A 70 km / 4,700 m race 23 weeks out builds a trail-l plan: 3 taper weeks (17 days), no road test race, no
    race-pace workout, long runs easy, volume rising from base to the specific block."""
    p = plan("trail-l", 70, 4700, 22)
    assert p["goal"] == "trail-l" and len(p["weeks"]) == 23
    assert [w["phase"] for w in p["weeks"]][-3:] == ["taper"] * 3
    sessions = [s for w in p["weeks"] for d in w["days"] for s in d["sessions"]]
    assert not [s for s in sessions if s["kind"] == "T"]
    assert not [s for s in sessions if s.get("category") == "Race pace"]
    assert all(s.get("long_spec", {}).get("variant", "easy") in ("easy", "test") for s in sessions if s["kind"] == "L")
    km = [w["planned_km"] for w in p["weeks"]]
    assert max(km[12:20]) > max(km[:6])


@pytest.mark.parametrize("goal, km, gain, weeks", [("trail-xs", 30, 800, 12), ("trail-m", 50, 2500, 18),
                                                   ("trail-xxl", 170, 10000, 28)])
def test_every_category_builds(goal, km, gain, weeks):
    """Short, middle and longest categories build to the race week; XXS-XS read the half-marathon tables, longer
    ones the marathon's (declared reference)."""
    p = plan(goal, km, gain, weeks)
    assert p["weeks"][-1]["phase"] == "taper" and p["goal"] == goal
    assert table_goal(goal) == ("half" if goal == "trail-xs" else "marathon")
    assert goal_profile(goal).tests == ()


def test_no_road_estimate_for_a_trail_goal():
    """The road success estimate is not given for a trail goal (its time depends on D+ and terrain)."""
    out = success_estimate(goal="trail-l", distance_km=70, target_s=12 * 3600, current_vdot=50, weeks=20,
                           weekly_km=50, planned_km=[60] * 20)
    assert out["available"] is False and "trail" in out["reason"]
