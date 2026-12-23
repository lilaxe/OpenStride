"""Course attached to a race (Calendar tab), drawn on the page of the race.

The file itself is not kept: its points are stored in `race_courses`. Nothing changes in the race unless the athlete
asks for it: its own distance and D+ stay those of the form, the ones the plan reads.
"""

import json
from datetime import datetime

from sqlalchemy.orm import Session

from app.db.models import Activity, RaceCourse, RaceEvent


def save(db: Session, event_id: int, name: str, course: dict) -> dict | None:
    """Attach a course (app.imports.course_file.read_file) to a race, in place of the previous one; None if the race does not exist."""
    if db.get(RaceEvent, event_id) is None:
        return None
    row = db.get(RaceCourse, event_id) or RaceCourse(event_id=event_id)
    row.file_name, row.points_json = name[-120:], json.dumps(course["points"], separators=(",", ":"))
    row.distance_km, row.elevation_gain_m = course["distance_km"], course["elevation_gain_m"]
    row.elevation_loss_m, row.updated_at = course["elevation_loss_m"], datetime.now()
    db.add(row)
    db.commit()
    return get(db, event_id)


def get(db: Session, event_id: int) -> dict:
    """Course to draw: that of the file, else the track of the run linked to the race, else {"source": None}."""
    row = db.get(RaceCourse, event_id)
    if row is not None:
        return {"source": "file", "file_name": row.file_name, "points": json.loads(row.points_json),
                "distance_km": row.distance_km, "elevation_gain_m": row.elevation_gain_m,
                "elevation_loss_m": row.elevation_loss_m}
    event = db.get(RaceEvent, event_id)
    run = db.get(Activity, event.activity_id) if event is not None and event.activity_id else None
    if run is not None and run.summary_polyline:
        return {"source": "run", "file_name": None, "polyline": run.summary_polyline, "points": [],
                "distance_km": round((run.distance_m or 0) / 1000, 2) or None,
                "elevation_gain_m": run.total_elevation_gain, "elevation_loss_m": run.elevation_loss_m}
    return {"source": None}


def delete(db: Session, event_id: int) -> bool:
    row = db.get(RaceCourse, event_id)
    if row is None:
        return False
    db.delete(row)
    db.commit()
    return True


def with_course(db: Session) -> set[int]:
    """Races that have a course file."""
    return {i for (i,) in db.query(RaceCourse.event_id)}
