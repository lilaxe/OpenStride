"""Tracks of the Map tab (app.tracks): legs drawn, figures, GPX files, place search, saved tracks."""

from datetime import date, datetime

from urllib.parse import parse_qsl
import pytest
import requests
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.api import routes_tracks
from app.db.base import Base
from app.db.models import Activity, MapTrack
from app.fitness import ride_speed
from app.garmin.fit import _haversine_m
from app.imports.parse import ImportFileError
from app.system import backup
from app.tracks import gpx, legs, places, routing, store
from app.tracks.summary import duration_s, summary

A, B, C = [45.0, 6.0, None], [45.01, 6.0, None], [45.02, 6.0, None]


def _leg(by="path", track=None):
    return {"by": by, "track": track, "ways": None, "error": None}


@pytest.fixture(autouse=True)
def ground(monkeypatch):
    """Ground at 500 m everywhere: no elevation tile is asked for."""
    for module in (legs, gpx):
        monkeypatch.setattr(module, "altitudes", lambda at, spread_m=0: [500.0] * len(at))


@pytest.fixture
def ways(monkeypatch):
    """Paths of the tests: 10 m east of each point; the legs asked for are listed."""
    asked = []

    def leg_between(activity, start, end):
        asked.append((start, end))
        return {"track": [[start[0], start[1] + 0.000125, 510.0], [end[0], end[1] + 0.000125, 520.0]],
                "ways": {"path": 1000, "track": 0, "road": 100, "marked": 550, "sac": 2}}

    monkeypatch.setattr(routing, "leg_between", leg_between)
    return asked


# --- legs -----------------------------------------------------------------------------------------------

def test_only_missing_legs_are_drawn(ways):
    """An edit asks again for the legs it changed only; the others stay as they are."""
    kept = _leg("file", [[45.0, 6.0, 400.0], [45.005, 6.001, 410.0], [45.01, 6.0, 420.0]])
    points, out = legs.complete("hike", [A, B, C], [kept, _leg()])
    assert ways == [((45.01, 6.0), (45.02, 6.0))]
    assert out[0]["track"] == kept["track"]
    assert out[1]["track"][0] == kept["track"][-1]  # the new leg leaves from the end of the one kept
    assert points[1] == [45.01, 6.0, 420.0]


def test_points_move_onto_the_path(ways, monkeypatch):
    """A point near a path takes its place on it; far from it, a straight section joins it."""
    points, out = legs.complete("hike", [A, B], [_leg()])
    assert points == [[45.0, 6.000125, 510.0], [45.01, 6.000125, 520.0]] and len(out[0]["track"]) == 2
    far, nearest = [45.0, 5.998, None], routing.leg_between  # 170 m from the first path
    monkeypatch.setattr(routing, "leg_between", lambda activity, start, end: nearest(activity, (45.0, 6.0), end))
    points, out = legs.complete("hike", [far, B], [_leg()])
    assert points[0][:2] == far[:2] and len(out[0]["track"]) > 5


def test_loop_stays_closed(ways):
    """Start and finish asked at the same place stay at the same place, whatever the paths of the two legs."""
    points, out = legs.complete("run", [A, B, list(A)], [_leg(), _leg()])
    assert points[0][:2] == points[-1][:2] == out[0]["track"][0][:2] == out[-1]["track"][-1][:2]


def test_loop_stays_closed_when_one_leg_changes(ways):
    """The leg kept decides: the new one leaves from the end of the loop, a point of the path a few metres away."""
    end = [45.0, 6.00002, 505.0]
    kept = _leg("path", [[45.01, 6.0, 520.0], [45.005, 6.0, 515.0], end])
    points, out = legs.complete("run", [end, B, list(end)], [_leg(), kept])
    assert points[0] == points[-1] == end and out[0]["track"][0] == end and out[1]["track"] == kept["track"]


