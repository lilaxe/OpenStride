"""Activities deleted by the athlete: taken out of `activities`, so that no computation sees them, and kept apart to
be restored. A sync leaves them out (`deleted_ids`). HR stream, laps and RPE stay in their tables for a restoration.
"""

import json
from datetime import datetime

from sqlalchemy import DateTime
from sqlalchemy.orm import Session

from app.db.models import Activity, DeletedActivity, RaceEvent


def deleted_ids(db: Session) -> set[int]:
    return {i for (i,) in db.query(DeletedActivity.activity_id)}


def delete(db: Session, a: Activity) -> None:
    """Move `a` to the deleted activities; the race it was linked to waits for another run of its day."""
    row = {c.name: getattr(a, c.name) for c in Activity.__table__.columns}
    db.merge(DeletedActivity(activity_id=a.id, name=a.name, type=a.type, start_date_local=a.start_date_local,
                             distance_m=a.distance_m, row_json=json.dumps(row, default=str), deleted_at=datetime.now()))
    for race in db.query(RaceEvent).filter(RaceEvent.activity_id == a.id):
        race.activity_id = None
        if race.status == "done":
            race.status = None
    db.delete(a)
    db.commit()


def restore(db: Session, activity_id: int) -> bool:
    """Put a deleted activity back; False if it is not among them."""
    kept = db.get(DeletedActivity, activity_id)
    if kept is None:
        return False
    if db.get(Activity, activity_id) is None:
        row = json.loads(kept.row_json)
        for c in Activity.__table__.columns:
            if isinstance(c.type, DateTime) and row.get(c.name):
                row[c.name] = datetime.fromisoformat(row[c.name])
        db.add(Activity(**{k: v for k, v in row.items() if k in Activity.__table__.columns}))
    db.delete(kept)
    db.commit()
    return True


def listed(db: Session) -> list[dict]:
    """Deleted activities, the last deleted first."""
    return [{"id": d.activity_id, "name": d.name, "type": d.type,
             "date": d.start_date_local.date().isoformat() if d.start_date_local else None,
             "distance_km": round((d.distance_m or 0) / 1000, 1)}
            for d in db.query(DeletedActivity).order_by(DeletedActivity.deleted_at.desc())]
