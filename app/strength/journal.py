"""Strength log: strength workouts completed (ticked in the plan, recorded from the Strength
tab, or a synced activity tagged as strength in the Overview tab), with the weekly total."""

import json
from datetime import date, datetime, timedelta

from sqlalchemy.orm import Session

from app.db.models import Activity, StrengthLog
from app.strength import vertical as sv

RECENT_ENTRIES = 30
SUMMARY_WEEKS = 8


def _entry(row: StrengthLog) -> dict:
    sets = json.loads(row.done_sets) if row.done_sets else None
    pct = 0 if sets and not any(sets.values()) else row.done_pct
    metres = row.done_equiv_m
    if metres is None and sets:
        metres = sv.sets_equiv_m(sets)  # older entries only stored the sets
    return {"id": row.id, "date": row.date.isoformat(), "session_id": row.session_id, "name": row.name,
            "minutes": row.minutes, "activity_id": row.activity_id, "done_pct": pct, "done_sets": sets,
            **({"done_equiv_m": metres} if metres is not None else {})}


def _set_part(row: StrengthLog, done_pct: int | None, done_sets: dict[str, int] | None) -> None:
    row.done_pct = done_pct if done_pct is not None and done_pct < 100 else None
    row.done_sets = json.dumps(done_sets) if done_sets else None
    row.done_equiv_m = sv.sets_equiv_m(done_sets) if done_sets else None


def add(db: Session, day: date, name: str, session_id: str | None = None, minutes: int | None = None,
        done_pct: int | None = None, done_sets: dict[str, int] | None = None) -> dict:
    row = StrengthLog(date=day, session_id=session_id, name=name.strip()[:120], minutes=minutes,
                      created_at=datetime.now())
    _set_part(row, done_pct, done_sets)
    db.add(row)
    db.commit()
    return _entry(row)


def set_part(db: Session, entry_id: int, done_pct: int, done_sets: dict[str, int] | None = None) -> dict | None:
    """Part of the planned workout done, in percent, and the sets of each exercise when entered; None: unknown entry."""
    row = db.get(StrengthLog, entry_id)
    if not row:
        return None
    _set_part(row, done_pct, done_sets)
    db.commit()
    return _entry(row)


def of_activity(db: Session, activity_id: int) -> dict | None:
    """Entry of the log linked to a synced activity, None when it is not tagged as strength."""
    row = db.query(StrengthLog).filter(StrengthLog.activity_id == activity_id).first()
    return _entry(row) if row else None


def describe_activity(db: Session, activity: Activity, session_id: str | None, done_pct: int) -> dict:
    """Tag the activity as strength, as this workout of the plan (None: another strength workout), done in this part."""
    tag_activity(db, activity, True)
    row = db.query(StrengthLog).filter(StrengthLog.activity_id == activity.id).first()
    row.session_id = session_id
    _set_part(row, done_pct, None)
    db.commit()
    return _entry(row)


def delete(db: Session, entry_id: int) -> bool:
    row = db.get(StrengthLog, entry_id)
    if not row:
        return False
    db.delete(row)
    db.commit()
    return True


def link_manual(db: Session, activity: Activity, entry_id: int) -> bool:
    """Attach this activity to the selected same-day log, keeping its sets, name and duration."""
    row = db.get(StrengthLog, entry_id)
    if not row or row.date != (activity.start_date_local or activity.start_date).date():
        return False
    if row.activity_id is not None or of_activity(db, activity.id):
        return False
    row.activity_id = activity.id
    row.linked_manual = True
    db.commit()
    return True


def tag_activity(db: Session, activity: Activity, strength: bool) -> bool:
    """Tag (strength=True) or untag a synced activity as a strength workout: one log entry linked to
    the activity, on its local date. Idempotent; returns the resulting state."""
    rows = db.query(StrengthLog).filter(StrengthLog.activity_id == activity.id).all()
    if strength and not rows:
        day = (activity.start_date_local or activity.start_date or datetime.now()).date()
        minutes = round((activity.moving_time_s or 0) / 60) or None
        db.add(StrengthLog(date=day, name=(activity.name or "Strength").strip()[:120] or "Strength",
                           minutes=minutes, activity_id=activity.id, created_at=datetime.now()))
    elif not strength:
        for row in rows:
            if row.linked_manual:
                row.activity_id = row.linked_manual = None
            else:
                db.delete(row)
    db.commit()
    return strength


def tagged_activity_ids(db: Session, activity_ids: list[int]) -> set[int]:
    """Ids, among `activity_ids`, of the activities tagged as strength."""
    if not activity_ids:
        return set()
    rows = db.query(StrengthLog.activity_id).filter(StrengthLog.activity_id.in_(activity_ids)).all()
    return {r[0] for r in rows}


def by_dates(db: Session, start: date, end: date) -> dict[str, list[dict]]:
    """Workouts completed per day (ISO) over [start, end]: to tick strength in the plan."""
    rows = db.query(StrengthLog).filter(StrengthLog.date >= start, StrengthLog.date <= end).all()
    out: dict[str, list[dict]] = {}
    for r in rows:
        out.setdefault(r.date.isoformat(), []).append(_entry(r))
    return out


def summary(db: Session, today: date) -> dict:
    """Latest workouts and count / minutes per week over SUMMARY_WEEKS weeks."""
    monday = today - timedelta(days=today.weekday())
    start = monday - timedelta(weeks=SUMMARY_WEEKS - 1)
    recent = db.query(StrengthLog).order_by(StrengthLog.date.desc(), StrengthLog.id.desc()).limit(RECENT_ENTRIES).all()
    rows = db.query(StrengthLog).filter(StrengthLog.date >= start, StrengthLog.date <= today).all()
    weeks = []
    for i in range(SUMMARY_WEEKS):
        m = start + timedelta(weeks=i)
        week = [r for r in rows if m <= r.date < m + timedelta(weeks=1)]
        weeks.append({"monday": m.isoformat(), "count": len(week), "minutes": sum(r.minutes or 0 for r in week)})
    return {"entries": [_entry(r) for r in recent], "weeks": weeks}
