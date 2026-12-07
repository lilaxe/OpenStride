"""Week layout (app/plan/week_layout.py): easy run days chosen by the user."""

from app.plan.generator import WEEK_TEMPLATES
from app.plan.week_layout import custom_template, parse_days

TEMPLATE = WEEK_TEMPLATES[5]  # 2 easy runs, 2 quality workouts, 1 long run


def _days(template, kind):
    return sorted(d for d, k in template.items() if k == kind)


def test_chosen_easy_days_are_used():
    """The easy runs go on the chosen days, next to the chosen long run and quality days."""
    out = custom_template(TEMPLATE, 6, [1, 3], [2, 5])
    assert _days(out, "E") == [2, 5] and _days(out, "L") == [6] and len(out) == len(TEMPLATE)


def test_easy_day_taken_by_a_hard_workout_is_replaced():
    """An easy day that holds a hard workout is skipped; the missing easy run is placed automatically."""
    out = custom_template(TEMPLATE, 6, [1, 3], [1, 5])
    assert _days(out, "E")[-1] == 5 and len(_days(out, "E")) == 2 and _days(out, "Q1") == [1]


def test_too_many_easy_days_keep_the_number_of_runs():
    """More easy days than easy runs in the template: the week keeps its number of runs."""
    out = custom_template(TEMPLATE, 6, [1, 3], [0, 2, 4])
    assert len(out) == len(TEMPLATE) and _days(out, "E") == [0, 2]


def test_easy_days_alone_change_the_template():
    """Easy days without a long or quality choice still reorganise the week; none: the template is unchanged."""
    assert custom_template(TEMPLATE) is TEMPLATE
    out = custom_template(TEMPLATE, easy_days=[0, 2])
    assert _days(out, "E") == [0, 2]
    assert parse_days("0,2,9,2") == [0, 2]
