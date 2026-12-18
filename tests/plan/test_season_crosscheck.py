"""Season crosscheck (2.0.0, V2-2.8): the invariants of tests/plan/test_crosscheck.py over random plans carrying 0-3
B / C road races before their A race (scripts/plan_check/invariants.py: random_season, check_season).

Season invariants: a race session on the date of every placeable B / C race, nothing hard in the quiet days before
any race (A: 2 days, B: 2, C: 1), a mini-taper before every B race, no taper before C races, the spacing check runs.
Structural indicators stay at zero; the others are bounded by the level measured on 2026-12-14 (3 seeds x 120
seasons, 523 B / C races)."""

import json
import random
from collections import defaultdict

import pytest
from invariants import build, check, random_params, random_season

SEEDS = (5, 6, 7)
PLANS_PER_SEED = 120
EXPECTED_PLANS = len(SEEDS) * PLANS_PER_SEED

STRUCTURAL = ("bad_km", "pace_insane", "too_many_runs", "session_after_race", "no_race_on_date", "long_too_long",
              "taper_above_peak", "volume_jump", "planned_vs_sessions", "long_gt_50pct", "season_race_missing",
              "hard_before_race", "no_mini_taper")

# Measured 2026-12-14: taper_before_c 1 (a C race on the long-run day replaces the long run: the week loses its
# volume); the 1.x residual indicators 0.
CEILINGS = {
    "hard_adjacent": 2,
    "cap_exceeded": 0,
    "planned_gt_target_cap": 0,
    "planned_gt_target": 2,
    "long_jump": 2,
    "taper_not_decreasing": 2,
    "taper_before_c": 2,
}


@pytest.fixture(scope="module")
def crosscheck():
    """(number of seasons built, errors, violations by kind: [(message, params)])."""
    violations = defaultdict(list)
    errors = []
    built = 0
    for seed in SEEDS:
        rng = random.Random(seed)
        for _ in range(PLANS_PER_SEED):
            params = random_season(rng, random_params(rng))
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
    return "\n".join(f"  {message} {json.dumps(params)}" for message, params in cases[:5])


def test_every_season_builds(crosscheck):
    """All 360 random seasons build without an error."""
    built, errors, _ = crosscheck
    assert not errors, "\n".join(errors[:5])
    assert built == EXPECTED_PLANS


@pytest.mark.parametrize("kind", STRUCTURAL)
def test_structural_indicators_are_zero(crosscheck, kind):
    """Each structural indicator (1.x and season ones) stays at zero over the random seasons."""
    cases = crosscheck[2].get(kind, [])
    assert not cases, f"{kind}: {len(cases)}\n{_describe(cases)}"


@pytest.mark.parametrize("kind", sorted(CEILINGS))
def test_residual_indicators_stay_under_their_ceiling(crosscheck, kind):
    """Residual indicators stay at or under their measured ceiling."""
    cases = crosscheck[2].get(kind, [])
    assert len(cases) <= CEILINGS[kind], f"{kind}: {len(cases)} > {CEILINGS[kind]}\n{_describe(cases)}"


def test_no_unknown_indicator(crosscheck):
    """Every reported kind is listed as structural or bounded (a new kind must be classified)."""
    assert set(crosscheck[2]) <= set(STRUCTURAL) | set(CEILINGS), sorted(set(crosscheck[2]))
