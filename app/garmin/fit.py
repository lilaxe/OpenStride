"""Reading of Garmin activity files (watch FIT files, GPX from other apps' imports):
streams (time / HR / distance) and GPS track."""

import io
import math
import xml.etree.ElementTree as ET
from datetime import datetime

from fitparse import FitFile

SEMICIRCLE_TO_DEG = 180 / 2**31
# One point out of N in the polyline: enough for the heat map, keeps the database light
# (a 1 h run recorded at 1 s = 3600 points).
POLYLINE_STEP = 5


def parse_fit(data: bytes) -> dict:
    """{"time": [s since start], "heartrate": [bpm], "distance": [m], "altitude": [m], "latlng": [(lat, lng)]}.

    time/heartrate/distance/altitude only keep the points where HR is present (same length,
    like Strava streams); None if the run has no HR (altitude: None without a profile).
    """
    start = None
    time_s, hr, dist, alt, latlng = [], [], [], [], []
    for record in FitFile(io.BytesIO(data)).get_messages("record"):
        values = record.get_values()
        ts = values.get("timestamp")
        if ts is None:
            continue
        if start is None:
            start = ts
        lat, lng = values.get("position_lat"), values.get("position_long")
        if lat is not None and lng is not None:
            latlng.append((lat * SEMICIRCLE_TO_DEG, lng * SEMICIRCLE_TO_DEG))
        bpm = values.get("heart_rate")
        if bpm:
            time_s.append(int((ts - start).total_seconds()))
            hr.append(bpm)
            dist.append(values.get("distance"))
            alt.append(values.get("enhanced_altitude", values.get("altitude")))
    has_hr = bool(hr)
    has_dist = has_hr and all(d is not None for d in dist)
    return {
        "time": time_s if has_hr else None,
        "heartrate": hr if has_hr else None,
        "distance": dist if has_dist else None,
        "altitude": alt if has_hr and any(a is not None for a in alt) else None,
        "latlng": latlng,
    }


# FIT enumerations sometimes returned as integers by fitparse (profile newer than the library)
LAP_INTENSITY = {0: "active", 1: "rest", 2: "warmup", 3: "cooldown", 4: "recovery", 5: "interval", 6: "other"}
LAP_TRIGGER = {0: "manual", 1: "time", 2: "distance", 3: "position_start", 4: "position_lap",
               5: "position_waypoint", 6: "position_marked", 7: "session_end", 8: "fitness_equipment"}


def _enum(value, names: dict) -> str | None:
    if value is None:
        return None
    return names.get(value, str(value)) if isinstance(value, int) else str(value)


def parse_laps(data: bytes) -> list[dict]:
    """Laps ("lap" messages) of a FIT: [{"start_s", "duration_s", "distance_m", "speed_ms",
    "avg_hr", "max_hr", "ascent_m", "descent_m", "intensity", "trigger"}], in order. `intensity`: "active", "rest",
    "warmup", "cooldown", "recovery"... set by the watch for a structured workout (otherwise
    "active" or None); `trigger`: "manual", "distance" (auto lap per km), "time"..."""
    laps, start = [], None
    for msg in FitFile(io.BytesIO(data)).get_messages("lap"):
        v = msg.get_values()
        begin = v.get("start_time")
        if begin is None:
            continue
        start = start or begin
        duration = v.get("total_timer_time") or v.get("total_elapsed_time") or 0
        distance = v.get("total_distance") or 0
        speed = v.get("enhanced_avg_speed") or v.get("avg_speed") or (distance / duration if duration else None)
        laps.append({
            "start_s": int((begin - start).total_seconds()),
            "duration_s": round(float(duration), 1),
            "distance_m": round(float(distance), 1),
            "speed_ms": round(float(speed), 3) if speed else None,
            "avg_hr": v.get("avg_heart_rate"),
            "max_hr": v.get("max_heart_rate"),
            "ascent_m": v.get("total_ascent"),
            "descent_m": v.get("total_descent"),
            "intensity": _enum(v.get("intensity"), LAP_INTENSITY),
            "trigger": _enum(v.get("lap_trigger"), LAP_TRIGGER),
        })
    return laps


