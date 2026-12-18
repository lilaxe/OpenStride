"""Activity category chosen by the athlete (app.fitness.activity_category): run, trail, hike or other; the
Garmin treadmill is "other"; the choice survives a sync and can be undone; an "other" session counts for its D+
only."""

import json
from datetime import date, datetime

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.db.base import Base
from app.db.models import Activity
from app.fitness import trail_history
from app.fitness.activity_category import category_of, keep_category, set_category
from app.garmin.mapping import activity_fields


@pytest.fixture
def db():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine, expire_on_commit=False)()
    yield session
    session.close()


def _garmin(type_key: str, gain: float = 0.0) -> dict:
    return {"activityId": 1, "activityName": "Session", "activityType": {"typeKey": type_key},
            "startTimeGMT": "2026-05-04 08:00:00", "startTimeLocal": "2026-05-04 10:00:00",
            "distance": 8000.0, "duration": 3000.0, "movingDuration": 3000.0, "elevationGain": gain}


def test_garmin_treadmill_is_other():
    """A Garmin treadmill run maps to the category "other" (Workout / Treadmill); an outdoor run stays a run."""
    fields = activity_fields(_garmin("treadmill_running"))
    assert (fields["type"], fields["sport_type"]) == ("Workout", "Treadmill")
    assert category_of(Activity(**fields)) == "other"
    assert category_of(Activity(**activity_fields(_garmin("running")))) == "run"
    assert category_of(Activity(**activity_fields(_garmin("trail_running")))) == "trail"


def test_chosen_category_survives_a_sync_and_can_be_undone(db):
    """A treadmill session set back to "run" stays a run when the source sends it again; "auto" returns to the
    source's type."""
    db.add(Activity(**activity_fields(_garmin("treadmill_running"))))
    db.commit()
    a = db.get(Activity, 1)
    set_category(a, "run")
    db.commit()
    assert (a.type, a.sport_type, a.category_override) == ("Run", "Run", "run")
    db.merge(keep_category(db, Activity(**activity_fields(_garmin("treadmill_running")))))
    db.commit()
    a = db.get(Activity, 1)
    assert (a.type, a.category_override) == ("Run", "run")
    set_category(a, None)
    db.commit()
    assert (a.type, a.sport_type, a.category_override) == ("Workout", "Treadmill", None)


def test_other_session_counts_for_its_entered_vertical_only():
    """An "other" session (treadmill incline) adds its entered D+ to the weekly D+; one without D+ is left out,
    and a ride never counts."""
    monday = date(2026, 5, 4)
    def act(id, type_, sport):
        return Activity(id=id, type=type_, sport_type=sport, start_date_local=datetime(2026, 5, 5, 8),
                        distance_m=5000, moving_time_s=2400, total_elevation_gain=0.0, raw_json=json.dumps({}))
    rows = [act(1, "Workout", "Treadmill"), act(2, "Workout", "Treadmill"), act(3, "Ride", "Ride")]
    weeks = trail_history.weekly_vertical(rows, monday, monday, {1: 600, 3: 400})
    assert weeks[0]["gain_m"] == 600
