"""Shock weekends proposed to the athlete (app.plan.terrain.suggest_shock_weekends)."""

from datetime import date, timedelta

from app.plan.terrain import suggest_shock_weekends
from app.terrain.profile import default_profile

TODAY = date(2026, 3, 2)
RACE = date(2026, 6, 28)


def weeks() -> list[dict]:
    mondays = [TODAY + timedelta(weeks=i) for i in range(17)]
    return [{"monday": m.isoformat(), "phase": "specific", "vertical": {"gain_m": 1830}} for m in mondays]


def test_free_weekends_are_proposed_by_category():
    """An L goal asking for two gets two free Saturdays, at least 3 weeks apart and more than 21 days before the race."""
    found = suggest_shock_weekends("trail-l", weeks(), default_profile(), RACE, TODAY, 2)
    days = [date.fromisoformat(s["start"]) for s in found]
    assert len(days) == 2 and all(d.weekday() == 5 and (RACE - d).days > 21 for d in days)
    assert (days[1] - days[0]).days >= 21
    assert found[0]["gain_m"] == 1800
    assert suggest_shock_weekends("trail-l", weeks(), default_profile(), RACE, TODAY, 0) == []


def test_planned_trips_count_and_are_kept_clear():
    """A shock trip already planned lowers the number proposed, and nothing is proposed around it."""
    profile = {**default_profile(), "trips": [{"start": "2026-05-16", "days": 2, "place": "Alps", "gain_m": 3000}]}
    found = suggest_shock_weekends("trail-l", weeks(), profile, RACE, TODAY, 2)
    assert len(found) == 1
    assert abs((date.fromisoformat(found[0]["start"]) - date(2026, 5, 16)).days) >= 21
