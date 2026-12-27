"""Cache of the athlete's heart rate zones, refreshed from the source."""

import json
from datetime import datetime, timedelta

from sqlalchemy.orm import Session

from app import sources
from app.db.models import AthleteZones
from app.fitness.physio_settings import zones_override

ROW_ID = 1
MAX_AGE = timedelta(days=7)
RETRY_AFTER = timedelta(minutes=10)  # after a failed refresh (network, quota): not asked again before
_last_failure: dict = {"at": None}


def get_hr_zones(db: Session) -> list[dict] | None:
    """Athlete HR zones: those set in the Analysis tab (app.fitness.physio_settings), otherwise those of the source."""
    return zones_override(db) or source_hr_zones(db)


def source_hr_zones(db: Session) -> list[dict] | None:
    """Zones of the source, refreshed if the cache is > 7 days old or comes from another source.

    Return the last known value if the refresh fails (endpoint unavailable, missing
    scope...) rather than breaking the coach analysis for a transient network problem.
    """
    row = db.get(AthleteZones, ROW_ID)
    source = sources.current()

    stale = row is None or datetime.now() - row.fetched_at > MAX_AGE or (row.source or "strava") != source.NAME
    failed = _last_failure["at"]
    if stale and not (failed and datetime.now() - failed < RETRY_AFTER):
        try:
            zones = source.fetch_hr_zones()
            if row is None:
                row = AthleteZones(id=ROW_ID)
                db.add(row)
            # `fetched_at` also set for an empty answer (no zones on the account): the 7-day delay
            # applies, the API is not asked again at each request
            row.source = source.NAME
            row.heart_rate_zones_json = json.dumps(zones) if zones else None
            row.fetched_at = datetime.now()
            db.commit()
        except Exception:
            db.rollback()
            _last_failure["at"] = datetime.now()  # existing cache (even stale) remains usable

    if row is None or row.heart_rate_zones_json is None:
        return None
    return json.loads(row.heart_rate_zones_json)
