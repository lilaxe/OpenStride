"""Week frames (2.0.0, V2-2.1): each frame carries its Monday, governing goal and race, the race window of its
week and empty vertical targets for road; the build reads them (golden plans unchanged)."""

from datetime import date

from app.plan.periodization import maintenance_frames, race_frames
from app.season.frames import governing_race_date, race_week_stub

MONDAY = date(2026, 1, 5)
RACE = date(2026, 4, 26)  # a Sunday, 16 weeks later


def test_race_frames_are_dated_and_governed():
    """16 weeks to a Sunday race: Mondays follow each other, every week is governed by the race, only the last
    week holds it, vertical targets stay empty for a road goal."""
    frames = race_frames("marathon", 16, first_monday=MONDAY, race_date=RACE.isoformat())
    assert [f.monday for f in frames[:2]] == [MONDAY, date(2026, 1, 12)]
    assert all(f.goal == "marathon" and f.race_date == RACE for f in frames)
    assert [f.index for f in frames if f.races] == [15] and frames[-1].races == (RACE,)
    assert all(f.d_plus_m is None and f.d_minus_m is None for f in frames)
    assert governing_race_date(frames) == RACE


def test_undated_frames_stay_as_in_1x():
    """Without a first Monday (saved trajectories, tests), frames carry no date: same skeleton as before."""
    dated = race_frames("half", 10, first_monday=MONDAY, race_date=RACE)
    plain = race_frames("half", 10)
    assert [(f.phase, f.weeks_to_race, f.recovery, f.taper_step) for f in plain] == \
           [(f.phase, f.weeks_to_race, f.recovery, f.taper_step) for f in dated]
    assert all(f.monday is None and f.goal is None for f in plain)


def test_maintenance_frames_have_no_governing_race():
    """Maintenance weeks are dated but governed by no race."""
    frames = maintenance_frames(MONDAY, 4)
    assert frames[3].monday == date(2026, 1, 26) and governing_race_date(frames) is None


def test_race_week_stub_keeps_the_governing_race():
    """The race week placed after its stand-in week keeps the phase, taper step and race of the last frame."""
    last = race_frames("10k", 8, first_monday=MONDAY, race_date=date(2026, 3, 2))[-1]
    stub = race_week_stub(last, 8, date(2026, 3, 2))
    assert (stub.race_week, stub.weeks_to_race, stub.phase, stub.race_date) == (True, 0, last.phase, date(2026, 3, 2))
    assert stub.races == (date(2026, 3, 2),)
