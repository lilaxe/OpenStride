"""D+ / D- of activities (2.0.0, V2-1.4): profile with hysteresis, device total kept, profile replacing an
estimate, estimate flagged, backfill of activities stored before 2.0.0."""

import json
from datetime import datetime

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.db.base import Base
from app.db.models import Activity, ActivityStream
from app.fitness import elevation


@pytest.fixture
def db():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine)()
    yield session
    session.close()


def _activity(id, gain, raw=None, **kw):
    return Activity(id=id, source="garmin", name="x", type="Run", sport_type="Run", start_date=datetime(2026, 5, 1),
                    start_date_local=datetime(2026, 5, 1), distance_m=10000, moving_time_s=3600,
                    total_elevation_gain=gain, raw_json=json.dumps(raw or {}), **kw)


def test_profile_gain_and_loss_ignore_noise():
    """Up 100 m then down 60 m, with +-2 m jitter: D+ 100, D- 60 (changes under 3 m ignored)."""
    up = [200 + i for i in range(0, 101, 5)]
    jitter = [300, 302, 300, 301, 299, 300]
    down = [300 - i for i in range(0, 61, 5)]
    assert elevation.gain_loss(up + jitter + down) == (100.0, 60.0)
    assert elevation.gain_loss([None, 5.0]) is None


def test_sources_in_order():
    """Device total first, else the altitude profile, else the D+ flagged estimated; nothing known: "none"."""
    assert elevation.resolve_loss(_activity(1, 500, {"elevationLoss": 480})) == (480.0, "device")
    assert elevation.resolve_loss(_activity(2, 500), [0, 50, 10]) == (40.0, "profile")
    assert elevation.resolve_loss(_activity(3, 500)) == (500.0, "estimated")
    assert elevation.resolve_loss(_activity(4, None)) == (None, "none")


def test_profile_replaces_an_estimate_never_a_device_total():
    """A stream fetched later turns an estimate into a profile value; a watch total is kept."""
    est = _activity(1, 500, elevation_loss_m=500, elevation_loss_source="estimated")
    assert elevation.set_loss(est, [0, 300, 0]) and (est.elevation_loss_m, est.elevation_loss_source) == (300.0, "profile")
    dev = _activity(2, 500, {"elevationLoss": 480}, elevation_loss_m=480, elevation_loss_source="device")
    assert not elevation.set_loss(dev, [0, 300, 0]) and dev.elevation_loss_m == 480


def test_backfill_fills_only_activities_without_a_descent(db):
    """Startup backfill: Garmin total, cached profile, estimate; second run touches nothing."""
    db.add_all([_activity(1, 900, {"elevationLoss": 880}), _activity(2, 300), _activity(3, 400),
                _activity(4, 100, elevation_loss_m=90, elevation_loss_source="device")])
    db.add(ActivityStream(activity_id=2, time_json="[0,1,2]", altitude_json="[100, 400, 150]",
                          fetched_at=datetime(2026, 5, 2)))
    db.commit()
    assert elevation.backfill_losses(db) == 3
    assert elevation.backfill_losses(db) == 0
    got = {a.id: (a.elevation_loss_m, a.elevation_loss_source) for a in db.query(Activity)}
    assert got == {1: (880.0, "device"), 2: (250.0, "profile"), 3: (400.0, "estimated"), 4: (90.0, "device")}


def test_each_source_returns_the_altitude_stream(monkeypatch):
    """Strava asks for the altitude key and passes it on; a Garmin GPX keeps the <ele> of the HR points."""
    from app.garmin import fit
    from app.strava import source as strava_source

    asked = {}

    def fake_streams(activity_id):
        asked["id"] = activity_id
        return {k: {"data": [1, 2]} for k in ("time", "heartrate", "distance", "altitude")}

    monkeypatch.setattr(strava_source, "get_activity_streams", fake_streams)
    assert strava_source.fetch_streams(7)["altitude"] == [1, 2]
    gpx = ('<gpx xmlns:gpxtpx="x"><trk><trkseg>'
           + "".join(f'<trkpt lat="45" lon="{5 + i / 1e4}"><ele>{100 + i}</ele><time>2026-05-01T08:00:0{i}Z</time>'
                     f'<extensions><gpxtpx:hr>140</gpxtpx:hr></extensions></trkpt>' for i in range(3))
           + "</trkseg></trk></gpx>").encode()
    assert fit.parse_gpx(gpx)["altitude"] == [100.0, 101.0, 102.0]


def test_fetched_stream_turns_the_estimate_into_a_profile(db, monkeypatch):
    """A stream fetched on demand is stored with its altitude and gives the D- of the run (profile)."""
    from app import sources
    from app.fitness import streams_cache

    class FakeSource:
        @staticmethod
        def fetch_streams(_id):
            return {"time": [0, 1, 2], "heartrate": [140, 141, 142], "distance": [0, 5, 10], "altitude": [100, 300, 120]}

    monkeypatch.setattr(sources, "current", lambda: FakeSource)
    a = _activity(9, 200, elevation_loss_m=200, elevation_loss_source="estimated")
    db.add(a)
    db.commit()
    assert streams_cache.get_or_fetch_streams(a, db)["altitude"] == [100, 300, 120]
    assert (a.elevation_loss_m, a.elevation_loss_source) == (180.0, "profile")
    assert json.loads(db.get(ActivityStream, 9).altitude_json) == [100, 300, 120]


def test_indoor_session_gets_the_entered_vertical_in_weekly_totals(db):
    """A stairs + treadmill session recorded with 0 m gets its entered D+ in the Overview weekly totals; an entered
    D+ also replaces a recorded one (an indoor barometer records noise)."""
    from app.db.models import ActivityFeedback
    from app.fitness.dashboard import _aggregate

    db.add_all([_activity(1, 0.0), _activity(2, 120.0)])
    db.add_all([ActivityFeedback(activity_id=1, vertical_m=650, pain=False, updated_at=datetime(2026, 5, 1)),
                ActivityFeedback(activity_id=2, vertical_m=999, pain=False, updated_at=datetime(2026, 5, 1))])
    db.commit()
    rows = db.query(Activity).all()
    verticals = elevation.manual_verticals(db, [a.id for a in rows])
    db.close()
    elevation.apply_manual_vertical(rows, verticals)
    totals, weekly = _aggregate(rows)
    assert totals["all"]["elevation_m"] == 650 + 999
    assert sum(w["all"]["elevation_m"] for w in weekly) == 650 + 999
