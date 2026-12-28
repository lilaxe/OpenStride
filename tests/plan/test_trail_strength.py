"""Trail strength (TS tickets): D+ equivalent by energy, circuits in turn and their dose, trail phases, weeks lacking D+."""

from datetime import date

import pytest

from app.plan import urban
from app.plan.generator import build_plan
from app.strength import vertical as sv
from app.strength.library import EXERCISES, PLYOMETRICS, SESSIONS
from app.terrain.profile import clean, default_profile


def test_equivalent_follows_the_energy_spent():
    """100 m of D+ cost the energy of about 134 squats, 195 step-ups on a 35 cm box or 513 calf raises; 10 % of body
    weight added gives 10 % more, an exercise without a value nothing."""
    assert [round(100 / sv.EQUIV_M[x]) for x in ("squat-bw", "step-up", "calf-raise")] == [133, 195, 513]
    assert sv.equivalent_m([("squat-bw", 100)], load=0.10) == pytest.approx(1.1 * sv.equivalent_m([("squat-bw", 100)]))
    assert sv.equivalent_m([("plank", 60)]) == 0
    assert sv.step_up_m(0.50) > sv.step_up_m(0.35) > sv.step_up_m(0.20)


def test_circuits_rotate_at_the_same_dose():
    """Three versions in turn, whose full dose is worth about the same D+ and never grows with the rank of the circuit; no
    automatic jumps nor ballast, braking exercises at 3 sets."""
    circuits = [sv.circuit(n) for n in range(1, 13)]
    assert [c["version"] for c in circuits[:4]] == ["climb", "descent", "mixed", "climb"]
    assert all(c["sets"] == sv.MAX_SETS and c["load"] == 0 for c in circuits)
    assert circuits[:3] == circuits[3:6] and all(250 <= c["equiv_m"] <= 350 for c in circuits)
    assert all(x["sets"] == 3 for c in circuits for x in c["exercises"] if x["id"] in sv.BRAKING)
    assert not {x["id"] for c in circuits for x in c["exercises"]} & PLYOMETRICS


def test_circuit_is_sized_by_the_missing_vertical():
    """Size the whole circuit including braking, keeping at least one set."""
    for n in range(1, 13):
        for braking in (False, True):
            c = sv.circuit(n, 150, braking)
            assert sum(x["equiv_m"] for x in c["exercises"]) <= 150
            assert c["load"] == 0
            assert sv.circuit(n, 10, braking)["sets"] == 1


def test_swaps_keep_the_vertical_of_the_exercise():
    """An exercise to swap is worth the same D+ within half a rep, is not already in the circuit and exists in the library."""
    names = {e["id"] for e in EXERCISES}
    for number in range(1, 11):
        c = sv.circuit(number)
        taken = tuple(x["id"] for x in c["exercises"])
        for x in c["exercises"]:
            one_set = x["equiv_m"] / x["sets"]
            for o in sv.swaps(x["id"], x["sets"], one_set, taken, c["load"]):
                rep = sv.EQUIV_M[o["id"]] * (1 + c["load"]) * (2 if o["per_leg"] else 1)
                assert abs(o["reps"] * rep - one_set) <= rep / 2 + 1e-9
                assert o["id"] in names and o["id"] not in taken and o["sets"] == x["sets"]
    assert sv.swaps("step-up", 4, 10.3)


def test_circuit_exercises_are_in_the_library():
    """Every exercise of the three circuits exists in the Strength tab, as does the session."""
    assert {x[0] for items in sv.CIRCUITS.values() for x in items} <= {e["id"] for e in EXERCISES}
    assert sv.CIRCUIT_ID in {s["id"] for s in SESSIONS}


def test_converter_matches_the_equivalents():
    """The converter of the Strength tab gives the values used by the plan, the box formula included."""
    c = sv.converter()
    assert c["kcal_kg_100m"] == pytest.approx(1.00934, abs=1e-5)
    assert round(70 * c["kcal_kg_100m"]) == 71
    assert sv.SQUAT_M / 100 * c["kcal_kg_100m"] * sv.SUBJECTS_KG == pytest.approx(0.50)
    assert all(x["equiv_m"] == round(sv.EQUIV_M[x["id"]], 5) for x in c["exercises"])
    assert c["step_base_m"] + c["step_per_box_m"] * 0.35 == pytest.approx(sv.EQUIV_M["step-up"], abs=0.001)


