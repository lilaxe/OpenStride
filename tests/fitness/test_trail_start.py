"""Trail starting point in the plan inputs (2.0.0, V2-1.7): effort-km and longest effort in hours sit beside the
road km, which a trail history no longer changes (road plans unchanged: golden plans)."""

from datetime import date, timedelta

from app.fitness.history import _Act, history_from_activities

TODAY = date(2026, 6, 17)  # Wednesday


def _weeks(trail: bool) -> list[_Act]:
    """Four full weeks before TODAY: 3 runs a week, the Sunday one 20 km with 1,000 m D+ when `trail`."""
    acts = []
    monday = TODAY - timedelta(days=TODAY.weekday()) - timedelta(weeks=4)
    for w in range(4):
        start = monday + timedelta(weeks=w)
        acts += [_Act(start + timedelta(days=1), "run", 10.0, 3000, False, 20.0),
                 _Act(start + timedelta(days=3), "run", 10.0, 3000, False, 20.0)]
        acts.append(_Act(start + timedelta(days=6), "run", 20.0, 3 * 3600 if trail else 6600, trail,
                         1000.0 if trail else 40.0))
    return acts


def test_effort_km_counts_the_climb_and_road_km_do_not():
    """Same 40 km a week: road km 40 either way; effort-km 40.8 on the road, 50.4 with the trail long runs (+1,000 m
    = +10 effort-km)."""
    road, trail = history_from_activities(_weeks(False), TODAY), history_from_activities(_weeks(True), TODAY)
    assert road["recent_km"] == trail["recent_km"] == 40.0
    assert road["recent_effort_km"] == 40.8 and trail["recent_effort_km"] == 50.4


def test_longest_recent_effort_is_in_hours():
    """The 3 h trail long run is the longest effort of the 30 days (road: 1 h 50)."""
    assert history_from_activities(_weeks(True), TODAY)["longest_effort_30d_h"] == 3.0
    assert history_from_activities(_weeks(False), TODAY)["longest_effort_30d_h"] == 1.83
