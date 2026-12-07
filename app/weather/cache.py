"""Weather cache of activities (weather_* columns of the activities table)."""

from datetime import datetime, timedelta

from sqlalchemy.orm import Session

from app.db.models import Activity
from app.weather.client import WeatherUnavailable, get_weather_at, weather_dict

# The Open-Meteo archive may take a few days to cover a date: a more recent run
# without data is retried later instead of being marked "no weather".
ARCHIVE_DELAY = timedelta(days=7)


def get_or_fetch_weather(activity: Activity, db: Session) -> dict | None:
    """Cached weather for the activity, or fetch + cache if absent.

    The weather of a past day never changes: once fetched it is permanent.
    `weather_fetched_at` set = "final response" (weather found, or absent for an
    activity without coordinates / old enough), so as never to hit the API in a loop;
    a network failure or a run too recent for the archive is not stored.
    """
    if activity.weather_fetched_at is not None:
        if activity.weather_temp_c is None:
            return None
        return weather_dict(activity.weather_temp_c, activity.weather_precip_mm, activity.weather_wind_kmh,
                            activity.weather_code)

    if activity.start_lat is None or activity.start_lng is None or activity.start_date_local is None:
        activity.weather_fetched_at = datetime.now()
        db.commit()
        return None

    try:
        weather = get_weather_at(activity.start_lat, activity.start_lng, activity.start_date_local)
    except WeatherUnavailable:
        return None
    if weather is None and datetime.now() - activity.start_date_local < ARCHIVE_DELAY:
        return None

    activity.weather_fetched_at = datetime.now()
    if weather:
        activity.weather_temp_c = weather["temp_c"]
        activity.weather_precip_mm = weather["precip_mm"]
        activity.weather_wind_kmh = weather["wind_kmh"]
        activity.weather_code = weather["code"]
    db.commit()
    return weather
