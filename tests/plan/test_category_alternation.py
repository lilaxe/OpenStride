"""Quality workouts drawn from a Tuning cell with several categories: the categories alternate
(app/plan/sessions.py, Rotation), instead of running through every structure of one of them first."""

from datetime import date, timedelta

from app.plan import tuning
from app.plan.generator import build_plan

TODAY = date(2026, 11, 30)
MIXED = {"quality_phases": {"half": {"base": [["VO2max / MAS", "Threshold"], ["Speed"]]}}}


def _plan(overrides):
    race = {"event_date": (TODAY + timedelta(weeks=18, days=5)).isoformat(), "name": "x", "distance_km": 21.0975}
    with tuning.using(overrides):
        return build_plan(today=TODAY, race=race, goal="half", level="intermediate", runs_per_week=3, start_km=25,
                          vdot=45, target_vdot=None, prior_km=25, capacity_km=25, longest_recent_run_km=12,
                          max_week_km=None, quality_delta=-1, test_races=False, adjust=0)


def _base_categories(plan):
    """Category of the quality workout of each base load week."""
    return [s["category"] for w in plan["weeks"] if w["phase"] == "base" and not w["recovery_week"]
            for d in w["days"] for s in d["sessions"] if s["kind"] == "Q"]


def test_two_categories_of_a_cell_alternate():
    """Base Q1 = VO2max / MAS + Threshold, one quality a week: no category twice in a row over the load weeks."""
    cats = _base_categories(_plan(MIXED))
    assert len(cats) >= 4 and {"VO2max / MAS", "Threshold"} <= set(cats)
    assert all(a != b for a, b in zip(cats, cats[1:])), cats


def test_single_category_cell_is_unchanged():
    """A cell with one category still rotates its structures (no repeat of the same workout in a row)."""
    plan = _plan({"quality_phases": {"half": {"base": [["VO2max / MAS"], ["Speed"]]}}})
    names = [s["name"] for w in plan["weeks"] if w["phase"] == "base" and not w["recovery_week"]
             for d in w["days"] for s in d["sessions"] if s["kind"] == "Q"]
    assert set(_base_categories(plan)) == {"VO2max / MAS"}
    assert all(a != b for a, b in zip(names, names[1:])), names
