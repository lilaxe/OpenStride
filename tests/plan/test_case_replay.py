"""Case replay (2.0.0, V2-5.6; proposal § 1.3 and § "Case replay test"): the Hautacam season (70 km / 4,746 m D+,
30/05/2026, Paris terrain profile, trail result of an earlier race, interruption at D-39) rebuilt on a seeded temporary
database with synthetic activities only (tests/plan/_case_replay_scenario.py), one test per lesson of the reference
case; plus the worked example § 4.10 (c) (the Paris peak week of an L race). Examples (a) and (b) are tests of
test_season_dose.py (V2-5.1) and test_spacing.py (the race-spacing check)."""

from datetime import date, timedelta
from statistics import median

import pytest

from app.plan import terrain as pt
from app.terrain.profile import clean
from tests.fitness.conftest import run_scenario

RACE = date(2026, 5, 30)
RACE_GAIN_M = 4746
ACTUAL_S = 12 * 3600 + 15 * 60
CASE_MEDIAN_GAIN_M = 880  # median weekly D+ of weeks 20-7 before the race in the case study (data)


@pytest.fixture(scope="module")
def replay(tmp_path_factory):
    pytest.importorskip("sqlalchemy")
    return run_scenario("tests/plan/_case_replay_scenario.py", tmp_path_factory.mktemp("case_replay_db"),
                        OPENSTRIDE_FROZEN_DATE="2026-01-12")


def _sessions(weeks, kinds=None):
    for w in weeks:
        for d in w["days"]:
            for s in d["sessions"]:
                if kinds is None or s["kind"] in kinds:
                    yield w, d["date"], s


def _specific(weeks):
    return [w for w in weeks if w["phase"] == "specific"]


def _loaded(weeks):
    """Weeks without recovery, race or taper."""
    return [w for w in weeks if w["phase"] != "taper" and not w["recovery_week"]]


# --- Lesson 1: vertical too low and irregular -> weekly D+ channel with a target ----------------------------------

def test_lesson_1_weekly_vertical_is_regular_and_reaches_the_specific_target(replay):
    """Every loaded week of the specific block targets at least 60 % of the race D+ (the case: median 880 m a week,
    19 %), the base median is above the case's, the weekly D+ never jumps more than 25 % above the best of the three
    previous weeks. The terrain (Paris) places 73 % of the specific D+ with the usual workouts: the climbing sessions
    the plan adds bring it above the 80 % advised, and the D+ still missing is stated."""
    weeks = replay["plan"]["weeks"]
    spec = _loaded(_specific(weeks))
    assert spec and all(w["vertical"]["gain_m"] >= 0.6 * RACE_GAIN_M for w in spec)
    early = [w["vertical"]["gain_m"] for w in weeks if w["weeks_to_race"] >= 7]
    assert median(early) > CASE_MEDIAN_GAIN_M
    gains = [w["vertical"]["gain_m"] for w in weeks]
    for i, g in enumerate(gains[1:], start=1):
        assert g <= 1.25 * max(gains[max(0, i - 3):i])
    cov = replay["coverage"]
    block = next(b for b in cov["blocks"] if b["phase"] == "specific")
    assert 0.8 <= block["coverage"] < 1 and "alert" not in cov
    assert block["missing_per_week_m"] > 0


# --- Lesson 2: road quality in the specific window -> phase content of the trail goal ------------------------------

def test_lesson_2_specific_block_quality_is_uphill_and_power_hike_not_flat_speed(replay):
    """From 10 weeks out, the quality sessions of loaded weeks are vertical work (power hike, uphill tempo or reps,
    stairs) on stairs or the treadmill (Paris weekdays, no road hills); flat speed (VO2max, threshold) is at most one
    session a week, and none in the case's weeks 9-6 window."""
    weeks = replay["plan"]["weeks"]
    spec = _loaded(_specific(weeks))
    quality = [(w, s) for w, _, s in _sessions(spec, {"Q"})]
    assert quality
    for w, s in quality:
        assert s["category"] == "Hills" and s["means"] in ("stairs", "treadmill"), (w["monday"], s)
    names = " ".join((s["name"] or "").lower() for _, s in quality)
    assert "power hike" in names and "uphill" in names
    assert all(sum(1 for _, _, s in _sessions([w], {"Q"}) if s["category"] != "Hills") <= 1 for w in spec)


# --- Lesson 3: specific load late and in spikes -> shock weekends scheduled, ramps ---------------------------------

