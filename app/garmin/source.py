"""Garmin plugged into the common source interface (see app.sources)."""

from datetime import date, timedelta

from app.garmin import client, fit
from app.garmin.mapping import hr_zones, wellness_rows
from app.garmin.sync import sync_activities  # noqa: F401  (part of the source interface)

NAME = "garmin"

# Maximum ranges per request (Personal API doc); HRV gives none, the sleep one is used.
SUMMARY_CHUNK_DAYS = 365
SLEEP_CHUNK_DAYS = 31

_athlete_cache: dict = {}


def is_connected() -> bool:
    return client.is_configured()


def athlete() -> dict | None:
    """Name and photo of the Garmin profile, read from the latest activity (the displayName of
    the profile settings is a technical identifier). Once per app launch."""
    if not client.is_configured():
        return None
    if not _athlete_cache:
        try:
            latest = client.latest_activity() or {}
        except Exception:
            return None
        _athlete_cache.update(
            athlete_id=latest.get("ownerId"),
            firstname=latest.get("ownerFullName"),
            lastname=None,
            profile_picture=latest.get("ownerProfileImageUrlMedium"),
        )
    return dict(_athlete_cache)


def connect_hint() -> str:
    return "Garmin not configured: set GARMIN_API_KEY in private/.env"


def fetch_streams(activity_id: int) -> dict:
    parsed = fit.parse_activity_file(*client.download_activity_file(activity_id))
    return {key: parsed[key] for key in ("time", "heartrate", "distance", "altitude")}


def fetch_laps(activity_id: int) -> list[dict]:
    """Laps of the activity, read from its original file (FIT; a GPX has none)."""
    name, data = client.download_activity_file(activity_id)
    return [] if name.lower().endswith(".gpx") else fit.parse_laps(data)


def fetch_hr_zones() -> list[dict] | None:
    return hr_zones(client.get_hr_zones())


def _chunks(start: date, end: date, days: int):
    """Split [start, end] into ranges of `days` days: (start, end) in ISO format."""
    while start <= end:
        stop = min(start + timedelta(days=days - 1), end)
        yield start.isoformat(), stop.isoformat()
        start = stop + timedelta(days=1)


def fetch_wellness(start: date, end: date) -> list[dict]:
    """Daily health data of [start, end] (summaries, nights, HRV), one entry per day."""
    summaries = [s for a, b in _chunks(start, end, SUMMARY_CHUNK_DAYS) for s in client.daily_summaries(a, b)]
    sleeps = [s for a, b in _chunks(start, end, SLEEP_CHUNK_DAYS) for s in client.sleep_summaries(a, b)]
    hrvs = [h for a, b in _chunks(start, end, SLEEP_CHUNK_DAYS) for h in client.hrv_summaries(a, b)]
    return wellness_rows(summaries, sleeps, hrvs)
