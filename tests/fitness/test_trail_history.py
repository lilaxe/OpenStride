"""Trail history (2.0.0, V2-1.6): trail outings with km-effort, km-effort/h on elapsed time and ITRA category,
weekly D+ / D- / km-effort, longest effort, vertical speed on climbs. Figures: a synthetic copy of the table of
the case study (no personal data)."""

from datetime import date, datetime

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.db.base import Base
from app.db.models import Activity, ActivityStream
from app.fitness import trail_history as th
from app.goals.races import itra_category

TODAY = date(2026, 6, 15)
# (id, date, km, D+, elapsed h, min, race)
CASE = [
    (1, (2025, 4, 25), 37.8, 2232, 5, 5, False),
    (2, (2025, 6, 29), 39.0, 987, 4, 46, False),
    (3, (2025, 8, 16), 39.7, 2959, 6, 19, True),
    (4, (2026, 4, 17), 46.4, 2349, 6, 8, False),
    (5, (2026, 5, 30), 69.7, 4746, 12, 15, True),
]


@pytest.fixture
def db():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine)()
    yield session
    session.close()


def _run(id, day, km, gain, elapsed_s, sport="TrailRun", loss=None, source=None):
    return Activity(id=id, source="garmin", name=f"run {id}", type="Run", sport_type=sport,
                    start_date=datetime(*day, 8), start_date_local=datetime(*day, 9), distance_m=km * 1000,
                    moving_time_s=elapsed_s * 0.9, elapsed_time_s=elapsed_s, total_elevation_gain=gain,
                    elevation_loss_m=loss if loss is not None else gain, elevation_loss_source=source or "device")


def _case(db):
    db.add_all([_run(i, d, km, gain, h * 3600 + m * 60) for i, d, km, gain, h, m, _ in CASE])
    db.add(_run(6, (2026, 5, 2), 12.0, 400, 5400))  # short trail run: not a long outing
    db.add(_run(7, (2026, 5, 3), 30.0, 120, 3 * 3600 + 60, sport="Run"))  # long road run: not trail
    db.commit()
    return db.query(Activity).order_by(Activity.start_date_local).all(), {i for i, *_, race in CASE if race}


def test_itra_categories():
    """117 km-effort is L, 270 is XXL, 24 is XXS, 25 is XS."""
    assert [itra_category(v) for v in (117.2, 270, 24, 25, None)] == ["L", "XXL", "XXS", "XS", None]


def test_outings_match_the_case_study_table(db):
    """The five outings of the case study come out with their km-effort, km-effort/h (elapsed) and category;
    short trail runs and road runs are left out."""
    rows, races = _case(db)
    got = [(o["id"], o["km_effort"], o["km_effort_per_h"], o["category"], o["race"]) for o in th.trail_outings(rows, races)]
    assert got == [(1, 60.1, 11.8, "S", False), (2, 48.9, 10.3, "S", False), (3, 69.3, 11.0, "S", True),
                   (4, 69.9, 11.4, "S", False), (5, 117.2, 9.6, "L", True)]


def test_history_longest_effort_and_weekly_vertical(db):
    """Longest effort is the 12 h 15 race; the race week holds its D+ / D- and km-effort; empty weeks are kept."""
    rows, races = _case(db)
    h = th.build(db, rows, races, TODAY)
    assert h["longest_effort"]["id"] == 5 and h["longest_effort"]["elapsed_s"] == 12 * 3600 + 15 * 60
    weeks = {w["week"]: w for w in h["weekly"]}
    race_week = weeks["2026-05-25"]
    assert (race_week["gain_m"], race_week["loss_m"], race_week["km_effort"]) == (4746, 4746, 117.2)
    assert len(h["weekly"]) >= 52 and weeks["2026-06-08"]["gain_m"] == 0


def test_estimated_descent_and_indoor_vertical_count_in_the_week(db):
    """A week with an indoor session (D+ entered, no descent: treadmill incline) and a run whose D- is estimated:
    both D+ counted, only the run's D- (estimated, reported apart)."""
    db.add_all([_run(1, (2026, 6, 1), 10, 300, 4000, loss=300, source="estimated"),
                _run(2, (2026, 6, 2), 5, 0, 2400, sport="Run", loss=0, source="none")])
    db.commit()
    rows = db.query(Activity).all()
    week = th.weekly_vertical(rows, date(2026, 6, 1), date(2026, 6, 7), {2: 450})[0]
    assert week["gain_m"] == 750 and week["loss_m"] == 300 and week["loss_estimated_m"] == 300


def test_vertical_speed_on_steep_long_climbs():
    """A 15 % climb of 600 m in 50 min gives 720 m/h; a 5 % drag and a 4-minute steep ramp are ignored."""
    t, d, z = [], [], []
    step = 10  # s
    def add(seconds, metres_per_s, climb_per_s):
        for _ in range(seconds // step):
            t.append((t[-1] if t else 0) + step)
            d.append((d[-1] if d else 0) + metres_per_s * step)
            z.append((z[-1] if z else 500) + climb_per_s * step)
    add(600, 3.0, 0.0)         # flat
    add(3000, 0.8, 0.2)        # 600 m in 50 min at 25 %... grade = 0.2/0.8 = 25 %
    add(600, 3.0, -0.5)        # down 300 m
    add(1200, 3.0, 0.15)       # 5 % drag, 180 m in 20 min
    add(300, 3.0, -0.5)        # down
    add(240, 1.0, 0.25)        # steep but 4 min
    found = th.climbs(t, d, z)
    assert [c["vertical_m_per_h"] for c in found] == [720]
    assert found[0]["gain_m"] == 600 and found[0]["grade"] == 0.25


def test_vertical_speed_reads_stored_streams_only(db):
    """Vertical speed comes from the altitude streams already stored; outings without one are not measured."""
    rows, races = _case(db)
    t = list(range(0, 3601, 60))
    db.add(ActivityStream(activity_id=5, time_json=str(t), distance_json=str([i * 4 for i in range(len(t))]),
                          altitude_json=str([500 + i * 12 for i in range(len(t))]), heartrate_json="[]",
                          fetched_at=datetime(2026, 6, 1)))
    db.commit()
    v = th.vertical_speed(db, th.trail_outings(rows, races))
    assert v == {"median_m_per_h": 720, "best_m_per_h": 720, "climbs": 1, "outings_measured": 1}
