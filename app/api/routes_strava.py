"""Strava OAuth connection (Strava-specific: Garmin authenticates with a key in private/.env).
Status, sync and activity list: shared routes in routes_sync."""

from urllib.parse import quote

import requests
from fastapi import APIRouter, HTTPException
from fastapi.responses import RedirectResponse

from app.strava import oauth

router = APIRouter(prefix="/api")


@router.get("/strava/connect")
def strava_connect():
    """URL of the Strava authorisation page, opened by the Connect button."""
    try:
        return {"authorize_url": oauth.build_authorize_url()}
    except oauth.StravaAuthError as e:
        raise HTTPException(400, str(e)) from e


@router.get("/strava/callback")
def strava_callback(code: str | None = None, error: str | None = None, state: str | None = None):
    """Strava callback after authorisation: checks the `state`, exchanges the code for a token, then
    returns to the app (with an error code in the address if anything fails)."""
    if error:
        return RedirectResponse(url=f"/?strava_error={quote(error, safe='')}")
    if not oauth.check_state(state):
        return RedirectResponse(url="/?strava_error=invalid_state")
    if not code:
        raise HTTPException(400, "code missing")
    try:
        oauth.exchange_code_for_token(code)
    except requests.RequestException:
        return RedirectResponse(url="/?strava_error=exchange_failed")
    return RedirectResponse(url="/?strava_connected=1")
