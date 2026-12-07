"""Reference races entered manually (Analysis tab): date, distance, time.

For a race missing from the synced runs (watch forgotten, race before the watch) or
poorly measured. They count as tagged races in the choice of the reference race time
(app.fitness.aerobic_fitness): a race less than 8 weeks old dominates the level. Stored in
the database (app_settings, key `manual_races`): [{"id", "date", "distance_km", "time_s", "name"}].
"""

import json
from datetime import date

from sqlalchemy.orm import Session

from app.db.models import AppSetting

KEY = "manual_races"
DISTANCE_KM_RANGE = (1.0, 50.0)
PACE_S_RANGE = (150, 720)  # 2:30 to 12:00 /km: beyond, probably a wrong entry


def get(db: Session) -> list[dict]:
    row = db.get(AppSetting, KEY)
    return json.loads(row.value) if row else []


def _save(db: Session, races: list[dict]) -> None:
    row = db.get(AppSetting, KEY)
    if races:
        if row is None:
            row = AppSetting(key=KEY, value="")
            db.add(row)
        row.value = json.dumps(races)
    elif row is not None:
        db.delete(row)
    db.commit()


def validate(day: date, distance_km: float, time_s: float, today: date) -> str | None:
    """Readable error message, or None if the entry is plausible."""
    if day > today:
        return "date in the future"
    if not DISTANCE_KM_RANGE[0] <= distance_km <= DISTANCE_KM_RANGE[1]:
        return f"distance between {DISTANCE_KM_RANGE[0]:g} and {DISTANCE_KM_RANGE[1]:g} km"
    pace = time_s / distance_km
    if not PACE_S_RANGE[0] <= pace <= PACE_S_RANGE[1]:
        return "implausible time for this distance (pace outside 2:30 to 12:00 /km)"
    return None


def add(db: Session, day: date, distance_km: float, time_s: float, name: str | None) -> dict:
    races = get(db)
    race = {"id": max((r["id"] for r in races), default=0) + 1, "date": day.isoformat(),
            "distance_km": round(distance_km, 3), "time_s": round(time_s), "name": (name or "").strip() or "Manual race"}
    _save(db, [*races, race])
    return race


def delete(db: Session, race_id: int) -> bool:
    races = get(db)
    kept = [r for r in races if r["id"] != race_id]
    if len(kept) == len(races):
        return False
    _save(db, kept)
    return True
