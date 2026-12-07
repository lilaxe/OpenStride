"""Volume ramp of the load weeks (Help › Plan, stage 2): the weeks follow what they can carry."""

import itertools
from datetime import date, timedelta

import pytest

from app.plan.generator import RAMP_MAX_FACTOR, RAMP_MIN_STEP_KM, build_plan

TODAY = date(2026, 11, 30)
DIST = {"5k": 5.0, "10k": 10.0, "half": 21.0975, "marathon": 42.195}
MAX_JUMP = 1.30  # of a load week over the previous one, for a realistic start volume (>= 30 km / week)


def _plan(goal, runs, start, weeks, level, adjust=0, quality_delta=0):
    race = {"event_date": (TODAY + timedelta(weeks=weeks, days=5)).isoformat(), "name": "x", "distance_km": DIST[goal]}
    return build_plan(today=TODAY, race=race, goal=goal, level=level, runs_per_week=runs, start_km=start, vdot=50,
                      target_vdot=51, prior_km=start, capacity_km=start, longest_recent_run_km=14, max_week_km=None,
                      quality_delta=quality_delta, test_races=True, adjust=adjust)


def _load_weeks(plan):
    return [w["target_km"] for w in plan["weeks"]
            if w["phase"] != "taper" and not w["recovery_week"] and not w["race_week"] and not w.get("test")
            and w["target_km"]]


CASES = list(itertools.product(("5k", "10k", "half", "marathon"), (3, 4, 6), (30, 45), (12, 24), ("intermediate",)))


@pytest.mark.parametrize("goal,runs,start,weeks,level", CASES)
def test_load_weeks_stay_within_the_ramp(goal, runs, start, weeks, level):
    """Each load week stays within the maximum jump over the previous one (ratio or minimum step)."""
    load = _load_weeks(_plan(goal, runs, start, weeks, level))
    for prev, cur in itertools.pairwise(load):
        assert cur <= max(prev * MAX_JUMP, prev + RAMP_MIN_STEP_KM), (prev, cur, load)


def test_ramp_constants_are_consistent_with_the_trajectory():
    """The ramp constants and the volume trajectory are consistent."""
    assert 1.0 < RAMP_MAX_FACTOR <= 1.15
