"""Live follow-up of a saved plan: same level and share of MAS as the Analysis tab, automatic versions (seeded database,
subprocess)."""

import pytest

from tests.fitness.conftest import run_scenario


@pytest.fixture(scope="module")
def follow(tmp_path_factory):
    pytest.importorskip("sqlalchemy")
    return run_scenario("tests/plan/_follow_scenario.py", tmp_path_factory.mktemp("follow_db"))


@pytest.mark.parametrize("step", ["created", "new_run", "calibrated"])
def test_plan_and_analysis_read_the_same_level(follow, step):
    """VDOT, share of MAS and time of the day are equal in both tabs: at creation, after a new run, after a calibration."""
    plan, analysis = follow[step]["plan"], follow[step]["analysis"]
    assert (plan["vdot"], plan["share"], plan["today_s"]) == (analysis["vdot"], analysis["share"], analysis["today_s"])
    assert plan["estimate_share"] == analysis["share"]


def test_plan_follows_once_per_change(follow):
    """A new run or a new calibration updates the plan once, in a version that names the cause; nothing new, no update."""
    assert follow["created"]["kinds"] == follow["again"]["kinds"] == ["creation"]
    assert follow["new_run"]["kinds"] == follow["new_run_again"]["kinds"] == ["automatic", "creation"]
    assert follow["new_run"]["summary"].startswith("1 new run")
    assert follow["calibrated"]["kinds"] == ["automatic", "automatic", "creation"]
    assert follow["calibrated"]["summary"].startswith("Level changed in Analysis")


def test_pause_applies_to_one_plan_only(follow):
    """While another plan follows each run, the paused one stays put until resumed, then catches up once."""
    assert follow["paused"]["kinds"] == ["creation"]
    assert follow["fixed"]["kinds"] == ["automatic", "creation"]


def test_past_days_never_change(follow):
    """The workouts of the days already passed stay as they were planned."""
    assert follow["created"]["past"] == follow["calibrated"]["past"]


def test_endurance_entered_by_hand_is_kept(follow):
    """A share of MAS entered by hand is not replaced by the one of the Analysis tab; the level still follows."""
    fixed = follow["fixed"]
    assert fixed["plan"]["share"] == fixed["plan"]["estimate_share"] == 0.78
    assert fixed["plan"]["vdot"] == fixed["analysis"]["vdot"]


def test_restored_version_stays_until_new_data(follow):
    """A restored version is shown as it was: no automatic update until the data change."""
    assert follow["restored"]["kinds"][0] == "restore"


def test_displayed_level_is_always_that_of_analysis(follow):
    """The MAS shown with a plan is that of the Analysis tab, even before the paces of its weeks are updated."""
    shown, analysis, weeks = follow["restored_other_level"]
    assert shown == analysis != weeks


def test_automatic_versions_do_not_push_out_the_others(follow):
    """Five automatic versions at most; the creation and the restore stay in the history."""
    assert follow["many"].count("automatic") == 5
    assert {"creation", "restore"} <= set(follow["many"])
