"""Plan display settings (Tuning tab), kept in the database (app_settings table).

Not generation parameters: they change what the Plan tab shows, never the workouts of a plan.
- bike alternatives: the road bike version of each running workout (app.plan.bike) in the workout
  detail; on by default.
"""

from sqlalchemy.orm import Session

from app.db.models import AppSetting

BIKE_ALTERNATIVES_KEY = "plan_bike_alternatives"  # "0": hidden; absent or "1": shown


def bike_alternatives(db: Session) -> bool:
    """True if the workout detail offers the bike alternative of a running workout."""
    row = db.get(AppSetting, BIKE_ALTERNATIVES_KEY)
    return row is None or row.value != "0"


def set_bike_alternatives(db: Session, enabled: bool) -> bool:
    db.merge(AppSetting(key=BIKE_ALTERNATIVES_KEY, value="1" if enabled else "0"))
    db.commit()
    return bool(enabled)
