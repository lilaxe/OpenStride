"""Week balance based on the load index B (Help › Plan, section 4)."""

from datetime import date, timedelta

import pytest

from app.plan import easy_runs as er
from app.plan import sessions as ss
from app.plan.generator import build_plan
from app.workouts.library import LIBRARY
from app.workouts.render import render_workout

TODAY = date(2026, 11, 30)
DIST = {"10k": 10.0, "half": 21.0975, "marathon": 42.195}
PROFILES = [("half", "intermediate", 5, 40, 50), ("marathon", "advanced", 6, 70, 55), ("10k", "intermediate", 4, 35, 48)]


def _plan(goal, level, runs, start, vdot, weeks=16):
    race = {"event_date": (TODAY + timedelta(weeks=weeks, days=5)).isoformat(), "name": "x", "distance_km": DIST[goal]}
    return build_plan(today=TODAY, race=race, goal=goal, level=level, runs_per_week=runs, start_km=start, vdot=vdot,
                      target_vdot=vdot + 1, prior_km=start, capacity_km=start, longest_recent_run_km=14,
                      max_week_km=None, quality_delta=0, test_races=True, adjust=0)


def _threshold_view(vdot=50):
    workout = next(w for w in LIBRARY if any(b["intensity"] == "threshold" for b in w["blocks"]))
    return ss.session_view("Q", render_workout(workout, vdot), vdot)


def test_session_view_carries_load_index():
    """A workout view carries its load index B (quality part not above the total)."""
    view = _threshold_view()
    assert view["load_b_quality"] > 0
    assert view["load_b_quality"] <= view["load_b"]


def test_session_load_uses_b_for_quality_and_old_formula_without_it():
    """The session load uses load index B for a quality workout, and the former formula when it is missing."""
    view = _threshold_view()
    assert er.session_load(view, 50, "half") == view["load_b_quality"]
    legacy = {k: v for k, v in view.items() if k not in ("load_b", "load_b_quality")}
    assert er.session_load(legacy, 50, "half") > 0
    assert er.session_load(legacy, 50, "half") != view["load_b_quality"]


def test_quality_loads_never_mix_units():
    """A week never mixes load index B and the former formula."""
    view = _threshold_view()
    legacy = {k: v for k, v in view.items() if k != "load_b_quality"}
    assert er.quality_loads([view, view], 50, "half") == [view["load_b_quality"]] * 2
    mixed = er.quality_loads([view, legacy], 50, "half")
    assert mixed[0] == mixed[1] != view["load_b_quality"]


def test_test_session_has_load_index():
    """A test race carries a load index."""
    s = ss.test_session({"key": "10k", "name": "Test", "distance_km": 10.0}, 21.0975, None, 50, "half")
    assert s["load_b"] > s["load_b_quality"] > 0


@pytest.mark.parametrize("goal,level,runs,start,vdot", PROFILES)
def test_week_quality_b(goal, level, runs, start, vdot):
    """The quality load of each week equals the sum of its quality workouts, over several profiles."""
    weeks = _plan(goal, level, runs, start, vdot)["weeks"]
    assert weeks
    prev_load = None
    for w in weeks:
        sessions = [s for d in w["days"] for s in d["sessions"]]
        assert w["quality_b"] >= 0
        assert w["quality_b"] == round(sum(s.get("load_b_quality", 0) for s in sessions if s["kind"] == "Q"), 1)
        if w["test"]:
            assert w["quality_b"] <= (prev_load or 0)  # light workout, as in a recovery week; the race is kind T
            assert any(s["kind"] == "T" for s in sessions)
        if w["recovery_week"] and prev_load is not None:
            has_q = any(s["kind"] == "Q" for s in sessions)
            assert w["quality_b"] < prev_load or (not has_q and w["quality_b"] == prev_load == 0)
        if not w["recovery_week"]:
            prev_load = w["quality_b"]
