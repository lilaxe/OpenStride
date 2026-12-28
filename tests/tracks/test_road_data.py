"""Paths and roads kept on this computer (app.tracks.road_data), and when the router uses them (app.tracks.local_router, routing)."""

import hashlib
import io
import threading
import time
import zipfile

import pytest
import requests

from app.tracks import local_router, road_data, routing

PAGE = "\n".join(f'<a href="{n}.rd5">{n}.rd5</a>   27-Dec-2026 01:03   {size}' for n, size in (("E0_N45", 6), ("E5_N45", 7), ("W5_N45", 5)))
PARIS, LYON, STRASBOURG = (48.8566, 2.3522), (45.7640, 4.8357), (48.5734, 7.7521)


def _zip(**files) -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as pack:
        for name, text in files.items():
            pack.writestr(name.replace("__", "/").replace("_dash_", "-"), text)
    return out.getvalue()


class _Answer:
    def __init__(self, body: bytes, status=200, length=None):
        self.body, self.status_code, self.text = body, status, body.decode("latin-1")
        self.headers = {"content-length": str(len(body) if length is None else length)}

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False

    def iter_content(self, _size):
        yield self.body[:3]
        yield self.body[3:]


@pytest.fixture
def service(tmp_path, monkeypatch):
    """Service on a throwaway folder: {end of the address: answer}; a pack of BRouter and one of Java with their fingerprints."""
    brouter = _zip(**{"b__brouter-1-all.jar": "program", "b__profiles2__mtb.brf": "p", "b__profiles2__lookups.dat": "l", "b__app.apk": "no"})
    java = _zip(**{"jre__bin__java.exe": "java", "jre__bin__java": "java"})
    answers = {"segments4/": _Answer(PAGE.encode()), "E0_N45.rd5": _Answer(b"paris!"), "E5_N45.rd5": _Answer(b"geneva!"), "brouter.zip": _Answer(brouter), "java.zip": _Answer(java)}
    monkeypatch.setattr(road_data, "ROOT", tmp_path / "routing")
    monkeypatch.setattr(road_data, "BROUTER", ("https://x/brouter.zip", len(brouter), hashlib.sha256(brouter).hexdigest()))
    monkeypatch.setattr(road_data, "_java_source", lambda: ("https://x/java.zip", len(java), hashlib.sha256(java).hexdigest()))
    monkeypatch.setattr(road_data._session, "get", lambda url, **_: answers[next(end for end in answers if url.endswith(end))])
    monkeypatch.setattr(road_data, "_errors", {})
    yield answers
    _wait()


def _wait():
    end = time.monotonic() + 10
    while (road_data.state()["waiting"] or road_data._working) and time.monotonic() < end:  # the thread tidies up after its last square
        time.sleep(0.01)


def test_first_square_comes_with_the_router_and_the_last_one_takes_it_away(service):
    """Only the program, the profiles and Java are kept of the packs; the second square downloads nothing else."""
    first = road_data.router_bytes()
    road_data.download("E0_N45")
    _wait()
    assert first > 0 == road_data.router_bytes() and road_data.state()["errors"] == {}
    names = {p.relative_to(road_data.ROOT).as_posix() for p in road_data.ROOT.rglob("*") if p.is_file()}
    assert names == {"squares.json", "squares/E0_N45.rd5", "router/router.jar", "router/profiles/mtb.brf", "router/profiles/lookups.dat",
                     "router/java/jre/bin/java.exe", "router/java/jre/bin/java"}
    road_data.download("E5_N45")
    _wait()
    assert {k: v["bytes"] for k, v in road_data.kept().items()} == {"E0_N45": 6, "E5_N45": 7}
    road_data.delete("E0_N45")
    assert road_data.java() is not None
    road_data.delete("E5_N45")
    assert road_data.kept() == {} and road_data.java() is None


@pytest.mark.parametrize("name, answer, reason", [
    ("brouter.zip", _Answer(b"another program"), "incomplete"),  # not the fingerprint: never unpacked
    ("E0_N45.rd5", _Answer(b"par", length=6), "incomplete"),
    ("E0_N45.rd5", _Answer(b"", status=503), "refused"),
])
def test_download_that_fails_leaves_nothing_and_says_why(service, name, answer, reason):
    """Another file than expected, a cut one, a service that refuses."""
    service[name] = answer
    road_data.download("E0_N45")
    _wait()
    assert reason in road_data.state()["errors"]["E0_N45"] and road_data.kept() == {}
    assert not list(road_data.ROOT.rglob("*.part")) and not (road_data.ROOT / "packs").exists()


def test_refused_before_any_download(service, monkeypatch):
    """At sea, a name that is not one, or a disk almost full."""
    for name in ("W40_N45", "../x", "E0_N45/../.."):
        with pytest.raises(road_data.DownloadError, match="no paths"):
            road_data.download(name)
    monkeypatch.setattr(road_data.shutil, "disk_usage", lambda _: type("Disk", (), {"free": 1000}))
    with pytest.raises(road_data.DownloadError, match="space"):
        road_data.download("E0_N45")


