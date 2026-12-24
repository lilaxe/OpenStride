"""Races linked to the activity of their day (2.0.0, V2-1.2), and the backfill of races entered before 2.0.0.

Lives above `goals` and `fitness` (which imports `goals`): reads both.
"""

from datetime import date, datetime, timedelta

from sqlalchemy.orm import Session

from app.db.models import Activity, RaceEvent
from app.fitness.activity_types import RUN_TYPES, is_trail
from app.goals import races


def _race_activity(db: Session, e: RaceEvent, linked: set[int]) -> Activity | None:
    """Only link an unambiguous, unused run within 15% of the race distance."""
    day = datetime.combine(e.event_date, datetime.min.time())
    rows = (db.query(Activity)
            .filter(Activity.start_date_local >= day, Activity.start_date_local < day + timedelta(days=1),
                    Activity.type.in_(RUN_TYPES))
            .all())
    if not e.distance_km or e.kind == "other":
        return None
    target = e.distance_km * 1000
    candidates = [a for a in rows if a.id not in linked and a.distance_m
                  and abs(a.distance_m - target) <= 0.15 * target]
    return candidates[0] if len(candidates) == 1 else None


def backfill_races(db: Session, today: date | None = None) -> int:
    """Season attributes of races created before 2.0.0, and races run since: priority A (one-race plans of
    1.x), kind inferred, past races linked to the run of their day (status done, D+ / D- copied when missing).
    Idempotent; returns the number of races changed."""
    today = today or date.today()
    changed = 0
    events = db.query(RaceEvent).all()
    linked = {e.activity_id for e in events if e.activity_id is not None}
    for e in events:
        before = (e.kind, e.priority, e.status, e.activity_id, e.elevation_gain_m, e.elevation_loss_m)
        if e.priority is None:
            e.priority = "A"
        if e.event_date < today and e.activity_id is None and e.status in (None, "planned"):
            a = _race_activity(db, e, linked)
            if a is not None:
                linked.add(a.id)
                e.activity_id, e.status = a.id, "done"
                if e.elevation_gain_m is None and a.total_elevation_gain is not None:
                    e.elevation_gain_m = round(a.total_elevation_gain)
                if e.elevation_loss_m is None:
                    loss = a.elevation_loss_m if a.elevation_loss_source in ("device", "profile") else None
                    e.elevation_loss_m = round(loss) if loss is not None else e.elevation_gain_m
                if e.kind is None and is_trail(a) and races.infer_kind(e.name, None, None) != "other":
                    e.kind = "trail"
        if e.kind is None:
            e.kind = races.infer_kind(e.name, e.distance_km, e.elevation_gain_m)
        if (e.kind, e.priority, e.status, e.activity_id, e.elevation_gain_m, e.elevation_loss_m) != before:
            changed += 1
    if changed:
        db.commit()
    return changed
