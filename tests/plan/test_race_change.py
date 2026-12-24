"""Race of a saved plan changed or deleted in Calendar after the plan was created, and plan created in the middle of a
week (seeded database, subprocess)."""

import pytest

from tests.fitness.conftest import run_scenario


@pytest.fixture(scope="module")
def race(tmp_path_factory):
    pytest.importorskip("sqlalchemy")
    return run_scenario("tests/plan/_race_change_scenario.py", tmp_path_factory.mktemp("race_db"))


def test_days_before_the_plan_are_not_missed(race):
    """Plan created on a Wednesday: Monday and Tuesday are marked as before the plan and count for nothing, the next
    days without a run are missed."""
    assert race["first_days_planned"] > 0 and race["first_adherence"]["count"] == 0
    assert race["before_plan"] == [True, True, False, False, False, False, False]
    assert race["days_after"] and set(race["days_after"]) == {"missed"}


@pytest.mark.parametrize("case", ["later", "sooner", "longer"])
def test_changed_race_is_signalled_then_followed(race, case):
    """A race moved or lengthened in Calendar is signalled on its plan; an update follows it, up to the list of plans."""
    now = race[case]
    assert race["in_step"] is None and now["change"] and now["after"] is None
    assert now["race"] == now["listed"] == now["last_week"] == now["expected"]


def test_target_time_does_not_survive_another_distance(race):
    """45 min entered for 10 km is kept when the race moves, dropped when it becomes a half marathon."""
    assert race["later"]["target_s"] == race["sooner"]["target_s"] == 2700
    assert race["longer"]["goal"] == "half" and race["longer"]["target_s"] is None


def test_plan_of_a_deleted_race_keeps_its_race(race):
    """Race deleted, then another one added: the plan keeps the last known date of its own race."""
    gone = race["deleted"]
    assert not gone["same_id"] and gone["change"] is None and gone["other_change"] is None
    assert gone["after_update"] == ["City 10K", race["longer"]["expected"], 21.1]


def test_race_beyond_the_planned_range_says_why(race):
    """Race changed to a 200 km trail: the plan stays as it was, and both the notice and the preview give the limit."""
    now = race["beyond"]
    assert "up to 170 km" in now["change"]["problem"] and "200 km" in now["change"]["problem"]
    assert not now["preview"]["possible"] and "up to 170 km" in now["preview"]["summary"]
    assert now["after"] == now["change"] and now["same_plan"] and now["version"][0] == now["version"][1]
