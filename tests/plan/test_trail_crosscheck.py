"""Trail crosscheck (2.0.0, V2-3.9, V2-4.8): invariants over seeded random trail plans XS-XXL, in nature terrain or
with a random terrain profile (scripts/plan_check/trail_invariants.py, CLI: cross.py --trail). Structural indicators stay at zero; the residual
ones are bounded by a ceiling set at the level measured on 2026-12-15 (3 seeds x 120 plans)."""

import json
import random
from collections import defaultdict

import pytest
from trail_invariants import build, check, random_params

SEEDS = (5, 6, 7)
PLANS_PER_SEED = 120
EXPECTED_PLANS = len(SEEDS) * PLANS_PER_SEED

STRUCTURAL = ("bad_km", "pace_insane", "session_after_race", "no_race_on_date", "too_many_runs", "no_hours",
              "no_vertical", "descent_in_cutoff", "volume_jump", "gain_jump", "long_effort_too_long",
              "long_effort_share", "long_effort_jump", "b2b_count", "b2b_outside_specific",
              "means_violation", "road_hills_used", "long_off_terrain", "shock_too_close")
# taper_not_decreasing: one L plan, 3 runs a week, taper 3.1 -> 3.3 h (dated long run of D-14)
CEILINGS = {"taper_not_decreasing": 2}


@pytest.fixture(scope="module")
def crosscheck():
    """(number of plans built, errors, violations by kind: [(message, params)])."""
    violations, errors, built = defaultdict(list), [], 0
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


def test_every_trail_plan_builds(crosscheck):
    """All 360 random trail plans build without an exception."""
    built, errors, _ = crosscheck
    assert not errors, "\n".join(errors[:10])
    assert built == EXPECTED_PLANS


@pytest.mark.parametrize("kind", STRUCTURAL)
def test_structural_trail_invariant(crosscheck, kind):
    """No structural violation: session sizes, runs per week, hours and D+ in every week, descents outside the
    cut-off, volume and D+ ramps, long efforts (category cap, share of the week, +20 % steps), back-to-back weekends
    (count, specific block only)."""
    cases = crosscheck[2].get(kind, [])
    assert not cases, f"{kind}: {len(cases)}\n{_describe(cases)}"


@pytest.mark.parametrize("kind, ceiling", sorted(CEILINGS.items()))
def test_residual_trail_indicator(crosscheck, kind, ceiling):
    """Residual indicators stay under their measured ceiling."""
    cases = crosscheck[2].get(kind, [])
    assert len(cases) <= ceiling, f"{kind}: {len(cases)} > {ceiling}\n{_describe(cases)}"
