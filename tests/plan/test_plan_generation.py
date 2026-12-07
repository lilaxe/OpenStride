"""Generated plans: dosed quality workouts and basic invariants (Help › Plan, stage 7)."""

from datetime import date, timedelta

import pytest

from app.plan import dosing
from app.plan.generator import build_plan
from app.plan.intensity import session_km
from app.workouts.structures import STRUCTURES_BY_ID

TODAY = date(2026, 11, 30)
DIST = {"5k": 5.0, "10k": 10.0, "half": 21.0975, "marathon": 42.195}
PROFILES = [
    ("5k", "intermediate", 4, 35, 50), ("10k", "intermediate", 4, 35, 48), ("10k", "advanced", 6, 65, 58),
    ("half", "intermediate", 5, 40, 50), ("half", "beginner", 3, 25, 40), ("marathon", "advanced", 6, 70, 55),
    ("marathon", "intermediate", 4, 45, 45),
]


def _plan(goal, level, runs, start, vdot, weeks=16, test_races=True):
    race = {"event_date": (TODAY + timedelta(weeks=weeks, days=5)).isoformat(), "name": "x", "distance_km": DIST[goal]}
    return build_plan(today=TODAY, race=race, goal=goal, level=level, runs_per_week=runs, start_km=start, vdot=vdot,
                      target_vdot=vdot + 1, prior_km=start, capacity_km=start, longest_recent_run_km=14,
                      max_week_km=None, quality_delta=0, test_races=test_races, adjust=0)


def _quality(plan):
    return [(w, s) for w in plan["weeks"] for d in w["days"] for s in d["sessions"] if s["kind"] == "Q"]


@pytest.mark.parametrize("goal,level,runs,start,vdot", PROFILES)
def test_dosed_workouts_resolve_and_stay_in_bounds(goal, level, runs, start, vdot):
    """The dosed workouts of a plan resolve to a known structure and stay within its bounds."""
    plan = _plan(goal, level, runs, start, vdot)
    dosed = [s for _, s in _quality(plan) if ":" in s["id"]]
    assert dosed or goal == "5k", "no dosed workout in the plan"
    for s in dosed:
        structure = STRUCTURES_BY_ID[s["id"].split(":")[0]]
        n, rep, sets = dosing.shape_of(s["id"])
        assert structure.n_range[0] <= n <= structure.n_range[1]
        assert structure.sets_range[0] <= sets <= structure.sets_range[1]
        assert rep in structure.reps
        assert dosing.workout_from_id(s["id"])["structure"] == structure.id
        assert sum(session_km(s, vdot, goal).values()) > 0


@pytest.mark.parametrize("goal,level,runs,start,vdot", PROFILES)
def test_same_dosed_variant_not_repeated_in_consecutive_weeks(goal, level, runs, start, vdot):
    """A dosed variant is repeated in consecutive weeks at most 3 times in a plan (race pace of the specific block may recur)."""
    plan = _plan(goal, level, runs, start, vdot)
    last: dict[str, int] = {}
    repeats = 0
    for w, s in _quality(plan):
        if ":" in s["id"] and s["id"] in last and w["index"] - last[s["id"]] <= 1 and w["phase"] != "taper":
            repeats += 1
        last[s["id"]] = w["index"]
    assert repeats <= 3, repeats  # a slowly rising race-pace dose can keep the same size for 3 weeks (granularity of the variants)


@pytest.mark.parametrize("goal,level,runs,start,vdot", PROFILES)
def test_quality_workout_fits_the_weekly_volume(goal, level, runs, start, vdot):
    """Quality workouts stay under 60 % of the weekly volume outside the taper."""
    plan = _plan(goal, level, runs, start, vdot)
    for w in plan["weeks"]:
        qkm = sum(s["total_km"] for d in w["days"] for s in d["sessions"] if s["kind"] == "Q")
        if w.get("target_km") and w["phase"] != "taper":
            assert qkm <= 0.6 * w["target_km"] + 1, (w["index"], qkm, w["target_km"])


def _sessions(plan, kind):
    return [(w, s) for w in plan["weeks"] for d in w["days"] for s in d["sessions"] if s["kind"] == kind]


