"""Garmin sync: activity summaries, then GPS tracks / HR streams read from the original files."""

import json
import logging
from datetime import date, datetime, timedelta, timezone

import requests
from sqlalchemy.orm import Session

from app.config import GARMIN_FIT_PER_SYNC
from app.db.database import SessionLocal
from app.db.models import Activity, ActivityStream
from app.fitness.activity_category import keep_category
from app.fitness.deleted_activities import deleted_ids
from app.fitness.elevation import keep_choice
from app.garmin import client, fit
from app.garmin.mapping import activity_fields
from app.sources import sync_progress
from app.sources.sync_state import (
    drop_imported_duplicates,
    history_start,
    listed_from,
    mark_synced,
    purge_other_sources,
    set_listed_from,
)

log = logging.getLogger(__name__)

# Incremental sync: activities since the most recent one already in the database minus this margin
# (runs edited or sent late by the watch). The whole history only on the
# first pass: listing it again each time cost ~1 request per 99 activities of the quota.
OVERLAP_DAYS = 14
COMMIT_EVERY = 50  # activities between two commits: a sync stopped early keeps what is read
EMPTY_FILE = {"time": None, "heartrate": None, "distance": None, "latlng": []}  # FIT read, no usable data


def _list_start(db: Session) -> str:
    """Start date of the list to request: the whole history period if it starts earlier than what a
    previous listing covered (first sync, or a longer period chosen later), otherwise the recent window."""
    start = history_start()
    covered = listed_from("garmin")
    latest = (db.query(Activity.start_date_local).filter(Activity.source == "garmin")
              .order_by(Activity.start_date_local.desc()).first())
    if latest and latest[0] and covered and start >= covered:
        recent = (latest[0].date() - timedelta(days=OVERLAP_DAYS)).isoformat()
        start = max(start, recent)
    return min(start, date.today().isoformat())


def sync_activities() -> int:
    """Fetch activity summaries (whole history on the first pass, otherwise the
    last OVERLAP_DAYS days since the most recent one in the database) and upsert into the DB, then
    complete the missing GPS tracks (heat map) from the FIT files.

    Return the number of NEW activities (absent from the database before the sync): the
    activities of the overlap window, already known, are updated without being counted.
    """
    db = SessionLocal()
    new = seen = 0
    try:
        start = _list_start(db)
        today = date.today().isoformat()
        sync_progress.update(0, 0, "activities")
        deleted = deleted_ids(db)
        try:
            for raw in client.list_activities(start):
                fields = activity_fields(raw)
                if fields["id"] in deleted:
                    continue
                known = db.get(Activity, fields["id"])
                new += known is None
                seen += 1
                day = fields["start_date_local"].isoformat() if fields.get("start_date_local") else None
                sync_progress.update(new, sync_progress.period_percent(day, start, today))
                # summary_polyline not set: merge keeps the track already extracted from the FIT
                read = Activity(**fields, synced_at=datetime.now(timezone.utc))
                db.merge(keep_choice(known, keep_category(db, read)))
                if seen % COMMIT_EVERY == 0:
                    db.commit()
        except RuntimeError:
            # quota or deadline: keep what is read (the listing is ascending, the next sync resumes
            # from the most recent activity stored), then report the error
            if seen:
                mark_synced(db)
            db.commit()
            raise
        purged = purge_other_sources(db, "garmin")
        drop_imported_duplicates(db)
        set_listed_from(db, "garmin", min(start, history_start()))
        mark_synced(db)
        db.commit()
        log.info("Garmin sync: %d new activities (%d read again in the window)", new, seen)
        if purged:
            log.info("Garmin sync: %d activities from another source replaced", purged)

        sync_progress.update(new, 0, "tracks")
        tracks = backfill_tracks(db, GARMIN_FIT_PER_SYNC)
        if tracks:
            log.info("Garmin sync: %d GPS tracks fetched", tracks)
    finally:
        db.close()
    return new


def store_fit(db: Session, activity: Activity, parsed: dict) -> None:
    """Track (polyline) + HR streams of an already read FIT. Polyline "" = FIT read but without
    usable GPS: the activity is no longer retried by backfill_tracks."""
    activity.summary_polyline = fit.encode_polyline(parsed["latlng"]) or ""
    if db.get(ActivityStream, activity.id) is None:
        # merge: the coach analysis may write the stream of the same run at the same time
        db.merge(
            ActivityStream(
                activity_id=activity.id,
                time_json=json.dumps(parsed["time"]) if parsed["heartrate"] else None,
                heartrate_json=json.dumps(parsed["heartrate"]) if parsed["heartrate"] else None,
                distance_json=json.dumps(parsed["distance"]) if parsed["distance"] else None,
                altitude_json=json.dumps(parsed["altitude"]) if parsed.get("altitude") else None,
                fetched_at=datetime.now(),
            )
        )
    db.commit()


def backfill_tracks(db: Session, limit: int) -> int:
    """Download the FIT files of GPS activities (known start point) without a track, from most
    recent to oldest, `limit` per call: the history fills up over the syncs."""
    # hasPolyline is documented but absent from the responses: GPS start point = outdoor
    # activity. The stream may already be cached (read on demand by the coach analysis) without
    # the track having been: only summary_polyline NULL counts ("" = already tried).
    todo = (
        db.query(Activity)
        .filter(Activity.source == "garmin", Activity.summary_polyline.is_(None), Activity.start_lat.isnot(None))
        .order_by(Activity.start_date.desc())
        .limit(limit)
        .all()
    )

    done = 0
    for i, activity in enumerate(todo):
        try:
            parsed = fit.parse_activity_file(*client.download_activity_file(activity.id))
        except RuntimeError:
            break  # rate limit: resumed at the next sync
        except requests.HTTPError as e:
            if e.response is not None and e.response.status_code == 404:
                parsed = EMPTY_FILE
            else:
                continue  # transient server error: retried at the next sync
        except requests.RequestException as e:
            log.warning("Garmin file %s not downloaded: %s", activity.id, e)
            continue
        except Exception as e:  # corrupt or unsupported file (FIT / GPX / zip parsing): never retried
            log.warning("Garmin file %s unreadable: %s", activity.id, e)
            parsed = EMPTY_FILE
        store_fit(db, activity, parsed)
        done += 1
        sync_progress.update(sync_progress.snapshot()["synced"], round(100 * (i + 1) / len(todo)), "tracks")
    return done
