"""Strava OAuth2 authentication: authorisation URL, code exchange, token renewal."""

import secrets
import time
from urllib.parse import urlencode

import requests

from app.config import (
    STRAVA_CLIENT_ID,
    STRAVA_CLIENT_SECRET,
    STRAVA_REDIRECT_URI,
    STRAVA_SCOPES,
)
from app.db.database import SessionLocal
from app.db.models import StravaToken

AUTHORIZE_URL = "https://www.strava.com/oauth/authorize"
TOKEN_URL = "https://www.strava.com/api/v3/oauth/token"

TOKEN_ROW_ID = 1


class StravaAuthError(Exception):
    pass


_pending_states: set[str] = set()  # OAuth `state` values issued and not yet used (this launch only)


def check_state(state: str | None) -> bool:
    """True once for a `state` issued by build_authorize_url (protects the callback against forged calls)."""
    if state in _pending_states:
        _pending_states.discard(state)
        return True
    return False


def build_authorize_url() -> str:
    """URL of the Strava page where the user authorises the app."""
    if not STRAVA_CLIENT_ID:
        raise StravaAuthError("STRAVA_CLIENT_ID missing in private/.env")
    state = secrets.token_urlsafe(16)
    _pending_states.add(state)
    params = {
        "state": state,
        "client_id": STRAVA_CLIENT_ID,
        "redirect_uri": STRAVA_REDIRECT_URI,
        "response_type": "code",
        "approval_prompt": "auto",
        "scope": STRAVA_SCOPES,
    }
    return f"{AUTHORIZE_URL}?{urlencode(params)}"


def exchange_code_for_token(code: str) -> StravaToken:
    """Exchange the code received from the Strava callback for tokens, and store them."""
    resp = requests.post(
        TOKEN_URL,
        data={
            "client_id": STRAVA_CLIENT_ID,
            "client_secret": STRAVA_CLIENT_SECRET,
            "code": code,
            "grant_type": "authorization_code",
        },
        timeout=15,
    )
    resp.raise_for_status()
    return _upsert_token(resp.json())


def get_valid_access_token() -> str | None:
    """Valid access token (renewed if it expires within 2 min), None if not connected."""
    db = SessionLocal()
    try:
        token = db.get(StravaToken, TOKEN_ROW_ID)
        if token is None:
            return None
        if token.expires_at - 120 <= int(time.time()):
            token = _refresh(token)
        return token.access_token
    finally:
        db.close()


def is_connected() -> bool:
    """A token is stored (no network call: the token is renewed when a request needs it)."""
    return get_token_row() is not None


def get_token_row() -> StravaToken | None:
    """Row holding the Strava tokens and profile, None if never connected."""
    db = SessionLocal()
    try:
        return db.get(StravaToken, TOKEN_ROW_ID)
    finally:
        db.close()


def _refresh(token: StravaToken) -> StravaToken:
    """Renew the access token with the refresh token."""
    resp = requests.post(
        TOKEN_URL,
        data={
            "client_id": STRAVA_CLIENT_ID,
            "client_secret": STRAVA_CLIENT_SECRET,
            "grant_type": "refresh_token",
            "refresh_token": token.refresh_token,
        },
        timeout=15,
    )
    resp.raise_for_status()
    return _upsert_token(resp.json())


def _upsert_token(payload: dict) -> StravaToken:
    """Store the tokens (and the profile when Strava returns it) in the single row."""
    db = SessionLocal()
    try:
        token = db.get(StravaToken, TOKEN_ROW_ID)
        if token is None:
            token = StravaToken(id=TOKEN_ROW_ID)
            db.add(token)

        athlete = payload.get("athlete") or {}
        if athlete.get("id") is not None:
            token.athlete_id = athlete["id"]
            token.firstname = athlete.get("firstname")
            token.lastname = athlete.get("lastname")
            token.profile_picture = athlete.get("profile")

        token.access_token = payload["access_token"]
        token.refresh_token = payload["refresh_token"]
        token.expires_at = payload["expires_at"]

        db.commit()
        return token
    finally:
        db.close()
