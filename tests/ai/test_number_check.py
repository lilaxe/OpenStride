"""Numbers of an AI analysis checked against the facts given to the model (app.ai.number_check)."""

import pytest

from app.ai.coach_llm import _principles_text
from app.ai.number_check import unsupported_numbers

FACTS = {
    "intensity_distribution_pct": {"easy_z1_z2": 72.5, "hard_z4_z5": 14},
    "races": [{"name": "Marathon", "days_left": 45, "distance_km": 42.195}],
    "period_weeks": 12,
    "load": {"km_run_last_7_days": 51.3, "km_increase_vs_previous_week_pct": 18},
    "strengths": ["Polarised intensity: 72.5% easy, 14% hard."],
    "estimated_vo2max": {"value": 52.4, "change_4_weeks": 13},
    "paces_min_km": {"Easy": "5:31-5:58"},
    "one_year_evolution": {"today": "46 km per week (17 runs over 4 weeks); easy runs at 5:40 min/km for an HR of 142 bpm"},
    "proposed_workouts": [{"title": "Threshold", "duration_min": 65}],
}


def _check(text):
    return unsupported_numbers({"analysis": text, "weekly_advice": "", "priorities": []}, FACTS, _principles_text())


@pytest.mark.parametrize("text", [
    "72.5 % easy and 14% hard, 51,3 km in the last 7 days.",
    "Marathon of 42.195 km in 45 days; easy pace 5:31-5:58 min/km.",
    "HR of 142 bpm at 5:40 min/km over 46 km per week.",
    "VO2max 52.4 (13 in 4 weeks), a 65-minute threshold session, 12 weeks read.",
    "Keep 3 easy runs and 2 days of rest.",
])
def test_numbers_copied_from_the_facts_are_accepted(text):
    """Units written another way ("%", "65-minute", decimal comma) and small integers do not reject an answer."""
    assert _check(text) == []


@pytest.mark.parametrize(("text", "bad"), [
    ("An easy HR of 72.5 bpm.", ["72.5 bpm"]),
    ("Only 45 km before the race.", ["45 km"]),
    ("142 km run this month.", ["142 km"]),
    ("You ran 63 km.", ["63"]),
])
def test_number_with_the_unit_of_another_fact_is_rejected(text, bad):
    """A number of the facts given with another unit is refused like an invented one."""
    assert _check(text) == bad


@pytest.mark.parametrize("text", [
    "You ran 51.3 km this week, up 18 % on the previous week.",
    "Over the last 7 days, 51.3 km; 46 km per week over the last 4 weeks.",
    "Over the last 12 weeks, 72.5 % of the time was easy.",
    "72.5 % easy over three months, 17 runs in 4 weeks.",
    "Volume averages 46 km over the last 4 weeks.",
    "The 42.195 km race is in 45 days, a 65-minute session this week.",
])
def test_figures_over_their_own_period_are_accepted(text):
    """The period of a figure said in another way (this week, three months) does not reject an answer."""
    assert _check(text) == []


@pytest.mark.parametrize(("text", "bad"), [
    ("You ran 51.3 km over the last 4 weeks.", ["51.3 km over 4 weeks"]),
    ("Over the last month, only 51.3 km.", ["51.3 km over 30 days"]),
    ("72.5 % of easy running this week.", ["72.5 % over 1 week"]),
    ("Load up 18 % over 4 weeks.", ["18 % over 4 weeks"]),
    ("A total of 46 km in the last 4 weeks.", ["46 km over 4 weeks"]),
])
def test_figure_given_over_another_period_is_rejected(text, bad):
    """The km of the last 7 days told as those of 4 weeks are refused like an invented number."""
    assert _check(text) == bad
