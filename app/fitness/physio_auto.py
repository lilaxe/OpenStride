"""Automatic heart rates of the profile and where each comes from: what an empty field stands for."""

from datetime import date, datetime

from sqlalchemy.orm import Session

from app.config import HR_MAX, HR_REST
from app.db.models import AthleteZones
from app.fitness.training_status import _auto_hr_max
from app.fitness.zones_cache import ROW_ID, source_hr_zones
from app.wellness.service import resting_hr_at, resting_hr_series


def automatic(db: Session, today: date | None = None) -> dict:
    """Max HR, resting HR and zone bounds used without a value entered, each with its source (None: unknown)."""
    today = today or date.today()
    runs = None if HR_MAX else _auto_hr_max(db, datetime.combine(today, datetime.max.time()))
    rest = resting_hr_at(resting_hr_series(db), today)
    zones = source_hr_zones(db)
    row = db.get(AthleteZones, ROW_ID)
    return {
        "hr_max": round(HR_MAX or runs) if HR_MAX or runs else None,
        "hr_max_source": "config" if HR_MAX else "runs" if runs else None,
        "hr_rest": round(rest or HR_REST),
        "hr_rest_source": "watch" if rest else "default",
        "zones": [z["max"] for z in zones[:-1]] if zones else None,
        "zones_source": (row.source or "strava") if zones and row else None,
    }
