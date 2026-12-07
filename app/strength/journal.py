"""Strength log: strength workouts completed (ticked in the plan or recorded from
the Strength tab), with the weekly total."""

from datetime import date, datetime, timedelta

from sqlalchemy.orm import Session

from app.db.models import StrengthLog

RECENT_ENTRIES = 30
SUMMARY_WEEKS = 8


def _entry(row: StrengthLog) -> dict:
    return {"id": row.id, "date": row.date.isoformat(), "session_id": row.session_id, "name": row.name,
            "minutes": row.minutes}


def add(db: Session, day: date, name: str, session_id: str | None = None, minutes: int | None = None) -> dict:
    row = StrengthLog(date=day, session_id=session_id, name=name.strip()[:120], minutes=minutes,
                      created_at=datetime.now())
    db.add(row)
    db.commit()
    return _entry(row)


def delete(db: Session, entry_id: int) -> bool:
    row = db.get(StrengthLog, entry_id)
    if not row:
        return False
    db.delete(row)
    db.commit()
    return True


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
