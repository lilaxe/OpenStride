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


def _fit_points_and_summary(data: bytes) -> tuple[list[dict], dict, dict]:
    """(points, session summary, extra) of a FIT file; `extra` holds the local time offset."""
    fit = FitFile(io.BytesIO(data))
    points = []
    for record in fit.get_messages("record"):
        v = record.get_values()
        ts = v.get("timestamp")
        if ts is None:
            continue
        lat, lng = v.get("position_lat"), v.get("position_long")
        points.append({
            "t": ts,
            "lat": lat * SEMICIRCLE_TO_DEG if lat is not None and lng is not None else None,
            "lng": lng * SEMICIRCLE_TO_DEG if lat is not None and lng is not None else None,
            "alt": v.get("enhanced_altitude", v.get("altitude")),
            "hr": v.get("heart_rate") or None,
            "dist": v.get("distance"),
            "cad": v.get("cadence"),
        })
    sessions = [m.get_values() for m in fit.get_messages("session")]
    summary: dict = {}
    if sessions:
        first = sessions[0]
        summary = {
            "start": first.get("start_time"),
            "sport": first.get("sport"),
            "sub_sport": first.get("sub_sport"),
            "distance_m": sum(s.get("total_distance") or 0 for s in sessions) or None,
            "moving_time_s": sum(s.get("total_timer_time") or 0 for s in sessions) or None,
            "elapsed_time_s": sum(s.get("total_elapsed_time") or 0 for s in sessions) or None,
            "elevation_gain": sum(s.get("total_ascent") or 0 for s in sessions) or None,
            "elevation_loss": (sum(s.get("total_descent") or 0 for s in sessions) or None
                               if any(s.get("total_descent") is not None for s in sessions) else None),
            "avg_hr": first.get("avg_heart_rate") if len(sessions) == 1 else None,
            "max_hr": max((s.get("max_heart_rate") or 0 for s in sessions), default=0) or None,
            "avg_cadence": first.get("avg_cadence") if len(sessions) == 1 else None,
            "max_speed": max((s.get("enhanced_max_speed") or s.get("max_speed") or 0 for s in sessions), default=0) or None,
        }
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
        distance = _child_text(lap, "DistanceMeters")
        avg_hr = next((v.text for n in lap if n.tag.endswith("AverageHeartRateBpm") for v in n if v.text), None)
        max_hr = next((v.text for n in lap if n.tag.endswith("MaximumHeartRateBpm") for v in n if v.text), None)
        intensity = _child_text(lap, "Intensity")
        if lap_start and total:
            laps.append({
                "start_s": int((lap_start - first_start).total_seconds()),
                "duration_s": round(float(total), 1),
                "distance_m": round(float(distance or 0), 1),
                "speed_ms": round(float(distance) / float(total), 3) if distance and float(total) else None,
                "avg_hr": int(float(avg_hr)) if avg_hr else None,
                "max_hr": int(float(max_hr)) if max_hr else None,
                "intensity": "rest" if (intensity or "").lower() == "resting" else "active",
                # TriggerMethod: Manual, Distance (auto lap), Location, Time, HeartRate
                "trigger": (_child_text(lap, "TriggerMethod") or "manual").lower(),
            })
        for tp in (n for n in lap.iter() if n.tag.endswith("Trackpoint")):
            when = _child_text(tp, "Time")
            lat = next((n.text for n in tp.iter() if n.tag.endswith("LatitudeDegrees") and n.text), None)
            lng = next((n.text for n in tp.iter() if n.tag.endswith("LongitudeDegrees") and n.text), None)
            hr = next((v.text for n in tp if n.tag.endswith("HeartRateBpm") for v in n if v.text), None)
            alt = _child_text(tp, "AltitudeMeters")
            dist = _child_text(tp, "DistanceMeters")
            cad = _child_text(tp, "Cadence") or next((n.text for n in tp.iter() if n.tag.endswith("RunCadence") and n.text), None)
            points.append({
                "t": _parse_iso(when) if when else None,
                "lat": float(lat) if lat and lng else None,
                "lng": float(lng) if lat and lng else None,
                "alt": float(alt) if alt else None,
                "hr": int(float(hr)) if hr else None,
                "dist": float(dist) if dist else None,
                "cad": float(cad) if cad else None,
            })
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


