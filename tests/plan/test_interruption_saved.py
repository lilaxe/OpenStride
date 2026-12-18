"""Saved plan and interruption (2.0.0, V2-5.5): a declared break is announced as a pending change, the update preview
carries the goal decision before anything is applied, the update places cross-training in the break, and lifting the
break is previewed too (seeded database, subprocess)."""

import pytest

from tests.fitness.conftest import run_scenario


@pytest.fixture(scope="module")
def scenario(tmp_path_factory):
    pytest.importorskip("sqlalchemy")
    return run_scenario("tests/plan/_interruption_scenario.py", tmp_path_factory.mktemp("interruption_db"))


def test_declared_interruption_is_announced_until_updated(scenario):
    """The saved plan is in step before the declaration, flags the change after it, and is in step once updated."""
    assert scenario["before"] is None
    assert scenario["declared"]["summary"].startswith("interruption declared")
    assert scenario["after"] is None


def test_update_preview_carries_the_decision(scenario):
    """The preview of the update holds the decision (D-39 on an L race: finish goal or shorter course), the ramp and
    the declared break, and its summary names the interruption."""
    pr = scenario["preview"]
    assert pr["summary"].startswith("interruption from ")
    decision = pr["interruption"]["decision"]
    assert decision["outcome"] == "finish_or_shorter" and decision["facts"]["days_to_race"] == 39
    assert pr["interruption"]["ramp"] == {"start_share": 0.65, "weeks": 3}


def test_update_places_cross_training_in_the_break(scenario):
    """After the update the break days carry only cross-training and the weeks report it; lifting the break is
    announced and previewed without a decision."""
    assert scenario["kinds_in_break"] == ["X"] and scenario["cross_weeks"] >= 2
    assert scenario["lifted"]["summary"].startswith("interruption lifted")
    assert scenario["lifted_summary"].startswith("interruption over") and not scenario["lifted_has_decision"]
