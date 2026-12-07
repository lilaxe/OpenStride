"""Client Garmin Connect Personal API (https://developer.garmin.com/gc-developer-program/personal/).

Auth: the personal key (GARMIN_API_KEY) is exchanged for a temporary access token,
then sent as Bearer on the data endpoints.
"""

import base64
import io
import json
import time
import zipfile
from collections.abc import Iterator

import requests

from app.config import DATA_DIR, GARMIN_API_KEY
from app.sources import deadline

API_BASE = "https://personal.connectapi.garmin.com"
TOKEN_URL = f"{API_BASE}/personalapitoken-service/personal-api/personal-api-key/token"
PAGE_SIZE = 99  # default maximum of the search endpoint
# Assumed lifetime if the token does not provide it: renewed at the first 401.
DEFAULT_TOKEN_TTL_S = 3600
# Token (valid 24 h) kept between two launches: the token endpoint counts towards the quota.
# Separate file, outside the database: the versioned backup (private/backup) does not copy it.
TOKEN_FILE = DATA_DIR / "garmin_token.json"
# Sliding quota (~100 requests, observed): on a 429, Garmin gives the waiting time.
RATE_LIMIT_RETRIES = 5
RATE_LIMIT_MAX_WAIT_S = 60
# Paginated list safeguard: beyond this, the pagination is considered to be looping
MAX_PAGES = 200


class GarminAuthError(Exception):
    pass


_token: dict = {"value": None, "expires_at": 0.0}


def _check_deadline(extra_s: float = 0.0) -> None:
    """Bound set by `app.sources.deadline.deadline` around the sync or the download."""
    if deadline.exceeded(extra_s):
        raise RuntimeError("Garmin sync too long (API quota reached?), try again in a few minutes")


def _send(method: str, url: str, **kwargs) -> requests.Response:
    """HTTP request that waits and retries when the Garmin quota is reached (429), within the
    `deadline` limit if there is one."""
    for _ in range(RATE_LIMIT_RETRIES):
        _check_deadline()
        resp = requests.request(method, url, **kwargs)
        if resp.status_code != 429:
            return resp
        wait = float(resp.headers.get("retry-after") or 5)
        if wait > RATE_LIMIT_MAX_WAIT_S:
            break
        _check_deadline(wait + 1)
        time.sleep(wait + 1)
    raise RuntimeError("Garmin rate limit reached, try again later")


def _load_saved_token() -> None:
    """Reload the token kept in TOKEN_FILE by a previous launch."""
    try:
        saved = json.loads(TOKEN_FILE.read_text(encoding="utf-8"))
        _token.update(value=saved["value"], expires_at=float(saved["expires_at"]))
    except (OSError, ValueError, KeyError):
        pass


def _fetch_token() -> str:
    """Exchange the personal key for an access token (and keep it on disk)."""
    if not GARMIN_API_KEY:
        raise GarminAuthError("GARMIN_API_KEY missing in private/.env")
    resp = _send("POST", TOKEN_URL, headers={"Authorization": f"ApiKey {GARMIN_API_KEY}"}, timeout=15)
    if resp.status_code in (401, 403):
        raise GarminAuthError("Garmin key refused (expired or revoked?)")
    resp.raise_for_status()
    # Response: the JWT as plain text (observed); JSON {access_token, expires_in} tolerated just in case.
    try:
        payload = resp.json()
    except ValueError:
        payload = resp.text.strip()
    if isinstance(payload, str):
        token, ttl = payload, _jwt_ttl(payload)
    else:
        token = payload.get("access_token") or payload.get("accessToken") or payload.get("token")
        ttl = payload.get("expires_in") or payload.get("expiresIn") or DEFAULT_TOKEN_TTL_S
    if not token:
        raise GarminAuthError(f"Unexpected Garmin token response: {str(payload)[:200]}")
    _token["value"] = token
    _token["expires_at"] = time.time() + float(ttl) - 120
    TOKEN_FILE.write_text(json.dumps(_token), encoding="utf-8")
    return token


def _jwt_ttl(token: str) -> float:
    """Remaining lifetime (s) read from the JWT `exp` field, without checking the signature."""
    try:
        claims = json.loads(base64.urlsafe_b64decode(token.split(".")[1] + "=="))
        return float(claims["exp"]) - time.time()
    except (IndexError, KeyError, ValueError):
        return DEFAULT_TOKEN_TTL_S


