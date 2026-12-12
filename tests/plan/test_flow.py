"""Workout flow of the workout detail (app/plan/sessions.py flow): steps as on a watch."""

from app.plan import sessions as ss
from app.workouts.library import LIBRARY_BY_ID as L
from app.workouts.render import render_workout


def test_flow_nests_reps_and_sets_between_warm_up_and_cool_down():
    """30/30 in 2 sets of 10: warm-up, a 2 x repeat holding the 10 x repeat (effort + jog) and the set recovery, cool-down."""
    nodes = ss.flow(render_workout(L["30-30"], 50))
    assert [n["type"] for n in nodes] == ["warmup", "repeat", "cooldown"]
    sets = nodes[1]
    assert sets["times"] == 2 and [c["type"] for c in sets["children"]] == ["repeat", "recovery"]
    reps = sets["children"][0]
    assert reps["times"] == 10 and [c["type"] for c in reps["children"]] == ["work", "recovery"]
    work = reps["children"][0]
    assert work["time_s"] == 30 and work["pace"] and work["km"] > 0


def test_flow_is_none_for_a_workout_rendered_before_it_existed():
    """Blocks without the repetition sizes (old stored plan): no flow, the page rebuilds it from the export blocks."""
    rendered = render_workout(L["30-30"], 50)
    old = {**rendered, "blocks": [{k: v for k, v in b.items() if k not in ("rep_s", "rep_m")} for b in rendered["blocks"]]}
    assert ss.flow(old) is None