EARTH_RADIUS_M = 6_371_000


def _haversine_m(a: tuple[float, float], b: tuple[float, float]) -> float:
    """Distance (m) between two points (lat, lng) in degrees."""
    lat1, lng1, lat2, lng2 = map(math.radians, (*a, *b))
    h = math.sin((lat2 - lat1) / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin((lng2 - lng1) / 2) ** 2
    return 2 * EARTH_RADIUS_M * math.asin(math.sqrt(h))


def parse_gpx(data: bytes) -> dict:
    """Same format as parse_fit for a GPX. GPX has no distance: it is accumulated
    point to point; HR comes from the Garmin TrackPointExtension (<gpxtpx:hr>)."""
    start = None
    prev = None
    total_m = 0.0
    time_s, hr, dist, alt, latlng = [], [], [], [], []
    for pt in ET.fromstring(data).iter():
        if not pt.tag.endswith("trkpt"):
            continue
        point = (float(pt.get("lat")), float(pt.get("lon")))
        latlng.append(point)
        if prev is not None:
            total_m += _haversine_m(prev, point)
        prev = point
        when = next((c.text for c in pt if c.tag.endswith("time")), None)
        bpm = next((e.text for e in pt.iter() if e.tag.endswith("}hr")), None)
        if not when or not bpm:
            continue
        ts = datetime.fromisoformat(when.replace("Z", "+00:00"))
        start = start or ts
        time_s.append(int((ts - start).total_seconds()))
        hr.append(int(float(bpm)))
        dist.append(total_m)
        ele = next((c.text for c in pt if c.tag.endswith("ele")), None)
        alt.append(float(ele) if ele else None)
    has_hr = bool(hr)
    return {
        "time": time_s if has_hr else None,
        "heartrate": hr if has_hr else None,
        "distance": dist if has_hr else None,
        "altitude": alt if has_hr and any(a is not None for a in alt) else None,
        "latlng": latlng,
    }


def parse_activity_file(name: str, data: bytes) -> dict:
    """Read an activity file according to its extension (.gpx, otherwise FIT)."""
    return parse_gpx(data) if name.lower().endswith(".gpx") else parse_fit(data)


def encode_polyline(points: list[tuple[float, float]], step: int = POLYLINE_STEP) -> str | None:
    """"Google polyline" encoding (Strava summary_polyline format, decoded by dashboard.js)."""
    if len(points) < 2:
        return None
    sampled = points[::step]
    if sampled[-1] != points[-1]:
        sampled.append(points[-1])
    out, prev_lat, prev_lng = [], 0, 0
    for lat, lng in sampled:
        ilat, ilng = round(lat * 1e5), round(lng * 1e5)
        for delta in (ilat - prev_lat, ilng - prev_lng):
            value = ~(delta << 1) if delta < 0 else delta << 1
            while value >= 0x20:
                out.append(chr((0x20 | (value & 0x1F)) + 63))
                value >>= 5
            out.append(chr(value + 63))
        prev_lat, prev_lng = ilat, ilng
    return "".join(out)


def decode_polyline(text: str, unit: float = 1e5) -> list[tuple[float, float]]:
    """Positions (lat, lng) of an encoded polyline: five decimals (`encode_polyline`, Strava), or 1 / `unit`."""
    out, at, lat, lng = [], 0, 0, 0
    while at < len(text):
        steps = []
        for _ in range(2):
            shift = value = 0
            while True:
                bits = ord(text[at]) - 63
                at += 1
                value |= (bits & 31) << shift
                shift += 5
                if bits < 32:
                    break
            steps.append(~(value >> 1) if value & 1 else value >> 1)
        lat, lng = lat + steps[0], lng + steps[1]
        out.append((lat / unit, lng / unit))
    return out
