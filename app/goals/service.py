"""Current training mode (stored setting) and races in the calendar."""

from datetime import date

from sqlalchemy.orm import Session

from app.db.models import AppSetting, RaceEvent
from app.goals.modes import DEFAULT_MODE_KEY, MODES, TrainingMode

MODE_SETTING = "training_mode"


def get_mode(db: Session) -> TrainingMode:
    row = db.get(AppSetting, MODE_SETTING)
    key = row.value if row else DEFAULT_MODE_KEY
    return MODES.get(key, MODES[DEFAULT_MODE_KEY])


def set_mode(db: Session, key: str) -> TrainingMode:
    """Store the training mode; ValueError if the key is unknown."""
    if key not in MODES:
        raise ValueError(key)
    row = db.get(AppSetting, MODE_SETTING)
    if row:
        row.value = key
    else:
        db.add(AppSetting(key=MODE_SETTING, value=key))
    db.commit()
    return MODES[key]


def event_to_dict(e: RaceEvent, today: date | None = None) -> dict:
    """Race in API format, with the number of days remaining."""
    today = today or date.today()
    return {
        "id": e.id,
        "name": e.name,
        "event_date": e.event_date.isoformat(),
        "distance_km": e.distance_km,
        "target": e.target,
        "days_left": (e.event_date - today).days,
    }


def list_events(db: Session) -> list[dict]:
    rows = db.query(RaceEvent).order_by(RaceEvent.event_date).all()
    return [event_to_dict(e) for e in rows]


def upcoming_events(db: Session, limit: int = 3) -> list[dict]:
    """Upcoming races (today included), from nearest to furthest."""
    rows = (
        db.query(RaceEvent)
        .filter(RaceEvent.event_date >= date.today())
        .order_by(RaceEvent.event_date)
        .limit(limit)
        .all()
    )
    return [event_to_dict(e) for e in rows]


def add_event(db: Session, name: str, event_date: date, distance_km: float | None, target: str | None) -> dict:
    """Add a race (name and target trimmed)."""
    e = RaceEvent(name=name.strip(), event_date=event_date, distance_km=distance_km, target=(target or "").strip() or None)
    db.add(e)
    db.commit()
    return event_to_dict(e)


def delete_event(db: Session, event_id: int) -> bool:
    """Delete a race; False if it does not exist."""
    e = db.get(RaceEvent, event_id)
    if not e:
        return False
    db.delete(e)
    db.commit()
    return True
