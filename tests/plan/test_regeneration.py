"""Regeneration of a saved plan with a new tuning (app.plan.saved.apply_tuning): the upcoming weeks get a new
trajectory, so a tuned long-run cap applies to them; the frozen trajectory alone would keep the old distances."""

from datetime import date, timedelta

from app.plan import tuning
from app.plan.generator import build_plan

TODAY = date(2026, 11, 30)
RACE = {"event_date": (TODAY + timedelta(weeks=18, days=6)).isoformat(), "name": "x", "distance_km": 42.195}
SHORTER = {"long_max_km": {"marathon": 30}, "long_peak_km": {"marathon": 30}}


def _plan(today, offset=0, trajectory=None, start_km_min=None, overrides=None):
    with tuning.using(overrides):
        return build_plan(today=today, race=RACE, goal="marathon", level="advanced", runs_per_week=5, start_km=60,
                          vdot=52, target_vdot=53, prior_km=60, capacity_km=60, longest_recent_run_km=24,
                          max_week_km=None, quality_delta=0, test_races=True, adjust=0, week_offset=offset,
                          trajectory=trajectory, start_km_min=start_km_min)


def test_new_tuning_reaches_the_long_runs_only_with_a_new_trajectory():
    """Marathon, 4 weeks in, long-run cap 32 -> 30 km: the frozen trajectory keeps runs above 30 km, the regenerated
    upcoming weeks stay within 30 km and start from the volume planned this week."""
    created = _plan(TODAY)
    assert max(w["long_km"] for w in created["weeks"]) > 30
    later = TODAY + timedelta(weeks=4)
    this_week = created["weeks"][4]["target_km"]
    frozen = _plan(later, 4, created["trajectory"], overrides=SHORTER)
    assert max(w["long_km"] for w in frozen["weeks"]) > 30  # why the tuning update needs a new trajectory
    regenerated = _plan(later, 4, None, start_km_min=this_week, overrides=SHORTER)
    assert max(w["long_km"] for w in regenerated["weeks"]) <= 30
    assert regenerated["weeks"][0]["index"] == 5 and regenerated["weeks"][0]["target_km"] >= this_week - 1
