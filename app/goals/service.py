"""Current training mode (stored setting) and races in the calendar."""

import json
from datetime import date

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.db.models import AppSetting, RaceEvent, SavedPlan
from app.goals import courses, races
from app.goals.modes import DEFAULT_MODE_KEY, MODES, TrainingMode

MODE_SETTING = "training_mode"
SAME_DISTANCE = 0.05  # share of the distance under which two races of one day are the same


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
    """Race in API format, with the number of days remaining and its km-effort."""
    today = today or date.today()
    return {
        "id": e.id,
        "name": e.name,
        "event_date": e.event_date.isoformat(),
        "distance_km": e.distance_km,
        "target": e.target,
        "days_left": (e.event_date - today).days,
        "kind": e.kind or races.infer_kind(e.name, e.distance_km, e.elevation_gain_m),
        "priority": e.priority,
        "elevation_gain_m": e.elevation_gain_m,
        "elevation_loss_m": e.elevation_loss_m,
        "km_effort": races.km_effort(e.distance_km, e.elevation_gain_m),
        "in_plan_range": races.within_limits(e.distance_km, e.elevation_gain_m),
        "target_kind": e.target_kind,
        "target_s": e.target_s,
        "cutoff_h": e.cutoff_h,
        "status": e.status or "planned",
        "activity_id": e.activity_id,
        "from_plan": bool(e.from_plan),
    }


def list_events(db: Session) -> list[dict]:
    """All races by date; `has_course`: a course file is attached (app.goals.courses)."""
    rows = db.query(RaceEvent).order_by(RaceEvent.event_date).all()
    drawn = courses.with_course(db)
    return [{**event_to_dict(e), "has_course": e.id in drawn} for e in rows]


def upcoming_events(db: Session, limit: int | None = 3) -> list[dict]:
    """Upcoming races (today included, cancelled ones left out), from nearest to furthest."""
    rows = (
        db.query(RaceEvent)
        .filter(RaceEvent.event_date >= date.today(), func.coalesce(RaceEvent.status, "planned") == "planned")
        .order_by(RaceEvent.event_date, RaceEvent.id)
        .limit(limit)
        .all()
    )
    return [event_to_dict(e) for e in rows]


def _free_id(db: Session) -> int:
    """Number never used by a race of a saved plan: SQLite gives the number of a deleted last race to the next one, and
    the plan of the deleted race would then follow the new one."""
    used = [json.loads(p).get("event_id") or 0 for (p,) in db.query(SavedPlan.params_json)]
    return max([db.query(func.max(RaceEvent.id)).scalar() or 0, *used]) + 1


def add_event(db: Session, name: str, event_date: date, distance_km: float | None, target: str | None,
              **attrs) -> dict:
    """Add a race (name and target trimmed). `attrs`: season attributes (kind, priority, elevation_gain_m,
    elevation_loss_m, target_kind, target_s, cutoff_h); kind inferred when absent, D- = D+ when absent."""
    e = RaceEvent(name=name.strip(), event_date=event_date, distance_km=distance_km,
                  target=(target or "").strip() or None)
    _set_attrs(e, attrs)
    e.id = _free_id(db)
    db.add(e)
    db.commit()
    return event_to_dict(e)


def race_of_plan(db: Session, name: str, event_date: date, distance_km: float | None, kind: str, **attrs) -> tuple[dict, bool]:
    """Race of a plan entered by hand, in the calendar: the planned race of that day when it is the same one (kind,
    distance within SAME_DISTANCE), otherwise a new race marked `from_plan`. Returns (race, added)."""
    def same(e: RaceEvent) -> bool:
        if (e.status or "planned") != "planned" or event_to_dict(e)["kind"] != kind:
            return False
        return not distance_km or not e.distance_km or abs(e.distance_km - distance_km) <= SAME_DISTANCE * distance_km

    held = next((e for e in db.query(RaceEvent).filter(RaceEvent.event_date == event_date).order_by(RaceEvent.id) if same(e)), None)
    if held:
        return event_to_dict(held), False
    return add_event(db, name, event_date, distance_km, None, kind=kind, from_plan=1, **attrs), True


def update_event(db: Session, event_id: int, name: str, event_date: date, distance_km: float | None,
                 target: str | None, **attrs) -> dict | None:
    """Replace the fields of a race (None if it does not exist); kind inferred again when not given, D- = D+
    when not given. Status and activity link are kept unless the date moves."""
    e = db.get(RaceEvent, event_id)
    if e is None:
        return None
    if event_date != e.event_date:
        e.status, e.activity_id = None, None  # linked again by season.race_links once run
    e.name, e.event_date, e.distance_km = name.strip(), event_date, distance_km
    e.target = (target or "").strip() or None
    e.kind = e.elevation_loss_m = None
    _set_attrs(e, attrs)
    db.commit()
    return event_to_dict(e)


def _set_attrs(e: RaceEvent, attrs: dict) -> None:
    for key in ("kind", "priority", "elevation_gain_m", "elevation_loss_m", "target_kind", "target_s", "cutoff_h", "from_plan"):
        if key in attrs:
            setattr(e, key, attrs[key])
    if e.elevation_gain_m is not None and e.elevation_loss_m is None:
        e.elevation_loss_m = e.elevation_gain_m  # a loop: the race comes down what it climbs
    if not e.kind:
        e.kind = races.infer_kind(e.name, e.distance_km, e.elevation_gain_m)


def set_status(db: Session, event_id: int, status: str) -> None:
    """Outcome given by the runner: "dns" (cancelled, not started), "dnf" (not finished; its run stays linked), or
    "planned" (as planned: done when its run is linked)."""
    e = db.get(RaceEvent, event_id)
    if status == "dns":
        e.activity_id = None
    e.status = status if status != "planned" or not e.activity_id else "done"
    db.commit()


def delete_event(db: Session, event_id: int) -> bool:
    """Delete a race; False if it does not exist."""
    e = db.get(RaceEvent, event_id)
    if not e:
        return False
    courses.delete(db, event_id)  # an id may be used again by a later race
    db.delete(e)
    db.commit()
    return True
