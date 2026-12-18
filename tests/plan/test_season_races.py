"""B and C races inside a preparation (2.0.0, V2-2.5, proposal § 4.2): a B race gets a mini-taper (week at about
-30 % of the load level, nothing hard in the 48 h before, no long run nor main quality that week) and easy days
after; a C race replaces the workout of its day with nothing before; a test race whose window holds a B race is
dropped; races in the taper are left out; without B / C races the plan is unchanged."""

from datetime import date, timedelta

import pytest

from app.plan.generator import build_plan
from app.plan.season_races import MINI_TAPER_FACTOR

TODAY = date(2026, 11, 30)  # Monday
HARD = ("Q", "L")


def plan(goal="half", weeks=14, races=(), **kw):
    km = {"half": 21.0975, "marathon": 42.195, "10k": 10.0}[goal]
    race = {"event_date": (TODAY + timedelta(weeks=weeks, days=6)).isoformat(), "name": "A race", "distance_km": km}
    args = dict(today=TODAY, race=race, goal=goal, level="intermediate", runs_per_week=5, start_km=40, vdot=48,
                season_races=list(races))
    args.update(kw)
    return build_plan(**args)


def event(rid, day, priority, km=10.0, name=None):
    return {"id": rid, "name": name or f"{priority} race", "event_date": day.isoformat(), "priority": priority,
            "kind": "road", "distance_km": km}


def sessions_by_date(p):
    out = {}
    for w in p["weeks"]:
        for d in w["days"]:
            out[date.fromisoformat(d["date"])] = d["sessions"]
    return out


def test_no_side_race_leaves_the_plan_unchanged():
    """No B / C race (or only an A race, a race after the A race, an "other" sport): same plan as 1.x."""
    base = plan()
    late = event(9, TODAY + timedelta(weeks=20), "B")
    other = {**event(8, TODAY + timedelta(weeks=5, days=6), "B"), "kind": "other"}
    assert plan(races=[late, other]) == base


def test_10k_b_before_a_half_a():
    """Example "10 km B before a half A": the race on its date, a lighter week, no quality nor long run in the
    race week, nothing hard in the 48 h before and the 7 days after (easy-only week of a 10 km)."""
    day = TODAY + timedelta(weeks=7, days=6)  # Sunday, 7 weeks before the half
    base, p = plan(), plan(races=[event(1, day, "B", name="City 10 km")])
    by_date = sessions_by_date(p)
    race = [s for s in by_date[day] if s.get("season_race") == "B"]
    assert len(race) == 1 and race[0]["name"] == "City 10 km" and race[0]["kind"] == "T"
    g = next(i for i, w in enumerate(p["weeks"]) if w.get("season_races"))
    week = p["weeks"][g]
    assert week["season_races"] == ["City 10 km (B)"]
    assert week["target_km"] < base["weeks"][g]["target_km"]
    assert week["target_km"] <= round(base["weeks"][g]["target_km"] * MINI_TAPER_FACTOR) + 1  # a load week
    race_week = [s for d in week["days"] for s in d["sessions"]]
    assert not [s for s in race_week if s["kind"] in HARD]
    for k in list(range(1, 3)) + list(range(-7, 0)):
        assert not [s for s in by_date.get(day - timedelta(days=k), []) if s["kind"] in HARD and
                    (k > 0 or s["kind"] == "Q")], k


def test_c_race_replaces_one_workout():
    """A C race on a Saturday (rest day): it takes the place of the nearest easy run (no extra run day), no
    taper (load week, volume within 10 %; easy runs shortened or dropped when the race takes their volume), no
    quality the day before and the 3 days after, controlled effort."""
    day = TODAY + timedelta(weeks=6, days=5)
    base, p = plan(), plan(races=[event(2, day, "C")])
    g = (day - TODAY).days // 7
    week, ref = p["weeks"][g], base["weeks"][g]
    assert not week["recovery_week"] and abs(week["target_km"] - ref["target_km"]) <= 0.1 * ref["target_km"]
    runs = [d for d in week["days"] if any(s["kind"] in ("E", "Q", "L", "T") for s in d["sessions"])]
    assert len(runs) <= 5 and not any(s["kind"] == "E" for d in week["days"] if d["date"] == (day - timedelta(days=1)).isoformat()
                                      for s in d["sessions"])
    by_date = sessions_by_date(p)
    race = [s for s in by_date[day] if s.get("season_race") == "C"][0]
    assert "controlled effort" in race["steps"][1]["text"]
    for k in (1, -1, -2, -3):
        assert not [s for s in by_date.get(day - timedelta(days=k), []) if s["kind"] == "Q"], k


