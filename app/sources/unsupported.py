"""Stand-in source for an ACTIVITY_SOURCE value that is not (or no longer) supported, such as "coros".

Never connected: the app stays usable with the activities already stored and the Import button,
and the connection card says what to change in private/.env.
"""

from app.config import ACTIVITY_SOURCE

NAME = ACTIVITY_SOURCE


def is_connected() -> bool:
    return False


def athlete() -> dict | None:
    return None


def connect_hint() -> str:
    return (f"ACTIVITY_SOURCE={ACTIVITY_SOURCE} is not supported: set garmin or strava in private/.env, "
            "or import activity files (Import button)")


def sync_activities() -> int:
    raise RuntimeError(connect_hint())


def fetch_streams(activity_id: int) -> dict:
    """No source to ask: a permanent 'no stream'."""
    return {"time": None, "heartrate": None, "distance": None}


def fetch_hr_zones() -> list[dict] | None:
    return None
