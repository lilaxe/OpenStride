"""Trail strength (TS tickets): conversion into climbing work, circuit progression, trail phases, weeks lacking D+."""

from datetime import date

import pytest

from app.plan import urban
from app.plan.generator import build_plan
from app.strength import vertical as sv
from app.strength.library import EXERCISES, SESSIONS
from app.terrain.profile import clean, default_profile


def test_climbing_work_is_reps_times_rise_times_load():
    """60 step-ups on a 35 cm box climb 21 m, 10 % more with 10 % of body weight; a calf raise counts nothing."""
    assert sv.climbing_work([("step-up", 60)]) == pytest.approx(21.0)
    assert sv.climbing_work([("step-up", 60)], load=0.10) == pytest.approx(23.1)
    assert sv.climbing_work([("calf-raise", 60)]) == 0


def test_circuit_grows_from_four_to_eight_sets():
    """Published progression: 4 sets at body weight without jumps, 8 sets with +20 % at the 10th, then steady."""
    first, last = sv.circuit(1), sv.circuit(10)
    assert (first["sets"], first["load"]) == (4, 0.0) and "squat-jump" not in first["exercises"]
    assert (last["sets"], last["load"]) == (8, 0.20) and "squat-jump" in last["exercises"]
    assert sv.circuit(25) == last
    metres = [sv.circuit(n)["climb_m"] for n in range(1, 11)]
    assert metres == sorted(metres) and 80 <= metres[0] <= 110 and 210 <= metres[-1] <= 250


def test_circuit_exercises_are_in_the_library():
    """Every exercise of the circuit, with or without jumps, exists in the Strength tab, as does the session."""
    ids = {e["id"] for e in EXERCISES}
    assert {ex for n in (1, 10) for ex in sv.circuit(n)["exercises"]} <= ids
    assert sv.CIRCUIT_ID in {s["id"] for s in SESSIONS}


def test_converter_values_match_the_rises():
    """The converter of the Strength tab uses the rises of the module and the first and last circuits."""
    c = sv.converter()
    assert c["circuit_m"] == [sv.circuit(1)["climb_m"], sv.circuit(10)["climb_m"]]
    assert {x["rise_m"] for x in c["exercises"]} <= set(sv.RISE_M.values())


# --- in the plan ------------------------------------------------------------------------------

TODAY = date(2026, 12, 21)
HARD = ("Q", "L", "T", "R")
FLAT_WEEK = {**{str(d): ["flat"] for d in range(5)}, "5": ["road_hills"], "6": ["road_hills"]}


@pytest.fixture(scope="module")
def plans():
    """Trail M plan (50 km, 2,800 m D+) with little terrain, with the default terrain, and the marathon plan."""
    def build(profile, goal="trail-m", **race):
        return build_plan(
            today=TODAY, goal=goal, vdot=48, start_km=45, runs_per_week=5, level="intermediate",
            terrain_profile=profile, race={"id": 1, "name": "Race", "event_date": "2027-05-16", "target": None, **race})

    trail = {"distance_km": 50, "elevation_gain_m": 2800, "elevation_loss_m": 2800, "kind": "trail"}
    flat = clean({"days": FLAT_WEEK, "weekend_gain_m": [100, 200]})[0]
    return {"flat": build(flat, **trail), "default": build(default_profile(), **trail),
            "road": build(None, goal="marathon", distance_km=42.195, kind="road")}


RACE = {"id": 1, "name": "Race", "event_date": "2027-05-16", "target": None, "distance_km": 50,
        "elevation_gain_m": 2800, "elevation_loss_m": 2800, "kind": "trail"}


def _trail(profile, **kw):
    return build_plan(today=TODAY, goal="trail-m", vdot=48, start_km=45, runs_per_week=5, level="intermediate",
                      terrain_profile=profile, race=RACE, **kw)


@pytest.fixture(scope="module")
def city():
    """Same trail race, stairs of 36 m from Monday to Thursday, a treadmill on Friday."""
    days = {**FLAT_WEEK, **{str(d): ["flat", "stairs"] for d in range(4)}, "4": ["flat", "treadmill"]}
    profile = clean({"days": days, "weekend_gain_m": [100, 200], "stairs_height_m": 36,
                     "treadmill": {"incline_max_pct": 15, "decline_max_pct": 0}})[0]
    return {"plan": _trail(profile), "profile": profile}


def _strength(plan):
    return [(w, d, s) for w in plan["weeks"] for d in w["days"] for s in d["sessions"] if s["kind"] == "S"]


def test_trail_plan_uses_trail_strength_and_road_does_not(plans):
    """Build and specific weeks of a trail plan hold the trail muscular endurance, base weeks the heavy leg strength;
    a marathon plan holds neither the trail session nor the circuit."""
    by_phase = {}
    for w, _, s in _strength(plans["default"]):
        by_phase.setdefault(w["phase"], set()).add(s["id"])
    assert "leg-strength" in by_phase["base"]
    assert all("trail-muscular-endurance" in by_phase[p] for p in ("build", "specific"))
    assert "trail-muscular-endurance" not in by_phase["taper"]
    assert not {s["id"] for _, _, s in _strength(plans["road"])} & {"trail-muscular-endurance", sv.CIRCUIT_ID}


def test_weeks_lacking_vertical_get_a_growing_circuit(plans):
    """Weeks under 80 % of their D+ in build and specific get one circuit, harder over time; none in the recovery or
    taper weeks, none with the default terrain (no coverage known)."""
    circuits = [(w, s) for w, _, s in _strength(plans["flat"]) if s["id"] == sv.CIRCUIT_ID]
    assert len(circuits) >= 4 and len({w["index"] for w, _ in circuits}) == len(circuits)
    for w, s in circuits:
        assert w["phase"] in ("build", "specific") and not w.get("recovery_week") and w["vertical"]["coverage"] < 0.8
        assert s["steps"] and "does not count in the D+" in s["description"]
    metres = [s["climb_work_m"] for _, s in circuits]
    assert metres == sorted(metres) and metres[-1] > metres[0]
    assert not any(s["id"] == sv.CIRCUIT_ID for _, _, s in _strength(plans["default"]))


