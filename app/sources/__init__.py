"""Activity sources (Strava, Garmin) behind a common interface.

Each source exposes a `source` module with:
- NAME: identifier ("strava", "garmin"; "import" for imported files), stored in Activity.source
- is_connected() -> bool
- athlete() -> dict | None : {"firstname", "lastname", "profile_picture", "athlete_id"}
- connect_hint() -> str: what to do when the source is not connected
- sync_activities() -> int: upsert of activities into the database, returns the number of new activities
- fetch_streams(activity_id) -> dict: {"time", "heartrate", "distance"} (None values if
  absent = permanent, cached); raising an exception = transient failure, retried later
- fetch_hr_zones() -> list[dict] | None: zones in the format [{"min": 0, "max": 125}, ...]

Optional (sources that have health data, see app.wellness):
- fetch_wellness(start, end) -> list[dict]: one entry per day {"date": date, + columns
  of DailyWellness}, absent fields = not measured

The rest of the app (fitness, plan, coach) depends only on this interface: removing a
source amounts to deleting its package and its entry in `_MODULES`.
"""

from importlib import import_module
from types import ModuleType

from app.config import ACTIVITY_SOURCE

_MODULES = {
    "strava": "app.strava.source",
    "garmin": "app.garmin.source",
}


def current() -> ModuleType:
    """Module of the configured source (ACTIVITY_SOURCE in private/.env). An unknown value (COROS, removed,
    or a typo) gives a source that is never connected and says what to set (app.sources.unsupported)."""
    return import_module(_MODULES.get(ACTIVITY_SOURCE, "app.sources.unsupported"))
