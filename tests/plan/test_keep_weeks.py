"""Update of a saved plan refused for some weeks: they stay as planned until accepted (seeded database, subprocess)."""

import pytest

from tests.fitness.conftest import run_scenario


@pytest.fixture(scope="module")
def plans(tmp_path_factory):
    pytest.importorskip("sqlalchemy")
    return run_scenario("tests/plan/_keep_weeks_scenario.py", tmp_path_factory.mktemp("keep_db"))


@pytest.fixture(params=["road", "trail"])
def plan(plans, request):
    return plans[request.param]


def test_unticked_weeks_stay_as_planned(plan):
    """One quality workout less, refused for two weeks: these two are identical, all the others change, the version says so."""
    assert all(plan["keepable"]) and plan["kept"] == plan["refused"]
    assert all(plan["refused_same"]) and all(plan["others_changed"])
    assert plan["applied"] == [m for m in plan["changed"] if m not in plan["refused"]]
    assert plan["summary"].endswith("left as planned")


def test_refusal_holds_at_automatic_updates(plan):
    """A new level updates the other weeks alone; the next preview shows the refused ones unticked."""
    assert plan["automatic"]["kept"] == plan["refused"] and all(plan["automatic"]["refused_same"])
    assert plan["automatic"]["others_changed"]
    assert plan["again"] == plan["refused"]


def test_own_setting_or_tick_accepts_the_week(plan):
    """An intensity asked for a refused week applies to it; ticked again, the last one is updated. A restored version finds
    its refusals back."""
    assert plan["own_setting"] == plan["refused"][1:]
    assert plan["accepted"] == {"kept": [], "changed": True}
    assert plan["restored"] == plan["refused"]


def test_no_refusal_when_the_race_moves(plan):
    """Race a week later: every week follows it, the refused ones too."""
    assert not plan["moved_keepable"] and plan["moved_kept"] == []
