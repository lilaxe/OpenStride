"""Trail long efforts in km-effort: the long run of a trail plan climbs a Koop ladder (steps of at most +20 %, one long
effort every other build week), capped by its category and by the race distance; its km and its D+ add up to its
km-effort, its time is an estimate; back-to-back weekends in the last big weeks of the specific block, as many as the
category advises."""

from datetime import date, timedelta

import pytest

from app.plan import overrides as ov
from app.plan.chain import build_season
from app.plan.generator import build_plan
from app.plan.trail_goals import TRAIL_GOALS, easy_kmh
from app.plan.trail_long import RACE_KM_SHARE, Course, outing, render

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


def test_outing_has_its_own_slope():
    """30 km-effort of a 45 km / 2,200 m race: 25 km with 500 m of D+, 16 km with 1,400 m (the slope is that of the
    outing, not of the race); its time is that of its km-effort at the easy speed."""
    course = Course.of("trail-s", 45, 2200)
    assert outing(30, 500, course) == (25.0, 500)
    assert outing(30, 1400, course) == (16.0, 1400)
    for km, gain in ((25.0, 500), (16.0, 1400)):
        w = render(km, gain, 50)
        assert w["total_km"] == km and w["gain_m"] == w["descent_m"] == gain
        assert w["total_s"] == pytest.approx(30 / easy_kmh(50) * 3600, abs=1)
        assert w["trail_hours"] == pytest.approx(w["total_s"] / 3600, abs=0.01)


def test_outing_is_never_too_steep_nor_longer_than_the_race_allows():
    """At most 100 m of D+ per km (more only for a steeper race), 70 % of the race distance from the S category up."""
    assert outing(20, 1800, Course.of("trail-s", 45, 2200)) == (10.0, 1000)
    assert outing(20, 1800, Course.of("trail-s", 20, 2600)) == (8.5, 1100)
    km, gain = outing(80, 1500, Course.of("trail-s", 45, 2200))
    assert km == pytest.approx(45 * RACE_KM_SHARE) and gain == 1500
    assert outing(30, 0, Course.of("trail-xxs", 15, 500)) == (30.0, 0)


def test_trail_long_step_is_a_distance_with_the_time_of_the_terrain():
    """The step of a trail long run is its distance (also on the watch), with the time and the pace of the terrain,
    slower than on the flat."""
    from app.plan.sessions import flow
    w, flat = render(16, 1400, 50), render(16, 0, 50)
    step = flow(w)[0]
    assert w["blocks"][0]["distance_m"] == 16000 and "duration_s" not in w["blocks"][0]
    assert step["km"] == 16 and step["time_s"] == pytest.approx(w["total_s"], abs=1)
    assert abs(step["time_s"] / step["km"] / ((step["pace"][0] + step["pace"][1]) / 2) - 1) < 0.08
    assert flow(flat)[0]["pace"][0] < step["pace"][0]


def test_back_to_back_weeks_do_not_report_easy_runs_left_out():
    """In a back-to-back weekend week the long efforts take the volume by design: no easy-run-left-out count."""
    p = trail_plan("trail-l", 70, 4700, 22, runs=5, start_km=70)
    weeks_b2b = [w for w in p["weeks"] if any(s.get("b2b") for d in w["days"] for s in d["sessions"])]
    assert weeks_b2b
    assert not any(w.get("runs_short") for w in weeks_b2b)


# --- distance changed by hand -------------------------------------------------------------------------------------

def edited(plan, day, km):
    """The long run of `day` before and after its distance is set to `km`."""
    week = next(w for w in plan["weeks"] if any(d["date"] == day for d in w["days"]))
    mains = [m for d in week["days"] if (m := ov.main_session(d))]
    planned = ov.main_session(next(d for d in week["days"] if d["date"] == day))
    ctx = ov.context({"plan": plan, "race": {}})
    return planned, ov.build_session("L", {"kind": "L", "km": km}, week, mains, ctx, day, planned)


def day_of(plan, wanted):
    return next(d["date"] for w in plan["weeks"] for d in w["days"] for s in d["sessions"] if s["kind"] == "L" and wanted(w, s))


def test_second_day_of_a_weekend_keeps_its_own_climb():
    """Back-to-back weekend: the second day with another distance keeps its D+ (not that of the main long run), its name
    and its place in the pair."""
    plan = trail_plan("trail-m", 50, 2500, 18)
    planned, view = edited(plan, day_of(plan, lambda w, s: s.get("b2b")), 15)
    main = max(s["gain_m"] for w in plan["weeks"] for d in w["days"] for s in d["sessions"] if s["kind"] == "L")
    assert view["total_km"] == 15 and view["gain_m"] == min(planned["gain_m"], 1500) < main
    assert view["b2b"] and view["name"].startswith("Back-to-back, day 2")


def test_longer_run_of_a_steep_race_climbs_as_much():
    """15 km with 2,700 m of D+: its long runs climb more than 100 m per km; half a km more takes nothing off."""
    plan = trail_plan("trail-xs", 15, 2700, 12, runs=4, start_km=45)
    day = day_of(plan, lambda w, s: s["gain_m"] > 120 * s["total_km"])
    planned, _ = edited(plan, day, 10)
    _, view = edited(plan, day, planned["total_km"] + 0.5)
    assert view["total_km"] == planned["total_km"] + 0.5 and view["gain_m"] == planned["gain_m"]


def test_road_long_run_of_a_season_that_ends_with_a_trail():
    """Marathon then trail: a long run of the marathon weeks stays a road long run, one of the trail weeks climbs."""
    races = [{"id": i, "name": kind, "event_date": (TODAY + timedelta(weeks=weeks, days=6)).isoformat(), "distance_km": km,
              "elevation_gain_m": gain, "days_left": weeks * 7 + 6, "priority": "A", "kind": kind, "status": "planned"}
             for i, (kind, weeks, km, gain) in enumerate([("road", 14, 42.195, None), ("trail", 34, 50, 2500)])]
    args = dict(today=TODAY, race=races[1], goal="x", level="advanced", runs_per_week=5, start_km=60, vdot=50, season_races=[])
    parts = [{"race": r, "goal": goal, "target_s": None, "target_vdot": None, "season_races": []}
             for r, goal in zip(races, ("marathon", "trail-m"), strict=True)]
    plan = build_season(build_plan, args, parts, 1, "10k")
    _, road = edited(plan, day_of(plan, lambda w, s: w.get("part_goal") == "marathon"), 24)
    _, trail = edited(plan, day_of(plan, lambda w, s: w.get("part_goal") == "trail-m" and s.get("gain_m")), 24)
    assert not road.get("gain_m") and road["long_spec"]["km"] == 24 and "Trail" not in road["name"]
    assert trail["gain_m"] > 0 and trail["name"] == "Trail long run 24 km"
