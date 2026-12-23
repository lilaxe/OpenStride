"""Update of a saved plan after a workout was run on another day than planned: it stays as it was run (seeded
database, subprocess)."""

import pytest

from tests.fitness.conftest import run_scenario


@pytest.fixture(scope="module")
def ahead(tmp_path_factory):
    pytest.importorskip("sqlalchemy")
    return run_scenario("tests/plan/_run_ahead_scenario.py", tmp_path_factory.mktemp("ahead_db"))


def test_workout_moved_to_a_past_day_is_not_generated_again(ahead):
    """Tomorrow's workout run yesterday keeps its content; without such a move, every coming day is generated again."""
    assert ahead["none"] == []
    assert ahead["moved_to_past"] == [ahead["tomorrow"]]


def test_workout_of_today_is_fixed_once_run(ahead):
    """Today's workout, planned today or moved from tomorrow, is fixed only once a run of today is recorded."""
    assert ahead["moved_to_today_not_run"] == []
    assert ahead["run_today"] == [ahead["today"]]
    assert ahead["moved_to_today_run"] == [ahead["tomorrow"]]
