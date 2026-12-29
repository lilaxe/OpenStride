"""D+ of an activity read again on request (app.tracks.activity_climb): the two readings, the choice kept across syncs and
followed by the computations, the way back to the recorded values."""

import json
import random
from datetime import datetime

import pytest
from fastapi import HTTPException
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app import sources
from app.api import routes_sync
from app.db.base import Base
from app.db.models import Activity, ActivityStream
from app.fitness import aerobic_fitness, elevation, running_tolerance, streams_cache
from app.garmin.fit import decode_polyline, encode_polyline
from app.garmin.mapping import activity_fields
from app.sources.sync_state import _merge_import
from app.tracks import activity_climb

DEGREE_M = 111_195  # one degree along the equator
TRACK = encode_polyline([(0.0, i * 50 / DEGREE_M) for i in range(81)], step=1)  # 4 km east on the equator


@pytest.fixture
def db():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine, expire_on_commit=False)()
    yield session
    session.close()


@pytest.fixture
def ground(monkeypatch):
    """Ground that climbs 200 m over the first 2 km and comes down as much; `noise`: error of each altitude (m)."""
    state = {"noise": 0.0, "offline": False}
    rng = random.Random(1)

    def altitudes(places, zoom=None):
        assert zoom == activity_climb.ZOOM
        rise = [200 - abs(lng * DEGREE_M - 2000) / 10 for _, lng in places]
        return [None if state["offline"] and i > 100 else h + rng.uniform(-1, 1) * state["noise"] for i, h in enumerate(rise)]

    monkeypatch.setattr(activity_climb, "altitudes", altitudes)
    return state


def _raw(gain=150.0, loss=140.0) -> dict:
    return {"activityId": 1, "activityName": "Hill", "activityType": {"typeKey": "running"},
            "startTimeGMT": "2026-05-04 08:00:00", "startTimeLocal": "2026-05-04 10:00:00", "distance": 4000.0,
            "duration": 1500.0, "movingDuration": 1500.0, "elevationGain": gain, "elevationLoss": loss,
            "startLatitude": 0.0, "startLongitude": 0.0}


def _run(db, **kw) -> Activity:
    a = Activity(**{**activity_fields(_raw()), "elevation_loss_m": 140.0, "elevation_loss_source": "device",
                    "summary_polyline": TRACK, **kw})
    db.add(a)
    db.commit()
    return a


def _choose(db, choice):
    return routes_sync.set_elevation(1, routes_sync.ElevationBody(choice=choice), db)


def test_polyline_comes_back():
    """An encoded track gives back its positions, south and west included."""
    track = [(-12.02, -3.85), (45.92375, 6.86947), (0.0, 0.0)]
    assert decode_polyline(encode_polyline(track, step=1)) == track


def test_ground_under_the_track(ground):
    """A 200 m hill reads 200 m up and down, and altitudes wrong by 4 m at every step add less than 10 %."""
    assert activity_climb.track_climb(TRACK) == pytest.approx((200, 200), abs=5)
    ground["noise"] = 4.0
    assert activity_climb.track_climb(TRACK) == pytest.approx((200, 200), rel=0.1)


def test_no_ground_reading_without_every_tile(ground):
    """Offline, or without a track, there is no reading rather than a part of the climb."""
    ground["offline"] = True
    assert activity_climb.track_climb(TRACK) is None
    assert activity_climb.track_climb("") is None and activity_climb.track_climb(None) is None


def test_readings_beside_the_recorded_climb(db, ground):
    """Both readings are proposed, nothing is changed before a choice, and the recorded D+ stays shown after it."""
    a = _run(db)
    db.add(ActivityStream(activity_id=1, altitude_json="[100, 260, 90]", fetched_at=datetime(2026, 5, 4)))
    db.commit()
    seen = routes_sync.get_elevation(1, db)
    assert seen["choice"] is None and (a.total_elevation_gain, a.elevation_loss_m) == (150.0, 140.0)
    assert (seen["profile"]["gain_m"], seen["profile"]["loss_m"]) == (160, 170)
    assert seen["track"]["gain_m"] == pytest.approx(200, abs=5)
    _choose(db, "track")
    _choose(db, "profile")
    assert (a.total_elevation_gain, a.elevation_loss_m) == (160, 170)
    seen = routes_sync.get_elevation(1, db)
    assert seen["choice"] == "profile" and seen["recorded"] == {"gain_m": 150.0, "loss_m": 140.0, "loss_source": "device"}
    _choose(db, None)
    assert (a.total_elevation_gain, a.elevation_loss_m, a.elevation_loss_source) == (150.0, 140.0, "device")
    assert a.elevation_choice is None and a.elevation_recorded_json is None


