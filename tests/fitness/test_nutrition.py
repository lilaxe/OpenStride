"""Energy and carbohydrate of a run: orders of magnitude, hills, intensity, intake by duration."""

import pytest

from app.fitness.vdot import race_time_s
from app.workouts import nutrition as nu


def test_flat_easy_run_costs_about_one_kcal_per_kg_and_km():
    """10 km in 55 min at 70 kg: 0.85 to 1.05 kcal per kg and km."""
    e = nu.estimate(52, 70, km=10, seconds=3300)
    assert 0.85 <= e["kcal"] / 700 <= 1.05


def test_carbohydrate_share_follows_the_measures():
    """46, 51 and 76 % of the energy at 44, 57 and 72 % of VO2max; never less with a harder effort, never above all."""
    assert [nu.carb_share(x) for x in (0.44, 0.57, 0.72)] == pytest.approx([0.46, 0.51, 0.76])
    shares = [nu.carb_share(x / 100) for x in range(30, 130)]
    assert shares == sorted(shares) and shares[-1] == 1.0


def test_faster_run_burns_more_carbohydrate_for_about_the_same_energy():
    """Same distance at marathon pace and easy: energy within 10 %, more carbohydrate."""
    easy, fast = (nu.estimate(52, 70, km=12, seconds=12 * p) for p in (330, 260))
    assert abs(easy["kcal"] - fast["kcal"]) < 0.1 * easy["kcal"] and fast["carbs_g"] > 1.2 * easy["carbs_g"]


def test_hills_cost_more():
    """1 000 m of D+ on 20 km (slope 10 %): 12 to 13 % more than the flat; no D+: the same."""
    assert 1.12 <= nu.hill_factor(20, 1000) <= 1.13 and nu.hill_factor(20, 0) == 1


def test_steps_of_a_workout_are_added_up():
    """Reps with their recovery, warm-up and cool-down: every minute counted, more carbohydrate than an easy run as long."""
    blocks = [{"label": "Warm-up", "duration_s": 1200, "intensity": "easy"},
              {"label": "Threshold", "reps": 3, "duration_s": 600, "intensity": "threshold", "recovery_s": 120},
              {"label": "Cool-down", "duration_s": 600, "intensity": "easy"}]
    e = nu.estimate(52, 70, blocks)
    assert e["minutes"] == 20 + 30 + 4 + 10
    easy = nu.estimate(52, 70, [{"label": "Easy run", "duration_s": 64 * 60, "intensity": "easy"}])
    assert e["carbs_g"] > easy["carbs_g"]


def test_effort_without_a_pace_uses_its_share_of_vo2max():
    """Hill reps have no pace: energy from the effort held, not from the slow speed of the climb."""
    hill = nu.estimate(52, 70, [{"label": "Hill", "reps": 1, "duration_s": 600, "intensity": "hill"}])
    assert hill["kcal"] == round(0.95 * 52 * 10 * 70 * nu.KCAL_PER_ML_O2, -1)


@pytest.mark.parametrize("minutes, per_h", [(60, None), (90, [30, 60]), (150, [60, 60]), (300, [60, 90])])
def test_intake_by_duration(minutes, per_h):
    """Nothing needed under 70 min, then 30-60 g/h, 60 g/h from 2 h, 60-90 g/h from 3 h."""
    found = nu.intake(minutes)
    assert (found and found["per_h"]) == per_h


def test_race_without_a_time_uses_the_prediction_and_no_weight_gives_no_energy():
    """Half marathon without a target: duration predicted from the level; without a weight only the intake is given."""
    e = nu.estimate(52, None, km=21.0975)
    assert e["minutes"] == round(race_time_s(52, 21.0975) / 60)
    assert e["kcal"] is None and e["carbs_g"] is None and e["intake"]
    assert nu.estimate(52, 70) is None
