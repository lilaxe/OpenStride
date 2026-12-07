"""Cache of activity laps, fetched on demand (detail of a plan workout).

Optional source of the interface (see app.sources): `fetch_laps(activity_id) -> list[dict]`
(Garmin: laps of the FIT file). Without it (Strava for now), no laps.
"""

import json
from datetime import datetime

from sqlalchemy.orm import Session

from app import sources
from app.db.models import Activity, ActivityLaps


def get_or_fetch_laps(activity: Activity, db: Session) -> list[dict] | None:
    """Cached laps, or downloaded then cached; None if unavailable."""
    row = db.get(ActivityLaps, activity.id)
    if row is not None:
        return json.loads(row.laps_json) if row.laps_json else None
    source = sources.current()
    if not hasattr(source, "fetch_laps"):
        return None
    try:
        laps = source.fetch_laps(activity.id)
    except Exception:  # noqa: BLE001  network, quota: no cache, retried on next call
        return None
    db.merge(ActivityLaps(activity_id=activity.id, laps_json=json.dumps(laps) if laps else None,
                          fetched_at=datetime.now()))
    db.commit()
    return laps or None
