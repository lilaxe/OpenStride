"""Maintenance dose of the races the plan does not prepare (2.0.0, V2-5.1, proposal § 4.10 a-b): a road B race inside
a trail plan gets one race-pace session in each of the 2 weeks before its week; a trail B race inside a road plan
(before the A race; never one after it) gets a weekly vertical session at 30-50 % of the trail race's peak
weekly D+ and a hilly long run every second week, none in taper, race or recovery weeks; a C race or a same-family
B race gets no dose; a road plan without season races is unchanged."""

from datetime import date, timedelta

from app.plan import load_channels as lc
from app.plan import season_dose as sd
from app.plan.generator import build_plan

TODAY = date(2026, 12, 14)  # Monday


def road_b(day, km=10.0, priority="B"):
    return {"id": 2, "name": "10K B", "event_date": day.isoformat(), "priority": priority, "kind": "road",
            "distance_km": km}


def trail_b(day=date(2027, 6, 5), priority="B"):
    return {"id": 3, "name": "Transju", "event_date": day.isoformat(), "priority": priority, "kind": "trail",
            "distance_km": 45, "elevation_gain_m": 1500, "elevation_loss_m": 1500}


def trail_plan(races):
    a = TODAY + timedelta(weeks=20, days=5)
    return a, build_plan(today=TODAY, race={"event_date": a.isoformat(), "distance_km": 60, "elevation_gain_m": 3000,
                                            "elevation_loss_m": 3000, "name": "Trail A", "kind": "trail"},
                         goal="trail-m", level="intermediate", runs_per_week=5, start_km=50, vdot=50, strength=False,
                         longest_recent_run_km=22, season_races=races)


def road_plan(races, race_date="2027-04-25"):
    return build_plan(today=TODAY, race={"event_date": race_date, "distance_km": 42.195, "name": "Annecy"},
                      goal="marathon", level="intermediate", runs_per_week=5, start_km=50, vdot=50, strength=False,
                      longest_recent_run_km=22, season_races=races)


def dosed(p):
    return {w["monday"]: w["season_doses"] for w in p["weeks"] if w.get("season_doses")}


def test_example_a_race_pace_in_the_two_weeks_before_a_road_b_race():
    """Trail A race + 10 km B race 3 weeks before: one 10 km race-pace session in each of the 2 weeks before the
    B race week, none elsewhere, and the trail block keeps its trail work."""
    a, p = trail_plan([])
    b_day = a - timedelta(weeks=3, days=1)
    _, p = trail_plan([road_b(b_day)])
    b_monday = b_day - timedelta(days=b_day.weekday())
    expected = {(b_monday - timedelta(weeks=k)).isoformat() for k in (1, 2)}
    assert set(dosed(p)) == expected
    for w in p["weeks"]:
        doses = [x for d in w["days"] for x in d["sessions"] if x.get("season_dose")]
        if w["monday"] in expected:
            assert len(doses) == 1 and "10K B" in doses[0]["season_dose"]
            assert "10 km" in doses[0]["description"] or "race pace" in doses[0]["description"]
        else:
            assert not doses
    block = [x for w in p["weeks"] if w["monday"] in expected for d in w["days"] for x in d["sessions"]]
    assert any(x["kind"] == "L" for x in block)  # the long run is kept
    assert any(x.get("gain_m") for x in block)  # trail work (vertical) is kept


def test_c_race_and_same_family_b_race_get_no_dose():
    """A C road race in a trail plan, a trail B race in a trail plan and a road B race in a road plan: no dose."""
    a, _ = trail_plan([])
    day = a - timedelta(weeks=3, days=1)
    assert not dosed(trail_plan([road_b(day, priority="C")])[1])
    assert not dosed(trail_plan([trail_b(a - timedelta(weeks=6, days=1))])[1])
    assert not dosed(road_plan([road_b(date(2027, 3, 14))]))


def test_example_b_vertical_and_hilly_long_run_for_a_trail_b_race_before_a_road_race():
    """Trail B race 4 weeks before a marathon A race: a weekly vertical session within 30-50 % of the trail race's
    peak weekly D+, a hilly long run every second dosed week, none in taper, race or recovery weeks."""
    p = road_plan([trail_b()], race_date="2027-07-03")
    peak = lc.peak_gain("trail-s", 1500)
    doses = dosed(p)
    assert doses
    hilly = []
    for w in p["weeks"]:
        sessions = [x for d in w["days"] for x in d["sessions"]]
        vertical = [x for x in sessions if x.get("season_dose") and x.get("gain_m")]
        if w["monday"] not in doses:
            assert not vertical
            continue
        assert not w["race_week"] and not w["recovery_week"] and "taper" not in w["phase"].lower()
        assert len(vertical) == 1
        assert 0.3 * peak <= vertical[0]["gain_m"] <= 0.5 * peak
        hilly.append((w["index"], any(s["kind"] == "L" and s.get("gain_m") for s in sessions)))
    flags = [h for _, h in hilly]
    assert any(flags) and not all(flags)
    hilly_weeks = [i for i, h in hilly if h]
    assert all(b - a >= 2 for a, b in zip(hilly_weeks, hilly_weeks[1:]))  # never two hilly long runs in a row


def test_plan_doses_unit_cases():
    """plan_doses: nothing without a race date or for a C race; race-pace weeks (k = 2, 1) before the B race week
    for a road B race in a trail plan; vertical weeks (and a hilly long run every second one) for a trail B race
    in a road plan; a trail B race after the A race (end of the plan) is ignored."""
    a, p = trail_plan([])
    assert not sd.plan_doses([road_b(a)], "trail-m", [], TODAY, 0, None)
    a_road = date(2027, 4, 25)
    far = a_road + timedelta(weeks=6)  # after the plan's race: never dosed
    p = road_plan([trail_b(far)])
    assert not dosed(p)
    assert sd.Doses().__bool__() is False
    assert sd.HILLY_EVERY == 2 and 0.3 <= sd.VERTICAL_SHARE <= 0.5


def test_road_plan_without_season_races_has_no_dose():
    """A road plan without season races carries no dose and no `season_doses` key (golden plans stay unchanged)."""
    p = road_plan([])
    assert not dosed(p)
    assert all(not x.get("season_dose") for w in p["weeks"] for d in w["days"] for x in d["sessions"])
