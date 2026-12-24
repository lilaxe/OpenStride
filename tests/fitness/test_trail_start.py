"""Trail starting point in the plan inputs: the same figures as the road ones (recent volume, longest run, best block)
in km-effort, which a trail history raises while the km stay the same (road plans unchanged: golden plans)."""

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
    assert road["effort"]["recent_km"] == 40.8 and trail["effort"]["recent_km"] == 50.4


def test_longest_run_and_best_block_in_km_effort():
    """The 20 km long run with 1,000 m of D+ weighs 30 km-effort; the best block and the capacity follow."""
    trail = history_from_activities(_weeks(True), TODAY)
    assert trail["longest_run_30d_km"] == 20.0 and trail["effort"]["longest_run_30d_km"] == 30.0
    assert trail["prior_block"]["mean_km"] == 40.0 and trail["effort"]["prior_block"]["mean_km"] == 50.4
    assert trail["effort"]["prior_capacity_km"] == 50.4
