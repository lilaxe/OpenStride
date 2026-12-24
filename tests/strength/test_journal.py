"""Strength log: what was really done of a planned workout."""

from datetime import date, datetime

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.db.database import Base
from app.strength import journal


@pytest.fixture
def db():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine)()
    yield session
    session.close()


def test_sets_really_done_are_kept(db):
    """Sets entered per exercise come back with the part done; entering "all of it" afterwards replaces them."""
    entry = journal.add(db, date(2027, 3, 12), "Climbing circuit", "climbing-circuit", 60, 40, {"step-up": 3, "squat-bw": 0})
    assert (entry["done_pct"], entry["done_sets"]) == (40, {"step-up": 3, "squat-bw": 0})
    whole = journal.set_part(db, entry["id"], 100)
    assert (whole["done_pct"], whole["done_sets"]) == (None, None)
    assert journal.set_part(db, entry["id"] + 1, 50) is None


def test_small_and_zero_sets_survive_link_and_untag(db):
    """Linking a same-day activity preserves the manual log, including a 1% share or a zero, with no second entry."""
    from app.api.routes_strength import StrengthLogBody, StrengthPartBody
    from app.db.models import Activity
    from app.strength import vertical as sv

    day = date(2027, 3, 12)
    activity = Activity(id=12, start_date_local=datetime(2027, 3, 12, 10))
    data = StrengthLogBody(date=day, name="Circuit", session_id=sv.CIRCUIT_ID, done_pct=1, done_sets={"calf-raise": 1})
    entry = journal.add(db, data.date, data.name, data.session_id, done_pct=data.done_pct, done_sets=data.done_sets)
    assert entry["done_equiv_m"] == pytest.approx(sv.equivalent_m([("calf-raise", 20)]))
    assert not journal.link_manual(db, Activity(id=13, start_date_local=datetime(2027, 3, 13)), entry["id"])
    assert journal.link_manual(db, activity, entry["id"])
    assert journal.of_activity(db, 12) == {**entry, "activity_id": 12}
    assert len(journal.by_dates(db, day, day)[day.isoformat()]) == 1
    empty = StrengthPartBody(done_pct=0, done_sets={"calf-raise": 0})
    edited = journal.set_part(db, entry["id"], empty.done_pct, empty.done_sets)
    assert edited["done_pct"] == edited["done_equiv_m"] == 0
    journal.tag_activity(db, activity, False)
    assert journal.of_activity(db, 12) is None
    assert journal.by_dates(db, day, day)[day.isoformat()] == [{**edited, "activity_id": None}]
    assert "done_equiv_m" not in journal.set_part(db, entry["id"], 50)
    with pytest.raises(ValueError):
        StrengthPartBody(done_pct=0, done_sets={"calf-raise": 1})
    with pytest.raises(ValueError):
        StrengthPartBody(done_pct=0)


def test_legacy_tagged_sets_protect_a_completed_circuit(db):
    """Sets entered on a tag before exact metres were stored still identify a partial circuit, until cleared."""
    from app.db.models import StrengthLog
    from app.plan.saved_view import completed_circuits

    day = date(2027, 3, 12)
    row = StrengthLog(date=day, name="Gym", activity_id=12, created_at=datetime(2027, 3, 12, 10),
                      done_pct=5, done_sets='{"calf-raise": 1}')
    db.add(row)
    db.commit()
    logs = journal.by_dates(db, day, day)
    assert completed_circuits(logs) == {day.isoformat()}
    assert round(logs[day.isoformat()][0]["done_equiv_m"]) == 4
    row.done_sets = '{"calf-raise": 0}'
    db.commit()
    assert not completed_circuits(journal.by_dates(db, day, day))
