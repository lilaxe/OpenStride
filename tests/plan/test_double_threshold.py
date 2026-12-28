"""On-demand double threshold (app.plan.double_threshold): refusals, adapted days, removal."""

import json
from datetime import date, timedelta
from types import SimpleNamespace

import pytest

from app.plan import double_threshold as dt

pytest.importorskip("sqlalchemy")
from app.plan import saved_edits  # noqa: E402

MONDAY = date(2027, 3, 1)
RACE = (MONDAY + timedelta(weeks=8)).isoformat()


def _week(monday: date, kinds: str, phase: str = "build") -> dict:
    """kinds: one letter per day (E, Q, L, T, '-' rest)."""
    days = [{"date": (monday + timedelta(days=i)).isoformat(),
             "sessions": [] if k == "-" else [{"kind": k, "id": f"{k}{i}"}]} for i, k in enumerate(kinds)]
    return {"monday": monday.isoformat(), "phase": phase, "days": days}


def _plan(level: str = "advanced") -> dict:
    return {"level": level, "weeks": [_week(MONDAY, "EQEQE-L"), _week(MONDAY + timedelta(weeks=1), "QEQE-EL")]}


def _day(offset: int) -> str:
    return (MONDAY + timedelta(days=offset)).isoformat()


def test_refusals():
    """Refused when off, below advanced level, on a past day, after a hard day, near the race or twice a week."""
    plan = _plan()
    assert "Tuning" in dt.problem(plan, None, _day(6), MONDAY, RACE, enabled=False)
    assert "advanced" in dt.problem(_plan("intermediate"), None, _day(6), MONDAY, RACE, enabled=True)
    assert dt.problem(plan, None, _day(0), MONDAY + timedelta(days=1), RACE, enabled=True) == "past day"
    assert "day before" in dt.problem(plan, None, _day(2), MONDAY, RACE, enabled=True)  # Tuesday quality before
    assert "race" in dt.problem(plan, None, _day(6), MONDAY, _day(10), enabled=True)
    data = {"days": {_day(4): {"kind": "Q", "double": _day(4)}}}
    assert "per week" in dt.problem(plan, data, _day(6), MONDAY, RACE, enabled=True)
    assert dt.problem(plan, None, _day(6), MONDAY, RACE, enabled=True) is None


def test_sunday_double_adapts_next_day_and_keeps_tuesday():
    """Sunday (long run day) after a missed week: double placed, Monday's quality becomes an easy run."""
    plan = _plan()
    set_days, extra, notes = dt.changes(plan, None, _day(6), MONDAY + timedelta(days=6))
    assert set_days[_day(6)]["kind"] == "Q" and set_days[_day(6)]["workout_id"] in dt.MORNING_IDS
    assert extra[_day(6)][-1]["workout_id"] in dt.EVENING_IDS
    assert set_days[_day(7)] == {"kind": "E", "double": _day(6)}  # next Monday quality -> easy
    assert _day(9) not in set_days  # Wednesday quality kept (one easy day in between)
    assert any("long run" in n for n in notes)
    assert any("4 quality workouts" in n for n in notes)  # Tuesday and Thursday are over: said, not refused


def test_week_quality_budget():
    """Double on Wednesday of a 2-quality week: Friday's quality becomes an easy run (planned + 1 at most)."""
    plan = {"level": "advanced", "weeks": [_week(MONDAY, "QEEEQEL")]}
    set_days, _, _ = dt.changes(plan, None, _day(2), MONDAY)
    # planned 2 + double 2 = 4 > 3: Friday's quality becomes an easy run
    assert set_days[_day(4)]["kind"] == "E"


def test_removal_gives_days_back():
    """Removing the double gives back to the plan every day it adapted, other changes kept."""
    data = {"days": {_day(6): {"kind": "Q", "double": _day(6)}, _day(7): {"kind": "E", "double": _day(6)},
                     _day(9): {"kind": "L"}},
            "extra": {_day(6): [{"kind": "S"}, {"kind": "Q", "double": _day(6)}]}}
    set_days, extra = dt.removal(data, _day(6))
    assert set_days == {_day(6): None, _day(7): None}
    assert extra == {_day(6): [{"kind": "S"}]}
    assert dt.doubles(data) == [_day(6)]


def test_double_of_a_past_day_is_not_removed():
    """Page left open past midnight: the double of a day already over stays as it was planned."""
    data = {"days": {_day(6): {"kind": "Q", "double": _day(6)}}, "extra": {_day(6): [{"kind": "Q", "double": _day(6)}]}}
    db = SimpleNamespace(get=lambda model, key: SimpleNamespace(overrides_json=json.dumps(data)))
    problem, notes = saved_edits.set_double_threshold(db, 1, _day(6), False, today=MONDAY + timedelta(days=7))
    assert problem == "past day: not editable" and notes == []


def test_button_only_on_eligible_days(monkeypatch):
    """The 2×T button is offered only on upcoming days where the double is accepted."""
    monkeypatch.setattr(dt, "is_enabled", lambda db: True)
    st = dt.state(None, _plan(), None, MONDAY, RACE)
    assert _day(6) in st["eligible"]  # Sunday: Saturday is a rest day
    assert _day(2) not in st["eligible"]  # Wednesday: quality on Tuesday
    assert dt.state(None, _plan("intermediate"), None, MONDAY, RACE)["eligible"] == []
