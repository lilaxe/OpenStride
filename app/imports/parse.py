"""Reading of activity files (.fit, .tcx, .gpx) into one common structure.

Whatever the format, `parse_file` returns the same dictionary (see `ParsedActivity` below). Data a
file does not hold is left empty (None / empty list) rather than guessed: the rest of the application
copes with missing HR, altitude or GPS (the matching features are then unavailable for that activity).
"""

import io
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone

from fitparse import FitFile

from app.fitness.elevation import gain_loss
from app.garmin.fit import SEMICIRCLE_TO_DEG, _haversine_m, parse_laps

# Altitude change ignored below this value (m): GPS / barometer noise would otherwise inflate the gain.
ELEVATION_THRESHOLD_M = 3.0
# Gap between two points beyond which the interval is a pause (s), and speed below which the athlete is stopped (m/s).
PAUSE_GAP_S = 30
STOPPED_SPEED_MS = 0.3
# Average speed bounds (m/s) used to guess the sport of a file that does not name one: ~16 km/h to ~4 km/h is a run.
RUN_SPEED_RANGE_MS = (2.0, 4.5)
RIDE_MIN_SPEED_MS = 4.5


class ImportFileError(ValueError):
    """A file that cannot be read as an activity (message shown to the user)."""


def _empty_streams() -> dict:
    return {"time": None, "heartrate": None, "distance": None, "altitude": None}


def _strip_tz(value: datetime) -> datetime:
    """Naive UTC datetime (the database convention)."""
    if value.tzinfo is not None:
        value = value.astimezone(timezone.utc).replace(tzinfo=None)
    return value


# ---- FIT -------------------------------------------------------------------------------------------


def _fit_point(v: dict) -> dict:
    lat, lng = v.get("position_lat"), v.get("position_long")
    located = lat is not None and lng is not None
    return {
        "t": v["timestamp"],
        "lat": lat * SEMICIRCLE_TO_DEG if located else None,
        "lng": lng * SEMICIRCLE_TO_DEG if located else None,
        "alt": v.get("enhanced_altitude", v.get("altitude")),
        "hr": v.get("heart_rate") or None,
        "dist": v.get("distance"),
        "cad": v.get("cadence"),
    }


def _fit_summary(sessions: list[dict]) -> dict:
    """Totals of the sessions of the file (several for a triathlon); averages only for a single one."""
    if not sessions:
        return {}

    def total(key: str) -> float | None:
        return sum(s.get(key) or 0 for s in sessions) or None

    def highest(*keys: str) -> float | None:
        return max(next((s[k] for k in keys if s.get(k)), 0) for s in sessions) or None

    first, single = sessions[0], len(sessions) == 1
    return {
        "start": first.get("start_time"),
        "sport": first.get("sport"),
        "sub_sport": first.get("sub_sport"),
        "distance_m": total("total_distance"),
        "moving_time_s": total("total_timer_time"),
        "elapsed_time_s": total("total_elapsed_time"),
        "elevation_gain": total("total_ascent"),
        "elevation_loss": total("total_descent"),
        "avg_hr": first.get("avg_heart_rate") if single else None,
        "max_hr": highest("max_heart_rate"),
        "avg_cadence": first.get("avg_cadence") if single else None,
        "max_speed": highest("enhanced_max_speed", "max_speed"),
    }


def _fit_points_and_summary(data: bytes) -> tuple[list[dict], dict, dict]:
    """(points, session summary, extra) of a FIT file; `extra` holds the local time offset."""
    fit = FitFile(io.BytesIO(data))
    points = [_fit_point(v) for v in (m.get_values() for m in fit.get_messages("record")) if v.get("timestamp") is not None]
    summary = _fit_summary([m.get_values() for m in fit.get_messages("session")])
    extra = {}
    for msg in fit.get_messages("activity"):
        v = msg.get_values()
        local, utc = v.get("local_timestamp"), v.get("timestamp")
        if local is not None and utc is not None:
            extra["local_offset"] = local - utc
        break
    return points, summary, extra


# ---- GPX -------------------------------------------------------------------------------------------


