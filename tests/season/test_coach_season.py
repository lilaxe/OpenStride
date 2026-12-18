"""Coach context and the season (2.0.0, V2-2.10): the facts given to the coach list each race with its priority and
name the race governing the week (a B race in its own race week, else the next A race); the preparation phase is
read against that race, not against the nearest race."""

from datetime import date, timedelta

from app.ai.coach_llm import build_facts

TODAY = date(2027, 2, 10)  # a Wednesday


def event(rid, name, day, priority, km):
    return {"id": rid, "name": name, "event_date": day.isoformat(), "days_left": (day - TODAY).days,
            "distance_km": km, "target": None, "priority": priority, "kind": "road", "status": "planned"}


def facts(events, mode="race_prep"):
    return build_facts({"goal": {"mode": mode, "upcoming_events": events}})


def test_coach_names_the_a_race_and_reads_the_phase_against_it():
    """A C race in 10 days and the half A race in 7 weeks: the governing race is the half, phase "build"."""
    events = [event(1, "Club 5 km", TODAY + timedelta(days=10), "C", 5),
              event(2, "Paris Half", TODAY + timedelta(weeks=7), "A", 21.1)]
    f = facts(events)
    assert f["governing_race"]["name"] == "Paris Half" and f["governing_race"]["priority"] == "A"
    assert f["phase"].startswith("build")
    assert [r["priority"] for r in f["races"]] == ["C", "A"]


def test_b_race_governs_its_own_race_week():
    """A B race on Sunday of this week governs it (its mini-taper)."""
    events = [event(1, "Winter 10 km", TODAY + timedelta(days=4), "B", 10),
              event(2, "Paris Half", TODAY + timedelta(weeks=7), "A", 21.1)]
    assert facts(events)["governing_race"]["name"] == "Winter 10 km"


def test_no_race_no_governing_race():
    """Without a race, nothing is named and the phase says so."""
    f = facts([])
    assert "governing_race" not in f and f["phase"] == "no race defined"
