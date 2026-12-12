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


def _rotation_after_vo2(**kw):
    from app.plan import sessions as ss
    rotation = ss.Rotation(**kw)
    rotation.picks, rotation.category_last = 1, {"VO2max / MAS": 1}  # VO2max used last: Threshold is due
    return rotation


def test_category_alternation_keeps_the_volume_first():
    """The due category is not taken when its only workout is far from its work target (> 1.5 km of work)."""
    from app.workouts.library import LIBRARY_BY_ID as L
    # size 8.5 km: work targets 4.9 km (threshold), 3.3 km (VO2max); VDOT 50: 8 km of work, 2.7 km
    pool = [L["threshold-8x1000"], L["30-30"]]
    assert _rotation_after_vo2().pick(pool, 50.0, 8.5)["id"] == "30-30"
    pool = [L["threshold-2x15"], L["30-30"]]  # 30 min of threshold: close enough, the due category wins
    assert _rotation_after_vo2().pick(pool, 50.0, 8.5)["id"] == "threshold-2x15"


def test_shortest_and_mix_picks_leave_the_category_clock():
    """A shortest pick (3rd quality, replayed apart) and the mix rotation never move the category clock."""
    from app.workouts.library import LIBRARY_BY_ID as L
    rotation = _rotation_after_vo2()
    rotation.pick([L["tempo-20"]], 50.0, shortest=True)
    assert rotation.category_last == {"VO2max / MAS": 1} and rotation.picks == 1
    mix = _rotation_after_vo2(alternate_categories=False)
    mix.pick([L["threshold-8x1000"], L["30-30"]], 50.0, 9.5)
    assert mix.category_last == {"VO2max / MAS": 1}
