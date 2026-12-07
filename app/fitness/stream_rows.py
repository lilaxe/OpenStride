"""Stored streams of many activities read in one query, instead of one query per activity."""

from sqlalchemy.orm import Session

from app.db.models import Activity, ActivityStream

BATCH = 500  # ids per IN (...) query, under the SQLite variable limit


def prefetch(db: Session, activities: list[Activity]) -> list[ActivityStream]:
    """Loads the stored streams of these activities into the session, in one query per batch: a later
    db.get(ActivityStream, id) then finds them without a query. The caller keeps the answer while it
    reads them (the session only holds weak references)."""
    ids = [a.id for a in activities]
    return [row for k in range(0, len(ids), BATCH)
            for row in db.query(ActivityStream).filter(ActivityStream.activity_id.in_(ids[k:k + BATCH]))]
