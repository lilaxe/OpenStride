"""Plan update stability: budget margin, stored workouts kept, easy runs absorbing the leftover,
quality pace shift from how the quality workouts went."""

from datetime import date

from app.plan import easy_runs as er
from app.plan import quality_shift as qs
from app.plan import sessions as ss

VDOT = 60
TODAY = date(2026, 12, 13)


def _pool(*ids):
    return [ss.LIBRARY_BY_ID[i] for i in ids]


def _km(workout_id):
    return ss.render_workout(ss.LIBRARY_BY_ID[workout_id], VDOT)["total_km"]


def test_budget_margin_keeps_a_workout_slightly_over_budget():
    """A quality workout up to 1 km over the week's budget still fits; beyond, the smaller one is taken."""
    # tempo-30 (~14.6 km) over a budget 0.5 km lower still fits; tempo-20 is picked only beyond the margin
    budget = _km("tempo-30") - 0.5
    w = ss.Rotation().pick(_pool("tempo-20", "tempo-30"), VDOT, goal=20, max_km=budget)
    assert w["id"] == "tempo-30"
    budget = _km("tempo-30") - ss.BUDGET_TOLERANCE_KM - 0.5
    w = ss.Rotation().pick(_pool("tempo-20", "tempo-30"), VDOT, goal=20, max_km=budget)
    assert w["id"] == "tempo-20"


def test_preferred_workout_is_kept_while_it_fits():
    """Plan update: the stored workout of the day is kept while it fits the budget, chosen again otherwise."""
    rotation = ss.Rotation()
    rotation.prefer = {"tempo-20"}
    w = rotation.pick(_pool("tempo-20", "tempo-30", "cruise-1600"), VDOT, goal=14)
    assert w["id"] == "tempo-20"  # not the closest to the goal, but the stored one
    rotation.prefer = {"tempo-30"}
    w = rotation.pick(_pool("tempo-20", "tempo-30"), VDOT, goal=14, max_km=_km("tempo-20"))
    assert w["id"] == "tempo-20"  # the stored one no longer fits: chosen again


def test_easy_runs_absorb_the_leftover_except_recovery_runs():
    """Easy runs take up to ABSORB_MAX_KM of the volume left over by the function caps; recovery runs do not."""
    roles = {2: {"role": "assimilation", "factor": 1.0, "context": ""},
             4: {"role": "recovery", "factor": 1.0, "context": ""}}
    caps = {2: 20.0, 4: 20.0}
    km = er.allocate(roles, remaining=6.0 + 6.0 + er.ABSORB_MAX_KM + 2.0, min_km=6.0, caps=caps)
    assert km[4] == 6.0
    assert abs(km[2] - (6.0 + er.ABSORB_MAX_KM)) < 1e-6  # beyond that, not run


def _week(workouts):
    """Plan of one week with tracked quality workouts: (day, gap_s, done / planned km at pace, rpe)."""
    days = []
    for i, (gap, done_km, rpe) in enumerate(workouts):
        run_id = 100 + i
        tracking = {"status": "done", "run_id": run_id, "at_pace": {"planned_km": 6.0, "done_km": done_km},
                    "pace_delta_s": gap}
        days.append({"date": f"2026-12-{8 + i:02d}", "sessions": [{"kind": "Q", "tracking": tracking}],
                     "done": [{"id": run_id, "rpe": rpe, "pain": False}]})
    return {"weeks": [{"days": days}]}


def test_easy_quality_workouts_raise_the_paces_once():
    """Three quality workouts faster than planned on average, at moderate RPE, raise the quality paces by 0.5 VDOT, counted once."""
    plan = _week([(-5, 6.0, 6), (-2, 6.0, None), (-4, 6.0, 7)])
    state, step = qs.update(None, plan, TODAY)
    assert state["vdot"] == qs.STEP and step["step"] == qs.STEP
    again, step = qs.update(state, plan, TODAY)  # same workouts: not counted twice
    assert again["vdot"] == qs.STEP and step is None


def test_hard_quality_workouts_lower_the_paces():
    """Reps slower than planned on average, km at pace cut short or two workouts at RPE 9+ lower the quality paces by 0.5 VDOT."""
    state, _ = qs.update(None, _week([(6, 6.0, 7), (3, 6.0, 7), (4, 6.0, 7)]), TODAY)
    assert state["vdot"] == -qs.STEP
    state, _ = qs.update(None, _week([(0, 4.0, 7), (0, 4.5, 7), (0, 5.5, 7)]), TODAY)
    assert state["vdot"] == -qs.STEP
    state, _ = qs.update(None, _week([(0, 6.0, 9), (-1, 6.0, 9), (0, 6.0, 7)]), TODAY)
    assert state["vdot"] == -qs.STEP


def test_one_noisy_workout_does_not_move_the_paces():
    """One rep set 6 s/km slower among workouts on plan leaves the paces as they are; fewer than 3 new workouts wait."""
    state, _ = qs.update(None, _week([(6, 6.0, 7), (-1, 6.0, 7), (-2, 6.0, 7)]), TODAY)
    assert state["vdot"] == 0.0 and len(state["runs"]) == 3  # counted, as planned on average
    state, _ = qs.update(None, _week([(-6, 6.0, 6), (-6, 6.0, 6)]), TODAY)
    assert state["vdot"] == 0.0 and state["runs"] == []  # waits for a third workout


def test_missing_reps_and_shifted_ratings():
    """Unmatched reps give no evidence of a failed workout. A rating on the next week's run still counts."""
    plan = _week([(None, 0, None), (0, 6, 6), (0, 6, 6)])
    state, step = qs.update(None, plan, TODAY)
    assert step is None and state["runs"] == []
    day = plan["weeks"][0]["days"][-1]
    plan["weeks"].append({"days": [{"sessions": [], "done": day.pop("done")}]})
    assert qs.new_workouts(plan, set())[-1]["rpe"] == 6


def test_easy_needs_a_moderate_rpe():
    """Reps faster than planned at a high average RPE do not raise the paces."""
    state, _ = qs.update(None, _week([(-5, 6.0, 8), (-5, 6.0, 8), (-5, 6.0, 8)]), TODAY)
    assert state["vdot"] == 0.0


def test_easy_run_after_a_light_quality_is_not_an_assimilation_run():
    """Day after a quality at most half as hard as the week's hardest (accelerations): development, not capped."""
    hard = {"kind": "Q", "name": "threshold", "load_b_quality": 40.0}
    light = {"kind": "Q", "name": "accelerations", "load_b_quality": 12.0}
    roles = er.assign_roles([2, 4], {1: [hard], 3: [light], 5: [{"kind": "L"}]}, light_week=False,
                            strides=False, vdot=50.0, goal="marathon")
    assert roles[2]["role"] == "assimilation" and roles[2]["factor"] is not None
    assert roles[4]["role"] == "development" and roles[4]["factor"] is None
