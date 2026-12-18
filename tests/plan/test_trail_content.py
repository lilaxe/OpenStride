"""Trail phase content (2.0.0, V2-3.6): quality table per phase, trail structures per phase and slot (domains),
descent stimulus every 2-3 weeks in the specific block, and long-effort instructions (gut training, night runs,
gear tests)."""

import re
from datetime import date, timedelta

import pytest

from app.plan import trail_content as tc
from app.plan.generator import build_plan
from app.plan.goal_profile import goal_profile

TODAY = date(2026, 12, 14)
DESCENT_STRUCTURES = {"downhill-reps", "downhill-stairs"}


def _plan(goal, km, gain, weeks, runs=5):
    race = {"id": 1, "name": "T", "event_date": (TODAY + timedelta(weeks=weeks, days=6)).isoformat(),
            "distance_km": km, "elevation_gain_m": gain, "elevation_loss_m": gain, "target": None,
            "days_left": weeks * 7, "kind": "trail"}
    return build_plan(today=TODAY, race=race, goal=goal, level="advanced", runs_per_week=runs, start_km=70, vdot=50,
                      longest_recent_run_km=25, prior_km=70)


def _sessions(week, kind):
    return [s for d in week["days"] for s in d["sessions"] if s["kind"] == kind]


@pytest.mark.parametrize("runs", (4, 5, 6))
def test_specific_block_of_an_m_plan(runs):
    """M plan (50 km / 2,500 m): the specific block has climbs at race effort (uphill tempo or long climbs), a power
    hike, and a descent stimulus (descent session or big-descent long run) at least every 3 weeks."""
    weeks = [w for w in _plan("trail-m", 50, 2500, 18, runs)["weeks"] if w["phase"] == "specific"]
    structures = {s.get("structure") for w in weeks for s in _sessions(w, "Q")}
    assert structures & {"uphill-tempo", "uphill-long"} and "power-hike" in structures
    stimulus = [w["index"] for w in weeks
                if (w.get("vertical") or {}).get("big_descent")
                or {s.get("structure") for s in _sessions(w, "Q")} & DESCENT_STRUCTURES]
    bounds = [weeks[0]["index"] - 1, *stimulus, weeks[-1]["index"]]
    assert stimulus and max(b - a for a, b in zip(bounds, bounds[1:])) <= 3


def test_trail_quality_table():
    """Base: flat threshold + hills; build: hills + flat VO2max; specific: hills only; taper: hills reminder."""
    q = goal_profile("trail-l").quality
    assert q["base"] == (["Threshold"], ["Hills"]) and q["build"] == (["Hills"], ["VO2max / MAS"])
    assert q["specific"] == (["Hills"], ["Hills"]) and q["taper"][0] == ["Hills"]


def test_phase_domains_and_descent_cut_off():
    """Base draws climbing power (uphill, stairs); no descent session inside the cut-off nor next to a big descent."""
    class F:
        def __init__(self, index, phase, weeks_to_race, taper_step=None):
            self.index, self.phase, self.weeks_to_race, self.taper_step = index, phase, weeks_to_race, taper_step

    assert tc.hills_domains("trail-l", F(0, "base", 20), "Q2") == (tc.UPHILL, tc.STAIRS)
    assert tc.hills_domains("trail-l", F(10, "specific", 8), "Q1") == (tc.UPHILL,)
    assert tc.hills_domains("trail-l", F(10, "specific", 8), "Q2") == (tc.DESCENT,)
    assert tc.hills_domains("trail-l", F(10, "specific", 8), "Q2", big_descent={9}) == (tc.HIKE,)
    assert tc.hills_domains("trail-l", F(10, "specific", 8), "Q2", last_descent=9) == (tc.HIKE,)
    assert tc.hills_domains("trail-xl", F(10, "specific", 2), "Q2") == (tc.HIKE,)  # 21-day cut-off


def test_long_effort_instructions():
    """Gut training on the specific long efforts with a rising dose (60 -> 90 g/h); a night run and gear tests for an
    L race, no night run for an M race."""
    def notes(plan):
        return [s.get("description", "") for w in plan["weeks"] for s in _sessions(w, "L")]

    long_l = notes(_plan("trail-l", 70, 4700, 22))
    grams = [int(g) for d in long_l for g in re.findall(r"about (\d+) g of carbohydrate", d)]
    assert len(grams) >= 3 and grams == sorted(grams) and grams[0] >= 60 and grams[-1] <= 90
    assert sum("Night run" in d for d in long_l) == 1 and sum("Gear test" in d for d in long_l) >= 1
    assert not any("Night run" in d for d in notes(_plan("trail-m", 50, 2500, 18)))


def test_week_descent_is_a_whole_number():
    """Week D+ / D- targets are whole metres (no "3290.0 m" in a description)."""
    plan = _plan("trail-l", 70, 4700, 22)
    assert all(isinstance(w["vertical"]["descent_m"], int) for w in plan["weeks"] if w.get("vertical"))
    assert not any(".0 m" in s.get("description", "") for w in plan["weeks"] for s in _sessions(w, "L"))
