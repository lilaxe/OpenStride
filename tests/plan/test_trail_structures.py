"""Trail structures (2.0.0, V2-3.5): seven structures dosed by the plan (short and long uphill reps, uphill tempo,
stair reps, power hike, downhill reps, slow downhill stairs), run by HR zone / RPE without a target pace, weighed by
their metabolic cost; an example of each in the Workouts tab; the trail muscular-endurance / eccentric strength
session."""

from datetime import date, timedelta

import pytest

from app.plan import dosing
from app.plan.generator import build_plan
from app.strength.library import EXERCISES, SESSIONS
from app.workouts.library import LIBRARY_BY_ID
from app.workouts.render import render_workout

TRAIL = ("uphill-short", "uphill-long", "uphill-tempo", "stair-reps", "power-hike", "downhill-reps", "downhill-stairs")
EXAMPLES = ("trail-uphill-short", "trail-uphill-long", "trail-uphill-tempo", "trail-stairs", "trail-power-hike",
            "trail-downhill", "trail-downhill-stairs")
TODAY = date(2026, 12, 14)


@pytest.mark.parametrize("structure", TRAIL)
def test_each_structure_has_a_dose_ladder_for_trail_only(structure):
    """At least 3 doses for a trail goal, none for a road goal; work blocks by effort (no pace), with a duration."""
    trail = [v for v in dosing.variants(["Hills"], "trail", "advanced", None, 50, None) if v["structure"] == structure]
    road = [v for g in ("5k", "10k", "half", "marathon")
            for v in dosing.variants(["Hills"], g, "advanced", None, 50, None) if v["structure"] == structure]
    assert len(trail) >= 3 and not road
    work = [b for b in render_workout(trail[0], 50)["blocks"] if b.get("label") not in ("Warm-up", "Cool-down")]
    assert work and all(b["pace_fast_s"] is None and b["total_s"] > 0 for b in work)


def test_trail_efforts_weigh_their_metabolic_cost():
    """HR zone 4-5 uphill weighs more than zone 3, which weighs more than a power hike or slow downhill stairs."""
    w = dosing.intensity_weight
    assert w("uphill_z4") > w("uphill_z3") > w("power_hike") > w("downhill_slow")


@pytest.mark.parametrize("wid", EXAMPLES)
def test_workouts_tab_example_of_each_structure(wid):
    """Each structure has an example in the library (shown and drawn in the Workouts tab), never drawn by a plan."""
    w = LIBRARY_BY_ID[wid]
    assert w["goals"] == ["trail"] and w.get("phases") == ()
    assert render_workout(w, 50)["total_s"] > 0


def test_trail_plan_draws_trail_structures_and_road_plans_none():
    """A 70 km / 4,700 m plan draws at least 3 different trail structures; a half-marathon plan none."""
    def plan(race, goal):
        return build_plan(today=TODAY, race=race, goal=goal, level="advanced", runs_per_week=6, start_km=90, vdot=50,
                          longest_recent_run_km=28, prior_km=100)

    def structures(p):
        return {s.get("structure") for w in p["weeks"] for d in w["days"] for s in d["sessions"]} & set(TRAIL)

    day = (TODAY + timedelta(weeks=22, days=6)).isoformat()
    trail = plan({"id": 1, "name": "T", "event_date": day, "distance_km": 70, "elevation_gain_m": 4700,
                  "target": None, "days_left": 160, "kind": "trail"}, "trail-l")
    road = plan({"id": 1, "name": "H", "event_date": day, "distance_km": 21.0975, "target": None, "days_left": 160},
                "half")
    assert len(structures(trail)) >= 3 and not structures(road)


def test_trail_strength_session():
    """The trail muscular-endurance / eccentric session lists step-ups, slow step-downs and eccentric squats."""
    ids = {e["id"] for e in EXERCISES}
    session = next(s for s in SESSIONS if s["id"] == "trail-muscular-endurance")
    items = [i for i, _ in session["items"]]
    assert {"step-up", "step-down", "eccentric-squat"} <= set(items) and set(items) <= ids
