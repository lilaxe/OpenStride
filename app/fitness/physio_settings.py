"""Physiological settings entered in the Analysis tab: max HR, heart rate zones and calibration of the
estimated VO2max (in %, to align it with the watch's), body weight (energy of a run, app/workouts/nutrition.py).

Stored in the database (app_settings, key `physio`); they take precedence over the private/.env values
(HR_MAX, VO2MAX_FACTOR) and over the zones read from Strava / Garmin. Absent: original
behaviour (.env, watch zones, max HR derived from runs).
"""

import itertools
import json

from sqlalchemy.orm import Session

from app.config import HR_MAX, VO2MAX_FACTOR
from app.db.models import AppSetting

KEY = "physio"
HR_MAX_RANGE = (120, 230)
VO2MAX_PCT_RANGE = (-30.0, 30.0)
WEIGHT_RANGE = (30.0, 200.0)  # kg
FIELDS = ("hr_max", "zones", "vo2max_pct", "weight_kg")
N_BOUNDS = 4  # upper bounds of Z1 to Z4; Z5 open


def get(db: Session) -> dict:
    """{"hr_max": int | None, "zones": [4 bounds] | None, "vo2max_pct": float | None, "weight_kg": float | None}."""
    row = db.get(AppSetting, KEY)
    data = json.loads(row.value) if row else {}
    return {k: data.get(k) for k in FIELDS}


def problem(values: dict) -> str | None:
    """Message if the values are invalid, otherwise None."""
    hr_max, zones, pct = values.get("hr_max"), values.get("zones"), values.get("vo2max_pct")
    if hr_max is not None and not HR_MAX_RANGE[0] <= hr_max <= HR_MAX_RANGE[1]:
        return f"Max HR between {HR_MAX_RANGE[0]} and {HR_MAX_RANGE[1]}."
    if zones is not None:
        if len(zones) != N_BOUNDS or any(b <= a for a, b in itertools.pairwise(zones)):
            return "Zones: 4 increasing bounds (end of Z1, Z2, Z3, Z4)."
        if zones[0] < 60:
            return "Zones: end of Z1 at 60 bpm at least."
        cap = hr_max or HR_MAX
        if cap and zones[-1] >= cap:
            return "Zones: the end of Z4 must stay below max HR."
    if pct is not None and not VO2MAX_PCT_RANGE[0] <= pct <= VO2MAX_PCT_RANGE[1]:
        return f"VO2max calibration between {VO2MAX_PCT_RANGE[0]:g} and +{VO2MAX_PCT_RANGE[1]:g} %."
    weight = values.get("weight_kg")
    if weight is not None and not WEIGHT_RANGE[0] <= weight <= WEIGHT_RANGE[1]:
        return f"Weight between {WEIGHT_RANGE[0]:g} and {WEIGHT_RANGE[1]:g} kg."
    return None


def save(db: Session, values: dict) -> dict:
    """Store the settings (None = original value); validate with problem() first."""
    data = {k: values.get(k) for k in FIELDS if values.get(k) is not None}
    row = db.get(AppSetting, KEY)
    if data:
        if row is None:
            row = AppSetting(key=KEY, value="")
            db.add(row)
        row.value = json.dumps(data)
    elif row is not None:
        db.delete(row)
    db.commit()
    return get(db)


def hr_max_override(db: Session) -> int | None:
    """Max HR set in the app, otherwise HR_MAX from private/.env, otherwise None (derived from runs)."""
    return get(db)["hr_max"] or HR_MAX or None


def vo2max_factor(db: Session) -> float:
    """Factor applied to the estimated VO2max: calibration in % entered, otherwise VO2MAX_FACTOR (.env)."""
    pct = get(db)["vo2max_pct"]
    return round(1 + pct / 100, 4) if pct is not None else VO2MAX_FACTOR


def zones_override(db: Session) -> list[dict] | None:
    """Zones in Strava format ([{"min", "max"}], max -1 for the last one) if they are set."""
    bounds = get(db)["zones"]
    if not bounds:
        return None
    lows = [0, *bounds]
    return [{"min": lo, "max": hi} for lo, hi in zip(lows, [*bounds, -1], strict=True)]
