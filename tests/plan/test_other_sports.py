"""Other sports of a plan (skiing, tennis...): every week from the layout of a new plan, or on one day of a saved plan."""

import re
from datetime import date, timedelta
from pathlib import Path

import pytest

from tests.fitness.conftest import run_scenario


@pytest.fixture(scope="module")
def sports(tmp_path_factory):
    pytest.importorskip("sqlalchemy")
    return run_scenario("tests/plan/_other_sports_scenario.py", tmp_path_factory.mktemp("sports_db"))


def test_weekly_sports_are_on_every_week(sports):
    """Tennis on Tuesdays and skiing on Saturdays, from today to three days before the race."""
    today, race = date.fromisoformat(sports["today"]), date.fromisoformat(sports["race"])
    days = [today + timedelta(days=i) for i in range((race - today).days - 2)]
    assert sports["weekly"]["sports"] == {d.isoformat(): ["tennis 90" if d.weekday() == 1 else "ski 180"]
                                          for d in days if d.weekday() in (1, 5)}


def test_other_sports_change_nothing_else(sports):
    """Same runs, strength, km, running time and alerts as the plan without other sports."""
    for state in ("weekly", "one_day", "removed_then_updated"):
        assert sports[state]["runs"] == sports["plain"]["runs"]
        assert sports[state]["totals"] == sports["plain"]["totals"]


def test_sport_added_to_one_day_stays_there(sports):
    """Padel added on a Wednesday is on that day only."""
    day = sports["next_week"][2]
    assert sports["one_day"]["sports"] == {**sports["weekly"]["sports"], day: ["padel 60"]}


def test_weekly_sport_removed_from_one_day(sports):
    """Tennis removed one Tuesday stays removed after an update; the other weeks keep it."""
    expected = {d: v for d, v in sports["one_day"]["sports"].items() if d != sports["next_week"][1]}
    assert sports["removed_then_updated"]["sports"] == expected


def test_invalid_sports_are_refused(sports):
    """Sport in place of the workout of a day, unknown sport, sport without duration, race day."""
    assert all(isinstance(r, str) for r in sports["refused"]), sports["refused"]


@pytest.mark.parametrize("text", ["7:ski:60", "1:chess:60", "1:ski:5", "1:ski:900", "ski"])
def test_invalid_weekly_setting(text):
    """Day, sport or duration out of range in the setting of a new plan."""
    from app.plan.other_sports import parse
    with pytest.raises(ValueError):
        parse(text)


def test_page_offers_the_same_sports():
    """The list of the page has the keys and names of the server."""
    from app.plan.other_sports import SPORTS
    page = Path("app/web/static/plan_sports.js").read_text(encoding="utf-8")
    assert dict(re.findall(r'\["(\w+)", "([^"]+)", "', page)) == SPORTS