def _access_token() -> str:
    """Valid token: in memory, otherwise on disk, otherwise a new one."""
    if _token["value"] is None:
        _load_saved_token()
    if _token["value"] and _token["expires_at"] > time.time():
        return _token["value"]
    return _fetch_token()


def _get(path: str, params: dict | None = None, timeout: int = 20) -> requests.Response:
    """Authenticated GET on the API; requests a token again once if the server refuses it (401)."""
    for attempt in range(2):
        resp = _send(
            "GET",
            f"{API_BASE}{path}",
            headers={"Authorization": f"Bearer {_access_token()}"},
            params=params,
            timeout=timeout,
        )
        if resp.status_code == 401:
            if attempt == 0:
                _token.update(value=None, expires_at=0.0)  # revoked or expired earlier: request a new one
                TOKEN_FILE.unlink(missing_ok=True)
                continue
            raise GarminAuthError("Garmin token refused")
        resp.raise_for_status()
        return resp
    raise GarminAuthError("Garmin token refused")


def is_configured() -> bool:
    return bool(GARMIN_API_KEY)


def latest_activity() -> dict | None:
    batch = _get("/activitylist-service/activities/search/activities", params={"limit": 1}, timeout=15).json()
    return batch[0] if batch else None


def list_activities(start_date: str) -> Iterator[dict]:
    """Iterate over activities (summaries) since `start_date` (YYYY-MM-DD, local time), from
    oldest to most recent, page by page until an empty page. Also stops on a page
    without any new activity (`start` offset ignored by the API: otherwise endless loop)."""
    start, seen = 0, set()
    for _ in range(MAX_PAGES):
        batch = _get(
            "/activitylist-service/activities/search/activities",
            params={"startDate": start_date, "start": start, "limit": PAGE_SIZE, "sortOrder": "asc"},
        ).json()
        fresh = [a for a in batch if a.get("activityId") not in seen]
        if not fresh:
            return
        seen.update(a.get("activityId") for a in fresh)
        yield from fresh
        if len(batch) < PAGE_SIZE:
            return
        start += len(batch)


def get_hr_zones() -> list[dict]:
    return _get("/biometric-service/heartRateZones/v2", timeout=15).json()


ACTIVITY_FILE_TYPES = (".fit", ".gpx")


def download_activity_file(activity_id: int) -> tuple[str, bytes]:
    """Original file of the activity: (name, content). A .fit for Garmin watches, a
    .gpx for activities imported from other apps (e.g. Runtastic). Garmin sends it in
    a zip, sometimes raw (.fit)."""
    content = _get(f"/download-service/files/activity/{activity_id}", timeout=60).content
    if not zipfile.is_zipfile(io.BytesIO(content)):
        return f"{activity_id}.fit", content
    with zipfile.ZipFile(io.BytesIO(content)) as zf:
        names = [n for n in zf.namelist() if n.lower().endswith(ACTIVITY_FILE_TYPES)]
        if not names:
            raise ValueError(f"Neither .fit nor .gpx in the archive of activity {activity_id}: {zf.namelist()}")
        return names[0], zf.read(names[0])


def _json_or_empty(resp: requests.Response, empty):
    # Days without data: empty body (HRV before the compatible watch) rather than an empty JSON
    return resp.json() if resp.content.strip() else empty


def daily_summaries(start: str, end: str) -> list[dict]:
    """Daily summaries (resting HR, stress, Body Battery, steps...), 1-year range max."""
    resp = _get("/usersummary-service/v2/dailysummaries", params={"startDate": start, "endDate": end}, timeout=30)
    return _json_or_empty(resp, {}).get("data") or []


def sleep_summaries(start: str, end: str) -> list[dict]:
    """Nights (duration, stages, score), 31-day range max."""
    resp = _get("/sleep-service/sleep/dailySleepSummariesByDate", params={"startDate": start, "endDate": end})
    return _json_or_empty(resp, [])


def hrv_summaries(start: str, end: str) -> list[dict]:
    """HRV of each night and personal baseline; empty before the first compatible watch."""
    resp = _get(f"/hrv-service/hrv/daily/{start}/{end}")
    return _json_or_empty(resp, {}).get("hrvSummaries") or []
