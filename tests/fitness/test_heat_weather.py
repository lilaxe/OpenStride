"""Weather of the easy runs fetched apart from the display of the Analysis tab."""

from datetime import date, datetime, timedelta

import pytest
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker

from app.db.base import Base
from app.db.models import Activity
from app.fitness import footing_heat, heat_weather
from app.weather import cache as weather_cache
from app.weather.client import WeatherUnavailable

TODAY = date(2026, 6, 15)


@pytest.fixture
def make_session(tmp_path, monkeypatch):
    engine = create_engine(f"sqlite:///{tmp_path / 'heat.db'}")
    Base.metadata.create_all(engine)
    make = sessionmaker(bind=engine)
    monkeypatch.setattr(heat_weather, "SessionLocal", make)
    monkeypatch.setattr(heat_weather, "_last_start", None)
    monkeypatch.setattr(footing_heat, "classify_run", lambda a: "easy")
    with make() as db:
        for i in range(3):
            db.add(Activity(id=i + 1, type="Run", sport_type="Run", distance_m=10000, moving_time_s=3300, average_heartrate=140,
                            start_lat=45.0, start_lng=5.0, start_date_local=datetime(2026, 5, 1, 8) + timedelta(days=i)))
        db.commit()
    yield make
    engine.dispose()


def test_display_never_calls_the_weather_api(make_session, monkeypatch):
    """The curve is read from the stored weather, even when runs lack it."""
    monkeypatch.setattr(weather_cache, "get_weather_at", lambda *a: pytest.fail("network call"))
    with make_session() as db:
        footing_heat.footing_heat(db, TODAY)
        assert [a.id for a in footing_heat.without_weather(db, TODAY)] == [3, 2, 1]


def test_filling_saves_once_and_keeps_what_was_received(make_session, monkeypatch):
    """Network lost after two answers: both are saved, in one commit, and the third run waits for the next filling."""
    answers = iter([{"temp_c": 20.0, "precip_mm": 0, "wind_kmh": 5, "code": 0}, None])

    def fetch(*_):
        for answer in answers:
            return answer
        raise WeatherUnavailable("down")

    monkeypatch.setattr(weather_cache, "get_weather_at", fetch)
    heat_weather._running.acquire()
    heat_weather._fill(TODAY)
    assert not heat_weather.filling()
    with make_session() as db:
        assert db.get(Activity, 3).weather_temp_c == 20.0
        assert db.get(Activity, 2).weather_fetched_at and db.get(Activity, 2).weather_temp_c is None
        assert [a.id for a in footing_heat.without_weather(db, TODAY)] == [1]


def test_filling_is_not_started_again_at_each_display(make_session, monkeypatch):
    """One filling at a time, and none for a while after it: a display without network costs nothing more."""
    started = []

    class Thread:
        def __init__(self, target, **_):
            self.target = target

        def start(self):
            started.append(1)
            heat_weather._running.release()

    monkeypatch.setattr(heat_weather.threading, "Thread", Thread)
    with make_session() as db:
        assert heat_weather.start(db, TODAY) is True
        assert heat_weather.start(db, TODAY) is False
    assert len(started) == 1


def test_weather_of_a_list_is_saved_once(make_session, monkeypatch):
    """Overview: the missing weather of the activities listed is saved in one commit; without coordinates, no call, no write."""
    monkeypatch.setattr(weather_cache, "get_weather_at", lambda *a: {"temp_c": 12.0, "precip_mm": 0, "wind_kmh": 5, "code": 0})
    with make_session() as db:
        db.add(Activity(id=9, type="Swim", start_date_local=datetime(2026, 5, 9, 8)))
        db.commit()
        saved = []
        event.listen(db, "after_commit", lambda *_: saved.append(1))
        weather = weather_cache.weather_of(db, db.query(Activity).all())
        assert [weather[k] and weather[k]["temp_c"] for k in (1, 2, 3, 9)] == [12.0, 12.0, 12.0, None] and len(saved) == 1
        monkeypatch.setattr(weather_cache, "get_weather_at", lambda *a: pytest.fail("network call"))
        weather_cache.weather_of(db, db.query(Activity).all())
        assert len(saved) == 1 and db.get(Activity, 9).weather_fetched_at is None
