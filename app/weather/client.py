"""Hourly historical weather (Open-Meteo archive, free and keyless)."""

from datetime import datetime, timedelta

import requests

ARCHIVE_URL = "https://archive-api.open-meteo.com/v1/archive"


class WeatherUnavailable(Exception):
    """Transient failure (network, server): to retry later, unlike missing data."""


# WMO weather codes -> (label, icon of app/web/static/icons.js)
WMO_LABELS: dict[int, tuple[str, str]] = {
    0: ("clear sky", "sun"),
    1: ("mainly clear", "part-sun"),
    2: ("partly cloudy", "part-sun"),
    3: ("overcast", "cloud"),
    45: ("fog", "fog"),
    48: ("freezing fog", "fog"),
    51: ("light drizzle", "drizzle"),
    53: ("drizzle", "drizzle"),
    55: ("heavy drizzle", "rain"),
    61: ("light rain", "rain"),
    63: ("rain", "rain"),
    65: ("heavy rain", "rain"),
    71: ("light snow", "snow"),
    73: ("snow", "snow"),
    75: ("heavy snow", "snowflake"),
    80: ("light showers", "drizzle"),
    81: ("showers", "rain"),
    82: ("violent showers", "storm"),
    95: ("thunderstorm", "storm"),
    96: ("thunderstorm + hail", "storm"),
    99: ("heavy thunderstorm + hail", "storm"),
}


def weather_dict(temp_c: float, precip_mm: float | None, wind_kmh: float | None, code: int | None) -> dict:
    """Weather in the format returned to the interface (label and icon of the WMO code added)."""
    label, icon = WMO_LABELS.get(code, ("", ""))
    return {"temp_c": temp_c, "precip_mm": precip_mm, "wind_kmh": wind_kmh, "code": code, "label": label, "icon": icon}


def get_weather_at(lat: float, lng: float, local_dt: datetime) -> dict | None:
    """Hourly weather at the given point / time, None if the archive has no data; raises
    WeatherUnavailable if the API could not respond.

    `local_dt` must be the naive local time of the place (e.g. start_date_local of an
    activity). The Open-Meteo archive is queried with timezone=auto: the
    returned timestamps are already in the point's local time -> direct comparison
    with `local_dt`, without UTC conversion.
    """
    date_str = local_dt.strftime("%Y-%m-%d")
    try:
        resp = requests.get(
            ARCHIVE_URL,
            params={
                "latitude": lat,
                "longitude": lng,
                "start_date": date_str,
                "end_date": date_str,
                "hourly": "temperature_2m,precipitation,windspeed_10m,weathercode",
                "timezone": "auto",
            },
            timeout=8,
        )
        resp.raise_for_status()
        hourly = resp.json().get("hourly")
    except (requests.RequestException, ValueError) as e:
        raise WeatherUnavailable(str(e)) from e

    if not hourly or not hourly.get("time"):
        return None

    # nearest full hour to the start
    rounded = local_dt.replace(minute=0, second=0, microsecond=0)
    if local_dt.minute >= 30:
        rounded += timedelta(hours=1)
    target = rounded.strftime("%Y-%m-%dT%H:00")

    try:
        idx = hourly["time"].index(target)
        temp = hourly["temperature_2m"][idx]
        code = hourly["weathercode"][idx]
    except (ValueError, IndexError):
        return None

    if temp is None:
        return None

    return weather_dict(temp, hourly["precipitation"][idx], hourly["windspeed_10m"][idx], code)
