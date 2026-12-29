"""Weekly race predictions when the level comes from a reference race."""

from datetime import timedelta

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.db.base import Base
from app.fitness import cache, manual_races
from app.fitness.activity_types import WORKOUT_TYPE_RACE
from app.fitness.aerobic_fitness import ANCHOR_LOOKBACK_WEEKS
from app.fitness.race_prediction import TIMES, predict_races, prediction_history
from tests.fitness._scenario import TODAY, _activity


@pytest.fixture
def db():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    cache.invalidate()
    with Session(engine) as session:
        yield session
    cache.invalidate()
    engine.dispose()


def test_race_week_ignores_later_runs(db):
    """Faster runs after a race leave all three predictions on race day unchanged for every distance."""
    day = TODAY - timedelta(weeks=32)
    db.add(_activity(0, day, 10, 45, None, workout_type=WORKOUT_TYPE_RACE))
    # Four easy runs give an efficiency estimate, too few to replace the reference race.
    db.add_all(_activity(i, day - timedelta(days=4 * i), 8, 52, 140) for i in range(1, 5))
    db.commit()
    before = predict_races(db, day)
    assert before["runs"] is None

    db.add_all(_activity(4 + i, day + timedelta(days=3 * i), 8, 40, 140) for i in range(1, 9))
    db.commit()
    history = prediction_history(db, 33, TODAY)
    assert history["dates"][0] == day.isoformat()
    for race, expected in zip(history["races"], before["races"], strict=True):
        assert [race[k][0] for k in TIMES] == [expected[k] for k in TIMES]


def test_manual_race_expires_per_week(db):
    """A manual race counts through its last eligible week, whether the 24 weeks open directly or after 8 weeks."""
    manual_races.add(db, TODAY - timedelta(weeks=ANCHOR_LOOKBACK_WEEKS + 6), 10, 2700, "Old race")
    manual_races.add(db, TODAY - timedelta(weeks=2), 10, 3120, "Recent race")
    direct = prediction_history(db, 24, TODAY)
    cache.invalidate()
    prediction_history(db, 8, TODAY)
    expanded = prediction_history(db, 24, TODAY)
    assert direct == expanded
    # The first race expires after week -6. Weeks -5, -4 and -3 have no reference.
    for race in direct["races"]:
        assert [v is not None for v in race["mid_s"]] == [True] * 18 + [False] * 3 + [True] * 3
