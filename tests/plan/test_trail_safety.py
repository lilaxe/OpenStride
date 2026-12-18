"""Safety block of the plan payload (2.0.0, V2-5.4): an XL goal without L history carries the warning and the plan is
still built; a finished L race clears it; a road plan carries no safety block (seeded database, subprocess)."""

import pytest

from tests.fitness.conftest import run_scenario


@pytest.fixture(scope="module")
def safe(tmp_path_factory):
    pytest.importorskip("sqlalchemy")
    return run_scenario("tests/plan/_trail_safety_scenario.py", tmp_path_factory.mktemp("safety_db"))


def test_xl_goal_without_l_history_warns_and_builds_the_plan(safe):
    """160 km / 9,000 m goal, no finished L race: an experience gate, medical prompt and checklist; weeks exist."""
    xl = safe["xl"]
    assert xl["weeks"] > 0 and [g["kind"] for g in xl["gates"]] == ["experience"]
    assert xl["medical"] and xl["gear"]


def test_a_finished_l_race_clears_the_gate(safe):
    """With a finished 70 km / 4,700 m race linked to the history, the XL goal shows no gate."""
    assert safe["xl_with_l"]["gates"] == [] and safe["xl_with_l"]["weeks"] > 0


def test_road_plan_has_no_safety_block(safe):
    """A marathon plan carries safety None."""
    assert safe["road"] is None
