"""GPX files of the tracks: written for a watch or another application, read to go on from an existing one."""

import xml.etree.ElementTree as ET

from app.imports import course_file
from app.maps.altitude import altitudes

NAMESPACE = "http://www.topografix.com/GPX/1/1"
SCHEMA = "http://www.w3.org/2001/XMLSchema-instance"
TYPES = {"hike": "hiking", "run": "running", "trail": "trail_running",
         "road": "road_biking", "gravel": "gravel_cycling", "mtb": "mountain_biking"}  # names used by Garmin Connect
# An imported track is cut into parts of about PART_KM, MAX_PARTS at most: moving a point draws again its parts only
PART_KM = 2.0
MAX_PARTS = 12
MAX_POINTS = 20_000  # of an imported track: 5 m apart over 100 km, its bends and its length stay


def write(name: str, activity: str, places: list[list]) -> bytes:
    """GPX 1.1 file with one track: `places` = [lat, lng, altitude | None] from the start to the finish."""
    ET.register_namespace("", NAMESPACE)
    ET.register_namespace("xsi", SCHEMA)
    root = ET.Element(f"{{{NAMESPACE}}}gpx", {"version": "1.1", "creator": "OpenStride",
                      f"{{{SCHEMA}}}schemaLocation": f"{NAMESPACE} {NAMESPACE}/gpx.xsd"})

    def add(parent, tag: str, text: str | None = None, **attributes):
        node = ET.SubElement(parent, f"{{{NAMESPACE}}}{tag}", attributes)
        node.text = text
        return node

    add(add(root, "metadata"), "name", name)
    track = add(root, "trk")
    add(track, "name", name)
    add(track, "type", TYPES[activity])
    segment = add(track, "trkseg")
    for lat, lng, alt in places:
        point = add(segment, "trkpt", lat=f"{lat:.6f}", lon=f"{lng:.6f}")
        if alt is not None:
            add(point, "ele", f"{alt:.1f}")
    ET.indent(root, " ")
    return ET.tostring(root, encoding="utf-8", xml_declaration=True)


def read(filename: str, data: bytes) -> dict:
    """{"name", "points", "legs"} of a track file (.gpx, .tcx, .fit, .kml), its way kept as it is; ImportFileError
    (message for the athlete) without a track. Altitudes missing from the file: those of the ground."""
    course = course_file.read_file(filename, data, MAX_POINTS)
    track = [[lat, lng, alt] for lat, lng, _, alt in course["points"]]
    if all(p[2] is None for p in track):
        for place, alt in zip(track, altitudes([(p[0], p[1]) for p in track], course["distance_km"] * 1000)):
            place[2] = alt
    parts = min(max(1, round(course["distance_km"] / PART_KM)), MAX_PARTS, len(track) - 1)
    cuts = [0]
    for i in range(1, parts):  # the position nearest to each even distance, at least one step after the last cut
        at = course["distance_km"] * 1000 * i / parts
        cut = min(range(len(track)), key=lambda k: abs(course["points"][k][2] - at))
        if cut > cuts[-1] and cut < len(track) - 1:
            cuts.append(cut)
    cuts.append(len(track) - 1)
    legs = [{"by": "file", "track": track[a:b + 1], "ways": None, "error": None} for a, b in zip(cuts, cuts[1:])]
    points = [{"lat": track[c][0], "lng": track[c][1], "alt": track[c][2], "name": None} for c in cuts]
    return {"name": filename.rsplit(".", 1)[0][:80], "points": points, "legs": legs}
