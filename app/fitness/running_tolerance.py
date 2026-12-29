"""Running tolerance (Load tab): weekly impact load of the runs against the load the legs are used to.

Inspired by the Garmin "Running tolerance" (Forerunner 970, 2025), whose formula is not published:
this is an estimate in the same spirit, calibrated on one athlete's Garmin values (2025-2026).

- Impact load of a run, in km of easy running on flat ground ("impact km"):
      km × (speed / easy speed) ^ INTENSITY_EXPONENT + DESCENT_KM_PER_100M × descent / 100 m
  Easy speed = EASY_SHARE_OF_MAS × MAS of the reference level (app.fitness.level). Faster running loads
  each km a little more; a descent adds impact (eccentric landings), slow trail or walking less per km.
  Descent: the elevation loss chosen by the athlete, else the recorded one (Garmin), else the elevation gain (loops).
- Tolerance, in impact km per week: it moves towards a target, CHRONIC_FACTOR × chronic load
  (exponential average of the weekly impact load, CHRONIC_WEEKS), by CATCH_UP of the gap each week, at most
  +MAX_RISE / −MAX_FALL of its value: it builds up slowly with regular training and fades slowly after a
  break. The tolerance of a week is the one reached at the end of the previous week (known on Monday).
- A week whose impact load reaches its tolerance is flagged (Garmin: proceed with care).

Calibration: weekly values of the athlete's Garmin (impact load ≈ 1.03 × km on road; tolerance over one
year): mean gap 3 km. The constants below are that calibration, not physiology from the literature.
"""

import json
from collections import defaultdict
from datetime import date, timedelta

from sqlalchemy.orm import Session

from app.db.models import Activity
from app.fitness.activity_types import RUN_TYPES
from app.fitness.level import current_level

EASY_SHARE_OF_MAS = 0.61  # easy speed / MAS (≈ 11.2 km/h at MAS 18.3)
DEFAULT_EASY_KMH = 11.0  # without a reference level
INTENSITY_EXPONENT = 0.3
DESCENT_KM_PER_100M = 0.3
CHRONIC_WEEKS = 4.0  # time constant of the chronic load (weeks)
CHRONIC_FACTOR = 1.6
CATCH_UP = 0.1  # share of the gap to the target covered in one week
MAX_RISE = 0.05  # per week
MAX_FALL = 0.07  # per week


def _descent_m(a: Activity) -> float:
    if a.elevation_choice:  # D- read again on request (app.tracks.activity_climb)
        return a.elevation_loss_m
    try:
        loss = json.loads(a.raw_json or "{}").get("elevationLoss")
    except (TypeError, ValueError):
        loss = None
    return float(loss if loss is not None else (a.total_elevation_gain or 0))


def impact_load(a: Activity, easy_kmh: float) -> float:
    """Impact load of a run, in km of easy running on flat ground (see the module docstring)."""
    km = (a.distance_m or 0) / 1000
    if km <= 0:
        return 0.0
    hours = (a.moving_time_s or 0) / 3600
    speed_factor = ((km / hours) / easy_kmh) ** INTENSITY_EXPONENT if hours > 0 else 1.0
    return km * speed_factor + DESCENT_KM_PER_100M * _descent_m(a) / 100


def tolerance_series(weekly_impact: list[float]) -> list[float]:
    """Tolerance at the end of each week of `weekly_impact` (consecutive weeks, oldest first)."""
    chronic = tolerance = None
    out = []
    for load in weekly_impact:
        if chronic is None:  # first week: no history yet, start at the steady state of that load
            chronic = load
            tolerance = CHRONIC_FACTOR * chronic
        chronic += (load - chronic) / CHRONIC_WEEKS
        step = CATCH_UP * (CHRONIC_FACTOR * chronic - tolerance)
        tolerance += max(-MAX_FALL * tolerance, min(MAX_RISE * tolerance, step))
        out.append(tolerance)
    return out


def easy_speed_kmh(db: Session, today: date) -> float:
    level = current_level(db, today)
    return EASY_SHARE_OF_MAS * level["mas"] if level and level.get("mas") else DEFAULT_EASY_KMH


def running_tolerance(db: Session, today: date, weeks: int) -> dict:
    """Calendar weeks (Monday -> Sunday, the current one up to today) of the last `weeks`: run distance,
    impact load, tolerance, flag. The tolerance runs over the whole history (it remembers older training)."""
    runs = db.query(Activity).filter(Activity.type.in_(RUN_TYPES)).order_by(Activity.start_date_local).all()
    if not runs:
        return {"available": False, "weeks": []}
    easy = easy_speed_kmh(db, today)
    monday = today - timedelta(days=today.weekday())
    first = runs[0].start_date_local.date()
    first_monday = first - timedelta(days=first.weekday())

    km: dict[date, float] = defaultdict(float)
    impact: dict[date, float] = defaultdict(float)
    for a in runs:
        day = a.start_date_local.date()
        if day > today:
            continue
        week = day - timedelta(days=day.weekday())
        km[week] += (a.distance_m or 0) / 1000
        impact[week] += impact_load(a, easy)

    mondays = [first_monday + timedelta(weeks=i) for i in range((monday - first_monday).days // 7 + 1)]
    ends = tolerance_series([impact[m] for m in mondays])
    out = []
    for i, m in enumerate(mondays[-weeks:], start=len(mondays) - min(weeks, len(mondays))):
        tolerance = ends[i - 1] if i > 0 else ends[0]
        current = m == monday
        out.append({
            "week_start": m.isoformat(),
            "week_ending": (today if current else m + timedelta(days=6)).isoformat(),
            "current": current,
            "distance_km": round(km[m], 1),
            "impact_km": round(impact[m], 1),
            "tolerance_km": round(tolerance, 1),
            "over": impact[m] >= tolerance,
        })
    return {"available": True, "easy_kmh": round(easy, 1), "weeks": out}
