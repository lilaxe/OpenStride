"""Version history of a saved plan: numbering restarted from 1."""

from datetime import datetime

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.db.base import Base
from app.db.models import SavedPlan, SavedPlanVersion
from app.plan import versions


@pytest.fixture
def db_session():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine)()
    yield session
    session.close()


def test_renumber_restarts_from_one_and_keeps_every_version(db_session):
    """Kept versions numbered 1..n in their order, the newest stays current, none deleted."""
    now = datetime.now()
    row = SavedPlan(name="p", params_json="{}", payload_json="{}", created_at=now, updated_at=now)
    db_session.add(row)
    db_session.commit()
    for _ in range(4):
        versions.add(db_session, row, versions.KIND_UPDATED, "u", "{}", None)
    first = versions.head(db_session, row)
    oldest = (db_session.query(SavedPlanVersion).filter_by(plan_id=row.id)
              .order_by(SavedPlanVersion.number).first())
    db_session.delete(oldest)
    db_session.commit()

    assert versions.renumber(db_session, row) == 3
    numbers = [v["number"] for v in versions.list_versions(db_session, row)]
    assert numbers == [3, 2, 1]
    assert versions.head(db_session, row).id == first.id


def test_renumber_follows_the_restored_version(db_session):
    """A restore's reference follows the new numbering; a copied version since deleted is no longer named."""
    now = datetime.now()
    row = SavedPlan(name="p", params_json="{}", payload_json="{}", created_at=now, updated_at=now)
    db_session.add(row)
    db_session.commit()
    v1 = versions.add(db_session, row, versions.KIND_CREATED, "c", "{}", None)
    for _ in range(3):
        versions.add(db_session, row, versions.KIND_UPDATED, "u", "{}", None)
    v3 = db_session.query(SavedPlanVersion).filter_by(plan_id=row.id, number=3).one()
    versions.add(db_session, row, versions.KIND_RESTORED, "Restored v3 (update of x)", "{}", None, {"restored_from": 3})
    versions.add(db_session, row, versions.KIND_RESTORED, "Restored v1 (creation of x)", "{}", None, {"restored_from": 1})
    db_session.delete(v1)
    db_session.delete(db_session.query(SavedPlanVersion).filter_by(plan_id=row.id, number=2).one())
    db_session.commit()

    versions.renumber(db_session, row)
    by_number = {v["number"]: v for v in versions.list_versions(db_session, row)}
    assert v3.number == 1
    assert by_number[3]["summary"] == "Restored v1 (update of x)" and by_number[3]["details"] == {"restored_from": 1}
    assert by_number[4]["summary"] == "Restored a deleted version (creation of x)"
