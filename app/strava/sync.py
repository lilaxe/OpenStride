"""Strava sync: all activities since the start of the history, upserted into the database."""

import json
import logging
from datetime import date, datetime, timezone

from app.db.database import SessionLocal
from app.db.models import Activity
from app.fitness.activity_category import keep_category
from app.fitness.deleted_activities import deleted_ids
from app.fitness.elevation import keep_choice
from app.sources import sync_progress
from app.sources.sync_state import drop_imported_duplicates, history_start, mark_synced, purge_other_sources
from app.strava.client import list_activities

log = logging.getLogger(__name__)

COMMIT_EVERY = 50  # activities between two commits: a sync stopped early keeps what is read


def _parse_dt(value: str | None) -> datetime | None:
    """Strava ISO date ("...Z") -> datetime with UTC timezone."""
    if not value:
        return None
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def _activity(raw: dict) -> Activity:
    latlng = raw.get("start_latlng") or [None, None]
    return Activity(
        id=raw["id"],
        source="strava",
        name=raw.get("name"),
        type=raw.get("type"),
        sport_type=raw.get("sport_type"),
        start_date=_parse_dt(raw.get("start_date")),
        start_date_local=_parse_dt(raw.get("start_date_local")),
        timezone=raw.get("timezone"),
        distance_m=raw.get("distance"),
        moving_time_s=raw.get("moving_time"),
        elapsed_time_s=raw.get("elapsed_time"),
        total_elevation_gain=raw.get("total_elevation_gain"),
        average_speed=raw.get("average_speed"),
        max_speed=raw.get("max_speed"),
        average_heartrate=raw.get("average_heartrate"),
        max_heartrate=raw.get("max_heartrate"),
        average_cadence=raw.get("average_cadence"),
        suffer_score=raw.get("suffer_score"),
        workout_type=raw.get("workout_type"),
        start_lat=latlng[0],
        start_lng=latlng[1],
        summary_polyline=(raw.get("map") or {}).get("summary_polyline"),
        gear_id=raw.get("gear_id"),
        raw_json=json.dumps(raw),
        synced_at=datetime.now(timezone.utc),
    )


def sync_activities() -> int:
    """Fetch all activities since history_start() and upsert them into the DB.

    Return the number of NEW activities (absent from the database before the sync);
    already known activities are updated without being counted. A sync stopped by the rate limit
    keeps what is already read (committed every COMMIT_EVERY activities), then raises.
    """
    start, today = history_start(), date.today().isoformat()
    after_epoch = int(datetime.fromisoformat(start).replace(tzinfo=timezone.utc).timestamp())
    latest_day = start

    db = SessionLocal()
    new = seen = 0
    sync_progress.update(0, 0, "activities")
    try:
        deleted = deleted_ids(db)
        try:
            for raw in list_activities(after_epoch):
                if raw["id"] in deleted:
                    continue
                known = db.get(Activity, raw["id"])
                new += known is None
                seen += 1
                latest_day = max(latest_day, (raw.get("start_date_local") or start)[:10])
                sync_progress.update(new, sync_progress.period_percent(latest_day, start, today))
                db.merge(keep_choice(known, keep_category(db, _activity(raw))))
                if seen % COMMIT_EVERY == 0:
                    db.commit()
        except RuntimeError:
            if seen:
                mark_synced(db)
            db.commit()
            raise
        purge_other_sources(db, "strava")
        drop_imported_duplicates(db)
        mark_synced(db)
        db.commit()
        log.info("Strava sync: %d new activities (%d read again)", new, seen)
    finally:
        db.close()
    return new
