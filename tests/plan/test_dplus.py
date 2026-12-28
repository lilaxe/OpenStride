"""D+ of a trail week in three parts: runs, strength (energy equivalent), missing (app/plan/dplus.py)"""

import pytest

from app.plan import dplus
from app.plan.placement import TRAIL_ENDURANCE_ID, circuit_view, trail_strength_view

CIRCUIT = circuit_view(1, 730)
DAYS = [f"2027-03-{d:02}" for d in range(1, 8)]


def _week(sessions, logs=None, **vertical):
    days = [{"date": d, "sessions": [], "strength_done": []} for d in DAYS]
    days[1]["sessions"] = sessions
    for day, entry in (logs or {}).items():
        days[day]["strength_done"].append({"session_id": None, "activity_id": None, "done_pct": None, **entry})
    return {"days": days, "vertical": {"gain_m": 2750, "placed_m": 2020, **vertical}}


def test_planned_parts_add_up_to_the_target():
    """Runs, strength and missing make the target; nothing done yet before the first workout of the week."""
    parts = dplus.week_parts(_week([CIRCUIT]), None, "2027-03-01")
    planned = parts["planned"]
    assert planned["runs_m"] == 2020 and planned["strength_m"] == CIRCUIT["equiv_m"]
    assert sum(planned.values()) == parts["asked_m"] == 2750 and parts["done"] is None


def test_missing_never_goes_below_zero():
    """More D+ placed than asked: nothing is missing."""
    assert dplus.week_parts(_week([CIRCUIT], placed_m=3000), None, "2027-03-01")["planned"]["missing_m"] == 0


@pytest.mark.parametrize("entry, share", [
    ({"session_id": "climbing-circuit"}, 1), ({"session_id": "climbing-circuit", "done_pct": 50}, 0.5),
    ({"activity_id": 7, "done_pct": 25}, 0.25), ({"activity_id": 7, "session_id": "other"}, 0)])
def test_strength_counts_for_the_part_done(entry, share):
    """Ticked or tagged on an activity, the circuit counts for the part entered; another workout does not count as it."""
    done = dplus.week_parts(_week([CIRCUIT], {1: entry}), 900, "2027-03-04")["done"]
    assert done["runs_m"] == 900 and done["strength_m"] == pytest.approx(CIRCUIT["equiv_m"] * share, abs=5)
    assert sum(done.values()) == 2750


def test_circuit_logged_on_another_day_keeps_its_dose():
    """Planned on Tuesday, logged on Thursday under its name: the dose of the plan counts."""
    done = dplus.week_parts(_week([CIRCUIT], {3: {"session_id": "climbing-circuit"}}), 0, "2027-03-04")["done"]
    assert done["strength_m"] == CIRCUIT["equiv_m"]


def test_usual_trail_strength_has_an_equivalent():
    """A week with enough D+ holds the usual trail strength, worth its own D+ equivalent."""
    assert dplus.week_parts(_week([trail_strength_view(TRAIL_ENDURANCE_ID)]), None, "2027-03-01")["planned"]["strength_m"] > 0


def test_week_without_known_terrain_or_target():
    """Terrain unknown: no planned split; no D+ target: nothing."""
    assert dplus.week_parts(_week([CIRCUIT], placed_m=None), None, "2027-03-01")["planned"] is None
    assert dplus.week_parts({"days": [], "vertical": {}}, None, "2027-03-01") is None


@pytest.mark.parametrize("sid", [None, "climbing-circuit"])
def test_activity_does_not_duplicate_a_manual_completion(sid):
    """A same-day tag cannot add a second full dose to an already logged partial circuit, in either order."""
    w = _week([CIRCUIT], {1: {"session_id": "climbing-circuit", "done_pct": 50}})
    entries = w["days"][1]["strength_done"]
    entries.append({"session_id": sid, "activity_id": 345})
    for _ in range(2):
        assert dplus.week_parts(w, 0, DAYS[2])["done"]["strength_m"] == CIRCUIT["equiv_m"] / 2
        entries.reverse()


def test_set_credit_uses_energy_before_rounding():
    """One calf set is worth about four metres, zero sets none, even with an older log rounded up to 5%."""
    for sets, expected in [(0, 0), (1, 4), (2, 8)]:
        w = _week([CIRCUIT], {1: {"activity_id": 7, "done_pct": 5, "done_sets": {"calf-raise": sets}}})
        done = dplus.week_parts(w, 100, DAYS[2])["done"]
        assert done == {"runs_m": 100, "strength_m": expected, "missing_m": 2650 - expected}


def test_two_different_strength_workouts_count():
    """Two genuinely different workouts on the same day both count, even when one is a synced activity."""
    w = _week([CIRCUIT, trail_strength_view(TRAIL_ENDURANCE_ID)], {1: {"session_id": "climbing-circuit"}})
    w["days"][1]["strength_done"].append({"session_id": TRAIL_ENDURANCE_ID, "activity_id": 22})
    parts = dplus.week_parts(w, 0, DAYS[2])
    assert parts["done"]["strength_m"] == parts["planned"]["strength_m"]


def test_stair_machine_in_place_of_the_strength_count_as_climbing():
    """Climbs that stand in for the strength: planned in the D+ placed, never as strength. Ticked by hand, half done: half of their D+;
    an activity tagged brings its own D+ instead."""
    from app.plan.urban import strength_climb

    climb = strength_climb(5000)
    assert climb["kind"] == "S" and climb["gain_m"] == 480
    half = dplus.week_parts(_week([climb], {1: {"session_id": "climb-stair_machine", "done_pct": 50}}), 100, "2027-03-04")
    assert half["planned"]["strength_m"] == 0 and (half["done"]["runs_m"], half["done"]["strength_m"]) == (340, 0)
    tagged = dplus.week_parts(_week([climb], {1: {"session_id": "climb-stair_machine", "activity_id": 7}}), 100, "2027-03-04")
    assert tagged["done"]["runs_m"] == 100