def test_written_dose_gives_reps_and_metres():
    """"3 × 8-10 per leg" is 54 reps, "3 × 30 s" none; 3 × 15 squats are worth 34 m of D+, a plank nothing."""
    assert [sv.dose_reps(d) for d in ("3 × 8-10 per leg", "15", "3 × 30-60 s", "4 × 30 m", "4 × 4-6 (heavy load, 3 min recovery)",
                                      "3 × 15 straight knee + 3 × 15 bent knee")] == [54, 15, 0, 0, 20, 90]
    assert (sv.dose_equiv_m("squat-bw", "3 × 15"), sv.dose_equiv_m("plank", "40 s")) == (34, 0)


def test_converter_lists_every_climbing_means():
    """Stairs, stair machine and treadmill are always given with their rate, marked when the terrain has them."""
    means = {m["means"]: m for m in urban.climb_means(None)}
    assert set(means) == {"stairs", "stair_machine", "treadmill"} and not any(m["available"] for m in means.values())
    assert means["stair_machine"]["rate_m_h"] == 720 and 730 < means["treadmill"]["rate_m_h"] < 750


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


@pytest.mark.parametrize("cap", [15, 45, 65])
def test_rendered_trail_weeks_respect_effort_cap(city, cap):
    """The weekly cap includes climbs, the second long outing, and dated workouts in the taper."""
    plan = _trail(city["profile"], max_week_km=cap)
    for w in plan["weeks"]:
        if w["race_week"] or w["test"]:
            continue
        sessions = [s for d in w["days"] for s in d["sessions"] if s["kind"] not in ("X", "O")]
        total = sum((s.get("total_km") or 0) + (s.get("gain_m") or 0) / 100 for s in sessions)
        assert total <= cap + 1e-6, (w["index"], total)
        assert w["planned_effort_km"] == round(total)
    if cap == 65:
        assert plan["urban"]["climbs"] and any(s.get("b2b") for w in plan["weeks"] for d in w["days"] for s in d["sessions"])


def test_mountain_trip_days_share_the_weekly_cap(city):
    """Both days of a mountain trip fit within the week even when the requested D+ alone would exceed its cap."""
    profile = {**city["profile"], "trips": [{"start": "2027-03-20", "days": 2, "gain_m": 4000, "place": "Trip"}]}
    plan = _trail(profile, max_week_km=25)
    week = next(w for w in plan["weeks"] if w["monday"] == "2027-03-15")
    assert len([s for d in week["days"] for s in d["sessions"] if s.get("trip")]) == 2
    assert week["planned_effort_km"] <= 25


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


def test_weeks_lacking_vertical_get_circuits_in_turn(plans):
    """Weeks under 80 % of their D+ in build and specific get one circuit, never twice the same version in a row; none in the recovery or
    taper weeks, none with the default terrain (no coverage known)."""
    circuits = [(w, s) for w, _, s in _strength(plans["flat"]) if s["id"] == sv.CIRCUIT_ID]
    assert len(circuits) >= 4 and len({w["index"] for w, _ in circuits}) == len(circuits)
    for w, s in circuits:
        assert w["phase"] in ("build", "specific") and not w.get("recovery_week") and w["vertical"]["coverage"] < 0.8
        assert s["steps"] and all(x["note"] for x in s["steps"]) and "enter the sets done" in s["description"]
    versions = [s["version"] for _, s in circuits]
    assert set(versions) == set(sv.ROTATION) and all(a != b for a, b in zip(versions, versions[1:], strict=False))
    gauges = plans["flat"]["urban"]["gauges"]
    kept = [w for w in plans["flat"]["weeks"] if w["phase"] == "specific" and not w.get("recovery_week") and not w.get("race_week")]
    circuit_m = sum(s["equiv_m"] for w, s in circuits if w in kept)
    assert gauges["phase"] == "specific" and gauges["equiv_m_week"] >= round(circuit_m / len(kept), -1) > 0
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


def test_step_downs_for_limited_descent(plans):
    """Low downhill exposure adds braking work even with enough uphill training."""
    for w, _, s in _strength(plans["flat"]):
        if s["id"] == sv.CIRCUIT_ID:
            assert any(x["label"] == "Eccentric step-down" for x in s["steps"]) == (
                w["vertical"]["descent_coverage"] < 0.5 or s["version"] == "descent")


