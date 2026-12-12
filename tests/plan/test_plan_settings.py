"""Plan display settings kept in app_settings (app/plan/plan_settings.py)."""

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.db.base import Base
from app.plan import plan_settings


@pytest.fixture
def db():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine)()
    yield session
    session.close()


def test_bike_alternatives_on_by_default_and_switchable(db):
    """Bike alternatives are shown until switched off, and the choice is kept."""
    assert plan_settings.bike_alternatives(db) is True
    assert plan_settings.set_bike_alternatives(db, False) is False
    assert plan_settings.bike_alternatives(db) is False
    plan_settings.set_bike_alternatives(db, True)
    assert plan_settings.bike_alternatives(db) is True
