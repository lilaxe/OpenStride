"""Way between two points of a track (app.tracks.routing): services, second tries, memory of the legs."""

import threading
from urllib.parse import parse_qsl

import pytest
import requests

from app.tracks import routing

A, B = (45.9240, 6.8690), (45.9600, 6.8870)


class _Answer:
    def __init__(self, body=None, status=200):
        self.status_code, self.body, self.text = status, body, ""

    def json(self):
        if self.body is None:
            raise ValueError("not JSON")
        return self.body


def _brouter(*segments):
    """Answer of BRouter: a way of three positions; `segments` = (metres, tags)."""
    return _Answer({"features": [{
        "geometry": {"coordinates": [[6.869, 45.924, 1040], [6.878, 45.942, 1500.04], [6.887, 45.96]]},
        "properties": {"messages": [["Longitude", "Distance", "WayTags"], *(["0", str(m), tags] for m, tags in segments)]}}]})


VALHALLA = _Answer({"trip": {"legs": [{"shape": "_izlhA~rlgdF_{geC~ywl@_kwzCn`{nI", "elevation": [10, 20, 40], "elevation_interval": 30}]}})


@pytest.fixture
def services(monkeypatch):
    """Fake services: successive answers of each one (an exception is raised); the requests are listed."""
    answers, asked = {"brouter": [], "valhalla": []}, []

    def answer(name, sent):
        asked.append((name, sent))
        a = answers[name].pop(0)
        if isinstance(a, Exception):
            raise a
        return a

    monkeypatch.setattr(routing._session, "get", lambda url, params, timeout: answer("brouter", dict(parse_qsl(params))))
    monkeypatch.setattr(routing._session, "post", lambda url, json, timeout: answer("valhalla", json))
    routing._cache.clear()
    yield answers, asked
    routing._cache.clear()


def test_leg_with_its_ways(services):
    """Positions and altitudes in order; metres on paths, tracks, roads and marked trails; hardest path met."""
    answers, asked = services
    answers["brouter"] = [_brouter((700, "highway=path sac_scale=mountain_hiking route_hiking_lwn=yes"), (200, "highway=track"),
                                   (100, "highway=residential sac_scale=hiking"))]
    leg = routing.leg_between("hike", A, B)
    assert leg["track"] == [[45.924, 6.869, 1040], [45.942, 6.878, 1500.0], [45.96, 6.887, None]]
    assert leg["ways"] == {"path": 700, "track": 200, "road": 100, "marked": 700, "sac": 2}
    assert asked[0][1]["lonlats"] == "6.869,45.924|6.887,45.96"


@pytest.mark.parametrize("activity", routing.FOOT)
def test_no_ferry_on_foot(services, activity):
    """A way on foot never takes a boat, whatever the service."""
    answers, asked = services
    answers["brouter"], answers["valhalla"] = [_Answer(status=400)] * 2, [VALHALLA]
    routing.leg_between(activity, A, B)
    assert asked[0][1]["profile:allow_ferries"] == "0"
    assert asked[-1][1]["costing_options"]["pedestrian"]["use_ferry"] == 0


def test_harder_paths_then_the_other_service(services):
    """Without a way: a second search with harder paths, then the second service."""
    answers, asked = services
    answers["brouter"], answers["valhalla"] = [_Answer(status=400), _Answer(status=400)], [VALHALLA]
    leg = routing.leg_between("hike", A, B)
    assert [name for name, _ in asked] == ["brouter", "brouter", "valhalla"]
    assert [sent["profile:SAC_scale_limit"] for name, sent in asked if name == "brouter"] == ["3", "4"]
    assert leg["ways"] is None and [p[2] for p in leg["track"]] == [10.0, 40.0, 40.0]  # altitudes every 30 m, then the last


def test_silent_service_is_not_asked_twice(services):
    """A service that does not answer costs one wait, not two."""
    answers, asked = services
    answers["brouter"], answers["valhalla"] = [requests.Timeout()], [VALHALLA]
    routing.leg_between("run", A, B)
    assert [name for name, _ in asked] == ["brouter", "valhalla"]


@pytest.mark.parametrize("brouter, valhalla, message", [
    ([_Answer(status=400)] * 2, _Answer(status=400), "no path found"),
    ([_Answer(), _Answer({"features": []})], _Answer({"trip": {}}), "no path found"),
    ([requests.ConnectionError()], requests.ConnectionError(), "not reachable"),
])
def test_reason_of_a_missing_way(services, brouter, valhalla, message):
    """The message tells a place without a path from a missing connection; an unreadable answer counts as no way."""
    answers, _ = services
    answers["brouter"], answers["valhalla"] = list(brouter), [valhalla]
    with pytest.raises(routing.RouteError, match=message):
        routing.leg_between("trail", A, B)


