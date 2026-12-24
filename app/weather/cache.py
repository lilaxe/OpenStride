"""Weather cache of activities (weather_* columns of the activities table)."""

from datetime import datetime, timedelta

from sqlalchemy.orm import Session

from app.db.models import Activity
from app.weather.client import WeatherUnavailable, get_weather_at, weather_dict

# The Open-Meteo archive may take a few days to cover a date: a more recent run
# without data is retried later instead of being marked "no weather".
ARCHIVE_DELAY = timedelta(days=7)


def weather_of(db: Session, activities: list[Activity]) -> dict[int, dict | None]:
    """Weather of each activity (by id), the missing ones fetched and saved together: the caches are recomputed once.

    The weather of a past day never changes: once fetched it is permanent. `weather_fetched_at` set = "final
    response" (weather found, or none for an old enough activity), so as never to hit the API in a loop; a network
    failure or a run too recent for the archive is not stored."""
    missing = [a for a in activities if a.weather_fetched_at is None and a.weather_temp_c is None
               and None not in (a.start_lat, a.start_lng, a.start_date_local)]
    if missing:
        fetch_missing(db, missing)
    return {a.id: None if a.weather_temp_c is None else weather_dict(a.weather_temp_c, a.weather_precip_mm,
                                                                     a.weather_wind_kmh, a.weather_code)
            for a in activities}


def fetch_missing(db: Session, activities: list[Activity]) -> bool:
    """Weather of `activities` (none stored yet), saved in one commit: the caches are recomputed once. False when the
    API stopped answering; what was received before is kept."""
    answers, reachable = [], True
    for a in activities:
        try:
            answers.append((a, get_weather_at(a.start_lat, a.start_lng, a.start_date_local)))
        except WeatherUnavailable:
            reachable = False
            break
    for a, weather in answers:
        if weather or datetime.now() - a.start_date_local >= ARCHIVE_DELAY:
            _store(a, weather)
    db.commit()
    return reachable


def _store(activity: Activity, weather: dict | None) -> None:
    """Final response of the archive (None: no data for this place and time)."""
    activity.weather_fetched_at = datetime.now()
    if weather:
        activity.weather_temp_c = weather["temp_c"]
        activity.weather_precip_mm = weather["precip_mm"]
        activity.weather_wind_kmh = weather["wind_kmh"]
        activity.weather_code = weather["code"]
