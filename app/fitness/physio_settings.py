"""Physiological settings in Profile and Analysis: max and resting HR, heart rate zones,
calibration of the estimates and body weight (energy of a run, app/workouts/nutrition.py).

Stored in the database (app_settings, key `physio`); they take precedence over the private/.env values
(HR_MAX, VO2MAX_FACTOR) and over the zones read from Strava / Garmin. Absent: original
behaviour (.env, watch zones, max HR derived from runs).
"""

import itertools
import json
from datetime import date
from statistics import median

from sqlalchemy.orm import Session

from app.config import HR_MAX, HR_REST, VO2MAX_FACTOR
from app.db.models import AppSetting
from app.fitness import mas_test

KEY = "physio"
HR_MAX_RANGE = (120, 230)
HR_REST_RANGE = (25, 110)
VO2MAX_PCT_RANGE = (-30.0, 30.0)
WEIGHT_RANGE = (30.0, 200.0)  # kg
FIELDS = ("hr_max", "hr_rest", "zones", "vo2max_pct", "weight_kg")
N_BOUNDS = 4  # upper bounds of Z1 to Z4; Z5 open


def get(db: Session) -> dict:
    """Values entered by the user. An empty field leaves its automatic value in place."""
    row = db.get(AppSetting, KEY)
    data = json.loads(row.value) if row else {}
    return {k: data.get(k) for k in FIELDS}


def problem(values: dict, known_max: int | None = None) -> str | None:
    """Message if the values are invalid, otherwise None. `known_max`: max HR in use when none is entered."""
    hr_max, zones, pct = values.get("hr_max"), values.get("zones"), values.get("vo2max_pct")
    if hr_max is not None and not HR_MAX_RANGE[0] <= hr_max <= HR_MAX_RANGE[1]:
        return f"Max HR between {HR_MAX_RANGE[0]} and {HR_MAX_RANGE[1]}."
    rest = values.get("hr_rest")
    if rest is not None and not HR_REST_RANGE[0] <= rest <= HR_REST_RANGE[1]:
        return f"Resting HR between {HR_REST_RANGE[0]} and {HR_REST_RANGE[1]}."
    if zones is not None:
        if len(zones) != N_BOUNDS or any(b <= a for a, b in itertools.pairwise(zones)):
            return "Zones: 4 increasing bounds (end of Z1, Z2, Z3, Z4)."
        if zones[0] < 60:
            return "Zones: end of Z1 at 60 bpm at least."
        cap = hr_max or known_max or HR_MAX or HR_MAX_RANGE[1]
        if zones[-1] >= cap:
            return f"Zones: the end of Z4 must stay below max HR ({cap} bpm)."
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
    if data.get("vo2max_pct") and not _previous_model(json.loads(row.value) if row else {}):
        data["run_model"] = 2
    if data:
        if row is None:
            row = AppSetting(key=KEY, value="")
            db.add(row)
        row.value = json.dumps(data)
    elif row is not None:
        db.delete(row)
    db.commit()
    return get(db)


def _previous_model(data: dict) -> bool:
    """An existing non-zero correction was chosen for the earlier estimate. Keep that pairing until reset."""
    pct = data.get("vo2max_pct")
    adjusted = VO2MAX_FACTOR != 1 if pct is None else pct != 0
    return adjusted and data.get("run_model", 1) == 1


def previous_run_model(db: Session) -> bool:
    """Protect an existing calibration from compounding with the new submaximal running estimate. A MAS test pauses
    the calibration, and the estimate it corrects is the current one."""
    if mas_test.current(db):
        return False
    row = db.get(AppSetting, KEY)
    return _previous_model(json.loads(row.value) if row else {})


def hr_max_override(db: Session) -> int | None:
    """Max HR set in the app, otherwise HR_MAX from private/.env, otherwise None (derived from runs)."""
    return get(db)["hr_max"] or HR_MAX or None


def resting_summary(values: list[float], measured: int, fixed: float | None, week: float | None) -> dict:
    """Report the resting heart rates used by the accepted runs, including gaps in watch coverage, and the one of the
    current week (`week`: watch median, None without enough readings), the only figure shown, as in Profile."""
    source = "profile" if fixed else "config" if not measured else "measured" if measured == len(values) else "mixed"
    return {"hr_rest": round(median(values)) if values else fixed or HR_REST, "hr_rest_source": source,
            "hr_rest_measured": measured, "hr_rest_default": HR_REST,
            "hr_rest_week": round(fixed or week or HR_REST), "hr_rest_week_watch": bool(week) and not fixed}


def vo2max_factors(db: Session, days: list[date]) -> list[float]:
    """Factor applied to the estimated VO2max on each day: calibration in % entered, otherwise VO2MAX_FACTOR (.env).
    A MAS test pauses it, then gives it back as its own correction fades (app.fitness.mas_test): no jump on the day the
    test stops counting. A calibration of the previous model stays off until then: it belongs to the other estimate."""
    pct = get(db)["vo2max_pct"]
    full = round(1 + pct / 100, 4) if pct is not None else VO2MAX_FACTOR
    if full == 1 or not days:
        return [1.0] * len(days)
    row = db.get(AppSetting, KEY)
    if _previous_model(json.loads(row.value) if row else {}) and mas_test.current(db):
        return [1.0] * len(days)
    tests = mas_test.history(db, max(days))
    weights = [test.weight(day) if (test := mas_test.active(tests, day)) else 0.0 for day in days]
    return [round(1 + (full - 1) * (1 - w), 4) for w in weights]


def vo2max_factor(db: Session, day: date | None = None) -> float:
    """Factor of one day (today by default), see vo2max_factors."""
    return vo2max_factors(db, [day or date.today()])[0]


def zones_override(db: Session) -> list[dict] | None:
    """Zones in Strava format ([{"min", "max"}], max -1 for the last one) if they are set."""
    bounds = get(db)["zones"]
    if not bounds:
        return None
    lows = [0, *bounds]
    return [{"min": lo, "max": hi} for lo, hi in zip(lows, [*bounds, -1], strict=True)]