def test_unavailable_reading_changes_nothing(db, ground):
    """A reading that cannot be made is refused, and so is an activity without GPS or in the water."""
    a = _run(db)
    ground["offline"] = True
    with pytest.raises(HTTPException) as refused:
        _choose(db, "track")
    assert refused.value.status_code == 409 and a.total_elevation_gain == 150.0 and a.elevation_choice is None
    assert not elevation.estimable(Activity(type="Run", summary_polyline=""))
    assert not elevation.estimable(Activity(type="Swim", summary_polyline=TRACK))


def test_choice_survives_a_sync(db, ground):
    """The source sends the activity again with another D+: the choice stays, and "recorded" returns to the new values."""
    _run(db)
    _choose(db, "track")
    read = Activity(**activity_fields(_raw(gain=155.0, loss=145.0)))
    db.merge(elevation.keep_choice(db.get(Activity, 1), read))
    db.commit()
    a = db.get(Activity, 1)
    assert a.elevation_choice == "track" and a.total_elevation_gain == pytest.approx(200, abs=5)
    assert elevation.backfill_losses(db) == 0
    _choose(db, None)
    assert (a.total_elevation_gain, a.elevation_loss_m, a.elevation_loss_source) == (155.0, 145.0, "device")


def test_choice_follows_an_import_replaced_by_its_sync(db, ground):
    """An imported activity then found by a sync gives its choice to the synced one, which keeps its own recorded D+."""
    _run(db, source="import")
    _choose(db, "track")
    synced = Activity(**{**activity_fields(_raw()), "id": 2})
    db.add(synced)
    db.flush()
    assert _merge_import(db, db.get(Activity, 1), synced)
    assert synced.elevation_choice == "track" and synced.total_elevation_gain == pytest.approx(200, abs=5)
    assert json.loads(synced.elevation_recorded_json)[0] == 150.0


def test_computations_follow_the_choice(db, ground):
    """Descent load and flat pace use the reading, not the total of the watch nor the profile it replaces."""
    a = _run(db)
    row = ActivityStream(activity_id=1, altitude_json="[100, 101, 100]", fetched_at=datetime(2026, 5, 4))
    assert running_tolerance._descent_m(a) == 140.0 and aerobic_fitness.flat_factor_from_stream(a, row) == 1
    _choose(db, "track")
    assert running_tolerance._descent_m(a) == pytest.approx(200, abs=5)
    assert aerobic_fitness.flat_factor_from_stream(a, row) > 1.05


class _Source:
    """Garmin that gives a stream of three samples, and counts the requests."""
    NAME, asked = "garmin", 0

    @staticmethod
    def is_connected():
        return True

    @classmethod
    def fetch_streams(cls, _id):
        cls.asked += 1
        return {"time": [0, 1, 2], "heartrate": [140, 141, 142], "distance": [0, 5, 10], "altitude": [100, 300, 120]}


@pytest.mark.parametrize("stored, kept", [(None, True), ("[0, 1, 2]", True), ("[0, 1]", False)])
def test_missing_profile_is_downloaded(db, monkeypatch, stored, kept):
    """A stream stored without its altitudes gets them from the source, once; never beside the samples of another
    recording (other length)."""
    monkeypatch.setattr(sources, "current", lambda: _Source)
    monkeypatch.setattr(_Source, "asked", 0)
    a = _run(db)
    if stored:
        db.add(ActivityStream(activity_id=1, time_json=stored, heartrate_json=stored, fetched_at=datetime(2026, 5, 4)))
        db.commit()
    assert activity_climb.reading(db, a, "profile") == (200, 180)
    assert (streams_cache.stored_altitude(a, db) is not None) == kept
    activity_climb.reading(db, a, "profile")
    assert _Source.asked == (1 if kept else 2)


def test_other_source_is_not_asked(db, monkeypatch):
    """An imported file, or an activity of another source, is never looked for at the source in use."""
    monkeypatch.setattr(sources, "current", lambda: _Source)
    monkeypatch.setattr(_Source, "asked", 0)
    assert activity_climb.reading(db, _run(db, source="import"), "profile") is None
    assert _Source.asked == 0
