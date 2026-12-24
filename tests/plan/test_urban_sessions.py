"""Urban trail sessions (2.0.0, V2-4.7): stair ladder, treadmill power hike and pre-fatigued short climbs, with the
stair reps and downhill stairs, are in the library (Workouts tab) and dosed in a Paris-profile plan; pre-fatigue
only when the longest climb nearby lasts under 2 min, treadmill sessions only with a treadmill."""

from collections import Counter
from datetime import date

import pytest

from app.plan import terrain as pt
from app.terrain.profile import clean
from app.workouts.library import LIBRARY_BY_ID
from app.workouts.structures import STRUCTURES_BY_ID
from tests.plan.test_terrain_selection import PARIS, _plan

SHORT_HILL = clean({**PARIS, "road_hills": True, "longest_climb": {"duration_s": 90, "grade_pct": 10},
                    "days": {**PARIS["days"], "1": ["flat", "road_hills"]}})[0]


def _structures(plan):
    return Counter(s.get("structure") for w in plan["weeks"] for d in w["days"] for s in d["sessions"] if s["kind"] == "Q")


def test_urban_sessions_are_in_the_library_with_their_means():
    """The three new structures and their library examples exist (Hills, trail) and need the right means."""
    for sid in ("stair-ladder", "treadmill-hike", "prefatigue-uphill"):
        assert STRUCTURES_BY_ID[sid].category == "Hills" and "trail" in STRUCTURES_BY_ID[sid].goals
    for wid in ("trail-stair-ladder", "trail-treadmill-hike", "trail-prefatigue", "trail-stairs",
                "trail-downhill-stairs"):
        assert wid in LIBRARY_BY_ID and LIBRARY_BY_ID[wid]["category"] == "Hills"
    assert pt.requires({"id": "treadmill-hike:5x480"}) == pt.TREADMILL_ONLY
    assert pt.requires({"id": "stair-ladder:3x5x60"}) == pt.STAIRS_UP


def test_paris_plan_doses_the_urban_sessions():
    """A Paris-profile plan (stairs and treadmill on weekdays) draws stair ladders and treadmill hikes; a ladder's D+
    counts the climbing time of every set."""
    plan = _plan(terrain=PARIS)
    found = _structures(plan)
    assert found["treadmill-hike"] and found["stair-ladder"]
    ladder = next(s for w in plan["weeks"] for d in w["days"] for s in d["sessions"] if s.get("structure") == "stair-ladder")
    block = ladder["fit"][1]
    climbing_h = block["sets"] * block["reps"] * block["duration_s"] / 3600
    assert ladder["gain_m"] == pytest.approx(climbing_h * pt.STAIRS_RATE_M_H, rel=0.15)


def test_prefatigue_only_with_a_short_climb():
    """Pre-fatigued climbs appear with a 90 s climb nearby (Tuesday: that hill only) and not otherwise; on Tuesdays no uphill rep lasts
    longer than the climb."""
    assert not _structures(_plan(terrain=PARIS))["prefatigue-uphill"]
    plan = _plan(terrain=SHORT_HILL)
    assert _structures(plan)["prefatigue-uphill"]
    tuesday = [s for w in plan["weeks"] for d in w["days"] for s in d["sessions"]
                 if s["kind"] == "Q" and date.fromisoformat(d["date"]).weekday() == 1]
    assert any(pt._longest_rep_s(s) for s in tuesday)
    assert all(pt._longest_rep_s(s) <= 90 * pt.CLIMB_MARGIN for s in tuesday if pt.requires(s) == pt.SLOPE)


def test_no_treadmill_session_without_a_treadmill():
    """Without a terrain profile (trails every day) no treadmill hike is drawn."""
    assert not _structures(_plan())["treadmill-hike"]
