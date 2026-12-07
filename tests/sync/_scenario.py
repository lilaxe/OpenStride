"""Sync scenarios run in a subprocess on a temporary database (see test_sync_resilience.py)."""

import json
import sys
from datetime import date, timedelta

from app.db.database import SessionLocal, init_db
from app.db.models import Activity
from app.garmin import client, sync
from app.sources import sync_progress
from app.sources.sync_state import history_start, is_first_sync, listed_from, set_history_weeks

TODAY = date.today()


def fake(day: date, i: int) -> dict:
    return {"activityId": 1000 + i, "activityName": f"run {i}", "activityType": {"typeKey": "running"},
            "startTimeLocal": f"{day.isoformat()} 07:00:00", "startTimeGMT": f"{day.isoformat()} 06:00:00",
            "distance": 10000.0, "duration": 3000.0}


def listing(start: str, fail_after: int | None = None):
    """Ascending listing from `start` to today, one activity per day; stops with a quota error after `fail_after`."""
    day, i = date.fromisoformat(start), 0
    while day <= TODAY:
        if fail_after is not None and i >= fail_after:
            raise RuntimeError("Garmin rate limit reached, try again later")
        yield fake(day, (day - date(2000, 1, 1)).days)
        day += timedelta(days=1)
        i += 1


def count() -> int:
    db = SessionLocal()
    try:
        return db.query(Activity).count()
    finally:
        db.close()


def main() -> dict:
    init_db()
    out = {}
    set_history_weeks(30)
    sync.backfill_tracks = lambda db, limit: 0  # no download here
    asked = []

    def patched(start):
        asked.append(start)
        return listing(start, fail_after=120 if len(asked) == 1 else None)

    client.list_activities = patched

    # 1. first sync stopped by the quota after 120 activities: they are kept, first sync is over
    try:
        sync.sync_activities()
        out["interrupted"] = False
    except RuntimeError:
        out["interrupted"] = True
    out["kept_after_interruption"] = count()
    out["first_sync_after_interruption"] = is_first_sync()
    out["listed_from_after_interruption"] = listed_from("garmin")

    # 2. the next sync resumes from the most recent activity stored (not from the whole history)
    sync.sync_activities()
    out["resume_start_is_recent"] = asked[1] > history_start()
    out["total_after_resume"] = count()
    # (the listing stopped at 120 days from the start: the resume covers the rest of the period only,
    #  the first part is complete, so the total is the whole period)
    out["listed_from_after_complete"] = listed_from("garmin")

    # 3. a longer period chosen later: the older activities are listed again
    set_history_weeks(40)
    before = count()
    sync.sync_activities()
    out["longer_period_start"] = asked[2] == history_start()
    out["longer_period_added"] = count() - before

    # 4. percentage of the period
    out["percent_mid"] = sync_progress.period_percent(
        (date.fromisoformat(history_start()) + (TODAY - date.fromisoformat(history_start())) / 2).isoformat(),
        history_start(), TODAY.isoformat())
    return out


if __name__ == "__main__":
    print(json.dumps(main()))
    sys.exit(0)
