"""Recovery week removed / imposed by the user (`recovery_weeks`): the week is built like a structural load
(or recovery) week: volume, long run and workouts (app/plan/trajectory.py, forced_recovery)."""

from datetime import date, timedelta

from app.plan.generator import build_plan

TODAY = date(2026, 11, 30)


def _plan(recovery_weeks=None):
    race = {"event_date": (TODAY + timedelta(weeks=20, days=5)).isoformat(), "name": "x", "distance_km": 42.195}
    return build_plan(today=TODAY, race=race, goal="marathon", level="advanced", runs_per_week=5, start_km=50, vdot=52,
                      target_vdot=54, prior_km=55, capacity_km=55, longest_recent_run_km=18, max_week_km=None,
                      quality_delta=0, test_races=False, adjust=0, recovery_weeks=recovery_weeks)


def _first_recovery(plan):
    return next(i for i, w in enumerate(plan["weeks"]) if w["recovery_week"] and i > 0)


def test_removed_recovery_week_gets_the_volume_and_long_run_of_a_load_week():
    """Recovery removed: the week holds the load level of the cycle and its long run is not cut to the recovery share."""
    default = _plan()
    i = _first_recovery(default)
    removed = _plan({default["weeks"][i]["monday"]: False})
    week, before = removed["weeks"][i], removed["weeks"][i - 1]
    assert not week["recovery_week"]
    assert week["target_km"] > default["weeks"][i]["target_km"]
    # load level, not a recovery cut: at least the load week two weeks before (the week just before can be
    # raised above its level by the minimum volume of its workouts, e.g. a long 2nd quality workout)
    assert week["target_km"] >= removed["weeks"][i - 2]["target_km"]
    assert (week["long_km"] or 0) > (default["weeks"][i]["long_km"] or 0)
    assert (week["long_km"] or 0) >= (before["long_km"] or 0)  # progression, no recovery cut of the long run


def test_imposed_recovery_week_is_built_like_a_structural_recovery_week():
    """Recovery imposed on a load week: volume and long run below the previous week, as in a structural recovery week."""
    default = _plan()
    i = _first_recovery(default) - 1  # load week before the structural recovery week
    imposed = _plan({default["weeks"][i]["monday"]: True})
    week, before = imposed["weeks"][i], imposed["weeks"][i - 1]
    assert week["recovery_week"]
    assert week["target_km"] < before["target_km"]
    assert (week["long_km"] or 0) < (before["long_km"] or 0)


def test_past_weeks_and_other_weeks_are_unchanged():
    """Only the chosen week and those that follow it can change: the weeks before are identical."""
    default = _plan()
    i = _first_recovery(default)
    removed = _plan({default["weeks"][i]["monday"]: False})
    assert [w["target_km"] for w in removed["weeks"][:i]] == [w["target_km"] for w in default["weeks"][:i]]