def test_lesson_3_shock_weekends_are_scheduled_and_never_late_or_after_a_gap(replay):
    """The three trips of the profile (D-42, D-28, D-14): only the first is a shock weekend (the others are less than
    3 weeks after it or in the last 21 days: easy outings); the biggest week is a shock week at least 5 weeks out,
    followed by a lighter week (at most 80 % of it); no week of the last 4 weeks exceeds 90 % of the biggest."""
    weeks = replay["plan"]["weeks"]
    trips = [t for w in weeks for t in (w["trips"] or [])]
    shocks = [t for t in trips if t["shock"]]
    assert [t["place"] for t in shocks] == ["Pyrenees"] and len(trips) == 3
    assert all((RACE - date.fromisoformat(t["start"])).days > 21 for t in shocks)
    assert all("easy outing" in t["reason"] for t in trips if not t["shock"])
    peak = max(weeks, key=lambda w: w["planned_hours"])
    assert peak["weeks_to_race"] >= 5 and any(t["shock"] for t in peak["trips"] or [])
    after = next(w for w in weeks if w["monday"] == (date.fromisoformat(peak["monday"]) + timedelta(weeks=1)).isoformat())
    assert after["planned_hours"] <= 0.8 * peak["planned_hours"]
    assert all(w["planned_hours"] <= 0.9 * peak["planned_hours"] for w in weeks if w["weeks_to_race"] <= 4)
    assert all(not any(s.get("shock") for _, _, s in _sessions([w])) for w in weeks if w["weeks_to_race"] <= 3)
    # an easy outing outside the last 21 days keeps the week's long run: the week is not gutted
    outing = next(w for w in weeks if any(not t["shock"] and "previous shock" in t["reason"] for t in w["trips"] or []))
    assert outing["planned_hours"] >= 0.75 * median(w["planned_hours"] for w in _loaded(weeks) if w["weeks_to_race"] > 4)


# --- Lesson 4: no long rehearsal -> longest effort by category, in time -------------------------------------------

def test_lesson_4_longest_effort_is_6_to_8_hours_and_not_in_the_last_three_weeks(replay):
    """The longest effort of the L plan lasts 6-8 h (the category's range; the case's longest was 6 h 08), comes at
    least 5 weeks before the race, and no long run is longer than 8 h; the plan also has a back-to-back weekend."""
    weeks = replay["plan"]["weeks"]
    longs = [(w, d, s) for w, d, s in _sessions(weeks, {"L"})]
    w, day, longest = max(longs, key=lambda x: x[2]["total_s"])
    assert 6 * 3600 <= longest["total_s"] <= 8 * 3600
    assert (RACE - date.fromisoformat(day)).days >= 35
    assert any(s.get("b2b") for _, _, s in longs)


# --- Lesson 5: descent left to chance -> D- channel and descent schedule --------------------------------------------

def test_lesson_5_descent_is_a_channel_with_a_primer_then_a_stimulus_every_few_weeks(replay):
    """Each loaded week carries its planned D-; weeks with a big descent start 12 weeks out (primer) and then follow
    every 3 weeks at most; weekday downhill stairs (D- equal to their D+) are in the specific block (Paris)."""
    weeks = replay["plan"]["weeks"]
    assert all(w["vertical"]["descent_m"] > 0 for w in _loaded(weeks))
    big = [w["weeks_to_race"] for w in weeks if w["vertical"].get("big_descent")]
    assert big and max(big) >= 10 and min(big) <= 3
    assert all(a - b <= 3 for a, b in zip(big, big[1:], strict=False))
    downhill = [s for _, _, s in _sessions(_specific(weeks), {"Q"}) if "downhill stairs" in (s["name"] or "")]
    assert downhill and all(s["descent_m"] == s["gain_m"] > 0 and s["means"] == "stairs" for s in downhill)


# --- Lesson 6: interruption not modelled -> interruption mode --------------------------------------------------------

def test_lesson_6_interruption_at_d_minus_39_decides_finish_or_shorter_course(replay):
    """A break declared 39 days before the race (14 days, stairs, treadmill walking, bike): the update preview holds
    "finish goal or shorter course" with the L minimum and a 3-week return ramp from 65 %."""
    it = replay["decision"]
    assert it["start"] == (RACE - timedelta(days=39)).isoformat() and it["break_days"] == 14
    d = it["decision"]
    assert d["outcome"] == "finish_or_shorter" and d["facts"]["days_to_race"] == 39 and d["facts"]["category"] == "L"
    assert d["facts"]["minimum"] == {"hours_per_week": 9.0, "weeks": 6}
    assert it["ramp"] == {"start_share": 0.65, "weeks": 3}


