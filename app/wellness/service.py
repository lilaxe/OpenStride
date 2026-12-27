"""Daily health data (daily_wellness table): sync from the source and shared
reads (reference resting HR of a given day)."""

from bisect import bisect_right
from datetime import date, datetime, timedelta
from statistics import median

from sqlalchemy.orm import Session

from app import sources
from app.db.database import SessionLocal
from app.db.models import AppSetting, DailyWellness
from app.sources.sync_state import history_start

# The last days are downloaded again at each sync: the current day (and the night
# synced late by the watch) is only complete afterwards.
REFRESH_DAYS = 3
SYNC_WINDOW_DAYS = 93  # 3 sleep / HRV requests of 31 days per batch
# Reference resting HR of a day = median of the last 7 days: smooths out a restless night.
RESTING_HR_WINDOW_DAYS = 7
RESTING_HR_MIN_VALUES = 3
# To increment when the source provides new columns: the next sync
# downloads the whole history again once to fill them (2 = steps, calories, stages...).
FIELDS_VERSION = 2
FIELDS_VERSION_SETTING = "wellness_fields_version"


def sync_wellness() -> int:
    """Upsert of health data since the last known date (whole history on the first
    pass). Return the number of days updated; 0 if the source provides none."""
    source = sources.current()
    if not hasattr(source, "fetch_wellness"):
        return 0
    db = SessionLocal()
    try:
        key = f"wellness_range_{source.NAME}_{FIELDS_VERSION}"
        checkpoint = db.get(AppSetting, key)
        requested = date.fromisoformat(history_start())
        today = date.today()
        first, last = (map(date.fromisoformat, checkpoint.value.split("/")) if checkpoint
                       else (requested, requested - timedelta(days=1)))
        count = 0

        def store(start, stop):
            now = datetime.now()
            rows = 0
            for row in source.fetch_wellness(start, stop):
                db.merge(DailyWellness(**row, fetched_at=now))
                rows += 1
            db.merge(AppSetting(key=key, value=f"{min(first, start)}/{max(last, stop)}"))
            db.commit()
            return rows

        # Extend backwards in contiguous chunks, even when a period has no observations.
        while requested < first:
            start = max(requested, first - timedelta(days=SYNC_WINDOW_DAYS))
            count += store(start, first - timedelta(days=1))
            first = start
        start = max(requested, last - timedelta(days=REFRESH_DAYS))
        if start > last + timedelta(days=1):
            first = start
        while start <= today:
            stop = min(start + timedelta(days=SYNC_WINDOW_DAYS - 1), today)
            count += store(start, stop)
            last, start = stop, stop + timedelta(days=1)
        db.merge(AppSetting(key=FIELDS_VERSION_SETTING, value=str(FIELDS_VERSION)))
        db.commit()
        return count
    finally:
        db.close()


def resting_hr_series(db: Session) -> list[tuple[date, int]]:
    """(date, resting HR) of all measured days, sorted by date."""
    rows = (
        db.query(DailyWellness.date, DailyWellness.resting_hr)
        .filter(DailyWellness.resting_hr > 0)  # a zero from the device does not count as a measured day
        .order_by(DailyWellness.date)
        .all()
    )
    return [(d, hr) for d, hr in rows]


def resting_hr_at(series: list[tuple[date, int]], day: date) -> float | None:
    """Reference resting HR on day `day` (median of the 7 days up to `day` included), None
    if too few measurements (watch not worn, days before the first watch)."""
    end = bisect_right(series, (day, float("inf")))
    start = bisect_right(series, (day - timedelta(days=RESTING_HR_WINDOW_DAYS), float("inf")))
    values = [hr for _, hr in series[start:end]]
    return median(values) if len(values) >= RESTING_HR_MIN_VALUES else None
