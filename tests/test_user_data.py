"""Data of the application: backup and restore, deleted activities, version announced."""

import json
from datetime import date, datetime

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.db.base import Base
from app.db.database import SessionLocal, init_db
from app.db.models import Activity, ActivityFeedback, ActivityLaps, ActivityStream, AppSetting, RaceEvent, StrengthLog
from app.sources.sync_state import drop_imported_duplicates
from app.fitness import deleted_activities
from app.goals import service
from app.season.race_links import backfill_races
from app.system import backup, version


@pytest.fixture
def db():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine)()
    yield session
    session.close()


def _run(db, id, hour):
    db.add(Activity(id=id, source="garmin", name="Race", type="Run", sport_type="Run", start_date=datetime(2026, 11, 1, hour),
                    start_date_local=datetime(2026, 11, 1, hour), distance_m=10000, moving_time_s=2700, raw_json="{}"))
    db.commit()


def test_deleted_activity_is_restored_as_it_was(db):
    """Out of the activities and known to the syncs as deleted; restored, every column is back, dates included."""
    _run(db, 5, 9)
    before = {c.name: getattr(db.get(Activity, 5), c.name) for c in Activity.__table__.columns}
    deleted_activities.delete(db, db.get(Activity, 5))
    assert db.get(Activity, 5) is None and deleted_activities.deleted_ids(db) == {5}
    assert deleted_activities.listed(db)[0]["distance_km"] == 10.0
    assert deleted_activities.restore(db, 5) and not deleted_activities.restore(db, 5)
    assert {c.name: getattr(db.get(Activity, 5), c.name) for c in Activity.__table__.columns} == before


def test_race_of_a_deleted_run_takes_the_other_one(db):
    """Run recorded twice on a race day: the linked one deleted, the race follows the other."""
    race = service.add_event(db, "10K", date(2026, 11, 1), 10.0, None, priority="A")
    _run(db, 5, 9)
    backfill_races(db, date(2026, 12, 1))
    _run(db, 6, 10)
    deleted_activities.delete(db, db.get(Activity, 5))
    backfill_races(db, date(2026, 12, 1))
    assert (db.get(RaceEvent, race["id"]).activity_id, db.get(RaceEvent, race["id"]).status) == (6, "done")


def test_backup_is_restored(tmp_path, monkeypatch):
    """Races and settings of the file replace the current ones, the state before is kept, the sync state does not move."""
    monkeypatch.setattr(backup, "BEFORE_RESTORE", tmp_path / "before.json")
    init_db()
    db = SessionLocal()
    kept = service.add_event(db, "Kept race", date(2099, 5, 1), 10.0, None, priority="A")
    text = backup.to_text(backup.export_data()).encode()
    service.add_event(db, "Later race", date(2099, 6, 1), 10.0, None, priority="B")
    db.merge(AppSetting(key="last_sync", value="2026-12-01"))
    db.commit()
    db.close()
    backup.restore_from_interface(text)
    db = SessionLocal()
    names = [e["name"] for e in service.list_events(db)]
    assert "Kept race" in names and "Later race" not in names
    assert db.get(AppSetting, "last_sync").value == "2026-12-01"
    assert "Later race" in (tmp_path / "before.json").read_text(encoding="utf-8")
    service.delete_event(db, kept["id"])
    db.query(AppSetting).filter(AppSetting.key == "last_sync").delete()
    db.commit()
    db.close()


@pytest.mark.parametrize("text", [b"", b"[]", b"{}", b'{"format": 9, "tables": {}}', b'{"format": 1, "tables": {"race_events": ["x"]}}',
                                  b'{"format": 1, "tables": {"race_events": [{"unknown": 1}]}}'])
def test_other_file_changes_nothing(text, tmp_path, monkeypatch):
    """A file that is not a backup, or a damaged one: refused, the data stay."""
    monkeypatch.setattr(backup, "BEFORE_RESTORE", tmp_path / "before.json")
    init_db()
    before = json.dumps(backup.export_data(), default=str)
    with pytest.raises(ValueError):
        backup.restore_from_interface(text)
    assert json.dumps(backup.export_data(), default=str) == before


