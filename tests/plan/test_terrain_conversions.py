"""Conversions and session D+ (2.0.0, V2-4.3, proposal § 4.4): stairs, treadmill and stair machine give the D+ of
the vertical work; a trail workout carries its means, D+ and D-; no flat-equivalent pace above 4 %."""

import pytest

from app.plan import terrain as pt
from app.plan import tracking
from app.terrain.profile import clean

PARIS = clean({"days": {**{str(d): ["flat", "stairs", "treadmill"] for d in range(5)}, "5": ["nature"], "6": ["nature"]},
               "stairs_height_m": 36, "treadmill": {"incline_max_pct": 15}})[0]


def _workout(intensity, duration_s, reps=1, structure="power-hike"):
    return {"id": f"{structure}:{reps}x{duration_s}", "structure": structure, "kind": "Q", "description": "",
            "fit": [{"label": "Warm-up", "duration_s": 600, "intensity": "easy"},
                    {"label": "Work", "duration_s": duration_s, "reps": reps, "intensity": intensity}]}


def test_values_of_the_proposal():
    """1,000 m of 36 m stairs ≈ 28 climbs; 5 km/h at 15 % ≈ 740 m/h; 60 steps/min ≈ 720 m/h."""
    assert pt.stairs_gain(28, 36) == pytest.approx(1008)
    assert pt.treadmill_vertical_m_h(5, 0.15) == pytest.approx(741.7, abs=0.5)
    assert pt.stair_machine_m_h(60) == pytest.approx(720)


def test_no_flat_equivalent_pace_above_four_percent():
    """Grades up to 4 % keep a flat-equivalent pace; steeper ones are run by heart rate or effort."""
    assert pt.flat_equivalent_allowed(0.04) and not pt.flat_equivalent_allowed(0.05)


def test_treadmill_power_hike_of_the_paris_week():
    """Power hike 60' on a 15 % treadmill ≈ 740 m D+ and no D-; the workout says to go by effort, not pace."""
    w = _workout("power_hike", 3600)
    pt.add_vertical(w, frozenset({"flat", "stairs", "treadmill"}), PARIS)
    assert w["means"] == "treadmill" and w["gain_m"] == 740 and w["descent_m"] == 0
    assert "heart rate or effort" in w["description"]


def test_stair_reps_count_whole_flights():
    """12 stair reps of 1'30 on 36 m stairs: one flight per rep, 12 × 36 ≈ 430 m D+, walked down (D- = D+)."""
    w = _workout("stairs", 90, 12, "stair-reps")
    pt.add_vertical(w, frozenset({"stairs"}), PARIS)
    assert w["means"] == "stairs" and w["gain_m"] == w["descent_m"] == 430
    assert "12 climbs of your 36 m stairs" in w["description"]


@pytest.mark.parametrize("rep_s, reps", [(45, 20), (60, 15), (90, 12), (150, 6)])
@pytest.mark.parametrize("height", [None, 6, 20, 36, 60])
def test_stairs_keep_a_plausible_climbing_speed(rep_s, reps, height):
    """Whatever the staircase and the length of the reps, the D+ is that of hard stair climbing (1,300 m an hour),
    within 20 %: a rep shorter than the staircase does not count a whole flight."""
    w = _workout("stairs", rep_s, reps, "stair-reps")
    pt.add_vertical(w, frozenset({"stairs"}), clean({**PARIS, "stairs_height_m": height})[0])
    assert w["climb_m_h"] == pytest.approx(pt.STAIRS_RATE_M_H, rel=0.2)


def test_preferred_means_and_descent_work():
    """Uphill work goes to trails before the treadmill; downhill reps climb back up (D+ = D-); a flat day without the
    preferred means falls back to the first allowed one; no vertical block: nothing added."""
    up = _workout("uphill_z4", 60, 10, "uphill-short")
    assert pt.means_for(up, frozenset({"nature", "treadmill"})) == "nature"
    assert pt.means_for(up, frozenset({"treadmill"})) == "treadmill"
    down = _workout("downhill", 60, 8, "downhill-reps")
    pt.add_vertical(down, frozenset({"nature"}), PARIS)
    assert down["gain_m"] == down["descent_m"] == 200
    flat = {"id": "sub-time:5x360", "fit": [{"duration_s": 360, "reps": 5, "intensity": "threshold"}]}
    pt.add_vertical(flat, None, None)
    assert "gain_m" not in flat


def test_indoor_zero_is_not_a_short_vertical():
    """A treadmill workout whose run recorded 0 m D+ is not flagged short (treadmills do not record climbing)."""
    session = {"means": "treadmill", "gain_m": 740, "descent_m": 0}
    assert tracking.session_vertical(session, {"gain_m": 0}) is None
    assert tracking.session_vertical({"means": "nature", "gain_m": 500}, {"gain_m": 0})["gain"]["short"]


def test_session_text_names_the_terrain_values_behind_it():
    """The D+ sentence says which terrain values set it: treadmill incline, stairs height (or the assumed one), longest
    climb on trails; a default profile says the D+ rests on default rates."""
    tm = _workout("power_hike", 3600)
    pt.add_vertical(tm, frozenset({"treadmill"}), PARIS)
    assert "Set at your max incline, 15 %." in tm["description"]
    stairs = _workout("stairs", 90, 12, "stair-reps")
    pt.add_vertical(stairs, frozenset({"stairs"}), clean({**PARIS, "stairs_height_m": None})[0])
    assert "Stairs height not set: 20 m assumed." in stairs["description"]
    hill = _workout("uphill_z4", 60, 10, "uphill-short")
    pt.add_vertical(hill, frozenset({"nature"}), clean({**PARIS, "longest_climb": {"duration_s": 180, "grade_pct": 8}})[0])
    assert "within your longest climb nearby (3 min)" in hill["description"]
    unset = _workout("uphill_z4", 60, 10, "uphill-short")
    pt.add_vertical(unset, None, None)
    assert "Terrain not set" in unset["description"]
