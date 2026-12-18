"""Double peak (2.0.0, V2-5.2, proposal § 4.2): two A races closer than one macrocycle share a specific block: a
short taper for the first race (week at 65 % of the load level, nothing hard in the 72 h before), the race as a
session, a recovery week, then load weeks that re-sharpen towards the taper of the second race; closer than the
spacing minimum the first race is run like a C race; a macrocycle or more apart the first race is not placed
and the plan of the second one starts after the transition that follows the first race."""

from datetime import date, timedelta

from invariants import check_double_peak

from app.plan import service
from app.plan.generator import build_plan
from app.plan.season_races import DOUBLE_PEAK_FACTOR
from app.season.model import SeasonRace
from app.season.spacing import transition_end

TODAY = date(2026, 11, 30)  # Monday
WEEKS = 24  # the marathon is 24 weeks away (macrocycle: 20 weeks)


def a2_date():
    return TODAY + timedelta(weeks=WEEKS, days=6)


def half(gap_weeks, priority="A"):
    return {"id": 5, "name": "Half A", "event_date": (a2_date() - timedelta(weeks=gap_weeks)).isoformat(),
            "priority": priority, "kind": "road", "distance_km": 21.0975}


def plan(races=()):
    return build_plan(today=TODAY, race={"event_date": a2_date().isoformat(), "name": "Marathon", "distance_km": 42.195},
                      goal="marathon", level="intermediate", runs_per_week=5, start_km=40, vdot=48,
                      season_races=list(races))


def week_of(p, day):
    return next(i for i, w in enumerate(p["weeks"]) if w["monday"] <= day.isoformat() <= w["days"][-1]["date"])


def sessions(p):
    return {d["date"]: d["sessions"] for w in p["weeks"] for d in w["days"]}


def test_two_a_races_share_the_block_with_a_short_taper_and_a_valley():
    """Half A 10 weeks before the marathon A: both races are sessions (the first tagged A), its week is a taper
    week at 65 % of the peak week before, the week after is a recovery week, and the volume between the two peaks
    stays below the peak before the first race and below the peak of the whole plan (load weeks only)."""
    p = plan([half(10)])
    day1 = a2_date() - timedelta(weeks=10)
    g = week_of(p, day1)
    ses = sessions(p)
    first = [s for s in ses[day1.isoformat()] if s.get("season_race")]
    assert first and first[0]["season_race"] == "A" and first[0]["name"] == "Half A"
    assert any(s["name"] == "Marathon" or s["kind"] == "T" for s in ses[a2_date().isoformat()])
    km = [w["target_km"] for w in p["weeks"]]
    load = [w["target_km"] for w in p["weeks"] if not w["recovery_week"] and not w["race_week"]]
    peak1 = max(k for k, w in zip(km[:g], p["weeks"][:g]) if not w["recovery_week"])
    peak2 = max(load)
    assert km[g] <= 0.75 * peak1 and km[g] < peak1 and km[g] < peak2
    assert p["weeks"][g + 1]["recovery_week"] and km[g + 1] < peak1 and km[g + 1] < peak2
    assert p["weeks"][g]["season_races"] == ["Half A (A)"]
    assert check_double_peak(p) == []  # the same rule as the plan_check invariant
    # re-sharpening: load weeks come back before the taper of the marathon, which has its own taper
    assert any(not w["recovery_week"] for w in p["weeks"][g + 2:-3])
    assert sum(1 for w in p["weeks"] if w["weeks_to_race"] is not None and w["phase"] == "taper") >= 2


def test_nothing_hard_in_the_72h_before_nor_in_the_week_after_the_first_race():
    """No quality session and no long run in the 3 days before the first A race, no quality session in the 7 days
    after it (easy-only week of a half marathon)."""
    p = plan([half(10)])
    day1 = a2_date() - timedelta(weeks=10)
    ses = sessions(p)
    for k in (1, 2, 3):
        assert all(s["kind"] not in ("Q", "L") for s in ses[(day1 - timedelta(days=k)).isoformat()])
    for k in range(1, 8):
        assert all(s["kind"] != "Q" for s in ses[(day1 + timedelta(days=k)).isoformat()])


def test_a_races_closer_than_the_spacing_minimum_are_run_like_a_c_race():
    """10 km A 3 weeks before a half marathon A (spacing minimum after a 10 km: 4 weeks): the first race is a
    C-like session without taper (its week is not reduced to 65 %); the season check reports the spacing."""
    a2 = TODAY + timedelta(weeks=14, days=6)
    day1 = a2 - timedelta(weeks=3)
    ten = {"id": 6, "name": "10K A", "event_date": day1.isoformat(), "priority": "A", "kind": "road",
           "distance_km": 10.0}

    def half_plan(races):
        return build_plan(today=TODAY, race={"event_date": a2.isoformat(), "name": "Half", "distance_km": 21.0975},
                          goal="half", level="intermediate", runs_per_week=5, start_km=40, vdot=48,
                          season_races=races)

    p, base = half_plan([ten]), half_plan([])
    first = [s for s in sessions(p)[day1.isoformat()] if s.get("season_race")]
    assert first and first[0]["season_race"] == "C"
    # labelled for what it is: an A race run at controlled effort
    assert first[0]["season_race_label"] == "A race · controlled effort" and "A race" in first[0]["description"]
    g = week_of(p, day1)
    assert p["weeks"][g]["target_km"] > DOUBLE_PEAK_FACTOR * base["weeks"][g]["target_km"] + 1


def test_a_races_a_macrocycle_apart_leave_the_plan_unchanged_and_start_after_the_transition(monkeypatch):
    """Half A 22 weeks before the marathon A (macrocycle 20 weeks): the build ignores it; the service offers it to
    no build and starts the marathon plan on the Monday after the transition of the half (1 easy week)."""
    assert plan([half(22)]) == plan()
    event = half(22)
    monkeypatch.setattr(service, "list_events", lambda db: [event])
    race = {"event_date": a2_date().isoformat(), "name": "Marathon", "distance_km": 42.195}
    assert service.season_side_races(None, race) == []
    day1 = date.fromisoformat(event["event_date"])
    start = service.transition_start(None, race, TODAY)
    assert start == transition_end(SeasonRace.from_event(event)) and start.weekday() == 0
    assert start >= day1 + timedelta(weeks=1)
    assert service.transition_start(None, race, day1 + timedelta(days=1)) is None


def test_service_offers_an_a_race_within_the_macrocycle(monkeypatch):
    """season_side_races passes an earlier A race closer than one macrocycle, and no transition start applies."""
    event = half(10)
    monkeypatch.setattr(service, "list_events", lambda db: [event])
    race = {"event_date": a2_date().isoformat(), "name": "Marathon", "distance_km": 42.195}
    assert service.season_side_races(None, race) == [event]
    assert service.transition_start(None, race, TODAY) is None