def test_new_version_is_announced(monkeypatch):
    """Highest release of a changelog, "Unreleased" ignored; announced only above the installed one."""
    assert version.last_release("## [Unreleased]\n## [2.10.0] - x\n## [2.9.1] - x") == (2, 10, 0)
    for published, newer in (((99, 0, 0), True), (version.current(), False), (None, False)):
        monkeypatch.setattr(version, "published", lambda p=published: p)
        assert version.status()["newer"] is newer


def test_version_check_sends_nothing_about_the_user(monkeypatch):
    """One request to the public changelog, with a generic name; none again the same day."""
    calls = []

    class Answer:
        ok, text = True, "## [3.0.0] - x"

    monkeypatch.setattr(version, "UPDATE_CHECK", True)
    monkeypatch.setattr(version, "_seen", None)
    monkeypatch.setattr(version.requests, "get", lambda url, **kw: calls.append((url, kw["headers"])) or Answer())
    assert version.published() == version.published() == (3, 0, 0)
    assert calls == [(version.CHANGELOG_URL, {"User-Agent": "OpenStride"})]


def test_race_requires_one_plausible_run(db):
    """Neither a warm-up nor two indistinguishable runs automatically complete a marathon."""
    race = RaceEvent(name="Marathon", event_date=date(2026, 11, 1), distance_km=42.195, status="planned")
    db.add(race)
    _run(db, 1, 8)
    db.get(Activity, 1).distance_m = 2000
    backfill_races(db, date(2026, 12, 1))
    assert race.activity_id is None and race.status == "planned"
    for i in (2, 3):
        _run(db, i, 8 + i)
        db.get(Activity, i).distance_m = 42100
    backfill_races(db, date(2026, 12, 1))
    assert race.activity_id is None


def test_import_matches_only_unique_compatible_records(db):
    """A ride or ambiguous pair cannot remove a run. A unique match carries feedback, track and links."""
    start = datetime(2026, 11, 1, 9)
    db.add_all([Activity(id=-1, type="Run", source="import", start_date=start, distance_m=10000),
                ActivityFeedback(activity_id=-1, pain=True, rpe=8, updated_at=start),
                ActivityStream(activity_id=-1, time_json="[1,2]", fetched_at=start),
                StrengthLog(name="Tagged", date=start.date(), activity_id=-1, created_at=start),
                RaceEvent(name="Race", event_date=start.date(), activity_id=-1)])
    _run(db, 1, 9)
    db.get(Activity, 1).type = "Ride"
    assert drop_imported_duplicates(db) == 0
    db.get(Activity, 1).type = "Run"
    db.get(Activity, 1).distance_m = 3000
    assert drop_imported_duplicates(db) == 0
    db.get(Activity, 1).distance_m = 10000
    _run(db, 2, 9)
    assert drop_imported_duplicates(db) == 0
    db.delete(db.get(Activity, 2))
    assert drop_imported_duplicates(db) == 1
    assert drop_imported_duplicates(db) == 0
    assert db.get(ActivityFeedback, 1).rpe == 8 and db.get(ActivityFeedback, 1).pain
    assert db.get(ActivityStream, 1).time_json == "[1,2]"
    assert db.query(RaceEvent).one().activity_id == db.query(StrengthLog).one().activity_id == 1


