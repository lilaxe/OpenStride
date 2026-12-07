"""Week slider bounds (app/fitness/period.py): from the oldest activity to this week, in calendar weeks."""

from datetime import date, datetime

import pytest

pytest.importorskip("sqlalchemy")

from sqlalchemy import create_engine  # noqa: E402
from sqlalchemy.orm import sessionmaker  # noqa: E402

from app.db.base import Base  # noqa: E402
from app.db.models import Activity  # noqa: E402
from app.fitness.period import MAX_PERIOD_WEEKS, clamp_weeks, history_weeks  # noqa: E402

TODAY = date(2026, 12, 5)  # a Saturday; its Monday is 2026-11-30


@pytest.fixture()
def db():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine)()
    yield session
    session.close()


def _add(db, *days):
    for i, day in enumerate(days):
        db.add(Activity(id=i + 1, type="Run", start_date_local=datetime.combine(day, datetime.min.time())))
    db.commit()


def test_no_activity_gives_the_minimum(db):
    """Without any activity the slider keeps its minimum of 2 weeks."""
    assert history_weeks(db, TODAY) == {"weeks": 2, "oldest": None}


def test_weeks_run_from_the_monday_of_the_oldest_activity(db):
    """Oldest activity on a Wednesday 10 weeks and 2 days before the Monday of this week: 11 calendar weeks."""
    _add(db, date(2026, 9, 23), date(2026, 11, 20))
    assert history_weeks(db, TODAY) == {"weeks": 11, "oldest": "2026-09-23"}


def test_a_very_short_history_still_gives_two_weeks(db):
    """An oldest activity of the current week (one calendar week) still gives the 2-week minimum."""
    _add(db, date(2026, 12, 2))
    assert history_weeks(db, TODAY)["weeks"] == 2


def test_longer_than_two_years_is_not_cut_at_104(db):
    """A history of more than two years gives more than 104 weeks."""
    _add(db, date(2022, 1, 5))
    assert history_weeks(db, TODAY)["weeks"] > 104


def test_period_is_bounded_by_the_safety_ceiling(db):
    """A very old activity stops at the safety ceiling; the clamp keeps 1 week at least."""
    _add(db, date(2005, 1, 5))
    assert history_weeks(db, TODAY)["weeks"] == MAX_PERIOD_WEEKS
    assert clamp_weeks(10_000) == MAX_PERIOD_WEEKS and clamp_weeks(0) == 1
