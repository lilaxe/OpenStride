"""Leg of a track that follows the paths: two free services over OpenStreetMap, without a key.

- BRouter (brouter.de): its walking profile, set for each activity (SETTINGS). It knows the waymarked trails, the
  difficulty of the paths (SAC scale T1 to T6) and the altitudes.
- Valhalla (FOSSGIS server), on foot: when BRouter does not answer or finds no way. It draws the same way for the three
  activities on foot: a leg drawn by it because BRouter was busy is marked `rough` and asked again the next time.

Off the roads, BRouter stops a search that is too long, and Valhalla refuses more than 100 km on foot, 150 km by bike:
between two points farther apart than WHOLE_M, the leg is drawn in pieces that meet on a road route (_in_pieces).

By bike, the same two services:
- gravel, mtb: the BRouter profile of that bike, then Valhalla;
- road: never off the roads. BRouter's road bike profile takes cycle paths, tracks and ferries, so Valhalla draws the leg
  and describes each of its sections: one that is not a paved road open to bikes, and the next proposal is read
  (ROAD_TRIES). None left: no way, rather than a wrong one. A point in a pedestrian centre moves to the nearest road of the
  leg (ROAD_END_M).

Where the paths are kept on this computer (app.tracks.road_data), BRouter runs here (app.tracks.local_router): on foot, gravel and
mtb before the online services, in one piece up to HERE_M; by road bike only without connection, over the roads of cars, checked
the same way.

Only the positions of the two ends are sent. A leg already computed stays in memory. On foot it serves in both
directions: a track walked the other way is the same track. By bike it does not (one-way streets).
"""

import re
import threading
import time
from collections import OrderedDict
from concurrent.futures import Future, ThreadPoolExecutor
from urllib.parse import urlencode

import requests

from app.garmin.fit import _haversine_m
from app.maps.tiles import USER_AGENT
from app.tracks import local_router

BROUTER_URL = "https://brouter.de/brouter"
VALHALLA_URL = "https://valhalla1.openstreetmap.de/route"
SECTIONS_URL = "https://valhalla1.openstreetmap.de/trace_attributes"
TIMEOUT_S = (4, 9)
BROUTER_TIMEOUT_S = (4, 20)  # usually 0.3 s, up to 10 s when the server is busy: worth the wait, Valhalla ignores the activity
STOPPED = "operation killed"  # answer of BRouter when it is too busy for a search
RETRY_S = 1
NOT_REACHABLE = "routing service not reachable"  # read by map_planner.js
NO_ROAD = "no road open to bikes found between two points"
_brouter_turn = threading.Semaphore(3)  # requests at once, whatever the number of legs and pieces: a free service

WHOLE_M, WHOLE_ROAD_M = 40_000, 90_000  # as the crow flies
PIECE_M, PIECE_ROAD_M = 30_000, 60_000
FAR_M, FAR_ROAD_M = 400_000, 1_000_000  # between two points
HERE_M = 250_000  # drawn whole on this computer: about 10 s
ROAD_JOINS = 4  # pieces without a way joined to the next one, by road bike
PIECE_GAP_M = 60  # by road bike, two pieces farther apart do not meet: their stop was not on a road
ROAD_END_M = 600  # length left out at an end of a road bike leg when it is not a road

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
# Road bike on this computer: the roads of cars. The road bike profile of BRouter only says where the way starts and ends when a
# point is on a road closed to cars.
HERE_ROAD = ("car-vario", {"avoid_motorways": "1", "avoid_unpaved": "1", "avoid_toll": "1", "vmax": "50"})
HERE_ROAD_ENDS = ("fastbike", {"allow_ferries": "0", "allow_steps": "0"})
CAR_ROADS = {"trunk", "primary", "secondary", "tertiary", "unclassified", "residential", "living_street", "service"}
UNPAVED = {"unpaved", "compacted", "fine_gravel", "gravel", "pebblestone", "ground", "dirt", "earth", "grass", "mud", "sand", "wood"}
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
ROAD_USES = {"road", "ramp", "turn_channel", "living_street", "service_road", "driveway", "alley", "parking_aisle", "culdesac",
             "cycle_street"}  # a street where bikes have priority over the cars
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