def test_circuit_never_counts_in_the_vertical(plans):
    """The circuit carries no D+ of its own: the coverage of the week stays that of its runs."""
    for w, _, s in _strength(plans["flat"]):
        assert "gain_m" not in s
        if s["id"] == sv.CIRCUIT_ID:
            assert w["vertical"]["placed_m"] < 0.8 * w["vertical"]["gain_m"]


def test_leg_strength_is_as_far_as_possible_from_the_next_hard_run(plans):
    """Of the strength days of a trail week, the leg workout takes the one with the most days before the next hard run."""
    checked = 0
    for w in plans["flat"]["weeks"]:
        hard = {i for i, d in enumerate(w["days"]) if any(s["kind"] in HARD for s in d["sessions"])}
        days = {s["id"]: i for i, d in enumerate(w["days"]) for s in d["sessions"] if s["kind"] == "S"}
        legs = next((i for sid, i in days.items() if sid in (sv.CIRCUIT_ID, "trail-muscular-endurance")), None)
        if legs is None or len(days) < 2 or not hard:
            continue
        other = next(i for i in days.values() if i != legs)
        gap = {i: min(k for k in range(1, 8) if (i + k) % 7 in hard) for i in (legs, other)}
        assert gap[legs] >= gap[other]
        checked += 1
    assert checked >= 4


def test_no_trail_strength_on_or_before_a_long_run(plans):
    """Back-to-back weekends included: no strength on a long-run day nor the day before, no circuit those weeks."""
    seen = 0
    for plan in (plans["flat"], plans["default"]):
        for w in plan["weeks"]:
            longs = {i for i, d in enumerate(w["days"]) if any(s["kind"] == "L" for s in d["sessions"])}
            strength = {i: s for i, d in enumerate(w["days"]) for s in d["sessions"] if s["kind"] == "S"}
            assert not longs & set(strength) and not {i - 1 for i in longs} & set(strength)
            if len(longs) > 1:
                seen += 1
                assert all(s["id"] != sv.CIRCUIT_ID for s in strength.values())
    assert seen


# --- urban trail runner: climbing sessions ------------------------------------------------------


def _climbs(plan):
    return [(w, i, s) for w in plan["weeks"] for i, d in enumerate(w["days"]) for s in d["sessions"] if s.get("climb")]


def test_climbing_sessions_added_only_with_the_means_of_the_day(city, plans):
    """The plan turns easy runs into climbing by itself, on a means ticked for the weekday and never next to a long
    run, two a week at most; none on a terrain without stairs, stair machine or treadmill."""
    found = _climbs(city["plan"])
    assert found and city["plan"]["urban"]["climbs"] == len(found)
    for w, i, s in found:
        assert s["climb"] in city["profile"]["days"][str(i)]
        assert w["phase"] in ("build", "specific") and not w.get("recovery_week")
        near = [x["kind"] for k in (i - 1, i + 1) if 0 <= k < 7 for x in w["days"][k]["sessions"]]
        assert "L" not in near
        assert sum(x is w for x, _, _ in found) <= 2
    assert not _climbs(plans["flat"]) and not _climbs(plans["default"]) and not _climbs(plans["road"])


def test_climbing_sessions_count_in_the_vertical(city):
    """The D+ of the climbing sessions is in the D+ placed of their week, and the planned km are those of the workouts."""
    for w, _, s in _climbs(city["plan"]):
        assert s["gain_m"] > 0
        assert w["vertical"]["placed_m"] >= sum(x["gain_m"] for d in w["days"] for x in d["sessions"] if x.get("climb"))
        assert abs(w["planned_km"] - sum(x.get("total_km", 0) for d in w["days"] for x in d["sessions"])) <= 1


def test_terrain_not_filled_in_reads_the_recent_runs(plans):
    """Without a terrain profile, 5 m of D+ per km in the recent runs brings the circuits but no stairs nor treadmill;
    70 m per km brings nothing; no recent runs, nothing is known and nothing is added."""
    flat, hilly = _trail(default_profile(), recent_gain_per_km=5.0), _trail(default_profile(), recent_gain_per_km=70.0)
    assert flat["urban"]["circuits"] >= 4 and flat["urban"]["climbs"] == 0 and flat["vertical_coverage"]["estimated"]
    assert hilly["urban"]["circuits"] == 0
    assert "urban" not in plans["default"]


def test_stairs_count_the_way_down():
    """30 min of stairs climb about 200 m (whole flights) against 360 m on a stair machine; a treadmill limited to
    5 % is not a climbing means."""
    assert urban.climb_gain("stairs", 30, {"stairs_height_m": 36}) == 220
    assert urban.climb_gain("stair_machine", 30, None) == 360
    low = clean({"days": {"0": ["treadmill"]}, "treadmill": {"incline_max_pct": 5, "decline_max_pct": 0}})[0]
    assert urban.means_of_day(low, "2027-01-04") == []


def test_step_downs_only_under_half_of_the_vertical(plans):
    """Weeks placing less than half of their D+ end the circuit with step-downs, for the descents."""
    for w, _, s in _strength(plans["flat"]):
        if s["id"] == sv.CIRCUIT_ID:
            assert any(x["label"] == "Eccentric step-down" for x in s["steps"]) == (w["vertical"]["coverage"] < 0.5)
