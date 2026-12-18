"""Saved plans and season races (2.0.0, V2-2.7): a plan saved before any B / C race opens unchanged; a B race added
in Calendar is announced (season_change), previewed on its own weeks only, recorded in the version summary, and
removed the same way (seeded database, subprocess)."""

from datetime import date, timedelta

import pytest

from tests.fitness.conftest import run_scenario


@pytest.fixture(scope="module")
def season(tmp_path_factory):
    pytest.importorskip("sqlalchemy")
    return run_scenario("tests/plan/_season_scenario.py", tmp_path_factory.mktemp("season_db"))


def test_saved_plan_opens_unchanged(season):
    """A plan saved without B / C races opens as stored, and stays so when a race is added in Calendar (until updated)."""
    assert season["opens_unchanged"] and season["change_before"] is None
    assert season["still_unchanged"]


def test_added_b_race_is_announced_previewed_and_recorded(season):
    """The added B race is listed as a pending season change; the preview names it, and against the same update
    without the race only its own week, the week after (quiet days) and the week before (last load week before the
    mini-taper: its quality dose) change; the update places it and records it in the version summary."""
    added = season["change_after_add"]["added"]
    assert [a[1:] for a in added] == [["City 10 km", "B"]]
    assert season["preview_summary"].startswith("season: + City 10 km (B, ")
    b_monday = date.fromisoformat(season["b_day"]) - timedelta(days=6)
    allowed = {(b_monday + timedelta(weeks=k)).isoformat() for k in (-1, 0, 1)}
    assert season["weeks_changed_by_b"] and set(season["weeks_changed_by_b"]) <= allowed
    assert season["change_after_update"] is None
    assert season["race_sessions"] == [[season["b_day"], "City 10 km", "B"]]
    assert season["versions"][0].startswith("season: + City 10 km")


def test_removed_b_race_is_announced(season):
    """Deleting the race in Calendar is announced and previewed as a removal."""
    assert [r[1] for r in season["change_after_delete"]["removed"]] == ["City 10 km"]
    assert season["preview_after_delete"].startswith("season: − City 10 km")


def test_version_comparison_ignores_later_schedule_edits(season):
    """A workout moved after the update is the athlete's edit, not a recomputation: the comparison of the first
    version with the current one is the same before and after the edit (both sides read the current schedule
    changes), and neither edited day shows as changed."""
    assert season["edit_refused"] is None
    assert season["diff_after_edit"] == season["diff_before_edit"]
    changed = {d for w in season["diff_after_edit"] for d in w[2]}
    assert not changed & set(season["edited_days"])