class Unreachable(RouteError):
    """No service answers."""


class Busy(requests.RequestException):
    """BRouter stopped the search, twice."""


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


def _brouter_answer(query: str) -> requests.Response:
    for wait in (RETRY_S, None):
        with _brouter_turn:
            answer = _session.get(BROUTER_URL, timeout=BROUTER_TIMEOUT_S, params=query)
        if answer.status_code == 200 or STOPPED not in answer.text:
            return answer
        if wait:
            time.sleep(wait)
    raise Busy(answer.text)


def _query(profile: str, settings: dict, start: tuple, end: tuple) -> str:
    """The colon of the settings stays as it is: the router on this computer does not read "%3A"."""
    return urlencode({"lonlats": f"{start[1]},{start[0]}|{end[1]},{end[0]}", "alternativeidx": 0, "profile": profile, "format": "geojson",
                      **{f"profile:{key}": value for key, value in settings.items()}}, safe=":,|")


def _brouter(activity: str, start: tuple, end: tuple, sac: str | None = None, ask=_brouter_answer) -> dict | None:
    """Leg from BRouter; None when it finds no way. RequestException when it does not answer or stops the search. `ask`: the
    online service, or the router of this computer."""
    bike = activity in BIKES
    settings = {} if bike else SETTINGS[activity] | ({"SAC_scale_limit": sac} if sac else {})
    return _read_leg(ask(_query(BIKE_PROFILES[activity] if bike else "hiking-mountain", settings, start, end)), _bike_ways if bike else _ways)


def _read_leg(answer: requests.Response | None, ways_of) -> dict | None:
    """The leg of an answer of BRouter; `ways_of` reads its segments."""
    if answer is None or answer.status_code != 200:
        return None
    try:
        feature = answer.json()["features"][0]
        track = [[round(p[1], 6), round(p[0], 6), round(p[2], 1) if len(p) > 2 else None]
                 for p in feature["geometry"]["coordinates"]]
        rows = feature["properties"].get("messages") or []
        ways = ways_of(rows)
        if len(track) < 2 or (ways_of is not _ways and ways is None):  # a ferry: Valhalla goes round
            return None
        return {"track": track, "ways": ways}
    except (ValueError, KeyError, IndexError, TypeError):  # an answer of another form: as without an answer
        return None


def _car_road_ways(rows: list[list[str]]) -> dict | None:
    """As `_bike_ways`; None unless every segment is a paved road open to bikes."""
    ways = _bike_ways(rows)
    if ways is None:
        return None
    tags = [dict(t.split("=", 1) for t in row[rows[0].index("WayTags")].split() if "=" in t) for row in rows[1:]]
    is_open = all(t.get("highway", "").removesuffix("_link") in CAR_ROADS and t.get("motorroad") != "yes" and t.get("surface") not in UNPAVED
                  and t.get("bicycle") not in ("no", "private", "dismount", "use_sidepath")
                  and (t.get("access") not in ("no", "private") or t.get("bicycle") in ("yes", "designated")) for t in tags)
    return ways if is_open else None


def _here(activity: str, start: tuple, end: tuple) -> dict | None:
    """Leg computed on this computer; None without a way there."""
    if activity == "road":
        return _here_by_road(start, end)
    limits = (None,) if activity in BIKES else (None, HARDER[activity])
    return next((leg for sac in limits if (leg := _brouter(activity, start, end, sac, local_router.ask))), None)


def _here_by_road(start: tuple, end: tuple) -> dict | None:
    """Road bike leg computed on this computer; an end on a road closed to cars moves along the way, ROAD_END_M at most."""
    def by_car(a, b):
        return _read_leg(local_router.ask(_query(*HERE_ROAD, a, b)), _car_road_ways)

    if leg := by_car(start, end):
        return leg
    way = _read_leg(local_router.ask(_query(*HERE_ROAD_ENDS, start, end)), _bike_ways)
    track = [tuple(p[:2]) for p in way["track"]] if way else []

    def inside(places, metres):
        """Last place at most `metres` along the way."""
        done, place = 0.0, places[0]
        for a, b in zip(places, places[1:]):
            done += _haversine_m(a, b)
            if done > metres:
                break
            place = b
        return place

    whole = sum(_haversine_m(a, b) for a, b in zip(track, track[1:]))
    for metres in (ROAD_END_M / 3, 2 * ROAD_END_M / 3, ROAD_END_M):
        if whole <= 2 * metres:  # the two ends would cross
            break
        if leg := by_car(inside(track, metres), inside(track[::-1], metres)):
            return leg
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