def _child_text(node, suffix: str) -> str | None:
    return next((c.text for c in node if c.tag.endswith(suffix) and c.text), None)


def _parse_iso(text: str) -> datetime:
    return datetime.fromisoformat(text.strip().replace("Z", "+00:00"))


def _gpx_points_and_summary(data: bytes) -> tuple[list[dict], dict, dict]:
    root = ET.fromstring(data)
    points = []
    for pt in root.iter():
        if not pt.tag.endswith("trkpt"):
            continue
        when = _child_text(pt, "time")
        ele = _child_text(pt, "ele")
        hr = next((e.text for e in pt.iter() if e.tag.endswith("}hr") and e.text), None)
        cad = next((e.text for e in pt.iter() if e.tag.endswith("}cad") and e.text), None)
        points.append({
            "t": _parse_iso(when) if when else None,
            "lat": float(pt.get("lat")),
            "lng": float(pt.get("lon")),
            "alt": float(ele) if ele else None,
            "hr": int(float(hr)) if hr else None,
            "dist": None,
            "cad": float(cad) if cad else None,
        })
    track = next((n for n in root.iter() if n.tag.endswith("}trk") or n.tag == "trk"), None)
    summary = {
        "name": _child_text(track, "name") if track is not None else None,
        "sport": _child_text(track, "type") if track is not None else None,
    }
    return points, summary, {}


# ---- TCX -------------------------------------------------------------------------------------------


def _number(text: str | None, kind=float):
    return kind(float(text)) if text else None


def _deep_text(node, suffix: str) -> str | None:
    """Text of the first element at any depth whose name ends with `suffix`."""
    return next((n.text for n in node.iter() if n.tag.endswith(suffix) and n.text), None)


def _value_text(node, suffix: str) -> str | None:
    """Text of the <Value> held by a child (heart rates)."""
    return next((v.text for n in node if n.tag.endswith(suffix) for v in n if v.text), None)


def _tcx_lap(lap, start_s: int, total: str) -> dict:
    distance, seconds = _child_text(lap, "DistanceMeters"), float(total)
    return {
        "start_s": start_s,
        "duration_s": round(seconds, 1),
        "distance_m": round(float(distance or 0), 1),
        "speed_ms": round(float(distance) / seconds, 3) if distance and seconds else None,
        "avg_hr": _number(_value_text(lap, "AverageHeartRateBpm"), int),
        "max_hr": _number(_value_text(lap, "MaximumHeartRateBpm"), int),
        "intensity": "rest" if (_child_text(lap, "Intensity") or "").lower() == "resting" else "active",
        # TriggerMethod: Manual, Distance (auto lap), Location, Time, HeartRate
        "trigger": (_child_text(lap, "TriggerMethod") or "manual").lower(),
    }


def _tcx_point(tp) -> dict:
    when = _child_text(tp, "Time")
    lat, lng = _deep_text(tp, "LatitudeDegrees"), _deep_text(tp, "LongitudeDegrees")
    return {
        "t": _parse_iso(when) if when else None,
        "lat": float(lat) if lat and lng else None,
        "lng": float(lng) if lat and lng else None,
        "alt": _number(_child_text(tp, "AltitudeMeters")),
        "hr": _number(_value_text(tp, "HeartRateBpm"), int),
        "dist": _number(_child_text(tp, "DistanceMeters")),
        "cad": _number(_child_text(tp, "Cadence") or _deep_text(tp, "RunCadence")),
    }


def _tcx_points_and_summary(data: bytes) -> tuple[list[dict], dict, dict, list[dict]]:
    root = ET.fromstring(data)
    activity = next((n for n in root.iter() if n.tag.endswith("Activity")), None)
    if activity is None:
        raise ImportFileError("no activity in the TCX file")
    points, laps = [], []
    first_start = None
    for lap in (n for n in activity if n.tag.endswith("Lap")):
        lap_start = _parse_iso(lap.get("StartTime")) if lap.get("StartTime") else None
        first_start = first_start or lap_start
        total = _child_text(lap, "TotalTimeSeconds")
        if lap_start and total:
            laps.append(_tcx_lap(lap, int((lap_start - first_start).total_seconds()), total))
        points += [_tcx_point(n) for n in lap.iter() if n.tag.endswith("Trackpoint")]
    return points, {"sport": activity.get("Sport"), "start": first_start}, {}, laps


