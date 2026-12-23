"""Rendered blocks kept between two workouts (app.workouts.render)."""

from app.workouts import tuning_context
from app.workouts.intensities import pace_overrides
from app.workouts.render import render_block

BLOCK = {"label": "Main", "reps": 4, "duration_s": 480, "intensity": "threshold", "recovery_s": 90}


def test_kept_block_is_independent_and_follows_the_paces():
    """A change made to a returned block does not reach the next one; entered paces and tuned zones give their own."""
    first = render_block(BLOCK, 55)
    first["text"] = "changed"
    again = render_block(BLOCK, 55)
    assert again["text"] != "changed"
    with pace_overrides({"threshold": (200, 210)}):
        assert render_block(BLOCK, 55)["pace_fast_s"] == 200
    token = tuning_context.ACTIVE.set({tuning_context.ZONES_KEY: {"threshold": [0.80, 0.82]}})
    try:
        assert render_block(BLOCK, 55)["pace_fast_s"] > again["pace_fast_s"]
    finally:
        tuning_context.ACTIVE.reset(token)
    assert render_block(BLOCK, 55) == again