def test_b_race_replaces_the_test_race_of_its_window():
    """Marathon: a half B race 9 weeks before the marathon falls in the window of the half test race, which is
    dropped; the 10 km test race (other window) stays."""
    day = TODAY + timedelta(weeks=10, days=6)  # 9 weeks before the marathon (week 19 of 20)
    base = plan("marathon", weeks=19, start_km=50)
    p = plan("marathon", weeks=19, start_km=50, races=[event(3, day, "B", km=21.0975, name="Half B")])
    assert "Half marathon test race" in [w["test"] for w in base["weeks"]]
    tests = [w["test"] for w in p["weeks"] if w["test"]]
    assert "Half marathon test race" not in tests and "10 km test race" in tests


@pytest.mark.parametrize("weeks_before", [0, 1])
def test_races_in_the_taper_are_left_out(weeks_before):
    """A B race in the taper or race week of the A race is not placed (the season check reports it)."""
    day = TODAY + timedelta(weeks=14 - weeks_before, days=2)
    p = plan(races=[event(4, day, "B")])
    assert not any(w.get("season_races") for w in p["weeks"])


def _payload(p, races):
    """Stored payload of a plan (plan + race), as saved plans keep it."""
    race = {"event_date": (TODAY + timedelta(weeks=14, days=6)).isoformat(), "name": "Paris Half", "distance_km": 21.0975}
    return {"plan": p, "race": race}


def test_schedule_edits_on_any_race_day_are_refused_with_its_name():
    """Edits on the day of the A race or of a B / C race are refused, the reason naming the race; a hard workout
    in the 48 h before a B race (the day before a C race) is refused too; an easy run there is accepted."""
    from app.plan import overrides as ov
    b_day, c_day = TODAY + timedelta(weeks=7, days=6), TODAY + timedelta(weeks=4, days=5)
    p = plan(races=[event(1, b_day, "B", name="City 10 km"), event(2, c_day, "C", name="Club 5 km", km=5)],
             race={"event_date": (TODAY + timedelta(weeks=14, days=6)).isoformat(), "name": "Paris Half",
                   "distance_km": 21.0975})
    ctx = ov.context(_payload(p, None))
    dates = {d["date"] for w in p["weeks"] for d in w["days"]}

    def check(day, value):
        return ov.edit_problem(day.isoformat(), value, dates, ctx["race_date"], TODAY, races=ctx["races"])

    assert check(b_day, {"kind": "E"}) == "race day (City 10 km)"
    assert check(c_day, None) == "race day (Club 5 km)"
    assert check(date.fromisoformat(ctx["race_date"]), {"kind": "E"}) == "race day (Paris Half)"
    assert check(b_day - timedelta(days=2), {"kind": "Q"}) == "no quality at D-2 of City 10 km"
    assert check(c_day - timedelta(days=1), {"kind": "L"}).endswith("at D-1 of Club 5 km")
    assert check(b_day - timedelta(days=1), {"kind": "E"}) is None
    notes = ov.apply(p, {"days": {b_day.isoformat(): {"kind": "Q"}}}, ctx, TODAY)
    assert any("City 10 km" in n for n in notes)


def test_no_double_threshold_before_a_b_race():
    """Double threshold is refused in the 10 days before a B race (it governs its race week)."""
    from app.plan import double_threshold as dt
    b_day = TODAY + timedelta(weeks=7, days=6)
    p = plan(level="advanced", races=[event(1, b_day, "B", name="City 10 km")])
    day = (b_day - timedelta(days=4)).isoformat()
    assert dt.problem(p, None, day, TODAY, None, True) == f"not in the last {dt.MIN_DAYS_TO_RACE} days before City 10 km"
