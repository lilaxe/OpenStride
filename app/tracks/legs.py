"""Legs of a track: those that miss are drawn, the others stay as they are (an edit asks again only for what it moved).

The points placed by the athlete end up on the path: a point put at most SNAP_M from it moves onto it; farther, it stays
where it is and a straight section joins it. By road bike it always moves onto the road: the track never leaves the roads.
"""

import math
from concurrent.futures import ThreadPoolExecutor

from app.garmin.fit import _haversine_m
from app.maps.altitude import altitudes
from app.tracks import routing

KINDS = ("path", "line", "file")
SNAP_M = 60
LINE_STEP_M = 25
LINE_MAX_POINTS = 400
ROAD_GAP_M = 5  # road bike: two legs that end farther apart are joined by the road, not by a straight section
PARALLEL = 3  # requests at once to the routing service, a free one


def straight(start: list, end: list) -> list[list]:
    """Straight line between two positions [lat, lng, altitude | None], both included, with the altitudes of the ground;
    an altitude given at an end is kept, and the ground follows it (two sources can differ by a few metres)."""
    metres = _haversine_m(start[:2], end[:2])
    n = min(max(1, math.ceil(metres / LINE_STEP_M)), LINE_MAX_POINTS)
    out = [[round(start[k] + (end[k] - start[k]) * i / n, 6) for k in (0, 1)] for i in range(n + 1)]
    heights = altitudes([tuple(p) for p in out], metres)
    first, last = ((given[2] - ground if given[2] is not None and ground is not None else 0.0)
                   for given, ground in ((start, heights[0]), (end, heights[-1])))
    for i, (place, h) in enumerate(zip(out, heights)):
        place.append(None if h is None else round(h + first + (last - first) * i / n, 1))
    for given, place in ((start, out[0]), (end, out[-1])):
        if given[2] is not None:
            place[2] = given[2]
    return out


def _joined(track: list[list], start: list, end: list) -> list[list]:
    """The way with straight sections to the points placed more than SNAP_M away from it."""
    if _haversine_m(start[:2], track[0][:2]) > SNAP_M:
        track = straight([*start[:2], None], track[0])[:-1] + track
    if _haversine_m(end[:2], track[-1][:2]) > SNAP_M:
        track = track + straight(track[-1], [*end[:2], None])[1:]
    return track


def _path_leg(activity: str, start: list, end: list) -> dict:
    """Leg by the paths; a straight line with its `error` without a way."""
    try:
        leg = routing.leg_between(activity, tuple(start[:2]), tuple(end[:2]))
    except routing.RouteError as e:
        return {"by": "path", "track": straight([*start[:2], None], [*end[:2], None]), "ways": None, "error": str(e)}
    track = leg["track"] if activity == "road" else _joined(leg["track"], start, end)
    return {"by": "path", "track": track, "ways": leg["ways"], "error": None, "rough": leg.get("rough", False)}


def _pin(before: dict | None, after: dict | None, asked: list) -> list:
    """Position of a point from the legs that meet there: the end of a leg already drawn first."""
    ends = [(leg["kept"], leg["track"][at]) for leg, at in ((before, -1), (after, 0)) if leg]
    return next((place for kept, place in ends if kept), ends[0][1] if ends else [*asked[:2], None])


def _draw(activity: str, points: list[list], out: list[dict]) -> None:
    """Paths of the legs of `out` that have none, asked for in parallel."""
    todo = [i for i, leg in enumerate(out) if not leg["kept"] and leg["by"] != "line"]
    if not todo:
        return
    with ThreadPoolExecutor(PARALLEL) as pool:
        for i, leg in zip(todo, pool.map(lambda i: _path_leg(activity, points[i], points[i + 1]), todo)):
            out[i] = {**leg, "kept": False}
    for i in todo if activity == "road" else []:  # a point between two roads: the leg after it starts where the one before arrived
        before = out[i - 1] if i else None
        if before and before["by"] == "path" and not before["error"] and not out[i]["error"] \
                and _haversine_m(before["track"][-1][:2], out[i]["track"][0][:2]) > ROAD_GAP_M:
            out[i] = {**_path_leg(activity, before["track"][-1], points[i + 1]), "kept": False}


def _pins(points: list[list], out: list[dict]) -> list:
    """Position of each point on the legs drawn around it."""
    drawn = [leg if leg.get("track") else None for leg in out]
    loop = len(points) > 2 and points[0][:2] == points[-1][:2]  # its first and last legs meet: one position for both
    before = [drawn[-1] if loop else None, *drawn]
    after = [*drawn, drawn[0] if loop else None]
    return [_pin(a, b, p) for a, b, p in zip(before, after, points, strict=False)]


def complete(activity: str, points: list[list], legs: list[dict]) -> tuple[list[list], list[dict]]:
    """(points, legs) with every leg drawn: `legs[i]` goes from `points[i]` to the next one, its `track` None when it has
    to be drawn."""
    out = [{**leg, "kept": leg.get("track") is not None} for leg in legs]
    _draw(activity, points, out)
    if not out:
        return [_pin(None, None, p) for p in points], []
    pins = _pins(points, out)
    for i, leg in enumerate(out):
        if not leg.get("track"):
            leg.update(track=straight(pins[i], pins[i + 1]), ways=None, error=None)
        elif not leg["kept"]:  # its ends on the points, whatever the leg next to it
            if leg["track"][0][:2] != pins[i][:2]:
                leg["track"] = [pins[i], *leg["track"]]
            if leg["track"][-1][:2] != pins[i + 1][:2]:
                leg["track"] = [*leg["track"], pins[i + 1]]
    pins = [list(leg["track"][0]) for leg in out] + [list(out[-1]["track"][-1])]
    return pins, [{"by": leg["by"], "track": leg["track"], "ways": leg.get("ways"), "error": leg.get("error"),
                   "rough": leg.get("rough", False)} for leg in out]


def whole(legs: list[dict]) -> list[list]:
    """Positions of the track, the common ends of two legs once."""
    out = []
    for leg in legs:
        for place in leg["track"]:
            if not out or out[-1][:2] != place[:2]:
                out.append(place)
    return out
