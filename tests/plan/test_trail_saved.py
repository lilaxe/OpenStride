"""Saved trail plan (2.0.0, V2-3.9): a plan saved for a 70 km / 4,700 m race of Calendar keeps its trail category and
D+ targets when reopened and updated (the race D+ / D- and kind travel with the stored date and distance), and the
two long efforts of a back-to-back weekend can be moved and reset (seeded database, subprocess)."""

import pytest

from tests.fitness.conftest import run_scenario


@pytest.fixture(scope="module")
def trail(tmp_path_factory):
    pytest.importorskip("sqlalchemy")
    return run_scenario("tests/plan/_trail_saved_scenario.py", tmp_path_factory.mktemp("trail_db"))


def test_saved_trail_plan_keeps_its_category_and_vertical(trail):
    """The saved plan is a trail-l plan, opens as stored, every week carries D+ / D- targets, also after an update."""
    assert trail["goal"] == "trail-l" and trail["opens_unchanged"]
    assert trail["weeks_with_vertical"] == trail["weeks"]
    assert trail["preview"] and trail["goal_after_update"] == "trail-l" and trail["vertical_after_update"] > 0


def test_back_to_back_long_effort_can_be_moved(trail):
    """In a back-to-back week (two long efforts), the second one moves to a free day; resetting brings it back."""
    assert trail["b2b_week"] and trail["move_refused"] is None
    assert trail["after_move"] == trail["expected_after_move"]
    assert trail["after_reset"] == trail["longs"]


def test_trail_plan_payload_carries_the_estimate(trail):
    """The payload of the saved 70 km / 4,700 m plan (L, cut-off 16 h) carries a trail estimate: a range with the
    cut-off margin, or the finish wording when the seeded history holds no trail result."""
    est = trail["trail_estimate"]
    assert est["available"] and est["category"] == "L" and est["km_effort"] == 117.0
    if est["kind"] == "range":
        assert est["low_s"] < est["mid_s"] < est["high_s"] and est["cutoff"]["cutoff_h"] == 16
    else:
        assert est["kind"] == "finish" and est["cutoff_h"] == 16


def test_new_terrain_says_what_it_changes_in_the_saved_plan(trail):
    """Stairs on weekdays and trails at the weekend: the plan is signalled with its new weekly D+ and workouts changed; once
    updated, its D+ is the one announced and nothing is signalled, nor after a setting that changes no workout."""
    terrain = trail["terrain"]
    assert terrain["same"] == terrain["applied"] == terrain["no_effect"] == [False, []]
    signalled, [effect] = terrain["changed"]
    assert signalled and effect["name"] == "Trail test" and effect["sessions_changed"] > 0
    assert effect["after_m"] == terrain["placed_m"]
