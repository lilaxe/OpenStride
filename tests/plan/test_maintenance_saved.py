"""Saved fitness maintenance plan: stable at updates, options changed afterwards (seeded database, subprocess)."""

import pytest

from tests.fitness.conftest import run_scenario


@pytest.fixture(scope="module")
def cycle(tmp_path_factory):
    pytest.importorskip("sqlalchemy")
    return run_scenario("tests/plan/_maintenance_scenario.py", tmp_path_factory.mktemp("maintenance_db"))


def test_update_keeps_the_cycle(cycle):
    """Recomputed the same day without a change, the plan keeps its volumes, its recovery weeks and its order of workout types."""
    def outline(weeks):
        return [[*w[:2], [[kind, str(i).split("-")[0]] for kind, i in w[2]]] for w in weeks]

    assert outline(cycle["recomputed"]) == outline(cycle["created"])
    assert cycle["volume"]["target"] == 30


def test_options_change_runs_and_volume(cycle):
    """2 runs and 20 km a week: named in the preview, then applied to the plan and its options."""
    assert "runs per week 3 → 2" in cycle["preview"]
    state = cycle["options_after"]
    assert (state["runs"], state["max_week_km"]) == (2, 20)
    last = [w for w in cycle["after"] if not w[1]][-1]
    assert last[0] <= 21 and len([s for s in last[2] if s[0] != "S"]) == 2


def test_workout_types_come_from_the_tuning(cycle):
    """Types changed in Tuning: announced on the saved plan, applied by its tuning update, then no longer announced."""
    assert [(c["label"], c["current"]) for c in cycle["tuning"]["changes"]] == [("Quality workout types", "Speed")]
    assert cycle["tuned"] == ["speed"] and not cycle["still_changed"]


def test_plan_saved_before_these_options_still_updates(cycle):
    """A maintenance plan saved without the new parameters is recomputed over all its weeks."""
    assert cycle["old_plan_weeks"] == 8
