"""Season model and governing goal (2.0.0, V2-2.3, proposal § 4.2): next A race governs, a B race takes its own race
week, a B race leads the block when the A race is more than one macrocycle away, C races never govern; a season of
one A race gives the 2.1 frames."""

from datetime import date, timedelta

from app.plan.periodization import race_frames, season_frames
from app.season.frames import block_race, governing_race, macrocycles
from app.season.model import Season, SeasonRace


def race(name, day, priority, kind="road", km=None, gain=None):
    return SeasonRace(id=None, name=name, date=day, priority=priority, kind=kind, distance_km=km, gain_m=gain)


def monday_of(day: date) -> date:
    return day - timedelta(days=day.weekday())


def names(season: Season, first: date, weeks: int, rule=governing_race) -> list[str | None]:
    out = []
    for i in range(weeks):
        r = rule(season, first + timedelta(weeks=i))
        out.append(r.name if r else None)
    return out


def test_goal_keys_of_races():
    """Road goal by distance, trail goal by ITRA category, none for other sports."""
    assert race("m", date(2027, 4, 25), "A", km=42.195).goal == "marathon"
    assert race("t", date(2027, 6, 5), "A", "trail", 70, 4700).goal == "trail-l"
    assert race("x", date(2027, 6, 5), "A", "other").goal is None


def test_one_a_race_gives_the_2_1_frames():
    """Season of one A race = race_frames of that race (same skeleton, dates and governing race)."""
    day, first = date(2027, 4, 25), date(2027, 1, 4)
    season = Season((race("Marathon", day, "A", km=42.195),))
    assert season_frames(season, first, 16) == race_frames("marathon", 16, True, first, day)


def test_10k_b_three_weeks_before_a_trail_a():
    """Example (a): the trail race governs throughout, except the 10 km race week (its mini-taper window); one
    block only."""
    trail = race("Trail M", date(2027, 6, 13), "A", "trail", 60, 3000)
    ten = race("10 km", date(2027, 5, 23), "B", km=10)
    season = Season((ten, trail))
    first = monday_of(date(2027, 3, 1))
    got = names(season, first, 15)
    assert got.count("10 km") == 1 and got[monday_of(ten.date).toordinal() // 7 - first.toordinal() // 7] == "10 km"
    assert set(got) == {"Trail M", "10 km"}
    assert [(b.race.name, b.n_weeks) for b in macrocycles(season, first, 15)] == [("Trail M", 15)]


def test_marathon_a_then_trail_b():
    """Example (b), marathon A: the marathon governs up to its race; then the trail B race, the last one, leads
    the block that follows it (transition after the marathon)."""
    marathon = race("Annecy", date(2027, 4, 25), "A", km=42.195)
    trail = race("Transju", date(2027, 6, 5), "B", "trail", 45, 1500)
    season = Season((marathon, trail))
    first = monday_of(date(2027, 1, 4))
    blocks = macrocycles(season, first, 22)  # up to the Transju week
    assert [(b.race.name, b.after.name if b.after else None) for b in blocks] == [("Annecy", None), ("Transju", "Annecy")]
    assert blocks[0].n_weeks + blocks[1].n_weeks == 22


def test_trail_a_far_away_lets_the_marathon_b_lead_first():
    """Example (b), trail A: more than one macrocycle (20 weeks) before the trail race, the marathon B leads the
    block; within it, the trail race governs, the marathon keeping only its race week."""
    marathon = race("Annecy", date(2027, 4, 25), "B", km=42.195)
    trail = race("Transju", date(2027, 6, 5), "A", "trail", 45, 1500)
    season = Season((marathon, trail))
    early, late = monday_of(date(2026, 12, 7)), monday_of(date(2027, 3, 1))
    assert block_race(season, early).name == "Annecy"
    assert governing_race(season, late).name == "Transju"
    assert governing_race(season, monday_of(marathon.date)).name == "Annecy"


def test_c_races_never_govern_and_season_ends_at_the_last_a():
    """A C race between two A races governs no week; races after the last A race are left out of the season."""
    events = [
        {"id": 1, "name": "Half", "event_date": "2027-03-14", "priority": "B", "kind": "road", "distance_km": 21.1},
        {"id": 2, "name": "Marathon", "event_date": "2027-04-25", "priority": "A", "kind": "road", "distance_km": 42.2},
        {"id": 3, "name": "10 km", "event_date": "2027-05-16", "priority": "C", "kind": "road", "distance_km": 10},
        {"id": 4, "name": "Trail L", "event_date": "2027-09-12", "priority": "A", "kind": "trail",
         "distance_km": 70, "elevation_gain_m": 4700},
        {"id": 5, "name": "Late 10 km", "event_date": "2027-10-10", "priority": "B", "kind": "road", "distance_km": 10},
        {"id": 6, "name": "Triathlon", "event_date": "2027-07-01", "priority": "B", "kind": "other"},
    ]
    season = Season.from_events(events, date(2027, 1, 1))
    assert [r.name for r in season.races] == ["Half", "Marathon", "10 km", "Trail L"]
    got = names(season, monday_of(date(2027, 1, 4)), 36)  # up to the Trail L week
    assert "10 km" not in got and got[0] == "Marathon" and got[-1] == "Trail L" and "Half" in got