def test_stairs_take_an_easy_run_and_the_stair_machine_the_strength(city):
    """Stairs on weekdays: easy runs of the weeks short of D+ climb there, the leg strength stays. A stair machine added takes the leg
    strength, without km and with its D+ counted, and leaves the runs on the stairs."""
    def climbs(plan, kind):
        return [s for w in plan["weeks"] for d in w["days"] for s in d["sessions"] if s["kind"] == kind and s.get("climb")]
    days = {d: ["stairs"] if int(d) < 5 else means for d, means in city["profile"]["days"].items()}
    stairs = _trail({**city["profile"], "days": days})
    both = _trail({**city["profile"], "days": {d: [*means, *(["stair_machine"] if int(d) < 5 else [])] for d, means in days.items()}})
    assert climbs(stairs, "E") and not climbs(stairs, "S") and climbs(both, "S")
    assert {s["climb"] for s in climbs(both, "S")} == {"stair_machine"} and {s["climb"] for s in climbs(both, "E")} == {"stairs"}
    assert all(s["gain_m"] and not s.get("total_km") for s in climbs(both, "S"))
    assert both["urban"]["gauges"]["placed_m_week"] > stairs["urban"]["gauges"]["placed_m_week"]


def test_easy_runs_take_the_stairs_before_the_treadmill(city):
    """Both the same day: the easy run climbs on the stairs, which train the descent. The treadmill takes it on the days without stairs."""
    def places(weekdays):
        days = {d: weekdays[int(d)] if int(d) < 5 else means for d, means in city["profile"]["days"].items()}
        weeks = _trail({**city["profile"], "days": days})["weeks"]
        return {s["climb"] for w in weeks for d in w["days"] for s in d["sessions"] if s["kind"] == "E" and s.get("climb")}
    assert places([["stairs", "treadmill"]] * 5) == {"stairs"}
    assert places([["stairs"]] * 4 + [["treadmill"]]) == {"treadmill"}


def test_circuit_uses_remaining_gap_after_climbing(city):
    """Treadmill sessions count before choosing a circuit and its braking exercises, on a terrain without stairs."""
    days = {d: [m for m in means if m != "stairs"] for d, means in city["profile"]["days"].items()}
    circuits = [(w["vertical"], s) for w, _, s in _strength(_trail({**city["profile"], "days": days})) if s["id"] == sv.CIRCUIT_ID]
    assert circuits
    for v, s in circuits:
        assert v["coverage"] < 0.8
        assert s["missing_m"] == v["gain_m"] - v["placed_m"]
        assert s["step_downs"] == (v["descent_coverage"] < 0.5)


def test_ticking_a_circuit_does_not_change_the_next_one():
    """Logged or missed, the circuits before leave the next one at the dose of the D+ its week lacks."""
    from app.plan.placement import circuit_view, refresh_circuits
    for logged in (set(), {f"2027-01-{i:02}" for i in range(1, 4)}):
        days = [{"date": f"2027-01-{i:02}", "sessions": [circuit_view(i, 900)]} for i in range(1, 5)]
        refresh_circuits([{"days": days}], "2027-01-04", 0.8, logged)
        assert days[-1]["sessions"][0] == circuit_view(4, 900)


def test_treadmill_never_counts_as_downhill(city):
    """Identical uphill coverage on stairs and treadmill yields different braking doses after editing."""
    from app.plan.placement import refresh_circuits, trail_strength_view, TRAIL_ENDURANCE_ID

    strength = trail_strength_view(TRAIL_ENDURANCE_ID)
    climb = {"kind": "E", "gain_m": 600, "descent_m": 0}
    v = {"coverage": 0.6, "placed_m": 600, "gain_m": 1000, "descent_m": 1000}
    week = {"phase": "build", "vertical": v, "days": [{"date": "2027-01-05", "sessions": [climb, strength]}]}
    for descent, expected in [(0, True), (600, False)]:
        climb["descent_m"] = descent
        urban._descent_coverage([week], city["profile"])
        refresh_circuits([week], "2027-01-01", 0.8)
        assert strength["step_downs"] == expected


def _circuit_weeks(*circuits):
    """One build week per circuit (planned on its Tuesday), each lacking 900 m of D+."""
    return [{"phase": "build", "vertical": {"coverage": 0.1, "placed_m": 100, "gain_m": 1000},
             "days": [{"date": f"2027-01-{4 + 7 * k + i:02}", "sessions": [c] if i == 1 else []} for i in range(7)]}
            for k, c in enumerate(circuits)]


def test_circuit_moved_by_hand_is_left_alone():
    """The first extra workout of a day has the index 0: it is protected like the next ones."""
    from app.plan.placement import circuit_view, refresh_circuits

    moved = {**circuit_view(1, 300), "extra": 0}
    weeks = _circuit_weeks(dict(moved))
    refresh_circuits(weeks, "2027-01-01", 0.8)
    assert weeks[0]["days"][1]["sessions"] == [moved]


