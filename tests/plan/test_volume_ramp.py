"""Volume ramp of the load weeks (Help › Plan, stage 2). Its effect on the plans: indicator `volume_jump` of test_crosscheck.py."""

from app.plan.trajectory import RAMP_MAX_FACTOR


def test_ramp_constants_are_consistent_with_the_trajectory():
    """The ramp constants and the volume trajectory are consistent."""
    assert 1.0 < RAMP_MAX_FACTOR <= 1.15
