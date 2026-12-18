"""Strava REST API v3 client (read-only, OAuth token from app.strava.oauth)."""

from collections.abc import Iterator

import requests

from app.strava.oauth import StravaAuthError, get_valid_access_token

API_BASE = "https://www.strava.com/api/v3"


def _headers() -> dict:
    """Authorisation header with a valid token; StravaAuthError if not connected."""
    token = get_valid_access_token()
    if not token:
        raise StravaAuthError("Strava not connected")
    return {"Authorization": f"Bearer {token}"}


def get_athlete_zones() -> dict:
    """HR / power zones configured by the athlete on Strava (/athlete/zones endpoint)."""
    resp = requests.get(f"{API_BASE}/athlete/zones", headers=_headers(), timeout=15)
    resp.raise_for_status()
    return resp.json()


def get_activity_streams(activity_id: int) -> dict:
    """Second-by-second streams (time / HR / distance / altitude) of an activity.

    May return an empty JSON `{}` if the activity has no HR sensor or no
    stream available -- not an error, the caller must handle this case.
    """
    resp = requests.get(
        f"{API_BASE}/activities/{activity_id}/streams",
        headers=_headers(),
        params={"keys": "time,heartrate,distance,altitude", "key_by_type": "true"},
        timeout=15,
    )
    resp.raise_for_status()
    return resp.json()


def list_activities(after_epoch: int, per_page: int = 200) -> Iterator[dict]:
    """Iterate over all activities since `after_epoch`, paginating until an empty page."""
    headers = _headers()
    page = 1
    while True:
        resp = requests.get(
            f"{API_BASE}/athlete/activities",
            headers=headers,
            params={"after": after_epoch, "per_page": per_page, "page": page},
            timeout=20,
        )
        if resp.status_code == 429:
            raise RuntimeError("Strava rate limit reached, try again later")
        resp.raise_for_status()
        batch = resp.json()
        if not batch:
            return
        yield from batch
        page += 1
