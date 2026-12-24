"""Leg of a track that follows the paths: two free services over OpenStreetMap, without a key.

- BRouter (brouter.de): its walking profile, set for each activity (SETTINGS). It knows the waymarked trails, the
  difficulty of the paths (SAC scale T1 to T6) and the altitudes.
- Valhalla (FOSSGIS server), on foot: when BRouter does not answer or finds no way.

By bike, the same two services:
- gravel, mtb: the BRouter profile of that bike, then Valhalla;
- road: never off the roads. BRouter's road bike profile takes cycle paths, tracks and ferries, so Valhalla draws the leg
  and describes each of its sections: one that is not a paved road open to bikes, and the next proposal is read
  (ROAD_TRIES). None left: no way, rather than a wrong one.

Only the positions of the two ends are sent. A leg already computed stays in memory. On foot it serves in both
directions: a track walked the other way is the same track. By bike it does not (one-way streets).
"""

import re
import threading
from collections import OrderedDict
from concurrent.futures import Future

import requests

from app.garmin.fit import _haversine_m
from app.maps.tiles import USER_AGENT

BROUTER_URL = "https://brouter.de/brouter"
VALHALLA_URL = "https://valhalla1.openstreetmap.de/route"
SECTIONS_URL = "https://valhalla1.openstreetmap.de/trace_attributes"
TIMEOUT_S = (4, 9)  # usually 0.3 s, a few seconds when the server is busy

# Parameters of the BRouter profile "hiking-mountain", compared on public places (mountain, forest, towns):
# - hike: the waymarked trails first (92 % of the way in Fontainebleau instead of 62 %), up to T3;
# - run: firm ground without the main roads, easy paths only (T1);
# - trail: paths rather than tracks and roads (52 % of the way instead of 27 %), up to T4. No longer proposed by the map,
#   which joins it to the hike; kept for the tracks saved with it.
SETTINGS = {
    "hike": {"hiking_routes_preference": "0.8", "SAC_scale_limit": "3", "allow_ferries": "0"},
    "run": {"hiking_routes_preference": "0.1", "SAC_scale_limit": "1", "Offroad_factor": "-0.5", "allow_ferries": "0"},
    "trail": {"path_preference": "20", "SAC_scale_limit": "4", "SAC_scale_preferred": "2", "allow_ferries": "0"},
}
FOOT = tuple(SETTINGS)
BIKES = ("road", "gravel", "mtb")
ACTIVITIES = FOOT + BIKES
# Second try: some places are only reached by harder paths, and the server sometimes stops a long search
HARDER = {"hike": "4", "run": "3", "trail": "5"}
VALHALLA_DIFFICULTY = {"hike": 4, "run": 2, "trail": 5}

# Bikes off the road: BRouter profile, then the settings of Valhalla
BIKE_PROFILES = {"gravel": "gravel", "mtb": "mtb"}
BIKE_COSTING = {
    "gravel": {"bicycle_type": "Cross", "use_roads": 0.3, "use_ferry": 0},
    "mtb": {"bicycle_type": "Mountain", "use_roads": 0.1, "use_ferry": 0}}
# Road bike: proposals in this order. "auto" with a low top speed: roads of cars, without a preference for the big ones.
ROAD_TRIES = (
    ("bicycle", {"bicycle_type": "Road", "use_roads": 1, "avoid_bad_surfaces": 1, "use_ferry": 0}, 0),
    ("auto", {"use_highways": 0, "use_tracks": 0, "use_ferry": 0, "exclude_unpaved": 1, "top_speed": 35}, 2))
ROAD_USES = {"road", "ramp", "turn_channel", "living_street", "service_road", "driveway", "alley", "parking_aisle", "culdesac"}
PAVED = {"paved_smooth", "paved", "paved_rough"}
MAIN_ROADS = {"trunk", "primary"}
MTB_SCALE = re.compile(r"\bmtb:scale=([0-6])")

SAC_LEVELS = {"strolling": 1, "hiking": 1, "mountain_hiking": 2, "demanding_mountain_hiking": 3, "alpine_hiking": 4,
              "demanding_alpine_hiking": 5, "difficult_alpine_hiking": 6}
PATHS = {"path", "footway", "steps", "bridleway", "pedestrian", "via_ferrata"}

CACHE_LEGS = 400
_cache: OrderedDict[tuple, dict] = OrderedDict()
_asked: dict[tuple, Future] = {}  # legs being computed: asked again meanwhile, they are waited for
_lock = threading.Lock()

_session = requests.Session()
_session.headers["User-Agent"] = USER_AGENT


class RouteError(Exception):
    """No way found, or no service answering; the message is for the athlete."""


