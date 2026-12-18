"""Trail long efforts in time (2.0.0, V2-3.3): the long run of a trail plan is set in hours on a Koop ladder (steps of
at most +20 %, one long effort every other build week), capped by its category; back-to-back weekends in the last big
weeks of the specific block, as many as the category advises; the km shown are those of the terrain."""

from datetime import date, timedelta

import pytest

from app.plan.generator import build_plan
from app.plan.trail_goals import TRAIL_GOALS, easy_kmh
from app.plan.trail_long import render, terrain_factor

TODAY = date(2026, 12, 14)


def trail_plan(goal, km, gain, weeks, runs=6, start_km=90):
    race = {"id": 1, "name": "Trail", "event_date": (TODAY + timedelta(weeks=weeks, days=6)).isoformat(),
            "distance_km": km, "elevation_gain_m": gain, "target": None, "days_left": weeks * 7 + 6, "kind": "trail"}
    return build_plan(today=TODAY, race=race, goal=goal, level="advanced", runs_per_week=runs, start_km=start_km,
                      vdot=50, longest_recent_run_km=28, prior_km=start_km + 10)


def long_runs(p):
    return [[s for d in w["days"] for s in d["sessions"] if s["kind"] == "L" and not s.get("b2b")] for w in p["weeks"]]


def test_l_plan_reaches_6_to_8_hours_by_steps_of_at_most_20_percent():
    """70 km / 4,700 m, 6 runs from 90 km a week: the longest effort reaches 6-8 h; each long effort is at most 20 %
    above the previous longest one."""
    p = trail_plan("trail-l", 70, 4700, 22)
    hours = [ls[0]["trail_hours"] for ls in long_runs(p) if ls]
    assert 6 <= max(hours) <= 8
    best = hours[0]
    for h in hours[1:]:
        assert h <= best * 1.2 + 0.05, hours
        best = max(best, h)


@pytest.mark.parametrize("goal, km, gain, weeks", [("trail-xs", 30, 800, 12), ("trail-s", 45, 1500, 14),
                                                   ("trail-m", 50, 2500, 18), ("trail-l", 70, 4700, 22)])
def test_back_to_back_weekends_by_category(goal, km, gain, weeks):
    """XS and S: none; M and L: within the category range (2-3, 3-4), all in the specific block, next to the long
    run, at about 60 % of its planned time (the first day may be shortened by the week's volume, the second never
    longer than it)."""
    p = trail_plan(goal, km, gain, weeks)
    weeks_b2b = [w for w in p["weeks"] if any(s.get("b2b") for d in w["days"] for s in d["sessions"])]
    lo, hi = TRAIL_GOALS[goal].back_to_back
    assert (len(weeks_b2b) == 0) if lo == 0 else (lo <= len(weeks_b2b) <= hi)
    for w in weeks_b2b:
        assert w["phase"] == "specific"
        second = next(s for d in w["days"] for s in d["sessions"] if s.get("b2b"))
        first = next(s for d in w["days"] for s in d["sessions"] if s["kind"] == "L" and not s.get("b2b"))
        assert 0.4 * first["trail_hours"] <= second["trail_hours"] <= first["trail_hours"]


def test_trail_long_run_shows_terrain_km_and_counts_its_hours():
    """A 6 h long run for a race climbing 67 m/km: 6 h of time, km slowed by 1.67 (km-effort rule), the week volume
    counted at the easy speed."""
    assert terrain_factor(70, 4700) == pytest.approx(1.671, abs=0.001)
    w = render(6, 50, terrain_factor(70, 4700))
    assert w["total_s"] == pytest.approx(6 * 3600, abs=60)
    assert w["volume_km"] == pytest.approx(6 * easy_kmh(50), abs=0.1)
    assert w["total_km"] == pytest.approx(w["volume_km"] / 1.671, abs=0.2)


def test_trail_long_step_shows_the_terrain_distance():
    """The step of a trail long run carries the km of the terrain (as the total), not the flat km of the easy speed,
    and the pace that goes with them."""
    from app.plan.sessions import flow
    w = render(4.58, 50, 1.5)
    step = flow(w)[0]
    assert step["km"] == w["total_km"] and step["km"] < w["volume_km"]
    assert abs(step["time_s"] / step["km"] / ((step["pace"][0] + step["pace"][1]) / 2) - 1) < 0.08


def test_back_to_back_weeks_do_not_report_easy_runs_left_out():
    """In a back-to-back weekend week the long efforts take the volume by design: no easy-run-left-out count."""
    p = trail_plan("trail-l", 70, 4700, 22, runs=5, start_km=70)
    weeks_b2b = [w for w in p["weeks"] if any(s.get("b2b") for d in w["days"] for s in d["sessions"])]
    assert weeks_b2b
    assert not any(w.get("runs_short") for w in weeks_b2b)
