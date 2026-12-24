"""Goal profiles (2.0.0, V2-2.2): every race goal answers every rule of the build, an unknown goal raises (no
silent marathon rules), and the profiles hold the 1.x values (golden plans unchanged)."""

import pytest

from app.plan import goal_profile as gp
from app.plan.generator import PLAN_GOALS
from app.plan.road_goals import road_goal


@pytest.mark.parametrize("goal", PLAN_GOALS)
def test_every_profile_defines_every_rule(goal):
    """Each rule of RULES is defined by the profile itself (no attribute missing, none borrowed by default)."""
    profile = gp.goal_profile(goal)
    missing = [rule for rule in gp.RULES if not hasattr(profile, rule)]
    assert not missing, missing
    assert profile.key == goal and profile.volume_unit == ("km-effort" if goal.startswith("trail-") else "km")
    assert set(profile.quality) == {"base", "build", "specific", "taper"}
    assert all(isinstance(day, int) and len(slot) == 2 for day, slot in profile.race_days.items())


def test_unknown_goal_raises():
    """A goal without a profile (an unknown trail category, a typo) is refused instead of getting the marathon rules."""
    for goal in ("trail-xxxl", "Marathon", None):
        with pytest.raises(ValueError):
            gp.goal_profile(goal)


def test_profiles_keep_the_1x_rules():
    """Marathon: its constants (6 runs, D-13 / D-17, test races); short road races: their table, 7 runs."""
    m = gp.goal_profile("marathon")
    assert (m.max_runs, m.quality_free_days, m.long_free_days, m.short_race) == (6, 13, 17, False)
    assert [t["key"] for t in m.tests] == ["10k", "half"] and m.quality_share(5, 0.25) == 0.25
    for goal in ("5k", "10k", "half"):
        p = gp.goal_profile(goal)
        assert p.short_race and p.max_runs == 7 and p.race_days == road_goal(goal).race_days
        assert p.quality_share(4, 0.25) == road_goal(goal).quality_share(4, 0.25)


def test_maintenance_has_only_its_rules():
    """A plan without a race: number of runs and shares only; no race calendar to read."""
    p = gp.plan_profile(None, maintenance=True)
    assert p.max_runs == 6 and p.easy_max_share(4, 0.3) == 0.3
    assert not hasattr(p, "race_days")