def test_place_without_a_path(monkeypatch):
    """Without a way: a straight line on the ground, with its reason; the track is still drawn."""
    def nothing(*_):
        raise routing.RouteError("no path found between two points")

    monkeypatch.setattr(routing, "leg_between", nothing)
    _, out = legs.complete("hike", [A, B], [_leg()])
    assert out[0]["error"] == "no path found between two points"
    assert out[0]["track"][0][:2] == A[:2] and out[0]["track"][-1][:2] == B[:2]
    assert max(_haversine_m(a[:2], b[:2]) for a, b in zip(out[0]["track"], out[0]["track"][1:])) <= legs.LINE_STEP_M + 1


def test_straight_line_follows_the_ground():
    """Straight leg: the altitude known at an end is kept, the ground is raised to it."""
    line = legs.straight([45.0, 6.0, 530.0], [45.001, 6.0, None])
    assert line[0][2] == 530.0 and line[-1][2] == 500.0
    assert all(a[2] >= b[2] for a, b in zip(line, line[1:]))


# --- figures ----------------------------------------------------------------------------------------------

@pytest.mark.parametrize("activity, km, up, down, hours", [
    ("hike", 8, 0, 0, 2.0),  # 4 km/h
    ("hike", 8, 600, 0, 3.0),  # 2 h flat, 2 h up: the shorter one for half
    ("hike", 4, 900, 500, 4.5),  # 1 h flat, 4 h vertical
    ("run", 10, 200, 200, 1.2),  # 12 km-effort at 10 km/h
    ("trail", 20, 1000, 1000, 3.0),
    ("road", 40, 1000, 1000, 6.0),  # 100 m of D+ for 2 km: 60 km at 10 km/h
])
def test_time(activity, km, up, down, hours):
    """Hike: rule of the signposts (DIN 33466). Run and trail: km-effort at the easy speed of the athlete. By
    bike: flat km at the speed of its rides."""
    assert duration_s(activity, km, up, down, 10) == round(hours * 3600)


def test_both_times_on_foot():
    """Hike / Trail is one mode: walking time of the signposts and running time at the easy speed; by bike, one time."""
    leg = _leg("path", [[45.0 + i / 1000, 6.0, 500.0 + 20 * i] for i in range(41)])
    f = summary("hike", [leg], 10)
    km, up, down = f["distance_km"], f["elevation_gain_m"], f["elevation_loss_m"]
    assert (f["walk_s"], f["run_s"]) == (duration_s("hike", km, up, down, 10), duration_s("run", km, up, down, 10))
    assert f["time_s"] == f["walk_s"] > f["run_s"]
    assert "walk_s" not in summary("mtb", [leg], 10)


def test_figures_of_a_track():
    """Distance, climb, extremes, kinds of ways and profile of two legs, their common point counted once."""
    up = [[45.0 + i / 1000, 6.0, 500.0 + 20 * i] for i in range(11)]
    down = [[45.01 + i / 1000, 6.0, 700.0 - 10 * i] for i in range(11)]
    f = summary("hike", [{**_leg("path", up), "ways": {"path": 900, "track": 212, "road": 0, "marked": 500, "sac": 3}},
                         _leg("line", down)], 10)
    assert f["distance_km"] == pytest.approx(2.22, abs=0.01)
    assert (f["elevation_gain_m"], f["elevation_loss_m"], f["lowest_m"], f["highest_m"]) == (200, 100, 500, 700)
    assert [leg["distance_km"] for leg in f["legs"]] == [1.11, 1.11]
    assert f["ways"] == {"path": 900, "track": 212, "road": 0, "marked": 500, "other": 1112, "sac": 3}
    assert f["profile"][0][:2] == [0, 500.0] and f["profile"][-1][1] == 600.0
    assert f["profile"][5][2] == pytest.approx(18, abs=1)  # 20 m over 111 m


def test_long_track_has_a_short_profile():
    """The profile keeps some 700 positions of a long file, both ends included."""
    track = [[45 + i / 10000, 6.0, 500.0 + i % 7] for i in range(20000)]
    rows = summary("trail", [_leg("file", track)], 10)["profile"]
    assert 600 <= len(rows) <= 701 and rows[0][0] == 0 and rows[-1][3] == track[-1][0]