def test_list_of_the_squares_is_kept_for_later(service, monkeypatch):
    """Read once, known without connection."""
    assert road_data.catalogue() == {"E0_N45": 6, "E5_N45": 7, "W5_N45": 5}

    def cut(*_, **__):
        raise requests.ConnectionError
    monkeypatch.setattr(road_data._session, "get", cut)
    assert road_data.catalogue() == road_data.known() == {"E0_N45": 6, "E5_N45": 7, "W5_N45": 5}


@pytest.fixture
def paris_kept(monkeypatch):
    """The square of Paris is on this computer; its neighbours exist, those at sea do not."""
    monkeypatch.setattr(road_data, "kept", lambda: {"E0_N45": {}})
    monkeypatch.setattr(road_data, "known", lambda: {"E0_N45": 1, "E5_N45": 1})
    monkeypatch.setattr(road_data, "java", lambda: "java")
    routing._cache.clear()
    yield
    routing._cache.clear()


def test_squares_needed_between_two_points(paris_kept):
    """Everything around must be there, except the sea; without connection, the two ends are enough."""
    assert local_router.covers(PARIS, (48.80, 2.13)) and not local_router.covers(PARIS, STRASBOURG)
    near = (48.9, 4.97), (48.9, 4.90)
    assert not local_router.covers(*near) and local_router.covers(*near, around=False)
    assert local_router.covers((48.9, 0.02), (48.9, 0.1))  # W5_N45 is not listed here: the sea


def _way(tags: str):
    """Answer of the router: 700 m with these tags."""
    return type("Reply", (), {"status_code": 200, "text": "", "json": lambda _: {"features": [{
        "geometry": {"coordinates": [[2.35, 48.85, 40], [2.36, 48.86, 41]]}, "properties": {"messages": [["Distance", "WayTags"], ["700", tags]]}}]}})()


@pytest.fixture
def cut(monkeypatch):
    """No connection; the queries of the router on this computer are listed."""
    def none(*_, **__):
        raise requests.ConnectionError
    monkeypatch.setattr(routing._session, "get", none)
    monkeypatch.setattr(routing._session, "post", none)
    asked = []
    return asked


def test_way_computed_here_without_asking_online(paris_kept, cut, monkeypatch):
    """On foot in a saved zone: same query as online, its settings readable by the local router; outside it, no service answers."""
    monkeypatch.setattr(local_router, "ask", lambda query: cut.append(query) or _way("highway=path"))
    leg = routing.leg_between("hike", PARIS, (48.80, 2.13))
    assert leg["ways"]["path"] == 700 and len(cut) == 1 and "&profile:SAC_scale_limit=3" in cut[0]
    with pytest.raises(routing.Unreachable, match="not reachable"):
        routing.leg_between("hike", PARIS, STRASBOURG)


def test_road_bike_here_only_without_connection_and_on_car_roads(paris_kept, cut, monkeypatch):
    """Drawn over the roads of cars and asked again later; a cycle path, a motorway or a road closed to bikes is refused."""
    tags = ["highway=secondary surface=asphalt"]
    monkeypatch.setattr(local_router, "ask", lambda query: cut.append(query) or _way(tags[0]))
    leg = routing.leg_between("road", PARIS, (48.80, 2.13))
    assert leg["rough"] and leg["ways"]["road"] == 700 and "profile=car-vario" in cut[0]
    for tags[0] in ("highway=cycleway", "highway=motorway", "highway=primary bicycle=no", "highway=track", "highway=tertiary surface=gravel"):
        with pytest.raises(routing.RouteError):
            routing.leg_between("road", PARIS, (48.81, 2.14))


def test_road_bike_ends_never_cross(paris_kept, cut, monkeypatch):
    """300 m between two points, no way by car: the ends moved along the way never pass each other, and 600 m is the most left out."""
    asked = []

    def short_way(start, end, step):
        places = [[start[1], start[0] + i * step, 40] for i in range(30)]
        return type("Reply", (), {"status_code": 200, "text": "", "json": lambda _: {"features": [{
            "geometry": {"coordinates": places}, "properties": {"messages": [["Distance", "WayTags"], ["300", "highway=footway"]]}}]}})()

    for step, tries in ((0.0001, 0), (0.0009, 3)):  # 320 m, then 2.9 km in steps of 100 m
        asked.clear()
        monkeypatch.setattr(routing, "_read_leg", lambda answer, ways_of, read=routing._read_leg: answer if isinstance(answer, dict) else read(answer, ways_of))
        monkeypatch.setattr(local_router, "ask", lambda query, step=step: asked.append(query) or (
            short_way(PARIS, None, step) if "fastbike" in query else type("No", (), {"status_code": 400, "text": ""})()))
        with pytest.raises(routing.RouteError):
            routing.leg_between("road", PARIS, (48.8566 + 29 * step, 2.3522))
        moved = [q for q in asked if "car-vario" in q][1:]
        assert len(moved) == tries
        for q in moved:
            (_, south), (_, north) = (map(float, p.split(",")) for p in q.split("lonlats=")[1].split("&")[0].split("|"))
            assert south < north and south - PARIS[0] <= routing.ROAD_END_M / 111_000