def test_leg_serves_in_both_directions(services):
    """The way back is the same way, without a new request; another activity asks again."""
    answers, asked = services
    answers["brouter"] = [_brouter((900, "highway=path")), _brouter((900, "highway=track"))]
    there = routing.leg_between("hike", A, B)
    assert routing.leg_between("hike", B, A) == {**there, "track": there["track"][::-1]}
    assert len(asked) == 1
    assert routing.leg_between("run", A, B)["ways"]["track"] == 900
    assert len(asked) == 2


def test_same_leg_asked_twice_at_once(services, monkeypatch):
    """There and back on the same way, drawn together: one request."""
    answers, asked = services
    begun, go = threading.Event(), threading.Event()

    def slow(activity, start, end, *_):
        asked.append("asked")
        begun.set()
        go.wait(5)
        return {"track": [[*start, 1.0], [*end, 2.0]], "ways": None}

    monkeypatch.setattr(routing, "_brouter", slow)
    out = {}
    first = threading.Thread(target=lambda: out.update(there=routing.leg_between("hike", A, B)))
    first.start()
    begun.wait(5)
    second = threading.Thread(target=lambda: out.update(back=routing.leg_between("hike", B, A)))
    second.start()
    go.set()
    first.join(5)
    second.join(5)
    assert len(asked) == 1 and out["back"]["track"] == out["there"]["track"][::-1]


def test_encoded_shape():
    """Encoded polyline of the format's documentation, read with six decimals."""
    assert routing.decode_shape("_p~iF~ps|U_ulLnnqC_mqNvxq`@") == [(3.85, -12.02), (4.07, -12.095), (4.3252, -12.6453)]


# --- by bike ------------------------------------------------------------------------------------------------

SHAPE = "_izlhA~rlgdF_{geC~ywl@_kwzCn`{nI"


def _proposal(*others):
    trip = {"legs": [{"shape": SHAPE, "elevation": [10, 20, 40], "elevation_interval": 30}]}
    return _Answer({"trip": trip, "alternates": [{"trip": trip} for _ in others]})


def _sections(*edges):
    """Description of the sections of a leg: (km, use, surface, class of road)."""
    return _Answer({"edges": [{"length": km, "use": use, "surface": surface, "road_class": kind} for km, use, surface, kind in edges]})


ROAD = (1.2, "road", "paved_smooth", "secondary")


def test_road_bike_leg_on_roads(services):
    """Every section is a paved road: the first proposal is kept, with its metres on main roads; BRouter is not asked."""
    answers, asked = services
    answers["valhalla"] = [_proposal(), _sections(ROAD, (0.8, "road", "paved", "primary"))]
    leg = routing.leg_between("road", A, B)
    assert (leg["ways"]["road"], leg["ways"]["main"], leg["ways"]["path"]) == (2000, 800, 0)
    assert [name for name, _ in asked] == ["valhalla", "valhalla"] and asked[0][1]["costing"] == "bicycle"


@pytest.mark.parametrize("edge", [
    (0.01, "cycleway", "paved_smooth", "service_other"), (0.01, "path", "paved", "service_other"), (0.01, "track", "paved", "unclassified"),
    (0.01, "footway", "paved", "service_other"), (0.01, "road", "gravel", "unclassified"), (0.01, "ferry", "paved", "primary"),
    (0.01, "road", "paved", "motorway")])
def test_road_bike_never_leaves_the_roads(services, edge):
    """Ten metres of cycle way, path, track, gravel, ferry or motorway are enough to refuse a leg: the next proposal is
    read, and without any the way is not found."""
    answers, asked = services
    answers["valhalla"] = [_proposal(), _sections(ROAD, edge), _proposal(), _sections(ROAD)]
    assert routing.leg_between("road", A, B)["ways"]["road"] == 1200 and asked[2][1]["costing"] == "auto"
    routing._cache.clear()
    answers["valhalla"] = [_proposal(), _sections(edge), _proposal("other"), _sections(edge), _sections(ROAD, edge)]
    with pytest.raises(routing.RouteError, match="no road open to bikes"):
        routing.leg_between("road", A, B)


def test_road_closed_to_bikes_is_refused(services):
    """The service refuses to follow a leg where bikes are not allowed: this proposal is left out."""
    answers, _ = services
    answers["valhalla"] = [_proposal(), _Answer(status=400), _proposal(), _Answer(status=400)]
    with pytest.raises(routing.RouteError):
        routing.leg_between("road", A, B)


def test_no_shared_way_back_by_bike(services):
    """One-way streets: the way back is asked for, the same way again is not."""
    answers, asked = services
    answers["valhalla"] = [_proposal(), _sections(ROAD), _proposal(), _sections(ROAD)]
    routing.leg_between("road", A, B)
    routing.leg_between("road", A, B)
    assert len(asked) == 2
    routing.leg_between("road", B, A)
    assert len(asked) == 4


