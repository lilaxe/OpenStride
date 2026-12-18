"""Starting point of a plan (app/plan/service.py start_point): the runner before the plan, as the generation
reads it; the runs done within the plan do not replace it."""

from datetime import date, datetime

import pytest

pytest.importorskip("sqlalchemy")

from sqlalchemy import create_engine  # noqa: E402
from sqlalchemy.orm import sessionmaker  # noqa: E402

from app.db.base import Base  # noqa: E402
from app.db.models import Activity  # noqa: E402
from app.plan.service import start_point  # noqa: E402

TODAY = date(2026, 12, 13)  # a Sunday


@pytest.fixture()
def db():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine)()
    yield session
    session.close()


def _runs(db, *runs):
    for i, (day, km) in enumerate(runs):
        db.add(Activity(id=i + 1, type="Run", distance_m=km * 1000, moving_time_s=int(km * 330),
                        start_date_local=datetime.combine(day, datetime.min.time())))
    db.commit()


def test_a_past_start_ignores_the_long_run_of_the_plan(db):
    """Plan started on Monday Dec 7: the 19 km of the plan (Dec 12) is not its starting point, the 18 km of Nov 29 is."""
    _runs(db, (date(2026, 11, 29), 18), (date(2026, 12, 12), 19))
    assert start_point(db, date(2026, 12, 7), TODAY)["start_longest_run_km"] == 18


def test_a_start_today_counts_the_run_of_the_day(db):
    """Plan created and started today, after a 25 km run this morning: the generation counted it, so does the starting point."""
    _runs(db, (date(2026, 11, 29), 18), (TODAY, 25))
    assert start_point(db, TODAY, TODAY)["start_longest_run_km"] == 25


def test_a_future_start_reads_the_history_up_to_today(db):
    """Plan starting in 3 weeks: the 4-week volume and the longest run are those of today, not of empty future weeks."""
    _runs(db, *[(date(2026, 11, 16) + (date(2026, 11, 23) - date(2026, 11, 16)) * w, 40) for w in range(4)])
    future = start_point(db, date(2027, 1, 4), TODAY)
    assert future == start_point(db, TODAY, TODAY)
    assert future["start_weekly_km"] > 0 and future["start_longest_run_km"] == 40