def _is_road(edge: dict) -> bool:
    return edge["use"] in ROAD_USES and edge["surface"] in PAVED and edge["road_class"] != "motorway"


def _on_roads(leg: dict) -> dict | None:
    """The leg with its metres on roads and on main roads, when each of its sections is a paved road open to bikes; else None. Up
    to ROAD_END_M that is not a road is left out at each end."""
    answer = _session.post(SECTIONS_URL, timeout=TIMEOUT_S, json={
        "encoded_polyline": leg["shape"], "costing": "bicycle", "costing_options": {"bicycle": {"bicycle_type": "Road"}},
        "shape_match": "edge_walk",  # refused by the service where bikes are not allowed
        "filters": {"attributes": ["edge.use", "edge.surface", "edge.road_class", "edge.length", "edge.begin_shape_index",
                                   "edge.end_shape_index"], "action": "include"}})
    if answer.status_code != 200:
        return None
    try:
        edges = answer.json()["edges"]
        roads = [i for i, e in enumerate(edges) if _is_road(e)]
        if not roads:
            return None
        first, last = roads[0], roads[-1]
        if len(roads) != last - first + 1 or any(sum(e["length"] for e in part) * 1000 > ROAD_END_M for part in (edges[:first], edges[last + 1:])):
            return None
        kept, track = edges[first:last + 1], leg["track"]
        if len(kept) < len(edges):
            track = track[kept[0]["begin_shape_index"]:kept[-1]["end_shape_index"] + 1]
        road, main = (round(sum(e["length"] for e in part) * 1000)
                      for part in (kept, [e for e in kept if e["road_class"] in MAIN_ROADS]))
    except (ValueError, KeyError, TypeError):
        return None
    if len(track) < 2:
        return None
    return {"track": track, "ways": {"path": 0, "track": 0, "cycleway": 0, "road": road, "marked": 0, "main": main, "mtb": 0}}


def _ask_road(start: tuple, end: tuple) -> dict:
    try:
        for costing, options, others in ROAD_TRIES:
            for leg in _valhalla_legs(start, end, costing, options, others):
                if found := _on_roads(leg):
                    return found
    except requests.RequestException as e:
        raise Unreachable(NOT_REACHABLE) from e
    raise RouteError(NO_ROAD)


def _ask(activity: str, start: tuple, end: tuple, whole: bool) -> dict:
    metres, road = _haversine_m(start, end), activity == "road"
    here = None if road or metres > HERE_M or not local_router.covers(start, end) else _here(activity, start, end)
    if here:
        return here
    try:
        return _ask_online(activity, start, end, metres, whole)
    except Unreachable:
        # without connection, what is kept between the two points is enough to try
        if metres <= HERE_M and local_router.covers(start, end, around=False) and (leg := _here(activity, start, end)):
            return {**leg, "rough": True}  # a zone around may miss, or the roads of cars: asked again once the connection is back
        raise


def _ask_online(activity: str, start: tuple, end: tuple, metres: float, whole: bool) -> dict:
    road = activity == "road"
    far = FAR_ROAD_M if road else FAR_M
    if metres > far:
        raise RouteError(f"points more than {far // 1000} km apart")
    if metres > (WHOLE_ROAD_M if road else WHOLE_M) and not whole:
        return _in_pieces(activity, start, end)
    return _ask_road(start, end) if road else _ask_whole(activity, start, end)


def _stops(track: list[list], start: tuple, end: tuple, piece_m: float) -> list[tuple]:
    """The two ends and a place every `piece_m` of the road route between them."""
    stops, metres, last = [start], 0.0, start
    for lat, lng, _ in track:
        metres, last = metres + _haversine_m(last, (lat, lng)), (lat, lng)
        if metres >= piece_m:
            stops.append(last)
            metres = 0.0
    if len(stops) > 1 and _haversine_m(stops[-1], end) < 100:  # the guide ends there: no piece of a few metres
        stops.pop()
    elif metres < piece_m / 2 and len(stops) > 2:  # the last piece takes the rest; two at least
        stops.pop()
    return [*stops, end]