def test_strength_joined_by_a_run_stays_the_circuit():
    """A run dropped on a day of strength chosen by hand makes the strength an added workout: still sized by the D+ missing.
    A planned workout moved to that week keeps its content."""
    from app.plan.placement import TRAIL_ENDURANCE_ID, circuit_view, refresh_circuits, trail_strength_view

    by_hand, moved = {**trail_strength_view(TRAIL_ENDURANCE_ID), "extra": 0, "by_phase": True}, {**trail_strength_view(TRAIL_ENDURANCE_ID), "extra": 0}
    weeks = _circuit_weeks(dict(by_hand), dict(moved))
    refresh_circuits(weeks, "2027-01-01", 0.8)
    assert weeks[0]["days"][1]["sessions"] == [{**circuit_view(1, 900, True), "extra": 0, "by_phase": True}]
    assert weeks[1]["days"][1]["sessions"] == [moved]


def test_circuit_done_on_another_day_of_the_week_counts():
    """Planned on Tuesday, logged on Thursday: the next version comes in turn all the same."""
    from app.plan.placement import circuit_view, refresh_circuits

    weeks = _circuit_weeks(*(circuit_view(n, 900, True) for n in range(1, 5)))
    refresh_circuits(weeks, "2027-01-25", 0.8, {"2027-01-07", "2027-01-14", "2027-01-21"})
    assert weeks[3]["days"][1]["sessions"] == [circuit_view(4, 900, True)]


def test_circuit_done_today_is_not_resized():
    """Logged today or earlier in the week than planned: kept as it was done, and counted."""
    from app.plan.placement import circuit_view, refresh_circuits

    for logged, today in (("2027-01-05", "2027-01-05"), ("2027-01-04", "2027-01-04")):
        done = circuit_view(1, 300)
        weeks = _circuit_weeks(dict(done), circuit_view(2, 900, True))
        refresh_circuits(weeks, today, 0.8, {logged})
        assert weeks[0]["days"][1]["sessions"] == [done]
        assert weeks[1]["days"][1]["sessions"] == [circuit_view(2, 900, True)]


def test_schedule_change_resizes_the_circuit():
    """A change of the week resizes its circuit on the D+ missing now and keeps its version; a circuit saved with the old
    growing dose takes the new one at display."""
    from app.plan.placement import circuit_view, refresh_circuits

    old = {**circuit_view(3, 900), "dose": 1, "equiv_m": 80}
    weeks = _circuit_weeks(circuit_view(1, 900), old)
    weeks[1]["vertical"].update(placed_m=850)
    refresh_circuits(weeks, "2027-01-01", 0.8)
    s = weeks[1]["days"][1]["sessions"][0]
    assert s == circuit_view(3, 150, True) and s["equiv_m"] <= 150


def test_leg_strength_goes_to_the_day_with_a_stair_machine():
    """The leg strength follows the stair machine, Monday or Friday."""
    from app.plan.placement import TRAIL_ENDURANCE_ID, add_strength

    slots = {1: "Q1", 3: "Q2", 6: "L"}
    for day in (0, 4):
        days = {d: [{"kind": "Q"}] if d in slots else [] for d in range(7)}
        add_strength(days, slots, "specific", 1, trail=True, machine={day})
        assert [d for d in days if any(s.get("id") == TRAIL_ENDURANCE_ID for s in days[d])] == [day]


def _on_stair_machine(plan, first="0000", last="9999"):
    return [d["date"] for w in plan["weeks"] for d in w["days"] for s in d["sessions"] if s.get("climb") == "stair_machine" and first <= d["date"] <= last]


def test_no_stair_machine_during_a_break_that_leaves_it_out(city):
    """Injured, strength and bike allowed: the leg strength of the break stays as it is; the machine only counts before and after."""
    profile = {**city["profile"], "days": {str(d): ["stair_machine"] if d < 5 else [] for d in range(7)}}
    days = _on_stair_machine(_trail(profile))
    start, end = days[2], days[4]
    off = {"start": start, "end": end, "cause": "injury", "note": "", "allowed": ["bike", "strength"]}
    assert _on_stair_machine(_trail(profile, interruption=off), start, end) == []


def test_stair_machine_on_another_day_than_the_strength_takes_an_easy_run():
    """The strength cannot move to a machine that is not there that day: an easy run of a machine day climbs instead."""
    def week(strength_day):
        days = [{"date": f"2024-01-0{d + 1}", "sessions": [{"id": urban.TRAIL_ENDURANCE_ID, "kind": "S"}] if d == strength_day else []} for d in range(7)]
        return {"days": days}
    profile = {**default_profile(), "days": {str(d): ["stair_machine"] if d == 1 else [] for d in range(7)}}
    assert [urban._run_means(week(day), {"date": "2024-01-02"}, profile) for day in (3, 1)] == [["stair_machine"], []]