def test_file_only_portable_backup(tmp_path, monkeypatch):
    """A fresh database recovers imported records, streams and laps, without copying online activities."""
    from sqlalchemy import create_engine

    path = tmp_path / "source.db"
    engine = create_engine(f"sqlite:///{path}")
    Base.metadata.create_all(engine)
    monkeypatch.setattr(backup, "DB_PATH", path)
    monkeypatch.setattr(backup, "AI_CACHE", tmp_path / "cache.json")
    monkeypatch.setattr(backup, "init_db", lambda: None)
    now = datetime.now()
    with sessionmaker(bind=engine)() as session:
        session.add_all([Activity(id=-7, source="import", type="Run"), Activity(id=9, source="garmin"),
                         ActivityStream(activity_id=-7, time_json="[0,1]", fetched_at=now),
                         ActivityLaps(activity_id=-7, laps_json="[{}]", fetched_at=now)])
        session.commit()
    data = backup.read(backup.to_text(backup.export_data()))
    target = tmp_path / "target.db"
    monkeypatch.setattr(backup, "DB_PATH", target)
    other = create_engine(f"sqlite:///{target}")
    Base.metadata.create_all(other)
    backup.restore(data, replace=True)
    backup.restore(backup.read('{"format":1,"tables":{}}'), replace=True)
    with sessionmaker(bind=other)() as session:
        assert session.query(Activity).one().id == -7
        assert session.get(ActivityStream, -7).time_json == "[0,1]"
        assert session.get(ActivityLaps, -7).laps_json == "[{}]"
    other.dispose()
    engine.dispose()


def test_health_expansion_fills_older_days(db, monkeypatch):
    """Moving the history start backwards requests only the missing prefix and recent overlap."""
    from datetime import timedelta
    from types import SimpleNamespace
    from app.wellness import service as wellness

    today = date.today()
    calls = []
    source = SimpleNamespace(NAME="garmin", fetch_wellness=lambda a, b: calls.append((a, b)) or [])
    monkeypatch.setattr(wellness.sources, "current", lambda: source)
    monkeypatch.setattr(wellness, "SessionLocal", sessionmaker(bind=db.get_bind()))
    start = today - timedelta(days=30)
    monkeypatch.setattr(wellness, "history_start", lambda: start.isoformat())
    wellness.sync_wellness()
    assert calls == [(start, today)]
    old = start
    start -= timedelta(days=10)
    calls.clear()
    wellness.sync_wellness()
    assert calls == [(start, old - timedelta(days=1)), (today - timedelta(days=3), today)]


def test_merged_import_keeps_its_race_exclusion(db):
    """A detected race removed by hand on an imported run stays removed once the sync brings the same run."""
    from app.fitness import race_exclusions

    start = datetime(2026, 11, 1, 9)
    db.add(Activity(id=-1, type="Run", source="import", start_date=start, distance_m=10000))
    _run(db, 1, 9)
    db.get(Activity, 1).distance_m = 10000
    race_exclusions.set_excluded(db, -1, True)
    assert drop_imported_duplicates(db) == 1
    assert race_exclusions.get(db) == {1}


def test_backup_keeps_the_track_of_a_deleted_import(tmp_path, monkeypatch):
    """An imported run deleted before the backup comes back with its track after a restoration."""
    from sqlalchemy import create_engine

    from app.db.models import DeletedActivity

    monkeypatch.setattr(backup, "AI_CACHE", tmp_path / "cache.json")
    monkeypatch.setattr(backup, "init_db", lambda: None)
    engines = [create_engine(f"sqlite:///{tmp_path / name}") for name in ("source.db", "target.db")]
    now = datetime.now()
    for engine in engines:
        Base.metadata.create_all(engine)
    with sessionmaker(bind=engines[0])() as session:
        for id_, source in ((-7, "import"), (9, "garmin")):
            session.add_all([Activity(id=id_, source=source, type="Run"),
                             ActivityStream(activity_id=id_, time_json="[0,1]", fetched_at=now)])
        session.commit()
        for id_ in (-7, 9):
            deleted_activities.delete(session, session.get(Activity, id_))
    monkeypatch.setattr(backup, "DB_PATH", tmp_path / "source.db")
    data = backup.read(backup.to_text(backup.export_data()))
    monkeypatch.setattr(backup, "DB_PATH", tmp_path / "target.db")
    backup.restore(data, replace=True)
    with sessionmaker(bind=engines[1])() as session:
        assert session.query(DeletedActivity).count() == 2
        assert [s.activity_id for s in session.query(ActivityStream)] == [-7]
        assert deleted_activities.restore(session, -7) and session.get(Activity, -7).source == "import"
    for engine in engines:
        engine.dispose()