def parse_file(name: str, data: bytes) -> dict:
    """Read one activity file (`.fit`, `.tcx` or `.gpx`) into:

    {"start": naive UTC datetime, "start_local": naive local datetime, "name": str | None,
     "sport": str | None, "sub_sport": str | None, "distance_m", "moving_time_s", "elapsed_time_s",
     "elevation_gain", "avg_hr", "max_hr", "avg_cadence", "max_speed", "start_lat", "start_lng",
     "elevation_loss", "elevation_loss_source", "latlng": [(lat, lng)],
     "streams": {"time", "heartrate", "distance", "altitude"}, "laps": [dict]}

    Values the file does not hold are None. Raise ImportFileError when no activity can be read.
    """
    ext = name.lower().rsplit(".", 1)[-1] if "." in name else ""
    laps: list[dict] = []
    try:
        if ext == "fit":
            points, summary, extra = _fit_points_and_summary(data)
            laps = parse_laps(data)
        elif ext == "gpx":
            points, summary, extra = _gpx_points_and_summary(data)
        elif ext == "tcx":
            points, summary, extra, laps = _tcx_points_and_summary(data)
        else:
            raise ImportFileError(f"unsupported file type (.{ext}): expected .fit, .tcx or .gpx")
    except ImportFileError:
        raise
    except Exception as e:  # corrupt file: fitparse / ElementTree / date errors
        raise ImportFileError(f"unreadable {ext.upper()} file ({type(e).__name__})") from e

    timed = [p for p in points if p["t"] is not None]
    for p in timed:
        p["t"] = _strip_tz(p["t"])
    start = _strip_tz(summary["start"]) if summary.get("start") else (timed[0]["t"] if timed else None)
    if start is None:
        raise ImportFileError("no start time in the file")
    if not timed and not summary.get("distance_m") and not summary.get("moving_time_s"):
        raise ImportFileError("no data in the file")

    _fill_distance(timed)
    gps = [(p["lat"], p["lng"]) for p in timed if p["lat"] is not None]
    altitudes = [p["alt"] for p in timed if p["alt"] is not None]
    elapsed = (timed[-1]["t"] - timed[0]["t"]).total_seconds() if len(timed) > 1 else None
    distance = summary.get("distance_m") or (timed[-1]["dist"] if timed and timed[-1]["dist"] else None)
    moving = summary.get("moving_time_s") or _moving_time(timed) or elapsed
    elapsed = summary.get("elapsed_time_s") or elapsed
    hrs = [p["hr"] for p in timed if p["hr"]]
    cadences = [p["cad"] for p in timed if p["cad"]]
    avg_speed = distance / moving if distance and moving else None
    sport = summary.get("sport")
    if not sport or str(sport).lower() in ("generic", "other", "all", "0"):
        sport = _guess_sport(avg_speed) or sport

    # D-: session total of a FIT, else the altitude profile of the file, else left to the estimate (D+)
    profile = gain_loss(altitudes)
    if summary.get("elevation_loss") is not None:
        loss, loss_source = summary["elevation_loss"], "device"
    elif profile is not None:
        loss, loss_source = profile[1], "profile"
    else:
        loss, loss_source = None, None
    offset = extra.get("local_offset")
    if offset is None:  # no local time in the file: the computer's time zone (personal, local application)
        offset = start.replace(tzinfo=timezone.utc).astimezone().utcoffset() or timedelta(0)
    return {
        "start": start,
        "start_local": start + offset,
        "name": summary.get("name"),
        "sport": str(sport).lower() if sport else None,
        "sub_sport": str(summary["sub_sport"]).lower() if summary.get("sub_sport") else None,
        "distance_m": round(distance, 1) if distance else None,
        "moving_time_s": round(moving) if moving else None,
        "elapsed_time_s": round(elapsed) if elapsed else None,
        "elevation_gain": summary.get("elevation_gain") or _elevation_gain(altitudes),
        "elevation_loss": loss,
        "elevation_loss_source": loss_source,
        "avg_hr": summary.get("avg_hr") or _average(hrs),
        "max_hr": summary.get("max_hr") or (max(hrs) if hrs else None),
        "avg_cadence": summary.get("avg_cadence") or _average(cadences),
        "max_speed": summary.get("max_speed"),
        "start_lat": gps[0][0] if gps else None,
        "start_lng": gps[0][1] if gps else None,
        "latlng": gps,
        "streams": _streams(timed) if timed else _empty_streams(),
        "laps": laps,
    }

