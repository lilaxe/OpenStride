"""MAS tests (app.fitness.mas_test): MAS given by each test, and its effect on the level of the app."""

from datetime import date, datetime, timedelta

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.db.base import Base
from app.db.models import Activity, ActivityFeedback
from app.fitness import cache, mas_test, physio_settings
from app.fitness.level import current_level, level_history
from app.fitness.mas_test_activity import longest_in, measure
from app.workouts.library import LIBRARY
from tests.fitness._scenario import _activity

DAY = date(2026, 6, 1)


def _recording(*parts, step=4):
    """(seconds, m/s) parts to time and distance streams."""
    t, d = [0], [0.0]
    for seconds, speed in parts:
        for _ in range(seconds // step):
            t.append(t[-1] + step)
            d.append(d[-1] + speed * step)
    return t, d


def test_each_test_reads_its_own_effort():
    """6 min at 14 km/h inside a run: half-Cooper 14; 12 min at 14: Cooper 14.4; 5 km at 12: 12.6; a VAMEVAL is entered."""
    v = 14 / 3.6
    assert measure("half_cooper", *_recording((1200, 2.5), (360, v), (600, 2.0))) == {"distance_m": 1400, "seconds": 360, "mas": 14.0}
    assert measure("cooper", *_recording((1200, 2.5), (720, v), (600, 2.0)))["mas"] == 14.4
    assert measure("5k", *_recording((600, 2.5), (1500, 12 / 3.6), (300, 2.0)))["mas"] == 12.6
    assert measure("vameval", *_recording((1800, v))) is None
    assert measure("cooper", *_recording((300, v))) is None and measure("cooper", None, None) is None


def test_exact_duration_with_sparse_points():
    """A recording with a point every 7 s is read over 360 s exactly, and a stop counts in the time."""
    assert longest_in(*_recording((700, 4.0), step=7), 360) == pytest.approx(1440)
    assert longest_in(*_recording((200, 4.0), (40, 0.0), (200, 4.0)), 360) == pytest.approx(1280)


@pytest.fixture
def db():
    """Runs every 3 days over 30 weeks around DAY."""
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    cache.invalidate()
    with Session(engine) as session:
        session.add_all(_activity(i, DAY + timedelta(days=i), 8, 48, 150) for i in range(-60, 201, 3))
        session.commit()
        yield session
    cache.invalidate()
    engine.dispose()


def _tag(db, day, mas, key="half_cooper"):
    run = db.query(Activity).filter(Activity.start_date_local >= datetime.combine(day, datetime.min.time())).order_by(Activity.start_date_local).first()
    db.merge(ActivityFeedback(activity_id=run.id, pain=False, mas_test=key, mas_test_kmh=mas, updated_at=datetime.now()))
    db.commit()
    return run


def test_level_equals_the_test_then_fades(db):
    """The MAS is that of the test on its day and for 8 weeks of unchanged runs, back to the estimate at 26 weeks, untouched before."""
    days = [DAY - timedelta(days=3), DAY, DAY + timedelta(weeks=8), DAY + timedelta(weeks=17), DAY + timedelta(weeks=26)]
    plain = [current_level(db, d)["mas"] for d in days]
    _tag(db, DAY, plain[1] + 1.5)
    found = [current_level(db, d)["mas"] for d in days]
    assert found[0] == plain[0] and found[4] == plain[4]
    assert found[1] == pytest.approx(plain[1] + 1.5, abs=0.06) and found[2] == pytest.approx(plain[2] + 1.5, abs=0.11)
    assert plain[3] + 0.5 < found[3] < plain[3] + 1.0
    assert current_level(db, days[4])["fitness"].get("mas_test") is None


def test_curve_and_level_agree(db):
    """Each point of the curve is the level of that day, before and after the test."""
    _tag(db, DAY, 15.0)
    days = [DAY - timedelta(days=7), DAY, DAY + timedelta(days=30), DAY + timedelta(days=120)]
    curve = level_history(db, days[-1], days)
    assert [p["mas"] for p in curve] == pytest.approx([current_level(db, d)["mas"] for d in days], abs=0.11)


def test_calibration_is_paused_by_the_test(db):
    """A calibration, even of the previous model, is not added to the test; it comes back when the tag is removed."""
    physio_settings.save(db, {"vo2max_pct": 10})
    calibrated = current_level(db, DAY)["mas"]
    run = _tag(db, DAY, 14.0)
    level = current_level(db, DAY)
    assert level["mas"] == pytest.approx(14.0, abs=0.06) and level["calibration_pct"] == 0
    assert level["fitness"]["runs"]["mas_low"] <= level["mas"] <= level["fitness"]["runs"]["mas_high"] + 0.06
    row = db.get(ActivityFeedback, run.id)
    row.mas_test = row.mas_test_kmh = None
    db.commit()
    assert current_level(db, DAY)["mas"] == calibrated


def test_calibration_comes_back_as_the_test_fades(db):
    """A calibration of +5 % returns little by little: no jump on the day the test stops counting (26 weeks), and
    recording the test leaves the curve before it as it was."""
    physio_settings.save(db, {"vo2max_pct": 5})
    before = [DAY - timedelta(weeks=w) for w in (4, 2)]
    curve = level_history(db, DAY, before)
    _tag(db, DAY, 15.0)
    end = DAY + timedelta(weeks=mas_test.END_WEEKS)
    assert current_level(db, DAY)["mas"] == pytest.approx(15.0, abs=0.06)
    assert current_level(db, end - timedelta(days=1))["mas"] == pytest.approx(current_level(db, end)["mas"], abs=0.11)
    assert current_level(db, end)["calibration_pct"] == 5
    assert level_history(db, DAY, before) == curve
    days = [DAY, DAY + timedelta(weeks=17), end]
    assert [p["mas"] for p in level_history(db, end, days)] == pytest.approx([current_level(db, d)["mas"] for d in days], abs=0.11)


def test_test_alone_gives_a_level():
    """Without enough runs or a race, the test is the level."""
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    cache.invalidate()
    with Session(engine) as session:
        session.add(_activity(0, DAY, 3, 20, None))
        session.commit()
        _tag(session, DAY, 13.0, "other")
        level = current_level(session, DAY)
        assert level["mas"] == pytest.approx(13.0, abs=0.06) and level["fitness"]["method"] == "MAS test"
        assert mas_test.current(session, DAY - timedelta(days=1)) is None
    cache.invalidate()
    engine.dispose()


def test_library_has_the_tests_and_plans_never_draw_them():
    """The MAS test type holds four workouts, kept out of the generated plans."""
    tests = [w for w in LIBRARY if w["category"] == "MAS test"]
    assert len(tests) == 4 and all(w["phases"] == () for w in tests)
