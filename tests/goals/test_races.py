"""Race attributes of a season (2.0.0, V2-1.2): kind, km-effort, limits, and the backfill of races entered
before 2.0.0 (priority A, kind, link to the run of the race day with its D+ / D-)."""

import json
from datetime import date, datetime

import pytest
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.orm import sessionmaker

from app.db.base import Base
from app.db.models import Activity, RaceEvent
from app.goals import races, service
from app.season.race_links import backfill_races

TODAY = date(2026, 12, 1)


@pytest.fixture
def db():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine)()
    yield session
    session.close()


def _run(db, id, day, km, gain, sport="Run", loss=None):
    db.add(Activity(id=id, source="garmin", name="x", type="Run", sport_type=sport, start_date=datetime(*day, 8),
                    start_date_local=datetime(*day, 9), distance_m=km * 1000, moving_time_s=3600,
                    total_elevation_gain=gain, raw_json=json.dumps({"elevationLoss": loss} if loss else {}),
                    elevation_loss_m=loss, elevation_loss_source="device" if loss else None))


def test_km_effort_and_kind():
    """km-effort = km + D+/100 (70 km 4,700 m -> 117 km-effort); trail by name or >= 15 m D+ per km; multisport
    names are "other"; a hilly road race stays road."""
    assert races.km_effort(70, 4700) == 117.0
    assert races.km_effort(None, 300) is None
    assert races.infer_kind("Trail des Templiers", 20, None) == "trail"
    assert races.infer_kind("Mountain race", 30, 1500) == "trail"
    assert races.infer_kind("Marathon de Paris", 42.195, 150) == "road"
    assert races.infer_kind("Triathlon de Dinard", None, None) == "other"


def test_limits_of_a_planned_race():
    """Plans cover races up to 170 km and 10,000 m D+."""
    assert races.within_limits(170, 10000)
    assert not races.within_limits(171, 5000)
    assert not races.within_limits(100, 10500)


def test_add_event_infers_kind_and_descent(db):
    """A race added with its D+ only gets D- = D+ and its kind from the climb rate."""
    e = service.add_event(db, "Mountain race", date(2027, 6, 5), 45.0, None, elevation_gain_m=2200, priority="B")
    assert e["kind"] == "trail" and e["elevation_loss_m"] == 2200 and e["priority"] == "B"
    assert e["km_effort"] == 67.0 and e["status"] == "planned" and e["in_plan_range"]


def test_race_beyond_the_plan_range_is_kept(db):
    """A 200 km race is stored (warning, not refusal: decision 4 of the proposal) and flagged out of range."""
    e = service.add_event(db, "Long trail", date(2027, 8, 27), 200.0, None, elevation_gain_m=11000, priority="A")
    assert e["id"] and not e["in_plan_range"]


def test_backfill_links_past_races_to_their_run(db):
    """Races entered before 2.0.0: priority A; a past race is linked to the run of its day closest in distance
    (status done, D+ / D- copied, trail when the run is a trail run); future races stay planned; idempotent."""
    db.add_all([RaceEvent(name="Mountain marathon", event_date=date(2025, 8, 16), distance_km=39.7),
                RaceEvent(name="City 10 km", event_date=date(2025, 12, 7), distance_km=10.0),
                RaceEvent(name="Spring marathon", event_date=date(2027, 4, 25), distance_km=42.195)])
    _run(db, 1, (2025, 8, 16), 39.7, 2959, sport="TrailRun", loss=2981)
    _run(db, 2, (2025, 12, 7), 3.0, 10)  # warm-up
    _run(db, 3, (2025, 12, 7), 10.1, 43)
    db.commit()
    assert backfill_races(db, TODAY) == 3
    assert backfill_races(db, TODAY) == 0
    by_name = {e["name"]: e for e in service.list_events(db)}
    trail = by_name["Mountain marathon"]
    assert (trail["kind"], trail["priority"], trail["status"], trail["activity_id"]) == ("trail", "A", "done", 1)
    assert (trail["elevation_gain_m"], trail["elevation_loss_m"]) == (2959, 2981)
    assert by_name["City 10 km"]["activity_id"] == 3 and by_name["City 10 km"]["kind"] == "road"
    assert by_name["Spring marathon"]["status"] == "planned" and by_name["Spring marathon"]["priority"] == "A"


def test_old_database_gains_the_columns():
    """A 1.x race table (without the season columns) gets them at startup, races kept."""
    from app.db import database

    engine = create_engine("sqlite://")
    with engine.begin() as conn:
        conn.execute(text("CREATE TABLE race_events (id INTEGER PRIMARY KEY, name VARCHAR NOT NULL, "
                          "event_date DATE NOT NULL, distance_km FLOAT, target VARCHAR)"))
        conn.execute(text("INSERT INTO race_events (name, event_date, distance_km) VALUES ('x', '2027-01-01', 10)"))
    previous = database.engine
    database.engine = engine
    try:
        database._ensure_columns()
    finally:
        database.engine = previous
    cols = {c["name"] for c in inspect(engine).get_columns("race_events")}
    assert {"kind", "priority", "elevation_gain_m", "elevation_loss_m", "status", "activity_id"} <= cols
    with engine.begin() as conn:
        assert conn.execute(text("SELECT name FROM race_events")).scalar() == "x"


def test_cancelled_race_leaves_the_plans(db):
    """A cancelled race stays in the list but is no longer offered to the plans; "planned" brings it back."""
    e = service.add_event(db, "City 10K", date(2099, 3, 1), 10.0, None, priority="A")
    service.set_status(db, e["id"], "dns")
    assert service.list_events(db)[0]["status"] == "dns" and service.upcoming_events(db) == []
    service.set_status(db, e["id"], "planned")
    assert [u["id"] for u in service.upcoming_events(db)] == [e["id"]]


def test_status_is_kept_when_the_runs_are_linked(db):
    """A race not started is never linked to a run of its day; one not finished keeps its status; back to
    "planned", it is linked again."""
    e = service.add_event(db, "Trail", date(2026, 11, 1), 30.0, None, priority="A", elevation_gain_m=1500)
    _run(db, 7, (2026, 11, 1), 29, 900)
    db.commit()
    service.set_status(db, e["id"], "dns")
    backfill_races(db, TODAY)
    assert db.get(RaceEvent, e["id"]).activity_id is None
    service.set_status(db, e["id"], "planned")
    backfill_races(db, TODAY)
    race = db.get(RaceEvent, e["id"])
    assert (race.activity_id, race.status) == (7, "done")
    service.set_status(db, e["id"], "dnf")
    backfill_races(db, TODAY)
    assert (race.activity_id, race.status) == (7, "dnf")
