"""Strength in a plan: number of sessions a week and days chosen (app.plan.placement.add_strength)."""

from datetime import date

import pytest

from app.plan.generator import build_plan
from app.plan.placement import strength_count, strength_layout
from app.plan.saved_options import with_options, options_state

TODAY = date(2027, 1, 4)
RACE = {"event_date": "2027-03-28", "name": "Race", "distance_km": 21.1}


def _plan(**kw):
    return build_plan(**{**dict(today=TODAY, race=RACE, goal="half", level="advanced", runs_per_week=4, start_km=40,
                                vdot=48), **kw})


def _strength_days(week):
    return [i for i, d in enumerate(week["days"]) for s in d["sessions"] if s["kind"] == "S"]


@pytest.mark.parametrize("trail", [False, True])
@pytest.mark.parametrize("days", [[0], [2, 4], [0, 1, 5]])
def test_chosen_days_are_used(days, trail):
    """Every full week has its strength on the chosen days, consecutive or before the long run included; the taper
    keeps one of them and the race week none."""
    race = {**RACE, "distance_km": 20, "elevation_gain_m": 900, "elevation_loss_m": 900, "kind": "trail"}
    kw = dict(race=race, goal="trail-xs") if trail else {}
    weeks = _plan(strength_days=days, strength_per_week=len(days), **kw)["weeks"]
    for w in weeks:
        got = _strength_days(w)
        if w["race_week"]:
            assert got == []
        elif w["phase"] == "taper":
            assert len(got) == 1 and got[0] in days
        else:
            assert got == days


@pytest.mark.parametrize("n", [1, 2, 3])
def test_number_a_week_without_days(n):
    """1 to 3 sessions placed automatically: never more than asked, at least one free day between two, and never the
    day before the long run."""
    counts = []
    for w in _plan(strength_per_week=n)["weeks"]:
        got = _strength_days(w)
        long_days = [i for i, d in enumerate(w["days"]) for s in d["sessions"] if s["kind"] == "L"]
        assert len(got) <= n and all(b - a > 1 for a, b in zip(got, got[1:], strict=False))
        assert not [d for d in got if d + 1 in long_days]
        counts.append(len(got))
    assert max(counts) == n


def test_default_is_two_a_week():
    """Without a choice, the plan is the one with 2 sessions a week."""
    assert _plan()["weeks"] == _plan(strength_per_week=2)["weeks"]


def test_a_chosen_day_and_an_automatic_one():
    """One day ticked and 2 sessions a week: the ticked day is used and the plan places the other session."""
    for w in _plan(strength_days=[3], strength_per_week=2)["weeks"]:
        if w["phase"] != "taper" and not w["race_week"]:
            got = _strength_days(w)
            assert 3 in got and len(got) == 2


def test_layout_shows_the_strength_days():
    """The template week carries the strength days, automatic or chosen."""
    template = _plan()["layout"]["template"]
    assert len(strength_layout(template, 2, False)) == 2
    assert strength_layout(template, strength_count(None, [1, 6]), False, [1, 6]) == [1, 6]


def test_options_of_a_saved_plan():
    """Update stores the number; with fewer sessions than chosen days, the first days are kept."""
    plan = {"goal": "half", "runs_per_week": 4, "weeks": []}
    new = with_options({"strength_days": "0,2,4"}, plan, {"strength_per_week": 2}, TODAY)
    assert options_state(new, plan, TODAY)["strength_per_week"] == 2 and new["strength_days"] == "0,2"
