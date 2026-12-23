"""Course of a race read from a file (app.imports.course_file) and attached to it (app.goals.courses): formats, figures, storage and link to the race."""

from datetime import date, datetime

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.db.base import Base
from app.db.models import Activity, RaceCourse
from app.goals import courses, service
from app.imports import course_file
from app.imports.parse import ImportFileError

GPX = '<gpx xmlns="http://www.topografix.com/GPX/1/1">{}</gpx>'


def _points(n, tag="trkpt", climb=10):
    return "".join(f'<{tag} lat="{45 + i * 0.001}" lon="6.5"><ele>{1000 + min(i, n - 1 - i) * climb}</ele></{tag}>'
                   for i in range(n))


@pytest.fixture
def db():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine)()
    yield session
    session.close()


@pytest.mark.parametrize("body", [f"<trk><trkseg>{_points(11)}</trkseg></trk>", f"<rte>{_points(11, 'rtept')}</rte>"])
def test_gpx_track_or_route_without_time(body):
    """A GPX without any time is read, as a track or as a route: 1.11 km, 50 m up and 50 m down."""
    c = course_file.read_file("Race.GPX", GPX.format(body).encode())
    assert c["distance_km"] == pytest.approx(1.11, abs=0.01)
    assert (c["elevation_gain_m"], c["elevation_loss_m"]) == (50, 50)
    assert c["points"][0] == [45.0, 6.5, 0.0, 1000.0] and len(c["points"]) == 11


def test_kml_and_tcx_courses():
    """KML gives lng,lat,alt (no D+ when every altitude is 0); a TCX course is read from its track points."""
    kml = "<kml><LineString><coordinates>6.5,45,0 6.5,45.01,0</coordinates></LineString></kml>"
    c = course_file.read_file("a.kml", kml.encode())
    assert c["points"][0][:2] == [45.0, 6.5] and c["elevation_gain_m"] is None
    pos = "<Position><LatitudeDegrees>{}</LatitudeDegrees><LongitudeDegrees>6</LongitudeDegrees></Position>"
    tcx = "<T><Courses><Course><Track>" + "".join(
        f"<Trackpoint>{pos.format(45 + i / 100)}<AltitudeMeters>{i * 20}</AltitudeMeters></Trackpoint>" for i in range(3))
    c = course_file.read_file("a.tcx", (tcx + "</Track></Course></Courses></T>").encode())
    assert c["elevation_gain_m"] == 40 and len(c["points"]) == 3


def test_long_course_is_thinned_but_measured_in_full():
    """20,000 points: 2,000 kept at most, both ends included, D+ of the full track."""
    c = course_file.read_file("a.gpx", GPX.format(_points(20_000, climb=1)).encode())
    assert len(c["points"]) <= course_file.MAX_POINTS
    assert c["points"][-1][0] == pytest.approx(45 + 19_999 * 0.001)
    assert c["elevation_gain_m"] == pytest.approx(9_999, abs=3)


@pytest.mark.parametrize("name, data", [("a.pdf", b"x"), ("a.gpx", b"not xml"), ("a.gpx", b"<gpx/>"),
                                        ("a.fit", b"nope"), ("a.gpx", GPX.format('<trkpt lat="nan" lon="6"/>' * 2).encode())])
def test_unusable_file_is_refused_with_a_reason(name, data):
    """Other type, corrupt file, no track, position that is not a number: ImportFileError, for the message shown."""
    with pytest.raises(ImportFileError):
        course_file.read_file(name, data)


def test_course_follows_its_race(db):
    """Attached, flagged in the list, replaced, then deleted with the race; the race keeps its own figures."""
    race = service.add_event(db, "Trail x", date(2027, 6, 6), 45.0, None, priority="A", elevation_gain_m=2200)
    data = course_file.read_file("a.gpx", GPX.format(_points(11)).encode())
    assert courses.save(db, 999, "a.gpx", data) is None
    assert service.list_events(db)[0]["has_course"] is False
    assert courses.save(db, race["id"], "a.gpx", data)["source"] == "file"
    assert courses.save(db, race["id"], "b.gpx", data)["file_name"] == "b.gpx"
    event = service.list_events(db)[0]
    assert event["has_course"] and (event["distance_km"], event["elevation_gain_m"]) == (45.0, 2200)
    service.delete_event(db, race["id"])
    assert db.query(RaceCourse).count() == 0


def test_race_already_run_shows_the_track_of_the_run(db):
    """Without a file: the track of the linked run; without either, no course."""
    race = service.add_event(db, "City 10 km", date(2026, 5, 3), 10.0, None, priority="B")
    assert courses.get(db, race["id"]) == {"source": None}
    db.add(Activity(id=7, source="garmin", name="x", type="Run", start_date=datetime(2026, 5, 3), distance_m=10_050,
                    start_date_local=datetime(2026, 5, 3), summary_polyline="_p~iF~ps|U_ulLnnqC"))
    db.get(service.RaceEvent, race["id"]).activity_id = 7
    db.commit()
    c = courses.get(db, race["id"])
    assert (c["source"], c["distance_km"], c["polyline"]) == ("run", 10.05, "_p~iF~ps|U_ulLnnqC")
