"""Strava plugged into the common source interface (see app.sources)."""

import requests

from app.strava import oauth
from app.strava.client import get_activity_streams, get_athlete_zones
from app.strava.sync import sync_activities  # noqa: F401  (part of the source interface)

NAME = "strava"


def is_connected() -> bool:
    return oauth.is_connected()


def athlete() -> dict | None:
    """Strava profile stored at OAuth connection."""
    token = oauth.get_token_row()
    if token is None:
        return None
    return {
        "athlete_id": token.athlete_id,
        "firstname": token.firstname,
        "lastname": token.lastname,
        "profile_picture": token.profile_picture,
    }


def connect_hint() -> str:
    return "Strava not connected"


def fetch_streams(activity_id: int) -> dict:
    """Time / HR / distance / altitude streams of an activity; {} if Strava has none (404)."""
    try:
        payload = get_activity_streams(activity_id)
    except requests.HTTPError as e:
        if e.response is not None and e.response.status_code == 404:
            return {}  # no stream for this activity: permanent
        raise
    return {
        key: (payload.get(key) or {}).get("data")
        for key in ("time", "heartrate", "distance", "altitude")
    }


def fetch_hr_zones() -> list[dict] | None:
    return (get_athlete_zones().get("heart_rate") or {}).get("zones")
