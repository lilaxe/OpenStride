"""Cache of the HR / time / distance / altitude streams of activities, fetched on demand."""

import json
from datetime import datetime

from sqlalchemy.orm import Session

from app import sources
from app.sources.deadline import deadline
from app.db.models import Activity, ActivityStream
from app.fitness import cache as fitness_cache
from app.fitness import elevation


FETCH_DEADLINE_S = 30  # one download (quota wait included) never blocks a request longer than this


def is_cached(activity: Activity, db: Session) -> bool:
    """The stream of the activity is already stored (possibly empty: "already tried")."""
    return db.get(ActivityStream, activity.id) is not None


def get_or_fetch_streams(activity: Activity, db: Session) -> dict | None:
    """HR / time / distance stream cached for the activity, or fetch + cache if absent.

    Return None if the activity has no usable HR (no sensor, or stream
    never successfully fetched). Fetch on demand only (called only for the
    long runs of the decoupling computation, feature 2) -- never in bulk at sync,
    to stay well within quotas (Strava: ~200 calls/15min, 2000/day).
    """
    row = db.get(ActivityStream, activity.id)
    if row is not None:
        if row.heartrate_json is None or row.time_json is None:
            return None
        return {
            "time": json.loads(row.time_json),
            "heartrate": json.loads(row.heartrate_json),
            "distance": json.loads(row.distance_json) if row.distance_json else None,
            "altitude": json.loads(row.altitude_json) if row.altitude_json else None,
        }

    try:
        with deadline(FETCH_DEADLINE_S):
            payload = sources.current().fetch_streams(activity.id)
    except Exception:
        return None  # transient failure (network, quota): no cache, retried on next call

    time_data = payload.get("time")
    hr_data = payload.get("heartrate")
    dist_data = payload.get("distance")
    alt_data = payload.get("altitude")
    if alt_data and len(alt_data) != len(time_data or []):
        alt_data = None  # not aligned with the time stream: unusable

    # `fetched_at` set even without HR: "already tried", the API is not hit again for this run.
    # merge rather than add: the sync (Garmin tracks) may have written the same row in the meantime.
    if not time_data or not hr_data:
        db.merge(ActivityStream(activity_id=activity.id, fetched_at=datetime.now()))
        db.commit()
        return None

    db.merge(
        ActivityStream(
            activity_id=activity.id,
            time_json=json.dumps(time_data),
            heartrate_json=json.dumps(hr_data),
            distance_json=json.dumps(dist_data) if dist_data else None,
            altitude_json=json.dumps(alt_data) if alt_data else None,
            fetched_at=datetime.now(),
        )
    )
    if alt_data:
        elevation.set_loss(activity, alt_data)  # D- from the profile replaces an estimate (never a device total)
    db.commit()
    fitness_cache.invalidate()  # race times and level re-read with this stream (may replace an empty row)

    return {"time": time_data, "heartrate": hr_data, "distance": dist_data, "altitude": alt_data}
