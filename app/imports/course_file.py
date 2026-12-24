"""Course of a race read from a file (.gpx, .tcx, .fit, .kml); stored by app.goals.courses.

Unlike an activity (app.imports.parse), a course often has no time and may be a route (`rtept`) instead of a track:
only the positions and altitudes are read. Points are thinned to `max_points`; the distance and D+ / D- are those of the
full track.
"""

import xml.etree.ElementTree as ET

from app.fitness.elevation import gain_loss
from app.garmin.fit import _haversine_m
from app.imports.parse import ImportFileError, _fit_points_and_summary

SUPPORTED = ("gpx", "tcx", "fit", "kml")
MAX_POINTS = 2000
MAX_FILE_BYTES = 30_000_000

Point = tuple[float, float, float | None]  # latitude, longitude, altitude (m)


def _name(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _text(node, name: str) -> str | None:
    return next((n.text for n in node.iter() if _name(n.tag) == name and n.text), None)


def _number(text: str | None) -> float | None:
    return float(text) if text else None


def _gpx(data: bytes) -> list[Point]:
    nodes = list(ET.fromstring(data).iter())
    # a planned route has no track: its route points then
    points = [n for n in nodes if _name(n.tag) == "trkpt"] or [n for n in nodes if _name(n.tag) == "rtept"]
    return [(float(p.get("lat")), float(p.get("lon")), _number(_text(p, "ele"))) for p in points]


def _tcx(data: bytes) -> list[Point]:
    points = []
    for p in (n for n in ET.fromstring(data).iter() if _name(n.tag) == "Trackpoint"):
        lat, lng = _text(p, "LatitudeDegrees"), _text(p, "LongitudeDegrees")
        if lat and lng:
            points.append((float(lat), float(lng), _number(_text(p, "AltitudeMeters"))))
    return points


def _kml(data: bytes) -> list[Point]:
    """Points of the lines of a KML ("lng,lat,alt lng,lat,alt ..."); its single markers are left out."""
    points = []
    for line in (n for n in ET.fromstring(data).iter() if _name(n.tag) == "LineString"):
        for item in (_text(line, "coordinates") or "").split():
            lng, lat, *alt = item.split(",")
            points.append((float(lat), float(lng), _number(alt[0]) if alt else None))
    if points and not any(p[2] for p in points):  # "0" everywhere: a line drawn without altitude
        points = [(lat, lng, None) for lat, lng, _ in points]
    return points


def _fit(data: bytes) -> list[Point]:
    points, _, _ = _fit_points_and_summary(data)
    return [(p["lat"], p["lng"], p["alt"]) for p in points if p["lat"] is not None]


READERS = {"gpx": _gpx, "tcx": _tcx, "kml": _kml, "fit": _fit}


def _thin(points: list[list], max_points: int) -> list[list]:
    """At most `max_points` points evenly spaced along the course, both ends kept."""
    if len(points) <= max_points:
        return points
    step = points[-1][2] / (max_points - 2)
    kept, due = [], 0.0
    for p in points[:-1]:
        if p[2] >= due:
            kept.append(p)
            due = p[2] + step
    return [*kept, points[-1]]


def build(points: list[Point], max_points: int = MAX_POINTS) -> dict:
    """{"points": [[lat, lng, metres from the start, altitude | None]], "distance_km", "elevation_gain_m",
    "elevation_loss_m"} of a track; D+ and D- None without altitudes."""
    if any(not (-90 <= lat <= 90 and -180 <= lng <= 180) for lat, lng, _ in points):  # also refuses NaN
        raise ImportFileError("positions out of range in the file")
    if len(points) < 2:
        raise ImportFileError("no track in the file")
    total, prev, track = 0.0, None, []
    for lat, lng, alt in points:
        if prev is not None:
            total += _haversine_m(prev, (lat, lng))
        prev = (lat, lng)
        track.append([round(lat, 6), round(lng, 6), round(total, 1), None if alt is None else round(alt, 1)])
    climb = gain_loss([p[3] for p in track])
    return {"points": _thin(track, max_points), "distance_km": round(total / 1000, 2),
            "elevation_gain_m": round(climb[0]) if climb else None, "elevation_loss_m": round(climb[1]) if climb else None}


def read_file(name: str, data: bytes, max_points: int = MAX_POINTS) -> dict:
    """Course of a file, see `build`; ImportFileError (message for the user) when there is none."""
    ext = name.lower().rsplit(".", 1)[-1] if "." in name else ""
    if ext not in READERS:
        raise ImportFileError("unsupported file type: expected .gpx, .tcx, .fit or .kml")
    if len(data) > MAX_FILE_BYTES:
        raise ImportFileError(f"file above {MAX_FILE_BYTES // 1_000_000} MB")
    try:
        points = READERS[ext](data)
    except Exception as e:  # corrupt file: ElementTree / fitparse / number errors
        raise ImportFileError(f"unreadable {ext.upper()} file ({type(e).__name__})") from e
    return build(points, max_points)