# ---- Common derivation -------------------------------------------------------------------------------


def _elevation_gain(altitudes: list[float]) -> float | None:
    """Total ascent (m), ignoring changes smaller than ELEVATION_THRESHOLD_M (hysteresis)."""
    if len(altitudes) < 2:
        return None
    gain, ref = 0.0, altitudes[0]
    for alt in altitudes[1:]:
        if alt - ref >= ELEVATION_THRESHOLD_M:
            gain += alt - ref
            ref = alt
        elif ref - alt >= ELEVATION_THRESHOLD_M:
            ref = alt
    return round(gain, 1)


def _fill_distance(points: list[dict]) -> None:
    """Cumulative distance of the points: kept when the file has it, otherwise accumulated from GPS."""
    if all(p["dist"] is not None for p in points):
        return
    total, prev = 0.0, None
    for p in points:
        if p["lat"] is not None:
            if prev is not None:
                total += _haversine_m(prev, (p["lat"], p["lng"]))
            prev = (p["lat"], p["lng"])
        p["dist"] = total if prev is not None else None


def _moving_time(points: list[dict]) -> float | None:
    """Seconds spent moving: intervals between consecutive points, pauses and stops excluded."""
    total, seen = 0.0, False
    for a, b in zip(points, points[1:], strict=False):
        dt = (b["t"] - a["t"]).total_seconds()
        if dt <= 0:
            continue
        seen = True
        if dt > PAUSE_GAP_S:
            continue
        if a["dist"] is not None and b["dist"] is not None and (b["dist"] - a["dist"]) / dt < STOPPED_SPEED_MS:
            continue
        total += dt
    return total if seen else None


def _average(values: list[float]) -> float | None:
    return round(sum(values) / len(values), 1) if values else None


def _streams(points: list[dict]) -> dict:
    """time / heartrate / distance on the points that have an HR (same layout as the Garmin / Strava
    streams); empty when the file has no HR or no distance."""
    start = points[0]["t"]
    kept = [p for p in points if p["hr"]]
    if not kept or any(p["dist"] is None for p in kept):
        return _empty_streams()
    altitude = [p["alt"] for p in kept]
    return {
        "time": [int((p["t"] - start).total_seconds()) for p in kept],
        "heartrate": [p["hr"] for p in kept],
        "distance": [p["dist"] for p in kept],
        "altitude": altitude if any(a is not None for a in altitude) else None,
    }


def _guess_sport(avg_speed: float | None) -> str | None:
    """Sport of a file that names none, from its average speed; None when it cannot be told."""
    if avg_speed is None:
        return None
    if RUN_SPEED_RANGE_MS[0] <= avg_speed < RUN_SPEED_RANGE_MS[1]:
        return "running"
    return "cycling" if avg_speed >= RIDE_MIN_SPEED_MS else None


def _read(name: str, data: bytes) -> tuple[list[dict], dict, dict, list[dict]]:
    """(points, summary, extra, laps) of a file, by its extension."""
    ext = name.lower().rsplit(".", 1)[-1] if "." in name else ""
    try:
        if ext == "fit":
            return *_fit_points_and_summary(data), parse_laps(data)
        if ext == "gpx":
            return *_gpx_points_and_summary(data), []
        if ext == "tcx":
            return _tcx_points_and_summary(data)
    except ImportFileError:
        raise
    except Exception as e:  # corrupt file: fitparse / ElementTree / date errors
        raise ImportFileError(f"unreadable {ext.upper()} file ({type(e).__name__})") from e
    raise ImportFileError(f"unsupported file type (.{ext}): expected .fit, .tcx or .gpx")


def _start_time(timed: list[dict], summary: dict) -> datetime:
    start = _strip_tz(summary["start"]) if summary.get("start") else (timed[0]["t"] if timed else None)
    if start is None:
        raise ImportFileError("no start time in the file")
    if not timed and not summary.get("distance_m") and not summary.get("moving_time_s"):
        raise ImportFileError("no data in the file")
    return start