def test_track_of_one_point():
    """A start alone: no distance, no profile, no error."""
    f = summary("hike", [], 10)
    assert (f["distance_km"], f["time_s"], f["profile"], f["legs"]) == (0.0, 0, [], [])


# --- files ------------------------------------------------------------------------------------------------

def test_gpx_written_then_read():
    """The file read again gives the same way and the same altitudes, cut in parts of about 2 km."""
    track = [[45 + i / 1000, 6.0, 500.0 + i] for i in range(61)]  # 6.7 km
    data = gpx.write("Lac & <col>", "trail", track)
    assert b"<type>trail_running</type>" in data and b"Lac &amp; &lt;col&gt;" in data
    read = gpx.read("Tour.gpx", data)
    assert (read["name"], len(read["legs"]), len(read["points"])) == ("Tour", 3, 4)
    assert [p[:3] for p in legs.whole(read["legs"])] == track
    assert {leg["by"] for leg in read["legs"]} == {"file"}


def test_long_file_keeps_its_bends():
    """100 km with a point every 10 m on a winding path: the length of the file and all its points are kept."""
    track = [[round(45 + i * 9e-5, 6), 6.0 + 4e-5 * (i % 4 < 2), 500.0] for i in range(9000)]
    read = gpx.read("Ultra.gpx", gpx.write("Ultra", "trail", track))
    assert [p[:2] for p in legs.whole(read["legs"])] == [p[:2] for p in track]


def test_file_without_altitudes():
    """Altitudes missing from a file: those of the ground."""
    read = gpx.read("flat.gpx", gpx.write("flat", "run", [[45 + i / 1000, 6.0, None] for i in range(20)]))
    assert {p[2] for p in legs.whole(read["legs"])} == {500.0}


def test_file_without_a_track():
    """A file that is not a track is refused with a message."""
    with pytest.raises(ImportFileError):
        gpx.read("note.gpx", b"<html/>")


# --- places ---------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("text, at", [
    ("45.9237, 6.8694", (45.9237, 6.8694)),
    ("45,9237 6,8694", (45.9237, 6.8694)),
    ("N 45.9237 E 6.8694", (45.9237, 6.8694)),
    ("45.92370° N, 6.86940° E", (45.9237, 6.8694)),  # form of the passport
    ("33.5° S, 70.6° W", (-33.5, -70.6)),
    ("-33.5 -70.6", (-33.5, -70.6)),
    ("95, 6", None),
    ("route 45", None),
    ("Chamonix", None),
])
def test_coordinates_are_read(text, at):
    """Coordinates in degrees are a place, without any request; other texts are searched."""
    assert places.coordinates(text) == at


def test_place_search(monkeypatch):
    """Places with their kind and region, twins once; the place of the map is sent to about 1 km only."""
    sent = {}

    class Answer:
        status_code = 200

        def raise_for_status(self):
            return None

        def json(self):
            lake = {"properties": {"name": "Lac Blanc", "osm_value": "water", "county": "Haute-Savoie", "country": "France"},
                    "geometry": {"coordinates": [6.8886, 45.9822]}}
            road = {"properties": {"name": "Tunnel", "osm_value": "trunk", "country": "France"},
                    "geometry": {"coordinates": [6.9, 45.8]}}
            return {"features": [lake, lake, road]}

    monkeypatch.setattr(places._session, "get", lambda url, params, timeout: sent.update(params) or Answer())
    found = places.search("lac blanc", (45.92345, 6.86912))
    assert [(p["name"], p["detail"]) for p in found] == [("Lac Blanc", "water · Haute-Savoie, France"), ("Tunnel", "road · France")]
    assert (sent["lat"], sent["lon"]) == (45.92, 6.87)


def test_place_with_a_very_long_name(monkeypatch):
    """A name longer than the tracks accept is cut: the place can be added to a track and the track drawn."""
    answer = {"features": [{"properties": {"name": "Sentier " * 20}, "geometry": {"coordinates": [6.9, 45.8]}}]}
    monkeypatch.setattr(places._session, "get",
                        lambda *_, **__: type("Answer", (), {"status_code": 200, "raise_for_status": lambda self: None, "json": lambda self: answer})())
    found = places.search("sentier")[0]
    assert found["name"].startswith("Sentier Sentier") and routes_tracks.Point(lat=45.8, lng=6.9, name=found["name"])


