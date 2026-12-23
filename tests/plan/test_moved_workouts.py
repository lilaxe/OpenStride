"""Workouts moved to another day of a saved plan: never duplicated nor lost (app.plan.overrides)."""

import copy
from collections import Counter
from datetime import date, timedelta

import pytest

from app.plan import overrides as ov
from app.plan.generator import build_plan

TODAY = date(2026, 11, 30)
RACE = {"event_date": (TODAY + timedelta(weeks=18, days=5)).isoformat(), "name": "x", "distance_km": 42.195}


@pytest.fixture(scope="module")
def plan():
    return build_plan(today=TODAY, race=RACE, goal="marathon", level="advanced", runs_per_week=5, start_km=50,
                      vdot=50, target_vdot=None, prior_km=50, capacity_km=60, longest_recent_run_km=20,
                      max_week_km=None, quality_delta=0, test_races=False, adjust=0)


@pytest.fixture(scope="module")
def ctx(plan):
    return ov.context({"plan": plan, "race": RACE})


@pytest.fixture(scope="module")
def days(plan):
    """Second week: day of its long run, of an easy run, of a quality workout, and a free day."""
    week = plan["weeks"][1]
    by_kind = {}
    for d in week["days"]:
        by_kind.setdefault(ov.main_kind(d), d["date"])
    return by_kind


def _week(plan, data, ctx, day):
    shown = copy.deepcopy(plan)
    ov.apply(shown, data, ctx, TODAY)
    return next(w for w in shown["weeks"] if any(d["date"] == day for d in w["days"]))


def _runs(week):
    return Counter(s["kind"] for d in week["days"] for s in d["sessions"] if s["kind"] in "EQLT")


def _on(week, day):
    return next(d for d in week["days"] if d["date"] == day)


def _settings(plan, day, kind):
    """Settings of a workout as the page saves them: format of a long run, chosen quality workout, distance."""
    if kind == "E":
        return {"kind": "E", "km": 9.0}
    main = ov.main_session(_on(next(w for w in plan["weeks"] if any(d["date"] == day for d in w["days"])), day))
    return dict(main["alternatives"][-1]["swap"])


@pytest.mark.parametrize("kind", ["L", "Q", "E"])
def test_workout_with_settings_moved_to_a_free_day_leaves_its_day(plan, ctx, days, kind):
    """Long run format, chosen quality workout, easy distance: moved, the week keeps the same workouts."""
    src, free = days[kind], days["rest"]
    data = ov.merged(None, {src: _settings(plan, src, kind)}, plan, ctx)
    before = _week(plan, data, ctx, src)
    origin = _on(before, src)["edit"]["origin"]
    assert origin == src
    moved = ov.merged(data, {free: {**data["days"][src], "from": origin}, src: None}, plan, ctx)
    after = _week(plan, moved, ctx, src)
    assert _runs(after) == _runs(before)
    assert ov.main_kind(_on(after, src)) == "rest"
    assert ov.main_session(_on(after, free))["name"] == ov.main_session(_on(before, src))["name"]
    # and back: the changes are those of before the move
    back = ov.merged(moved, {src: {**moved["days"][free]}, free: None}, plan, ctx)
    assert back["days"] == data["days"]


def test_long_run_with_a_format_swapped_with_an_easy_run(plan, ctx, days):
    """Swap: each workout takes the day of the other, the long run keeps its format."""
    long, easy = days["L"], days["E"]
    data = ov.merged(None, {long: _settings(plan, long, "L")}, plan, ctx)
    before = _week(plan, data, ctx, long)
    swapped = ov.merged(data, {easy: {**data["days"][long], "from": long}, long: {"kind": "E", "from": easy}}, plan, ctx)
    after = _week(plan, swapped, ctx, long)
    assert _runs(after) == _runs(before)
    assert ov.main_kind(_on(after, long)) == "E"
    assert ov.main_session(_on(after, easy))["name"] == ov.main_session(_on(before, long))["name"]


def test_long_run_with_a_format_added_to_a_day_frees_its_own(plan, ctx, days):
    """Added to an occupied day: an extra workout there, nothing left on the original day."""
    long, easy = days["L"], days["E"]
    data = ov.merged(None, {long: _settings(plan, long, "L")}, plan, ctx)
    added = ov.merged(data, {long: None}, plan, ctx, extra={easy: [{**data["days"][long], "from": long}]})
    after = _week(plan, added, ctx, long)
    assert _runs(after) == _runs(_week(plan, data, ctx, long))
    assert ov.main_kind(_on(after, long)) == "rest"
    assert [s.get("extra") for s in _on(after, easy)["sessions"] if s["kind"] in "EL"] == [None, 0]


def test_extra_run_left_alone_becomes_the_workout_of_the_day(plan, ctx, days):
    """The main workout leaves the day: the run added there is no longer an extra one."""
    long, easy, free = days["L"], days["E"], days["rest"]
    data = ov.merged(None, {}, plan, ctx, extra={easy: [{"kind": "L", "from": long}]})
    assert data["extra"]
    moved = ov.merged(data, {free: {"kind": "E", "from": easy}}, plan, ctx)
    assert moved["extra"] == {} and moved["days"][easy] == {"kind": "L", "from": long}
    after = _week(plan, moved, ctx, long)
    assert _runs(after) == _runs(_week(plan, None, ctx, long))
    assert ov.main_session(_on(after, easy)).get("extra") is None


def test_settings_given_to_a_moved_workout_keep_it_moved(plan, ctx, days):
    """Alternative chosen on the new day: the original day stays free and the planned workout is offered back."""
    src, free = days["Q"], days["rest"]
    moved = ov.merged(None, {free: {"kind": "Q", "from": src}}, plan, ctx)
    chosen = ov.merged(moved, {free: _settings(plan, src, "Q")}, plan, ctx)
    assert chosen["days"][free]["from"] == src
    after = _week(plan, chosen, ctx, src)
    assert _runs(after) == _runs(_week(plan, None, ctx, src))
    assert ov.main_session(_on(after, free))["alternatives"][0]["original"]
