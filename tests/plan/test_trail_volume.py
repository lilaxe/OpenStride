"""Trail volume in hours (2.0.0, V2-3.2): the peak week of a trail plan is set in hours by its category (range read
from the runs per week), the km follow at the easy speed; every week carries its hours, the progression stays
gradual in hours, and road plans are untouched (golden plans)."""

from datetime import date, timedelta

import pytest

from app.plan.generator import build_plan
from app.plan.trail_goals import TRAIL_GOALS, easy_kmh, peak_hours, peak_km

TODAY = date(2026, 12, 14)


def trail_plan(goal, km, gain, weeks, runs, start_km):
    race = {"id": 1, "name": "Trail", "event_date": (TODAY + timedelta(weeks=weeks, days=6)).isoformat(),
            "distance_km": km, "elevation_gain_m": gain, "target": None, "days_left": weeks * 7 + 6, "kind": "trail"}
    return build_plan(today=TODAY, race=race, goal=goal, level="advanced", runs_per_week=runs, start_km=start_km,
                      vdot=50, longest_recent_run_km=28, prior_km=start_km + 10)


def test_peak_hours_in_the_category_range():
    """3 runs a week: low end of the category hours, 6 and more: high end; km = hours at the easy speed."""
    assert peak_hours("trail-l", 3) == 9 and peak_hours("trail-l", 6) == 12 and peak_hours("trail-l", 7) == 12
    assert peak_km("trail-m", 6, 50) == pytest.approx(10 * easy_kmh(50))


@pytest.mark.parametrize("goal, km, gain, weeks, runs, start", [
    ("trail-l", 70, 4700, 22, 6, 90), ("trail-m", 50, 2500, 18, 5, 70), ("trail-xs", 30, 800, 12, 4, 30),
    ("trail-xxl", 170, 10000, 28, 6, 60)])
def test_weekly_hours_stay_in_the_category_and_rise_gradually(goal, km, gain, weeks, runs, start):
    """Each week carries its hours; none goes beyond the category peak (5 % margin; a back-to-back weekend week
    20 %, V2-3.3), and a week out of a recovery or taper week never exceeds the previous one by more than 20 % in
    hours (back-to-back weeks excepted: a planned weekend overload)."""
    p = trail_plan(goal, km, gain, weeks, runs, start)
    hours = [w["planned_hours"] for w in p["weeks"]]

    def b2b(week):
        return any(s.get("b2b") for d in week["days"] for s in d["sessions"])

    for week in p["weeks"]:
        assert week["planned_hours"] <= TRAIL_GOALS[goal].peak_hours[1] * (1.2 if b2b(week) else 1.05), hours
    for prev, week in zip(p["weeks"], p["weeks"][1:]):
        if prev["recovery_week"] or prev["phase"] == "taper" or week["phase"] == "taper" or b2b(week) or b2b(prev):
            continue
        assert week["planned_hours"] <= prev["planned_hours"] * 1.2 + 0.3, (week["index"], hours)


def test_road_weeks_have_no_hours_field():
    """A road plan keeps its 1.x week payload (no hours field)."""
    race = {"id": 1, "name": "City half", "event_date": (TODAY + timedelta(weeks=12, days=6)).isoformat(),
            "distance_km": 21.0975, "target": None, "days_left": 90}
    p = build_plan(today=TODAY, race=race, goal="half", level="advanced", runs_per_week=4, start_km=40, vdot=50)
    assert all("planned_hours" not in w for w in p["weeks"])