def test_place_search_offline(monkeypatch):
    """Without connection: an error of the search, for the message on screen."""
    def get(*_, **__):
        raise requests.ConnectionError()

    monkeypatch.setattr(places._session, "get", get)
    with pytest.raises(places.SearchError):
        places.search("lac blanc")


# --- saved tracks -----------------------------------------------------------------------------------------------

@pytest.fixture
def db():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine)()
    yield session
    session.close()


def test_saved_track(db):
    """Saved, listed with its outline, changed in place, deleted; a deleted track is not saved again under its number."""
    track = [[45 + i / 1000, 6.0, 500.0] for i in range(200)]
    points = [{"lat": 45.0, "lng": 6.0, "alt": 500.0, "name": "Étang"}, {"lat": 45.199, "lng": 6.0, "alt": 500.0, "name": None}]
    figures = summary("hike", [_leg("path", track)], 10)
    saved = store.save(db, "Tour", "hike", points, [_leg("path", track)], figures)
    assert saved["points"] == points and saved["legs"][0]["track"] == track
    listed = store.listed(db)
    assert [t["name"] for t in listed] == ["Tour"] and "legs" not in listed[0]
    assert len(listed[0]["outline"]) <= store.OUTLINE_POINTS + 1 and listed[0]["outline"][-1] == [45.199, 6.0]
    assert store.save(db, "Tour 2", "run", points, [_leg("path", track)], figures, saved["id"])["id"] == saved["id"]
    assert [(t["name"], t["activity"]) for t in store.listed(db)] == [("Tour 2", "run")]
    assert store.delete(db, saved["id"]) and not store.delete(db, saved["id"])
    assert store.save(db, "Tour", "hike", points, [_leg("path", track)], figures, saved["id"]) is None


def test_tracks_left_unsaved_are_not_listed(db):
    """Those that a former version kept by itself (history) stay in the database, but out of the list of saved tracks."""
    track = [[45.0, 6.0, 500.0], [45.01, 6.0, 500.0]]
    for name in ("Saved", "Left"):
        store.save(db, name, "run", [{"lat": 45, "lng": 6.0}], [_leg("path", track)], summary("run", [_leg("path", track)], 10))
    db.query(MapTrack).filter(MapTrack.name == "Left").update({"history": 1})
    assert [t["name"] for t in store.listed(db)] == ["Saved"]


def test_saved_tracks_are_in_the_backup():
    """The tracks exist nowhere else: they are part of the backup file."""
    assert "map_tracks" in backup.TABLES


# --- by bike ------------------------------------------------------------------------------------------------

def test_road_bike_track_stays_on_the_roads(monkeypatch):
    """A point 170 m from the road moves onto it, without a straight section; when the next leg starts on another road, it
    is asked again from where the one before arrived."""
    asked = []

    def leg_between(activity, start, end):
        asked.append(start)
        off = 0.0005 if start == (45.01, 6.0) else 0  # first answer of the second leg: another road, 40 m away
        return {"track": [[start[0], max(start[1], 6.002) + off, 500.0], [end[0], 6.002, 500.0]], "ways": None}

    monkeypatch.setattr(routing, "leg_between", leg_between)
    points, out = legs.complete("road", [A, B, C], [_leg(), _leg()])
    assert [len(leg["track"]) for leg in out] == [2, 2] and all(p[1] == 6.002 for p in points)
    assert asked[-1] == (45.01, 6.002) and out[0]["track"][-1][:2] == out[1]["track"][0][:2]