def _ways(rows: list[list[str]]) -> dict | None:
    """Metres of the leg on paths, tracks (forest and farm roads) and roads, on waymarked trails, and the hardest path
    met (SAC scale, 0: none noted), from the segments of BRouter (header first)."""
    if len(rows) < 2 or "WayTags" not in rows[0]:
        return None
    distance, tags = rows[0].index("Distance"), rows[0].index("WayTags")
    out = {"path": 0, "track": 0, "road": 0, "marked": 0, "sac": 0}
    for row in rows[1:]:
        metres, text = int(row[distance]), row[tags]
        kind = re.search(r"\bhighway=(\w+)", text)
        out["path" if kind and kind[1] in PATHS else "track" if kind and kind[1] == "track" else "road"] += metres
        if "route_hiking" in text or "route_foot" in text:
            out["marked"] += metres
        level = re.search(r"\bsac_scale=(\w+)", text)
        out["sac"] = max(out["sac"], SAC_LEVELS.get(level[1], 0) if level else 0)
    return out


def _bike_ways(rows: list[list[str]]) -> dict | None:
    """As `_ways` for a bike, from the segments of BRouter: cycle ways apart, marked cycle routes, main roads, hardest
    path met (`mtb`: scale S0 to S6 plus one, 0: none noted). None with a ferry."""
    if len(rows) < 2 or "WayTags" not in rows[0]:
        return None
    distance, tags = rows[0].index("Distance"), rows[0].index("WayTags")
    out = dict.fromkeys(("path", "track", "cycleway", "road", "marked", "main", "mtb"), 0)
    for row in rows[1:]:
        metres, text = int(row[distance]), row[tags]
        if "route=ferry" in text:
            return None
        kind = (re.search(r"\bhighway=(\w+)", text) or ("", ""))[1]
        out["path" if kind in PATHS else kind if kind in ("track", "cycleway") else "road"] += metres
        out["main"] += metres if kind in MAIN_ROADS else 0
        out["marked"] += metres if "route_bicycle" in text or "route_mtb" in text else 0
        level = MTB_SCALE.search(text)
        out["mtb"] = max(out["mtb"], int(level[1]) + 1 if level else 0)
    return out


def _brouter(activity: str, start: tuple, end: tuple, sac: str | None = None) -> dict | None:
    """Leg from BRouter; None when it finds no way or stops the search. RequestException when it does not answer."""
    bike = activity in BIKES
    settings = {} if bike else SETTINGS[activity] | ({"SAC_scale_limit": sac} if sac else {})
    answer = _session.get(BROUTER_URL, timeout=TIMEOUT_S, params={
        "lonlats": f"{start[1]},{start[0]}|{end[1]},{end[0]}", "alternativeidx": 0,
        "profile": BIKE_PROFILES[activity] if bike else "hiking-mountain",
        "format": "geojson", **{f"profile:{key}": value for key, value in settings.items()}})
    if answer.status_code != 200:
        return None
    try:
        feature = answer.json()["features"][0]
        track = [[round(p[1], 6), round(p[0], 6), round(p[2], 1) if len(p) > 2 else None]
                 for p in feature["geometry"]["coordinates"]]
        rows = feature["properties"].get("messages") or []
        ways = _bike_ways(rows) if bike else _ways(rows)
        if len(track) < 2 or (bike and ways is None):  # a ferry: Valhalla goes round
            return None
        return {"track": track, "ways": ways}
    except (ValueError, KeyError, IndexError, TypeError):  # an answer of another form: as without an answer
        return None


def decode_shape(text: str) -> list[tuple[float, float]]:
    """Positions of an encoded polyline with six decimals (the form used by Valhalla)."""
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
        out.append((lat / 1e6, lng / 1e6))
    return out


def _with_heights(shape: list[tuple[float, float]], heights: list[float], step: float) -> list[list]:
    """The positions with the altitude read in `heights`, given every `step` metres along the leg."""
    out, done, last = [], 0.0, None
    for place in shape:
        done += _haversine_m(last, place) if last else 0.0
        last = place
        at = min(done / step, len(heights) - 1) if heights else 0
        low = int(at)
        high = min(low + 1, len(heights) - 1)
        alt = round(heights[low] + (heights[high] - heights[low]) * (at - low), 1) if heights else None
        out.append([round(place[0], 6), round(place[1], 6), alt])
    return out


def _valhalla_legs(start: tuple, end: tuple, costing: str, options: dict, others: int = 0) -> list[dict]:
    """Legs proposed by Valhalla, the best first: {"track", "shape"}; empty when it finds no way."""
    answer = _session.post(VALHALLA_URL, timeout=TIMEOUT_S, json={
        "locations": [{"lat": lat, "lon": lng} for lat, lng in (start, end)], "costing": costing,
        "costing_options": {costing: options}, "elevation_interval": 30, "units": "kilometers",
        **({"alternates": others} if others else {})})
    if answer.status_code != 200:
        return []
    out = []
    try:
        body = answer.json()
        for trip in (body["trip"], *(a["trip"] for a in body.get("alternates") or [])):
            leg = trip["legs"][0]
            track = _with_heights(decode_shape(leg["shape"]), leg.get("elevation") or [], leg.get("elevation_interval") or 30)
            if len(track) > 1:
                out.append({"track": track, "shape": leg["shape"]})
    except (ValueError, KeyError, IndexError, TypeError):
        pass
    return out