@pytest.mark.parametrize("goal,level,runs,start,vdot", [p for p in PROFILES if p[0] in ("10k", "half", "marathon")])
def test_test_race_week_has_a_light_quality_workout(goal, level, runs, start, vdot):
    """A test-race week keeps only a light quality workout."""
    plan = _plan(goal, level, runs, start, vdot, weeks=18)
    test_weeks = {w["index"] for w, _ in _sessions(plan, "T")}
    assert test_weeks, "no test race placed"
    by_week: dict[int, list[float]] = {}
    for w, s in _quality(plan):
        by_week.setdefault(w["index"], []).append(s["total_km"])
    for w in plan["weeks"]:
        if w["index"] not in test_weeks:
            continue
        assert len(by_week.get(w["index"], [])) <= 1
        earlier = [w2 for w2 in plan["weeks"] if w2["index"] < w["index"] and not w2["recovery_week"]
                   and not w2["test"] and w2["index"] in by_week]
        if by_week.get(w["index"]) and earlier:  # at most 10 % above the workout of the last load week
            assert by_week[w["index"]][0] <= 1.1 * by_week[earlier[-1]["index"]][0] + 1e-6


@pytest.mark.parametrize("goal,level,runs,start,vdot", [p for p in PROFILES if p[0] in ("10k", "half", "marathon")])
def test_test_races_can_be_disabled(goal, level, runs, start, vdot):
    """With test races disabled no test race is placed."""
    plan = _plan(goal, level, runs, start, vdot, weeks=18, test_races=False)
    assert not _sessions(plan, "T")
    assert not any(w.get("test") for w in plan["weeks"])


@pytest.mark.parametrize("start", [35, 60])
@pytest.mark.parametrize("goal,level,runs,vdot", [("half", "intermediate", 5, 50), ("marathon", "advanced", 5, 55)])
def test_long_runs_carry_race_pace_before_the_specific_block(goal, level, runs, start, vdot):
    """Long runs carry race pace in the build phase and at least twice in the specific phase."""
    plan = _plan(goal, level, runs, start, vdot, weeks=18)
    pace = [w for w, s in _sessions(plan, "L") if (s.get("mp_km") or s.get("rp_km")) and w["phase"] == "build"]
    assert pace, "no race-pace block in the long runs of the build phase"
    specific = [w for w, s in _sessions(plan, "L") if (s.get("mp_km") or s.get("rp_km")) and w["phase"] == "specific"]
    assert len(specific) >= 2


def _domain_phases(plan, domain):
    return [w["phase"] for w, s in _quality(plan)
            if ":" in s["id"] and STRUCTURES_BY_ID[s["id"].split(":")[0]].domain == domain]


def test_marathon_plan_places_the_new_structures_in_their_phases():
    """Marathon plan: short MAS only in base, hills in base or build, race-pace workouts in specific or taper, at least 3 marathon-pace weekday workouts in the specific block."""
    plan = _plan("marathon", "advanced", 5, 60, 55, weeks=18)
    assert set(_domain_phases(plan, "mas_short")) <= {"base"}
    assert set(_domain_phases(plan, "hills")) <= {"base", "build"}
    assert set(_domain_phases(plan, "race_mp")) <= {"specific", "taper"}
    # weekday marathon-pace workouts of the specific block (dosed ones compete with the mixed library entries)
    mp = [s for w, s in _quality(plan) if w["phase"] == "specific" and s.get("mp_km")]
    assert len(mp) >= 3
    assert any(s["id"].startswith("mp-dist:") for s in mp)


@pytest.mark.parametrize("goal,level,runs,start,vdot", [("half", "intermediate", 5, 40, 50), ("half", "advanced", 6, 65, 58)])
def test_no_short_mas_in_the_specific_block(goal, level, runs, start, vdot):
    """No short MAS reps in the specific block."""
    plan = _plan(goal, level, runs, start, vdot, weeks=18)
    assert "specific" not in _domain_phases(plan, "mas_short")


def test_long_run_keeps_its_share_when_the_week_cannot_carry_the_volume():
    """Marathon in 10 weeks, 4 runs, 65 km start: the first week cannot carry its volume (capped easy runs); the long run follows the achieved week (at most 45 %)."""
    race = {"event_date": (TODAY + timedelta(weeks=10)).isoformat(), "name": "x", "distance_km": DIST["marathon"]}
    plan = build_plan(today=TODAY, race=race, goal="marathon", level="beginner", runs_per_week=4, start_km=65, vdot=42,
                      target_vdot=None, prior_km=None, capacity_km=None, longest_recent_run_km=None, max_week_km=None,
                      quality_delta=0, test_races=False, adjust=0)
    week = plan["weeks"][0]
    assert week["long_km"] <= 0.45 * week["planned_km"] + 0.5
