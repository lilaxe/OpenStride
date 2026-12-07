"""Quality workouts follow the Tuning table of categories per phase (periodization.quality_table): single-quality weeks,
3rd quality, speed work of the specific block, race pace of the build phase, fewer runs than asked."""

from datetime import date, timedelta

import pytest

from app.plan import periodization, tuning
from app.plan.generator import build_plan

TODAY = date(2026, 11, 30)
DIST = {"5k": 5.0, "10k": 10.0, "half": 21.0975, "marathon": 42.195}
START = {"5k": 30, "10k": 32, "half": 38, "marathon": 50}
LOAD_PHASES = ("base", "build", "specific")


def _plan(goal, runs=4, delta=0, start=None, max_week_km=None, overrides=None):
    race = {"event_date": (TODAY + timedelta(weeks=14, days=5)).isoformat(), "name": "x", "distance_km": DIST[goal]}
    start = start or START[goal]
    with tuning.using(overrides):
        return build_plan(today=TODAY, race=race, goal=goal, level="intermediate", runs_per_week=runs, start_km=start,
                          vdot=46, target_vdot=47, prior_km=start, capacity_km=start, longest_recent_run_km=14,
                          max_week_km=max_week_km, quality_delta=delta, test_races=True, adjust=0)


def _quality(week):
    return [s for d in week["days"] for s in d["sessions"] if s["kind"] == "Q"]


def _load_weeks(plan):
    return [w for w in plan["weeks"] if w["phase"] in LOAD_PHASES and not w["race_week"]]


@pytest.mark.parametrize("goal", list(DIST))
@pytest.mark.parametrize("runs", [3, 4, 5])
@pytest.mark.parametrize("delta", [0, -1, 1])
def test_quality_categories_stay_within_the_table(goal, runs, delta):
    """Base, build and specific weeks: every quality workout belongs to the Q1 or Q2 categories of its phase
    (fartlek / mixed allowed: fallback when no workout of a category suits the level)."""
    plan = _plan(goal, runs, delta)
    for w in _load_weeks(plan):
        q1, q2 = periodization.quality_table(goal, w["phase"])
        allowed = {*q1, *q2, "Mixed"}
        for s in _quality(w):
            assert s.get("category") in allowed, (w["index"], w["phase"], s["id"], s.get("category"))


@pytest.mark.parametrize("goal", ["5k", "10k", "half"])
@pytest.mark.parametrize("runs", [3, 4, 5])
def test_single_quality_is_drawn_from_q1_only(goal, runs):
    """One quality chosen: the weekly workout is drawn from the Q1 categories of the phase, never from Q2."""
    plan = _plan(goal, runs, -1)
    for w in _load_weeks(plan):
        q1, _ = periodization.quality_table(goal, w["phase"])
        for s in _quality(w):
            assert s.get("category") in {*q1, "Mixed"}, (w["index"], w["phase"], s["id"], s.get("category"))


def test_marathon_single_quality_base_keeps_q1():
    """Marathon, one quality: no hill sprints / strides of the Q2 family in place of the base workout."""
    plan = _plan("marathon", 4, -1)
    base = [s for w in plan["weeks"] if w["phase"] == "base" for s in _quality(w)]
    assert base and all(s.get("category") == "VO2max / MAS" for s in base)


def test_alternation_setting_brings_the_q2_family_back():
    """Single quality, alternate with Q2 on: the half base weeks with one quality also draw hills / speed."""
    off = _plan("half", 4, -1)
    on = _plan("half", 4, -1, overrides={"single_quality_alternate": 1})
    cats = lambda p: {s.get("category") for w in p["weeks"] if w["phase"] == "base" for s in _quality(w)}  # noqa: E731
    assert cats(off) == {"VO2max / MAS"}
    assert cats(on) & {"Hills", "Speed"}


def test_one_quality_and_long_run_at_race_pace_leave_no_weekday_quality():
    """Half, one quality: the week whose long run finishes at half pace has no weekday quality workout."""
    plan = _plan("half", 4, -1)
    rp_weeks = [w for w in plan["weeks"] if w["phase"] == "specific" and not w["test"]
                and any(s["kind"] == "L" and s.get("rp_km") for d in w["days"] for s in d["sessions"])]
    assert rp_weeks
    assert all(not _quality(w) for w in rp_weeks)


def test_specific_speed_work_follows_the_q2_cell():
    """Half specific block: VO2max / MAS in Q2 by default (speed 1 in N); removed from the cell, none is drawn."""
    default = _plan("half", 5, 0, start=50)
    no_speed = _plan("half", 5, 0, start=50, overrides={tuning.MATRIX_KEY: {"half": {"specific": [["Race pace"], ["Threshold"]]}}})
    spec = lambda p: [s.get("category") for w in p["weeks"] if w["phase"] == "specific" for s in _quality(w)]  # noqa: E731
    assert "VO2max / MAS" in spec(default)
    assert "VO2max / MAS" not in spec(no_speed)


def test_build_race_pace_follows_the_q1_cell():
    """10 km build: race-pace workouts by default (Race pace in Q1); removed from the cell, none before the specific block."""
    default = _plan("10k", 4, 0)
    no_rp = _plan("10k", 4, 0, overrides={tuning.MATRIX_KEY: {"10k": {"build": [["Threshold"], ["VO2max / MAS"]]}}})
    build = lambda p: [s.get("category") for w in p["weeks"] if w["phase"] == "build" for s in _quality(w)]  # noqa: E731
    assert "Race pace" in build(default)
    assert "Race pace" not in build(no_rp)


def test_third_quality_draws_from_q1_and_q2():
    """3 qualities: the 3rd workout of a week takes a category of Q1 or Q2, preferably one the week does not have yet."""
    plan = _plan("half", 5, 1, start=55)
    weeks = [w for w in _load_weeks(plan) if len(_quality(w)) == 3]
    assert weeks
    for w in weeks:
        q1, q2 = periodization.quality_table("half", w["phase"])
        cats = [s.get("category") for s in _quality(w)]
        assert set(cats) <= {*q1, *q2, "Mixed"}
        if w["phase"] == "base":  # MAS / hills / speed: three drawable categories (race pace only in specific)
            assert len(set(cats)) == 3, (w["index"], cats)


def test_fewer_runs_than_asked_are_flagged():
    """5 runs asked with a very low volume cap: the weeks that leave easy runs out say so (runs_short)."""
    plan = _plan("half", 5, 0, start=20, max_week_km=15)
    short = [w for w in plan["weeks"] if w.get("runs_short")]
    assert short
    for w in short:
        runs = sum(1 for d in w["days"] if any(s["kind"] in ("Q", "E", "L", "T") for s in d["sessions"]))
        assert runs + w["runs_short"] == 5 and w["min_easy_km"] > 0


def test_tuned_values_replaced_by_the_road_table_are_listed():
    """Short road race with 3 runs: a tuned 2nd-quality threshold is replaced by the race table and listed as such."""
    tuned = {"q2_min_weekly_km": 40, "long_step": 1.15}
    assert _plan("10k", 3, 0, overrides=tuned).get("tuning_ignored") == ["q2_min_weekly_km"]
    assert "tuning_ignored" not in _plan("10k", 4, 0, overrides=tuned)
    assert "tuning_ignored" not in _plan("marathon", 3, 0, overrides=tuned)