def test_way_over_incomplete_zones_is_asked_again_later(paris_kept, cut, monkeypatch):
    """Without connection, near a zone that is not saved: drawn, but not kept as final."""
    monkeypatch.setattr(local_router, "ask", lambda query: _way("highway=path"))
    assert not routing.leg_between("hike", PARIS, (48.80, 2.13)).get("rough")
    assert routing.leg_between("hike", (48.9, 4.97), (48.9, 4.90))["rough"]


@pytest.mark.parametrize("tags", ["highway=construction", "highway=secondary bicycle=dismount", "highway=secondary bicycle=use_sidepath", "highway=service access=private"])
def test_section_closed_to_bikes_is_no_road(tags):
    """Kinds of road that are not listed, and restrictions other than a plain "no"."""
    head = ["Distance", "WayTags"]
    assert routing._car_road_ways([head, ["700", tags]]) is None
    assert routing._car_road_ways([head, ["700", "highway=secondary_link bicycle=yes"]])["road"] == 700


def test_square_asked_again_after_a_cancel_is_downloaded(service, monkeypatch):
    """Cancelled then asked again while the first try is still stopping: another download, not the end of the old one. Meanwhile, no
    second thread."""
    road_data.download("E5_N45")
    _wait()
    go, started = threading.Event(), threading.Event()
    slow = service["E0_N45.rd5"]

    def content(_size):
        started.set()
        go.wait(5)
        yield slow.body
    slow.iter_content = content
    road_data.download("E0_N45")
    assert started.wait(5)
    road_data.download("W5_N45")
    road_data.cancel("E0_N45")
    service["W5_N45.rd5"] = _Answer(b"brest")
    service["E0_N45.rd5"] = _Answer(b"paris!")
    road_data.download("E0_N45")
    go.set()
    _wait()
    assert set(road_data.kept()) == {"E0_N45", "E5_N45", "W5_N45"} and road_data.state()["errors"] == {}


def test_first_square_cancelled_leaves_no_router(service):
    """The router is installed, then the square is refused or cancelled: nothing stays that the window could not delete."""
    service["E0_N45.rd5"] = _Answer(b"", status=503)
    road_data.download("E0_N45")
    _wait()
    end = time.monotonic() + 5
    while road_data.router_dir().exists() and time.monotonic() < end:
        time.sleep(0.01)
    assert not road_data.router_dir().exists()


def test_error_never_blocks_the_queue(service, monkeypatch):
    """A length that is not a number, as some proxies send: this square fails, the next one comes."""
    service["E0_N45.rd5"].headers["content-length"] = "6, 6"
    road_data.download("E0_N45")
    road_data.download("E5_N45")
    _wait()
    assert set(road_data.kept()) == {"E5_N45"} and "try again" in road_data.state()["errors"]["E0_N45"]


@pytest.fixture
def running(monkeypatch):
    """Router said to run, without any process."""
    monkeypatch.setattr(local_router, "_started", lambda: "http://127.0.0.1:1/brouter")
    stops = []
    monkeypatch.setattr(local_router, "stop", lambda: stops.append(1))
    return stops


def test_files_are_replaced_once_the_ways_are_drawn(running, monkeypatch):
    """A square deleted while a way is computed: the router stops after its answer."""
    asked, go, order = threading.Event(), threading.Event(), []

    def get(*_, **__):
        asked.set()
        go.wait(5)
        order.append("way")
        return "answer"
    monkeypatch.setattr(local_router._session, "get", get)

    def replace():
        with local_router.stopped():
            order.append("files")
    way, files = (threading.Thread(target=f, daemon=True) for f in (lambda: local_router.ask("q"), replace))
    way.start()
    assert asked.wait(5)
    files.start()
    time.sleep(0.05)
    assert order == []
    go.set()
    way.join(5)
    files.join(5)
    assert order == ["way", "files"]


def test_dead_router_is_started_again_once(running, monkeypatch):
    """It crashed since the last way: the next one restarts it; dead again, no answer."""
    replies = [requests.ConnectionError(), "answer", requests.ConnectionError(), requests.ConnectionError()]

    def get(*_, **__):
        reply = replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply
    monkeypatch.setattr(local_router._session, "get", get)
    assert local_router.ask("q") == "answer" and len(running) == 1
    assert local_router.ask("q") is None
