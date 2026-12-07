"""Period of the shared slider (1 week up to the oldest activity, 2 weeks at least): calendar weeks, not rolling days.

"1 week" = the current week since Monday (2 days on a Tuesday); "4 weeks" = the
current week + the 3 full weeks before. Same bounds as the charts
hebdomadaires (lundi -> dimanche).
"""

from datetime import date, datetime, timedelta

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.db.models import Activity

# Safety ceiling of the period asked of the API (same as the longest history offered at the first sync);
# the slider itself stops at the oldest activity (history_weeks).
MAX_PERIOD_WEEKS = 520
MIN_SLIDER_WEEKS = 2  # a very short history still leaves a slider and a trend to compare


def clamp_weeks(weeks: int) -> int:
    return max(1, min(weeks, MAX_PERIOD_WEEKS))


def history_weeks(db: Session, today: date | None = None) -> dict:
    """Longest period of the slider: calendar weeks from the Monday of the oldest activity to this week
    (at least MIN_SLIDER_WEEKS), and the date of that activity (None without activity)."""
    today = today or date.today()
    oldest = db.query(func.min(Activity.start_date_local)).scalar()
    if oldest is None:
        return {"weeks": MIN_SLIDER_WEEKS, "oldest": None}
    monday = today - timedelta(days=today.weekday())
    first_monday = oldest.date() - timedelta(days=oldest.weekday())
    weeks = max(MIN_SLIDER_WEEKS, clamp_weeks((monday - first_monday).days // 7 + 1))
    return {"weeks": weeks, "oldest": oldest.date().isoformat()}


def period_start_date(today: date, weeks: int) -> date:
    """Starting Monday of the period of `weeks` calendar weeks ending today."""
    monday = today - timedelta(days=today.weekday())
    return monday - timedelta(weeks=max(1, weeks) - 1)


def period_start(now: datetime, weeks: int) -> datetime:
    """Start (Monday 00:00) of the period of `weeks` calendar weeks ending at `now`."""
    return datetime.combine(period_start_date(now.date(), weeks), datetime.min.time())