def test_speed_of_the_rides(db):
    """Median of the outdoor rides of the year, 100 m of D+ counted as 2 km; the road rides slowed down for a bike with
    fewer than 3 rides; a usual speed without any ride."""
    today = date(2026, 6, 1)
    assert ride_speed.ride_speed_kmh(db, "road", today) == ride_speed.DEFAULT_KMH
    for k, (kind, km, gain) in enumerate([("Ride", 50, 500), ("Ride", 40, 0), ("Ride", 56, 400), ("MountainBikeRide", 20, 0)]):
        db.add(Activity(id=k + 1, type="Ride", sport_type=kind, distance_m=km * 1000, total_elevation_gain=gain, moving_time_s=7200,
                        start_date_local=datetime(2026, 5, 1 + k)))
    db.add(Activity(id=9, type="VirtualRide", sport_type="VirtualRide", distance_m=90000, moving_time_s=7200, start_date_local=datetime(2026, 5, 9)))
    db.commit()
    assert ride_speed.ride_speed_kmh(db, "road", today) == 30.0  # 60, 40 and 64 flat km in 2 h
    assert ride_speed.ride_speed_kmh(db, "mtb", today) == pytest.approx(18.0)


# --- services busy, far points ------------------------------------------------------------------------------

class _Reply:
    def __init__(self, status_code, text="", body=None):
        self.status_code, self.text, self._body = status_code, text, body

    def json(self):
        return self._body


def _brouter_way(params):
    ends = [[float(v) for v in p.split(",")] for p in dict(parse_qsl(params))["lonlats"].split("|")]
    return _Reply(200, body={"features": [{"geometry": {"coordinates": [[*e, 100.0] for e in ends]}, "properties": {"messages": [
        ["Distance", "WayTags"], ["1000", "highway=path sac_scale=hiking"]]}}]})


@pytest.fixture
def fresh(monkeypatch):
    routing._cache.clear()
    monkeypatch.setattr(routing, "RETRY_S", 0.001)
    yield
    routing._cache.clear()


def test_busy_service_gives_a_rough_way_asked_again_later(fresh, monkeypatch):
    """BRouter stops the search twice: Valhalla's way, marked rough and not kept; once BRouter answers, its way is."""
    asked, busy = [], [True]

    def get(url, params, timeout):
        asked.append(1)
        return _Reply(400, "operation killed by thread-priority-watchdog after 1 seconds") if busy[0] else _brouter_way(params)

    monkeypatch.setattr(routing._session, "get", get)
    monkeypatch.setattr(routing, "_valhalla", lambda *_: {"track": [[45.0, 6.0, None], [45.01, 6.0, None]], "ways": None})
    ends = (45.0, 6.0), (45.01, 6.0)
    assert routing.leg_between("hike", *ends)["rough"] and len(asked) == 2
    busy[0] = False
    right = routing.leg_between("hike", *ends)
    assert not right["rough"] and right["ways"]["path"] == 1000 and len(asked) == 3
    assert routing.leg_between("hike", *ends) == right and len(asked) == 3  # kept


def test_far_points_are_joined_in_pieces(fresh, monkeypatch):
    """220 km: pieces of about 30 km that follow each other from one end to the other, their metres added up; beyond the
    limit, a reason instead of a request."""
    road = [[45.0 + i / 100, 6.0, None] for i in range(201)]
    monkeypatch.setattr(routing, "_valhalla_legs", lambda *_: [{"track": road, "shape": ""}])
    monkeypatch.setattr(routing._session, "get", lambda url, params, timeout: _brouter_way(params))
    leg = routing.leg_between("mtb", (45.0, 6.0), (47.0, 6.0))
    ends = [p[0] for p in leg["track"]]
    assert ends == sorted(ends) and (ends[0], ends[-1]) == (45.0, 47.0)
    lengths = [_haversine_m((a, 6.0), (b, 6.0)) for a, b in zip(ends[::2], ends[1::2])]
    assert ends[1:-1:2] == ends[2::2] and all(15_000 <= m <= 46_000 for m in lengths)
    assert leg["ways"]["path"] == 1000 * len(lengths) and not leg["rough"]
    monkeypatch.setattr(routing, "_valhalla_legs", lambda *_: [{"track": road[:38], "shape": ""}])  # 41 km: two pieces
    assert len(routing.leg_between("mtb", (45.0, 6.0), (45.37, 6.0))["track"]) == 4
    with pytest.raises(routing.RouteError, match="400 km"):
        routing.leg_between("mtb", (45.0, 6.0), (49.0, 6.0))