def _distance_and_times(timed: list[dict], summary: dict) -> tuple[float | None, float | None, float | None]:
    """(distance, moving time, elapsed time) of the session, else of the points."""
    elapsed = (timed[-1]["t"] - timed[0]["t"]).total_seconds() if len(timed) > 1 else None
    distance = summary.get("distance_m") or (timed[-1]["dist"] if timed and timed[-1]["dist"] else None)
    moving = summary.get("moving_time_s") or _moving_time(timed) or elapsed
    return distance, moving, summary.get("elapsed_time_s") or elapsed


def _sport_of(summary: dict, distance: float | None, moving: float | None) -> str | None:
    sport = summary.get("sport")
    if not sport or str(sport).lower() in ("generic", "other", "all", "0"):
        sport = _guess_sport(distance / moving if distance and moving else None) or sport
    return str(sport).lower() if sport else None


def _climb_fields(altitudes: list[float], summary: dict) -> dict:
    """D+ and D-: session total of a FIT, else the altitude profile of the file, else D- left to the estimate (D+)."""
    profile = gain_loss(altitudes)
    if summary.get("elevation_loss") is not None:
        loss, source = summary["elevation_loss"], "device"
    elif profile is not None:
        loss, source = profile[1], "profile"
    else:
        loss, source = None, None
    return {"elevation_gain": summary.get("elevation_gain") or _elevation_gain(altitudes),
            "elevation_loss": loss, "elevation_loss_source": source}


def _body_fields(timed: list[dict], summary: dict) -> dict:
    """Heart rate, cadence and highest speed."""
    hrs = [p["hr"] for p in timed if p["hr"]]
    return {"avg_hr": summary.get("avg_hr") or _average(hrs),
            "max_hr": summary.get("max_hr") or max(hrs, default=None),
            "avg_cadence": summary.get("avg_cadence") or _average([p["cad"] for p in timed if p["cad"]]),
            "max_speed": summary.get("max_speed")}


def parse_file(name: str, data: bytes) -> dict:
    """Read one activity file (`.fit`, `.tcx` or `.gpx`) into:

    {"start": naive UTC datetime, "start_local": naive local datetime, "name": str | None,
     "sport": str | None, "sub_sport": str | None, "distance_m", "moving_time_s", "elapsed_time_s",
     "elevation_gain", "avg_hr", "max_hr", "avg_cadence", "max_speed", "start_lat", "start_lng",
     "elevation_loss", "elevation_loss_source", "latlng": [(lat, lng)],
     "streams": {"time", "heartrate", "distance", "altitude"}, "laps": [dict]}

    Values the file does not hold are None. Raise ImportFileError when no activity can be read.
    """
    points, summary, extra, laps = _read(name, data)
    timed = [p for p in points if p["t"] is not None]
    for p in timed:
        p["t"] = _strip_tz(p["t"])
    start = _start_time(timed, summary)
    _fill_distance(timed)
    gps = [(p["lat"], p["lng"]) for p in timed if p["lat"] is not None]
    distance, moving, elapsed = _distance_and_times(timed, summary)
    offset = extra.get("local_offset")
    if offset is None:  # no local time in the file: the computer's time zone (personal, local application)
        offset = start.replace(tzinfo=timezone.utc).astimezone().utcoffset() or timedelta(0)
    lat, lng = gps[0] if gps else (None, None)
    return {
        "start": start,
        "start_local": start + offset,
        "name": summary.get("name"),
        "sport": _sport_of(summary, distance, moving),
        "sub_sport": str(summary["sub_sport"]).lower() if summary.get("sub_sport") else None,
        "distance_m": round(distance, 1) if distance else None,
        "moving_time_s": round(moving) if moving else None,
        "elapsed_time_s": round(elapsed) if elapsed else None,
        **_climb_fields([p["alt"] for p in timed if p["alt"] is not None], summary),
        **_body_fields(timed, summary),
        "start_lat": lat,
        "start_lng": lng,
        "latlng": gps,
        "streams": _streams(timed) if timed else _empty_streams(),
        "laps": laps,
    }