def test_lesson_6_cross_training_replaces_runs_and_the_return_is_ramped(replay):
    """During the break only cross-training in the allowed modes (no run, no strength); the days before it keep the
    kinds, means and (within 5 %) the durations of the saved plan without a break; the week of the return carries
    less than 80 % of the same week of the plan without it."""
    base, plan = replay["saved"]["weeks"], replay["interrupted"]["weeks"]
    start, end = RACE - timedelta(days=39), RACE - timedelta(days=26)
    inside = [(d, s) for _, d, s in _sessions(plan) if start.isoformat() <= d <= end.isoformat()]
    assert inside and all(s["kind"] == "X" and s["mode"] in ("stairs", "treadmill_walk", "bike") for _, s in inside)
    before_b = [(d, s) for _, d, s in _sessions(base) if d < start.isoformat()]
    before_p = [(d, s) for _, d, s in _sessions(plan) if d < start.isoformat()]
    assert [(d, s["kind"], s["means"], s["category"]) for d, s in before_b] == [(d, s["kind"], s["means"], s["category"])
                                                                              for d, s in before_p]
    assert all(abs(a["total_s"] - b["total_s"]) <= 0.05 * a["total_s"] for (_, a), (_, b) in zip(before_b, before_p, strict=True))
    back = end + timedelta(days=1)
    back -= timedelta(days=back.weekday())  # Monday of the week of the return
    b = next(w for w in base if w["monday"] == back.isoformat())
    p = next(w for w in plan if w["monday"] == back.isoformat())
    assert p["planned_hours"] < 0.8 * b["planned_hours"]


def test_lesson_6_indoor_sessions_carry_their_vertical(replay):
    """Stairs and treadmill sessions, planned or cross-training, carry a D+ (not 0 m); a bike ride has none."""
    for plan in (replay["plan"], replay["interrupted"]):
        for _, _, s in _sessions(plan["weeks"], {"Q", "X"}):
            if s["means"] in ("stairs", "treadmill") or s["mode"] in ("stairs", "treadmill_walk"):
                assert s["gain_m"] and s["gain_m"] > 0, s
            if s["mode"] == "bike":
                assert not s["gain_m"]
    modes = {s["mode"] for _, _, s in _sessions(replay["interrupted"]["weeks"], {"X"})}
    assert {"stairs", "treadmill_walk", "bike"} <= modes


# --- Trail estimate (V2-5.3) on the replay's history -----------------------------------------------------------------

def test_trail_estimate_with_the_earlier_race_contains_the_actual_time(replay):
    """One earlier trail race (39.7 km / 2,959 m, 6 h 19) in the history: with the default exponent the plan gives a
    range and says the exponent is the default; with the case's exponent 1.26 the range contains the 12 h 15 and the
    middle is within 5 minutes of it."""
    default = replay["estimate"]
    assert default["kind"] == "range" and default["exponent"]["source"] == "default" and default["category"] == "L"
    est = replay["estimate_126"]
    assert est["exponent"]["value"] == 1.26
    assert est["low_s"] < ACTUAL_S < est["high_s"] and abs(est["mid_s"] - ACTUAL_S) < 300


# --- Worked example § 4.10 (c): Paris profile, peak week of an L race ---------------------------------------------------

def test_example_c_paris_peak_week_places_about_70_percent_of_3000_m():
    """The Tuesday stairs (12 climbs of 36 m, ~430 m), Thursday treadmill power hike (60 min at 15 %, ~740 m), Saturday
    long run (~600 m) and Sunday back-to-back (~350 m) place about 2,100 m of a 3,000 m target: coverage ~70 %, and the
    plan then names a trip or shock weekend 5-6 weeks out as the first substitute (examples (a) and (b): see
    test_season_dose.py and test_spacing.py)."""
    stairs = pt.stairs_gain(12, 36)
    hike = round(pt.treadmill_vertical_m_h(5.0, 0.15), -1)
    assert stairs == 432 and hike == 740
    day = lambda i, s: {"date": (date(2026, 4, 13) + timedelta(days=i)).isoformat(), "sessions": s}  # noqa: E731
    week = {"days": [day(0, []), day(1, [{"kind": "Q", "gain_m": stairs}]), day(2, [{"kind": "E", "total_s": 3000}]),
                     day(3, [{"kind": "Q", "gain_m": hike}]), day(4, []), day(5, [{"kind": "L", "gain_m": 600}]),
                     day(6, [{"kind": "L", "gain_m": 350, "b2b": True}])]}
    profile = clean({"days": {**{str(d): ["flat", "stairs", "treadmill"] for d in range(5)}, "5": ["nature"],
                              "6": ["nature"]}})[0]
    placed = pt.week_placed(week, profile)
    assert 2050 <= placed <= 2150 and 0.68 <= placed / 3000 <= 0.72
    assert "shock weekend" in pt.substitutes(profile, date(2026, 5, 30))[0]
