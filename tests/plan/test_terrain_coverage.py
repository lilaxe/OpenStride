"""Vertical coverage (2.0.0, V2-4.5, proposal § 4.4): D+ placed with the terrain against the demand, per week and per
block; Paris profile, L race: about 70 % in the peak week, and the substitutes listed in order."""

from datetime import date

from app.plan import season_advice
from app.plan import terrain as pt
from app.terrain.profile import clean, default_profile
from tests.plan.test_terrain_selection import PARIS, _plan

PARIS_WEEKEND = clean({**PARIS, "weekend_gain_m": [400, 700]})[0]


def test_paris_peak_weeks_are_about_seventy_percent():
    """The three biggest weeks of the Paris profile (forest outings 400-700 m) place 65-80 % of their D+ on average; the
    specific block is below 80 % and the plan lists, in order, a trip or shock weekend, more weekday stairs or
    treadmill time, then time on feet and strength."""
    plan = _plan(terrain=PARIS_WEEKEND)
    cov = plan["vertical_coverage"]
    biggest = sorted((w for w in plan["weeks"] if w["phase"] == "specific"), key=lambda w: w["planned_effort_km"])[-3:]
    assert 0.65 <= sum(w["vertical"]["coverage"] for w in biggest) / 3 <= 0.8
    assert "Specific block" in cov["alert"] and "missing per week" in cov["alert"]
    subs = cov["substitutes"]
    assert len(subs) == 3 and "shock weekend" in subs[0] and "stairs or inclined treadmill" in subs[1] and "Time on feet" in subs[2]


def test_long_runs_carry_what_the_weekend_terrain_gives():
    """With forest outings of 400-700 m, the long run carries at most 700 m and the second day 400 m, and says so."""
    plan = _plan(terrain=PARIS_WEEKEND)
    longs = [s for w in plan["weeks"] for d in w["days"] for s in d["sessions"] if s["kind"] == "L" and s.get("gain_m")]
    assert all(s["gain_m"] <= (400 if s.get("b2b") else 700) for s in longs)
    assert any("Your terrain gives about" in s.get("description", "") for s in longs)


def test_no_coverage_without_a_terrain_profile():
    """Default profile (nature trails every day): no coverage block, week D+ unchanged."""
    plan = _plan(terrain=default_profile())
    assert "vertical_coverage" not in plan
    assert not any("placed_m" in (w.get("vertical") or {}) for w in plan["weeks"])


def test_substitutes_without_weekday_means():
    """Stairs and treadmill are named only when the terrain profile has them."""
    flat = clean({"days": {**{str(d): ["flat"] for d in range(5)}, "5": ["nature"], "6": ["nature"]}})[0]
    assert not any("stairs" in o or "treadmill" in o for o in pt.substitutes(flat, None))
    machine = clean({"days": {**{str(d): ["stair_machine"] for d in range(5)}, "5": ["nature"], "6": ["nature"]}})[0]
    text = pt.substitutes(machine, None)[1]
    assert "stair machine" in text and "treadmill" not in text


def test_trip_advice_skips_weekends_already_taken():
    """The trip advice names a free weekend 5-6 weeks out, not one already taken by a trip; with both taken it asks
    for another one earlier."""
    race = date(2027, 5, 29)
    one = clean({**PARIS, "trips": [{"start": "2027-04-17", "days": 2}]})[0]
    assert "24/04" in pt.substitutes(one, race)[0]
    both = clean({**PARIS, "trips": [{"start": "2027-04-17", "days": 2}, {"start": "2027-04-24", "days": 2}]})[0]
    assert "earlier in the specific block" in pt.substitutes(both, race)[0]


def test_trail_plan_asks_to_fill_the_terrain_while_it_is_the_default():
    """A trail preparation on the default terrain profile opens the plan warnings with a red alert asking to fill
    Tuning › Terrain, with a link to it (once, whatever the number of trail races, sorted before the other
    warnings); a filled profile or a road race gets none."""
    race = {"name": "Trail", "date": "2027-06-12", "priority": "A", "goal": "trail-m", "prep_start": "2027-02-01",
            "prep_weeks": 18, "coverage": None, "suggestions": []}
    def advise(races, profile):
        return season_advice.advise(races, merged=[], warnings=["Races too close"], profile=profile, strength=True,
                                    today=date(2027, 1, 4))

    out = advise([race, {**race, "name": "Trail 2"}], default_profile())
    assert out[0]["level"] == "alert" and "Tuning › Terrain" in out[0]["text"]
    assert out[0]["action"] == {"label": "Open Terrain", "tab": "tuning", "anchor": "terrain-card"}
    assert sum(a["topic"] == "terrain" for a in out) == 1
    assert not any(a["topic"] == "terrain" for a in advise([race], PARIS_WEEKEND))
    assert not any(a["topic"] == "terrain" for a in advise([{**race, "goal": "marathon"}], default_profile()))
