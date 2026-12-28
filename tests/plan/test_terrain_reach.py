"""Weekly D+ the terrain allows (app.plan.terrain_reach): cases compared, split by where it is climbed."""

from app.plan import terrain, urban
from app.plan.terrain_reach import REFERENCE, _asked_race, case_profile
from app.terrain.profile import clean, default_profile


def test_each_case_keeps_the_limits_and_changes_only_the_means():
    """Outdoors only keeps the ticked hills and drops the stairs; a case with one more place has yours and that one on weekdays; the
    settings are left as they are."""
    profile = {**default_profile(), "days": {str(d): ["stairs"] if d < 5 else ["road_hills", "stairs"] for d in range(7)},
               "stairs_height_m": 36.0, "outing_m": {"nature": None, "road_hills": 1500, "stairs": None}}
    before = clean(profile)[0]
    assert case_profile(profile, "mine") == before
    assert case_profile(profile, "terrain")["days"] == {str(d): [] if d < 5 else ["road_hills"] for d in range(7)}
    for means in ("stairs", "stair_machine", "treadmill"):
        case = case_profile(profile, means)
        assert clean(case) == (case, []) and case["outing_m"] == before["outing_m"]
        assert all(set(m) == {*profile["days"][d], *([means] if int(d) < 5 else [])} for d, m in case["days"].items())
    assert set(case_profile(profile, "gym")["days"]["0"]) == {"stairs", "stair_machine", "treadmill"}
    assert clean(profile)[0] == before


def _week(*sessions, placed: int, phase: str = "specific", first: int = 1, **more) -> dict:
    """Week from Monday `first` January 2024, sessions given as (weekday, session)."""
    days = [{"date": f"2024-01-{first + d:02}", "sessions": [s for day, s in sessions if day == d]} for d in range(7)]
    return {"phase": phase, "planned_km": 40.0, "days": days, "vertical": {"gain_m": 2000, "placed_m": placed}, **more}


def test_split_adds_up_to_the_d_plus_placed_and_names_the_limit():
    """Two weeks: stairs reps, stairs in place of the strength, a long run on the hill at its limit, one on hilly routes and an easy hour there.
    Recovery weeks are left out; the parts of the average week add up to the D+ placed; its sessions are listed by weekday."""
    profile = {**default_profile(), "outing_m": {"nature": None, "road_hills": 1000, "stairs": None},
               "days": {str(d): ["stairs"] if d < 5 else ["road_hills"] if d == 5 else ["nature"] for d in range(7)}}
    reps, climb = {"kind": "Q", "means": "stairs", "gain_m": 400}, {"kind": "S", "climb": "stairs", "means": "stairs", "gain_m": 200}
    long, easy = {"kind": "L", "gain_m": 1000}, {"kind": "E", "total_s": 3600}  # easy: 300 m on routes, none elsewhere
    weeks = [_week((1, reps), (3, climb), (5, long), (6, easy), placed=1900), _week((1, reps), (2, easy), (5, easy), (6, long), placed=1400, first=8),
             _week((6, long), placed=1000, recovery_week=True)]
    split = urban.placed_parts(weeks, profile)
    assert {p["kind"]: (p["gain_m"], p["places"]) for p in split["parts"]} == {
        "long": (1000, {"nature": 500, "road_hills": 500}), "workout": (400, {"stairs": 400}), "easy": (150, {"nature": 150}),
        "strength": (100, {"stairs": 100})}
    assert sum(p["gain_m"] for p in split["parts"]) == 1650
    assert split["weeks"] == 2 and split["limited"] == 1
    week = urban.typical_week(weeks, profile)
    assert [[(s["kind"], s["gain_m"], s["source"]) for s in day] for day in week] == [
        [], [("Q", 400, "stairs")], [], [("S", 200, "stairs")], [], [("L", 1000, "road_hills")], [("E", 300, "nature")]]