def test_mountain_bike_ways_and_ferry(services):
    """Metres by kind of way, marked routes and grade of the hardest path; with a ferry the other service goes round."""
    answers, asked = services
    answers["brouter"] = [_brouter((700, "highway=path mtb:scale=2 route_mtb_rcn=yes"), (200, "highway=cycleway"), (100, "highway=primary"))]
    ways = routing.leg_between("mtb", A, B)["ways"]
    assert ways == {"path": 700, "track": 0, "cycleway": 200, "road": 100, "marked": 700, "main": 100, "mtb": 3}
    assert asked[0][1]["profile"] == "mtb"
    answers["brouter"], answers["valhalla"] = [_brouter((900, "route=ferry"))], [VALHALLA]
    assert routing.leg_between("gravel", A, B)["ways"] is None and asked[-1][1]["costing_options"]["bicycle"]["use_ferry"] == 0


def _road_services(monkeypatch, closed=()):
    """Roads without end: every way asked is a straight one with a place every 10 km. No road from or to the latitudes of `closed`."""
    asked = []

    def legs(start, end, costing, options, others=0):
        asked.append((start, end))
        if any(abs(p[0] - lat) < 0.01 for p in (start, end) for lat in closed):
            return []
        n = max(1, round(abs(end[0] - start[0]) * 111 / 10))
        return [{"track": [[start[0] + (end[0] - start[0]) * i / n, start[1], 0] for i in range(n + 1)], "shape": ""}]

    monkeypatch.setattr(routing, "_valhalla_legs", legs)
    monkeypatch.setattr(routing, "_on_roads", lambda leg: {"track": leg["track"], "ways": {"road": 1, "main": 0, "mtb": 0}})
    routing._cache.clear()
    return asked


def test_far_points_by_road_bike_are_joined_in_pieces(monkeypatch):
    """330 km, more than the service allows by bike: pieces of 60 km that follow each other, in order and without a hole; a stop where no
    road starts is left out; beyond 1,000 km, refused with the reason."""
    asked = _road_services(monkeypatch)
    leg = routing.leg_between("road", (45.0, 3.0), (48.0, 3.0))
    lats = [p[0] for p in leg["track"]]
    assert lats == sorted(lats) and (lats[0], lats[-1]) == (45.0, 48.0) and max(b - a for a, b in zip(lats, lats[1:])) < 0.12
    stops = sorted({p[0] for pair in asked for p in pair})
    assert len(stops) == 7 and leg["ways"]["road"] == 6
    _road_services(monkeypatch, closed=[stops[2]])
    assert routing.leg_between("road", (45.0, 3.0), (48.0, 3.0))["ways"]["road"] == 5
    with pytest.raises(routing.RouteError, match="more than 1000 km apart"):
        routing.leg_between("road", (40.0, 3.0), (50.0, 3.0))
    routing._cache.clear()


def test_road_bike_leg_ends_on_the_road(services):
    """A point in a pedestrian centre: the few hundred metres that are not a road are left out at that end, never in the middle."""
    answers, _ = services
    def edge(km, use, at):
        return {"length": km, "use": use, "surface": "paved", "road_class": "service_other", "begin_shape_index": at, "end_shape_index": at + 1}
    answers["valhalla"] = [_proposal(), _Answer({"edges": [edge(1.2, "road", 0), edge(0.3, "footway", 1)]})]
    leg = routing.leg_between("road", A, B)
    assert len(leg["track"]) == 2 and leg["ways"]["road"] == 1200


def test_pieces_by_road_bike_that_do_not_meet_are_joined(monkeypatch):
    """A stop on no road: both pieces end 300 m short of it. They become one, instead of a straight section across."""
    asked = _road_services(monkeypatch)
    stop = (45.54, 3.0)
    way = routing.leg_between

    def leg(activity, start, end, whole=False):
        found = way(activity, start, end, whole)
        if whole and stop in (start, end):
            found = {**found, "track": found["track"][1:] if start == stop else found["track"][:-1]}
        return found
    monkeypatch.setattr(routing, "leg_between", leg)
    stops = [(45.0, 3.0), stop, (46.0, 3.0), (46.5, 3.0)]
    pieces = routing._pieces("road", stops)
    assert len(pieces) == 2 and (stops[0], stops[2]) in asked
    routing._cache.clear()


def test_leg_in_one_piece_never_waits_for_itself(monkeypatch):
    """The road given as a guide has its two ends only: the piece is the leg itself, asked for whole."""
    guide = {"track": [[45.0, 3.0, None], [45.4, 3.0, None]], "shape": ""}
    monkeypatch.setattr(routing, "_valhalla_legs", lambda *_: [guide])
    monkeypatch.setattr(routing, "_ask_whole", lambda activity, start, end: {"track": [[*start, None], [*end, None]], "ways": None})
    routing._cache.clear()
    done = []
    asked = threading.Thread(target=lambda: done.append(routing.leg_between("hike", (45.0, 3.0), (45.4, 3.0))), daemon=True)
    asked.start()
    asked.join(5)
    assert done
    routing._cache.clear()