def _valhalla(activity: str, start: tuple, end: tuple) -> dict | None:
    if activity in BIKES:
        legs = _valhalla_legs(start, end, "bicycle", BIKE_COSTING[activity])
    else:
        legs = _valhalla_legs(start, end, "pedestrian", {"max_hiking_difficulty": VALHALLA_DIFFICULTY[activity], "use_ferry": 0})
    return {"track": legs[0]["track"], "ways": None} if legs else None


def _road_ways(shape: str) -> dict | None:
    """Metres on roads and on main roads of a leg, when each of its sections is a paved road open to bikes; else None."""
    answer = _session.post(SECTIONS_URL, timeout=TIMEOUT_S, json={
        "encoded_polyline": shape, "costing": "bicycle", "costing_options": {"bicycle": {"bicycle_type": "Road"}},
        "shape_match": "edge_walk",  # refused by the service where bikes are not allowed
        "filters": {"attributes": ["edge.use", "edge.surface", "edge.road_class", "edge.length"], "action": "include"}})
    if answer.status_code != 200:
        return None
    try:
        edges = answer.json()["edges"]
        if not edges or any(e["use"] not in ROAD_USES or e["surface"] not in PAVED or e["road_class"] == "motorway" for e in edges):
            return None
        road, main = (round(sum(e["length"] for e in part) * 1000)
                      for part in (edges, [e for e in edges if e["road_class"] in MAIN_ROADS]))
    except (ValueError, KeyError, TypeError):
        return None
    return {"path": 0, "track": 0, "cycleway": 0, "road": road, "marked": 0, "main": main, "mtb": 0}


def _ask_road(start: tuple, end: tuple) -> dict:
    try:
        for costing, options, others in ROAD_TRIES:
            for leg in _valhalla_legs(start, end, costing, options, others):
                if ways := _road_ways(leg["shape"]):
                    return {"track": leg["track"], "ways": ways}
    except requests.RequestException as e:
        raise RouteError("routing service not reachable") from e
    raise RouteError("no road open to bikes found between two points")


def _ask(activity: str, start: tuple, end: tuple) -> dict:
    if activity == "road":
        return _ask_road(start, end)
    answered = slow = False
    second = () if activity in BIKES else ((_brouter, HARDER[activity]),)
    for service, sac in ((_brouter, None), *second, (_valhalla, None)):
        if slow and service is _brouter:  # it did not answer: no second wait
            continue
        try:
            leg = service(activity, start, end, *([sac] if sac else []))
        except requests.RequestException:
            slow = True
            continue
        answered = True
        if leg:
            return leg
    raise RouteError("no path found between two points" if answered else "routing service not reachable")


def _key(activity: str, start: tuple, end: tuple) -> tuple:
    return (activity, *(round(v, 6) for v in (*start, *end)))


def _known(activity: str, start: tuple, end: tuple) -> dict | None:
    """Leg already computed, in this direction or, on foot, the other."""
    for a, b, back in ((start, end, False), (end, start, True))[:1 if activity in BIKES else 2]:
        hit = _cache.get(_key(activity, a, b))
        if hit:
            _cache.move_to_end(_key(activity, a, b))
            return {"track": hit["track"][::-1] if back else hit["track"], "ways": hit["ways"]}
    return None


def leg_between(activity: str, start: tuple[float, float], end: tuple[float, float]) -> dict:
    """{"track": [[lat, lng, altitude | None]], "ways": {...} | None} from one position to the other by the paths suited
    to the activity (ACTIVITIES); RouteError without a way."""
    pair = (activity, frozenset((_key(activity, start, end), *([] if activity in BIKES else [_key(activity, end, start)]))))
    with _lock:
        hit = _known(activity, start, end)
        if hit:
            return hit
        first = pair not in _asked
        asked = _asked.setdefault(pair, Future())
    if not first:  # the same leg (on foot, or its way back) is being computed
        asked.result()
        with _lock:
            return _known(activity, start, end)
    try:
        leg = _ask(activity, start, end)
        with _lock:
            _cache[_key(activity, start, end)] = leg
            while len(_cache) > CACHE_LEGS:
                _cache.popitem(last=False)
        asked.set_result(None)
        return leg
    except BaseException as e:
        asked.set_exception(e)
        raise
    finally:
        with _lock:
            _asked.pop(pair, None)
