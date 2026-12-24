"""Trail volume in km-effort (km + D+ / 100): the peak week of a trail plan comes from its category (hours read from the
runs per week, at the easy speed); target, planned and done share the unit, the time is an estimate that stays gradual,
and road plans are untouched (golden plans)."""

from datetime import date, timedelta

import pytest

from app.plan.generator import build_plan
from app.plan.trail_goals import TRAIL_GOALS, easy_kmh, peak_effort_km, peak_hours

TODAY = date(2026, 12, 14)


def trail_plan(goal, km, gain, weeks, runs, start_km, **options):
    race = {"id": 1, "name": "Trail", "event_date": (TODAY + timedelta(weeks=weeks, days=6)).isoformat(),
            "distance_km": km, "elevation_gain_m": gain, "target": None, "days_left": weeks * 7 + 6, "kind": "trail"}
    return build_plan(today=TODAY, race=race, goal=goal, level="advanced", runs_per_week=runs, start_km=start_km,
                      vdot=50, **{"longest_recent_run_km": 28, "prior_km": start_km + 10, **options})


def test_peak_hours_in_the_category_range():
    """3 runs a week: low end of the category hours, 6 and more: high end; km-effort = hours at the easy speed."""
    assert peak_hours("trail-l", 3) == 9 and peak_hours("trail-l", 6) == 12 and peak_hours("trail-l", 7) == 12
    assert peak_effort_km("trail-m", 6, 50) == pytest.approx(10 * easy_kmh(50))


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


def _runs(week):
    return [s for d in week["days"] for s in d["sessions"] if s["kind"] in "EQLT"]


@pytest.mark.parametrize("goal, km, gain, weeks, runs, start", [
    ("trail-s", 45, 2200, 20, 5, 60), ("trail-m", 50, 2500, 18, 5, 70), ("trail-xs", 30, 800, 12, 4, 30)])
def test_target_and_planned_volume_share_the_unit(goal, km, gain, weeks, runs, start):
    """The planned volume is the sum of the km and D+ / 100 of the workouts; it stays near the target of the week, which
    the real km alone do not (big D+ weeks)."""
    p = trail_plan(goal, km, gain, weeks, runs, start)
    for w in p["weeks"]:
        effort = sum(s["total_km"] + (s.get("gain_m") or 0) / 100 for s in _runs(w))
        assert w["planned_effort_km"] == pytest.approx(effort, abs=1)
        if w["phase"] in ("base", "build") and not w["race_week"]:
            assert w["planned_effort_km"] == pytest.approx(w["target_km"], abs=0.1 * w["target_km"] + 1), w["index"]
    assert max(w["planned_effort_km"] - w["planned_km"] for w in p["weeks"]) > 5


@pytest.mark.parametrize("goal, km, gain, weeks, runs, start", [
    ("trail-s", 45, 2200, 20, 4, 60), ("trail-l", 80, 4500, 24, 6, 80), ("trail-xs", 30, 800, 12, 3, 25)])
def test_an_update_without_change_gives_the_same_weeks(goal, km, gain, weeks, runs, start):
    """The plan recomputed from its own frozen progression keeps every workout, also in the weeks that could not hold
    their volume (their easy runs used to shorten at each update)."""
    first = trail_plan(goal, km, gain, weeks, runs, start)
    again = trail_plan(goal, km, gain, weeks, runs, start, trajectory=first["trajectory"])
    assert [w["days"] for w in again["weeks"]] == [w["days"] for w in first["weeks"]]


def test_trail_plan_starts_from_the_km_effort_of_the_runner():
    """Same km, hillier runs: the plan starts from the km-effort already run; a road plan ignores it."""
    hilly = {"start_km": 62, "prior_km": 72, "capacity_km": None, "longest_recent_run_km": 34}
    flat, climber = (trail_plan("trail-s", 45, 2200, 20, 5, 50, effort_start=e) for e in (None, hilly))
    assert climber["start_km"] == 62 and climber["weeks"][0]["target_km"] > flat["weeks"][0]["target_km"]
    race = {"id": 1, "name": "City half", "event_date": (TODAY + timedelta(weeks=12, days=6)).isoformat(),
            "distance_km": 21.0975, "target": None, "days_left": 90}
    road = [build_plan(today=TODAY, race=race, goal="half", level="advanced", runs_per_week=4, start_km=40, vdot=50,
                       effort_start=e)["weeks"] for e in (None, hilly)]
    assert road[0] == road[1]


def test_easy_run_kept_when_the_last_long_runs_change_day():
    """Long run on Saturday, race on a Sunday: the long runs of D-14 and D-7 fall on Sunday; the easy run of that Sunday
    moves to the free Saturday, short on the eve of the long run, and the week keeps its number of runs."""
    p = trail_plan("trail-s", 45, 2200, 20, 5, 60, long_day=5, quality_days=[1, 3], easy_days=[2, 6])
    for w in p["weeks"][-3:-1]:
        days = {date.fromisoformat(d["date"]).weekday(): d["sessions"] for d in w["days"]}
        assert days[6][0]["kind"] == "L" and days[5][0]["kind"] == "E", (w["index"], days)
        assert days[5][0]["total_km"] <= 7.5
        assert not w.get("runs_short") and len(_runs(w)) == 5


def test_warning_of_a_run_left_out_compares_the_same_unit():
    """A week whose long run and workouts leave no room for an easy run says so in km-effort, target included."""
    from app.plan import overrides as ov

    p = trail_plan("trail-s", 45, 2200, 20, 6, 45)
    short = [w for w in p["weeks"] if w.get("runs_short")]
    assert short, "no week of this plan leaves a run out"
    ov._warn(p["weeks"], TODAY, runs=p["runs_per_week"])
    text = next(t for t in short[0]["warnings"] if "left out" in t)
    assert f"of the {short[0]['target_km']} km-effort targeted" in text


def test_road_weeks_have_no_trail_fields():
    """A road plan keeps its 1.x week payload (no hours, no km-effort)."""
    race = {"id": 1, "name": "City half", "event_date": (TODAY + timedelta(weeks=12, days=6)).isoformat(),
            "distance_km": 21.0975, "target": None, "days_left": 90}
    p = build_plan(today=TODAY, race=race, goal="half", level="advanced", runs_per_week=4, start_km=40, vdot=50)
    assert not any(key in w for w in p["weeks"] for key in ("planned_hours", "planned_effort_km", "long_effort_km"))
