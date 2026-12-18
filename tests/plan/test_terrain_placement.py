"""Terrain-aware placement (2.0.0, V2-4.4): the long run and the vertical workouts go to days whose means fit; the
Paris week of the proposal (§ 4.10 c) is reproduced; mountain trips become shock weekends (A § 3 rules) or easy
outings."""

from datetime import date, timedelta

from app.plan import terrain as pt
from app.terrain.profile import clean
from tests.plan.test_terrain_selection import PARIS, _plan

PARIS_TRIPS = clean({**PARIS, "trips": [{"start": "2027-04-24", "days": 2, "place": "Chamonix", "gain_m": 3000},
                                        {"start": "2027-05-01", "days": 2, "place": "Alps", "gain_m": 2000},
                                        {"start": "2027-05-22", "days": 2, "place": "Vosges", "gain_m": 1500}]})[0]


def _sessions(week):
    return {date.fromisoformat(d["date"]).weekday(): d["sessions"] for d in week["days"]}


def test_template_moves_to_the_days_whose_means_fit():
    """Long run moved from Sunday to the only trail day (Saturday); quality workouts moved off flat-only days to days
    with stairs or a treadmill; the default profile and days chosen by the user are kept."""
    profile = clean({"days": {"0": ["flat"], "1": ["flat"], "2": ["stairs"], "3": ["flat"], "4": ["treadmill"],
                              "5": ["nature"], "6": ["flat"]}})[0]
    tpl = {0: "E", 1: "Q1", 3: "Q2", 4: "E", 6: "L"}
    moved = pt.terrain_template(tpl, profile)
    assert moved[5] == "L" and {d for d, k in moved.items() if k in ("Q1", "Q2")} == {2, 4}
    assert pt.terrain_template(tpl, None) == tpl and pt.terrain_template(tpl, profile, True, True) == tpl


def test_paris_peak_week_of_the_proposal():
    """Paris profile, L race, back-to-back weeks: quality workouts on weekdays on stairs or the treadmill with their D+,
    long run on Saturday then the second day on Sunday, both in the forest."""
    plan = _plan(terrain=PARIS)
    b2b = [w for w in plan["weeks"] if any(s.get("b2b") for d in w["days"] for s in d["sessions"])]
    assert b2b
    for w in b2b:
        days = _sessions(w)
        assert any(s["kind"] == "L" and not s.get("b2b") for s in days[5])
        assert any(s.get("b2b") for s in days[6])
        quality = [s for d in range(5) for s in days[d] if s["kind"] == "Q"]
        assert quality and all(s.get("means") in ("stairs", "treadmill") and s.get("gain_m") for s in quality
                               if s.get("category") == "Hills")


def test_mountain_trips_become_shock_weekends_or_easy_outings():
    """A trip far enough from the race is a shock weekend: long days at low intensity carrying the trip's D+, which
    replace the week's long run; no quality the day before, rest the day after, no quality the next day. A trip
    less than 3 weeks after it, or in the last 21 days, is an easy outing (only instead of a planned run)."""
    plan = _plan(terrain=PARIS_TRIPS)
    trips = {t["place"]: t for w in plan["weeks"] for t in w.get("trips", [])}
    assert trips["Chamonix"]["shock"] and not trips["Alps"]["shock"] and not trips["Vosges"]["shock"]
    by_date = {d["date"]: d["sessions"] for w in plan["weeks"] for d in w["days"]}
    sat, sun = by_date["2027-04-24"], by_date["2027-04-25"]
    assert [s.get("trip") for s in sat + sun] == ["Chamonix", "Chamonix"]
    assert sat[0]["gain_m"] > sun[0]["gain_m"] > 0 and sat[0]["gain_m"] + sun[0]["gain_m"] >= 2900
    week = [d for w in plan["weeks"] for d in w["days"] if "2027-04-19" <= d["date"] <= "2027-04-25"]
    assert sum(1 for d in week for s in d["sessions"] if s["kind"] == "L" and not s.get("trip")) == 0
    assert not any(s["kind"] == "Q" for s in by_date["2027-04-23"])
    assert not any(s["kind"] in ("Q", "E", "L") for s in by_date["2027-04-26"])
    assert not any(s["kind"] == "Q" for s in by_date["2027-04-27"])
    vosges = [s for day in ("2027-05-22", "2027-05-23") for s in by_date[day] if s.get("trip") == "Vosges"]
    assert all(s["gain_m"] <= pt.TRIP_EASY_HOURS * pt.EASY_OUTING_M_H for s in vosges)


def test_shock_day_is_capped_by_the_long_effort_step():
    """The first day of a shock weekend does not exceed the longest effort placed before it by more than the step."""
    plan = _plan(terrain=PARIS_TRIPS)
    before = [s["trail_hours"] for w in plan["weeks"] for d in w["days"] for s in d["sessions"]
              if s["kind"] == "L" and s.get("trail_hours") and not s.get("trip") and d["date"] < "2027-04-24"]
    sat = next(s for w in plan["weeks"] for d in w["days"] for s in d["sessions"] if d["date"] == "2027-04-24")
    assert sat["total_s"] / 3600 <= max(before) * 1.2 + 0.1


def test_trips_outside_the_plan_or_after_the_race_are_ignored():
    """Trips before the first week or from race day on are not part of the plan."""
    race = date(2027, 5, 31)
    profile = clean({**PARIS, "trips": [{"start": "2026-11-01", "days": 1}, {"start": "2027-05-31", "days": 1}]})[0]
    assert pt.classify_trips(profile, race, date(2026, 12, 14)) == []
    assert pt.classify_trips(profile, race - timedelta(days=400), date(2026, 12, 14)) == []


def test_easy_outing_on_the_long_run_day_keeps_the_long_run():
    """An easy outing (trip less than 3 weeks after a shock weekend) on the day of the week's long run keeps the
    long run's duration: the week stays within 10 % of the same plan without that trip."""
    base = clean({**PARIS, "trips": PARIS_TRIPS["trips"][:1]})[0]
    with_outing = clean({**PARIS, "trips": PARIS_TRIPS["trips"][:2]})[0]
    weeks = [{w["monday"]: w for w in _plan(terrain=t)["weeks"]} for t in (base, with_outing)]
    monday = "2027-04-26"
    a, b = weeks[0][monday], weeks[1][monday]
    assert any(s.get("trip") == "Alps" for d in b["days"] for s in d["sessions"])
    assert abs(b["planned_hours"] - a["planned_hours"]) <= 0.1 * a["planned_hours"]
