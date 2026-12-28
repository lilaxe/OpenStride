"""Seeded database + fitness computations, run in a subprocess on a temporary data folder
(OPENSTRIDE_DATA_DIR) so that the global engine never touches the real database.

Prints one JSON document: the computed results (test_computations.py)."""

import json
import re
from datetime import date, datetime, timedelta

from app.db.database import SessionLocal, init_db
from app.db.models import Activity
from tests.fitness.frozen_date import FIXED_TODAY, freeze_app_clock

TODAY = FIXED_TODAY  # the day the application sees (frozen_date)
RACE_KM, RACE_S = 10.0, 2700  # reference race: 10 km in 45:00
RACE_DAYS_AGO = 21


def _activity(i: int, day: date, km: float, minutes: float, hr: float | None, workout_type: int | None = None,
              name: str = "run") -> Activity:
    start = datetime.combine(day, datetime.min.time()).replace(hour=7)
    seconds = round(minutes * 60)
    return Activity(
        id=9000 + i, source="garmin", name=name, type="Run", sport_type="Run",
        start_date=start, start_date_local=start, timezone="UTC",
        distance_m=km * 1000, moving_time_s=seconds, elapsed_time_s=seconds, total_elevation_gain=40.0,
        average_speed=km * 1000 / seconds, max_speed=km * 1000 / seconds * 1.2,
        average_heartrate=hr, max_heartrate=(hr + 20) if hr else None, workout_type=workout_type,
        raw_json="{}", synced_at=datetime.now())


def seed() -> None:
    """12 weeks: 3 easy runs (8 km, 6:00/km, HR 140) and a Sunday long run (16 km) per week, plus
    one reference race of 10 km in 45:00. The last 10 days are left empty (rest, for the form)."""
    db = SessionLocal()
    try:
        i = 0
        for offset in range(7 * 12, 10, -1):
            day = TODAY - timedelta(days=offset)
            if day.weekday() in (1, 3, 5):
                db.add(_activity(i, day, 8.0, 48, 140))
            elif day.weekday() == 6:
                db.add(_activity(i, day, 16.0, 100, 142, workout_type=2, name="long run"))
            else:
                continue
            i += 1
        db.add(_activity(i, TODAY - timedelta(days=RACE_DAYS_AGO), RACE_KM, RACE_S / 60, 172,
                         workout_type=1, name="10 km race"))
        db.commit()
    finally:
        db.close()


_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def shape(value):
    """Structure of a JSON value: keys and types, never the values (stable from one day to the next)."""
    if isinstance(value, dict):
        if value and all(_DATE.match(k) for k in value):  # a calendar keyed by date: the dates move with the day
            return {"<date>": shape(value[min(value)])}
        return {k: shape(v) for k, v in sorted(value.items())}
    if isinstance(value, list):
        return [shape(value[0])] if value else []
    if value is None:
        return "null"
    return type(value).__name__


def compute() -> dict:
    from app.fitness import cache
    from app.fitness.daily_load import daily_loads
    from app.fitness.form_curve import form_curve
    from app.fitness.cache import fitness_reference, level_series  # same heat correction as current_level
    from app.fitness.level import current_level, level_history
    from app.fitness.race_prediction import predict_races, prediction_history
    from app.plan.training_week import training_week_facts

    db = SessionLocal()
    try:
        out = {}
        loads, hard = daily_loads(db, TODAY - timedelta(days=90), TODAY)
        out["loads"] = {d.isoformat(): v for d, v in loads.items()}
        out["hard_days"] = sorted(d.isoformat() for d in hard)
        out["form"] = form_curve(db, 12, TODAY)
        out["level"] = current_level(db, TODAY)
        # weekly level curve (one pass) against the level computed day by day
        ends = [TODAY - timedelta(weeks=w) for w in range(12, -1, -1)]
        out["level_history"] = level_history(db, TODAY, ends)
        out["level_series_raw"] = level_series(db, TODAY, tuple(ends))
        out["level_by_day"] = [fitness_reference(db, d).get("vdot") for d in ends]
        out["prediction"] = predict_races(db, TODAY)
        out["prediction_history"] = prediction_history(db, 13, TODAY)
        out["prediction_by_day"] = [predict_races(db, d) for d in ends]
        out["training_week"] = training_week_facts(db, TODAY)
        db.query(Activity).filter(Activity.workout_type.isnot(1)).update({"average_heartrate": None})
        db.commit()
        cache.invalidate()
        out["race_level"] = fitness_reference(db, TODAY)
        return out
    finally:
        db.close()


if __name__ == "__main__":
    freeze_app_clock()
    init_db()
    seed()
    print(json.dumps(compute(), default=str))
