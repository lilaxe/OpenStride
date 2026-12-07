"""AI coach settings (Analysis tab), kept in the database (app_settings table)."""

from sqlalchemy.orm import Session

from app.db.models import AppSetting

BIKE_SETTING = "coach_bike"  # "1": workouts offered with their bike alternative


def bike_suggestions(db: Session) -> bool:
    """True if the coach may suggest cycling ("Suggestions with bike" setting)."""
    row = db.get(AppSetting, BIKE_SETTING)
    return bool(row and row.value == "1")


def set_bike_suggestions(db: Session, enabled: bool) -> bool:
    db.merge(AppSetting(key=BIKE_SETTING, value="1" if enabled else "0"))
    db.commit()
    return enabled
