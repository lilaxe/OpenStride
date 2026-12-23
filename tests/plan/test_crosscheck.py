"""Crosscheck: invariants over seeded random plans (scripts/plan_check/invariants.py, CLI: cross.py).

Tolerances are documented in `invariants.check`. Structural indicators must stay at zero; the others are
bounded by a ceiling set at the level measured on 2026-12-01 (3 seeds x 120 plans) plus a small margin.
"""

import json
import random
from collections import defaultdict

import pytest
from invariants import build, check, random_params

SEEDS = (5, 6, 7)
PLANS_PER_SEED = 120
EXPECTED_PLANS = len(SEEDS) * PLANS_PER_SEED

# Always zero: a violation is a defect.
STRUCTURAL = ("bad_km", "pace_insane", "too_many_runs", "session_after_race", "no_race_on_date", "long_too_long",
              "taper_above_peak", "volume_jump", "planned_vs_sessions", "long_gt_50pct")

# Residual ceilings (violations over EXPECTED_PLANS plans), measured 2026-12-03: taper_not_decreasing 1 (in 1 plan), the
# others 0; the cap indicators are held at 0.
# long_gt_50pct is structural: only weeks of >= 25 km (>= 40 km for the marathon: below, the prep is extreme) are checked.
# taper_not_decreasing: Sunday marathon races, taper volumes 26 -> 28 / 46 -> 48 km.
CEILINGS = {
    "hard_adjacent": 2,
    "cap_exceeded": 0,
    "planned_gt_target_cap": 0,
    "planned_gt_target": 2,
    "long_jump": 2,
    "taper_not_decreasing": 2,
}


@pytest.fixture(scope="module")
def crosscheck():
    """(number of plans built, errors, violations by kind: [(message, params)])."""
    violations = defaultdict(list)
    errors = []
    built = 0
    for seed in SEEDS:
        rng = random.Random(seed)
        for _ in range(PLANS_PER_SEED):
            params = random_params(rng)
            try:
                plan, race = build(params)
            except Exception as exc:  # noqa: BLE001 - reported below, never skipped
                errors.append(f"{type(exc).__name__}: {exc} {json.dumps(params)}")
                continue
            built += 1
            for kind, message in check(params, plan, race):
                violations[kind].append((message, params))
    return built, errors, violations


def _describe(cases):
    return "\n".join(f"  {message} {json.dumps(params)}" for message, params in cases[:10])


def test_all_plans_generated(crosscheck):
    """The 360 plans are built without error."""
    built, errors, _ = crosscheck
    assert not errors, "plans raised:\n" + "\n".join(errors[:5])
    assert built == EXPECTED_PLANS


@pytest.mark.parametrize("kind", STRUCTURAL)
def test_structural_indicator_is_zero(crosscheck, kind):
    """Each of the 10 structural indicators is zero over the 360 plans."""
    cases = crosscheck[2].get(kind, [])
    assert not cases, f"{kind}: {len(cases)} violations\n{_describe(cases)}"


@pytest.mark.parametrize("kind", sorted(CEILINGS))
def test_residual_below_ceiling(crosscheck, kind):
    """Each of the 6 residual indicators stays under its ceiling."""
    cases = crosscheck[2].get(kind, [])
    assert len(cases) <= CEILINGS[kind], f"{kind}: {len(cases)} > {CEILINGS[kind]}\n{_describe(cases)}"


def test_no_unknown_indicator(crosscheck):
    """No indicator outside the documented list."""
    unknown = set(crosscheck[2]) - set(STRUCTURAL) - set(CEILINGS)
    assert not unknown, f"indicators without a threshold: {sorted(unknown)}"


def test_taper_long_run_follows_a_reduced_week():
    """Half marathon, slider on -2: the long run of D-7 is reduced with its week (it stayed at 14 km of a 27 km week)."""
    plan, _ = build({"goal": "half", "runs": 4, "weeks": 16, "start": 20, "level": "beginner", "cap": None, "qd": 0,
                     "vdot": 48, "tgt": 0.5, "lr": 14, "prior": 70, "tests": False, "adjust": -2, "start_off": 3, "rd": 3})
    before, taper = plan["weeks"][-3], plan["weeks"][-2]
    assert taper["long_km"] <= 0.5 * taper["planned_km"] and taper["long_km"] < before["long_km"]
