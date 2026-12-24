"""Tracks of the Map tab (table map_tracks) saved by the athlete."""

import json
from datetime import datetime

from sqlalchemy.orm import Session

from app.db.models import MapTrack
from app.tracks.legs import whole

OUTLINE_POINTS = 60
LIST_COLUMNS = (MapTrack.id, MapTrack.name, MapTrack.activity, MapTrack.outline_json, MapTrack.distance_km,
                MapTrack.elevation_gain_m, MapTrack.elevation_loss_m, MapTrack.time_s, MapTrack.updated_at)


def _outline(places: list[list]) -> list[list]:
    """Shape of the track for the list: at most OUTLINE_POINTS positions, both ends included."""
    step = max(1, -(-len(places) // OUTLINE_POINTS))
    return [[round(p[0], 5), round(p[1], 5)] for p in [*places[:-1:step], places[-1]]]


def _row(row) -> dict:
    return {"id": row.id, "name": row.name, "activity": row.activity, "outline": json.loads(row.outline_json),
            "distance_km": row.distance_km, "elevation_gain_m": row.elevation_gain_m,
            "elevation_loss_m": row.elevation_loss_m, "time_s": row.time_s, "updated_at": row.updated_at.isoformat()}


def listed(db: Session) -> list[dict]:
    """Saved tracks, the last changed first, without their legs."""
    return [_row(r) for r in db.query(*LIST_COLUMNS).filter(MapTrack.history.is_(None)).order_by(MapTrack.updated_at.desc(), MapTrack.id.desc())]


def get(db: Session, track_id: int) -> dict | None:
    row = db.get(MapTrack, track_id)
    if row is None:
        return None
    return {**_row(row), "points": json.loads(row.points_json), "legs": json.loads(row.legs_json)}


def save(db: Session, name: str, activity: str, points: list[dict], legs: list[dict], figures: dict,
         track_id: int | None = None) -> dict | None:
    """Save a track, in place of `track_id` when given; None if that one does not exist (deleted meanwhile)."""
    now = datetime.now()
    row = MapTrack(created_at=now) if track_id is None else db.get(MapTrack, track_id)
    if row is None:
        return None
    row.name, row.activity, row.updated_at = name, activity, now
    row.points_json, row.legs_json = (json.dumps(v, separators=(",", ":"), ensure_ascii=False) for v in (points, legs))
    row.outline_json = json.dumps(_outline(whole(legs)), separators=(",", ":"))
    row.distance_km, row.time_s = figures["distance_km"], figures["time_s"]
    row.elevation_gain_m, row.elevation_loss_m = figures["elevation_gain_m"], figures["elevation_loss_m"]
    db.add(row)
    db.commit()
    return get(db, row.id)


def delete(db: Session, track_id: int) -> bool:
    row = db.get(MapTrack, track_id)
    if row is None:
        return False
    db.delete(row)
    db.commit()
    return True