def _pieces(activity: str, stops: list[tuple]) -> list[dict]:
    """Legs between the stops. By road bike, a piece without a way, or that does not meet the next one, is joined to the one beside
    it: its stop was on a section closed to bikes."""
    def piece(pair):
        try:
            return leg_between(activity, *pair, whole=True)
        except RouteError as e:
            return e

    for left in range(ROAD_JOINS if activity == "road" else 0, -1, -1):
        with ThreadPoolExecutor(3) as pool:  # each piece is kept: asked again, only the missing and rough ones are
            found = list(pool.map(piece, zip(stops, stops[1:])))
        failed = next((i for i, p in enumerate(found) if isinstance(p, RouteError)), None)
        if failed is None and activity == "road":
            failed = next((i for i, (a, b) in enumerate(zip(found, found[1:]))
                           if _haversine_m(a["track"][-1][:2], b["track"][0][:2]) > PIECE_GAP_M), None)
        if failed is None:
            return found
        if not left or len(stops) < 4:
            raise found[failed] if isinstance(found[failed], RouteError) else RouteError(NO_ROAD)
        stops = [s for i, s in enumerate(stops) if i != min(failed + 1, len(stops) - 2)]
    return []


def _in_pieces(activity: str, start: tuple, end: tuple) -> dict:
    """Long leg: a road route gives the places where its pieces meet, each one follows the paths or roads of the activity."""
    costing, options, _ = ROAD_TRIES[1]  # no limit of distance, unlike the bike
    try:
        roads = _valhalla_legs(start, end, costing, options)
    except requests.RequestException as e:
        raise Unreachable(NOT_REACHABLE) from e
    if not roads:
        raise RouteError("no path found between two points")
    pieces = _pieces(activity, _stops(roads[0]["track"], start, end, PIECE_ROAD_M if activity == "road" else PIECE_M))
    known = [p["ways"] for p in pieces if p["ways"]]
    ways = {k: (max if k in ("sac", "mtb") else sum)(w[k] for w in known) for k in known[0]} if known else None
    return {"track": [place for p in pieces for place in p["track"]], "ways": ways, "rough": any(p.get("rough") for p in pieces)}


def _ask_whole(activity: str, start: tuple, end: tuple) -> dict:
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
            return {**leg, "rough": slow}
    if not answered:
        raise Unreachable(NOT_REACHABLE)
    raise RouteError("no path found between two points")


def _key(activity: str, start: tuple, end: tuple) -> tuple:
    return (activity, *(round(v, 6) for v in (*start, *end)))


def _known(activity: str, start: tuple, end: tuple, rough: bool = False) -> dict | None:
    """Leg already computed, in this direction or, on foot, the other; a rough one only when asked for."""
    for a, b, back in ((start, end, False), (end, start, True))[:1 if activity in BIKES else 2]:
        hit = _cache.get(_key(activity, a, b))
        if hit and (rough or not hit.get("rough")):
            _cache.move_to_end(_key(activity, a, b))
            return {"track": hit["track"][::-1] if back else hit["track"], "ways": hit["ways"],
                    "rough": hit.get("rough", False)}
    return None


def leg_between(activity: str, start: tuple[float, float], end: tuple[float, float], whole: bool = False) -> dict:
    """{"track": [[lat, lng, altitude | None]], "ways": {...} | None, "rough"} from one position to the other by the paths suited
    to the activity (ACTIVITIES); `whole`: never in pieces. RouteError without a way."""
    pair = (activity, whole, frozenset((_key(activity, start, end), *([] if activity in BIKES else [_key(activity, end, start)]))))
    with _lock:
        hit = _known(activity, start, end)
        if hit:
            return hit
        first = pair not in _asked
        asked = _asked.setdefault(pair, Future())
    if not first:  # the same leg (on foot, or its way back) is being computed
        asked.result()
        with _lock:
            return _known(activity, start, end, rough=True)
    try:
        leg = _ask(activity, start, end, whole)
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