def test_averages_are_read_on_the_specific_phase():
    """The specific phase asks for the most D+: its weeks alone make the average, the build ones only when none is left. Strength is
    counted over both."""
    build, specific = _week(placed=600, phase="build"), _week(placed=1400, first=8)
    g = urban.gauges([build, specific], default_profile())
    assert (g["phase"], g["placed_m_week"], g["strength"]["of"]) == ("specific", 1400, 2)
    assert urban.gauges([build], default_profile())["phase"] == "build"


def test_long_run_uses_the_place_that_allows_the_most():
    """A day with a hill and routes: no limit; hill and stairs: the hill's ten climbs; stairs alone: theirs; flat: nothing."""
    profile = {**default_profile(), "stairs_height_m": 15.0,
               "days": {"0": ["nature", "road_hills"], "1": ["road_hills", "stairs"], "2": ["stairs"], **{str(d): [] for d in range(3, 7)}}}
    assert [terrain.capped_long_gain(1200, profile, d) for d in range(4)] == [1200, 400, 150, 0]
    assert [terrain.long_place(profile, d) for d in range(4)] == ["nature", "road_hills", "stairs", None]


def test_easy_run_climbs_on_the_routes_even_beside_a_higher_hill():
    """Routes limited to 100 m and a 400 m hill the same day: the long run goes to the hill, the easy run stays on the routes."""
    profile = {**default_profile(), "outing_m": {"nature": 100, "road_hills": 400, "stairs": None}, "days": {str(d): ["nature", "road_hills"] for d in range(7)}}
    assert urban.source({"kind": "L"}, 2, profile) == "road_hills" and urban.source({"kind": "E"}, 2, profile) == "nature"
    assert urban.source({"kind": "L", "means": "nature", "trip": "Alps"}, 2, profile) == "trip"  # not a loop of the week


def test_workouts_stay_on_the_hills_and_stairs_when_a_machine_is_added():
    """Stairs on enough days: the workouts keep their days once a stair machine is ticked elsewhere. Too few: the machine days count."""
    stairs = {"days": {str(d): ["stairs"] if d in (0, 3) else [] for d in range(7)}}
    more = {"days": {d: [*m, "stair_machine"] if int(d) < 5 else m for d, m in stairs["days"].items()}}
    profiles = [{**default_profile(), **p} for p in (stairs, more)]
    assert [terrain._quality_days_with_means(p, [1, 3], 6) for p in profiles] == [[0, 3], [0, 3]]
    assert terrain._quality_days_with_means(profiles[1], [1, 3, 4], 6) == [1, 3, 4]


def test_race_asked_is_the_one_chosen_else_the_next_a_race():
    """Several trail races: the one picked; without a choice, or once it is gone, the nearest A race; none: the reference race."""
    races = [{"id": 1, "priority": "B", "event_date": "2024-04-01"}, {"id": 2, "priority": "A", "event_date": "2024-06-01"},
             {"id": 3, "priority": None, "event_date": "2024-09-01"}]
    assert [_asked_race(races, i)["id"] for i in (1, 3, None, 99)] == [1, 3, 2, 2]
    assert _asked_race([], 1) is REFERENCE


def test_outdoor_case_of_a_loop_every_day_is_still_a_terrain():
    """Default days (a hilly loop every day) plus stairs one day: without the stairs, the case is not read as a terrain left blank."""
    profile = {**default_profile(), "days": {**default_profile()["days"], "0": ["nature", "stairs"]}}
    case = case_profile(profile, "terrain")
    assert case["days"] == default_profile()["days"] and not terrain.is_default(case)


def test_almost_flat_treadmill_is_no_slope():
    """Incline of 0 %: no hill workout on that day; the same treadmill at 10 % gives one."""
    days = {"days": {str(d): ["treadmill"] for d in range(7)}}
    flat, steep = ({**default_profile(), **days, "treadmill": {"incline_max_pct": p}} for p in (0, 10))
    assert terrain.day_means(flat, "2024-01-02") == frozenset() and terrain.day_means(steep, "2024-01-02") == {"treadmill"}
