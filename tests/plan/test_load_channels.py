"""Trail D+ / D- channels (2.0.0, V2-3.4): every trail week carries D+ and D- targets; the D+ climbs by at most 15 % a
load week towards its category share of the race D+; recovery weeks halve the D-; big descents follow the schedule
(primer 10-12 weeks out, never a first one in the last 4 weeks, none in the last 14 days, 21 for XL-XXL)."""

from datetime import date, timedelta

import pytest

from app.plan.generator import build_plan
from app.plan.load_channels import big_descent_weeks, peak_gain
from app.plan.periodization import race_frames

TODAY = date(2026, 12, 14)


def trail_plan(goal, km, gain, weeks):
    race = {"id": 1, "name": "Trail", "event_date": (TODAY + timedelta(weeks=weeks, days=6)).isoformat(),
            "distance_km": km, "elevation_gain_m": gain, "elevation_loss_m": gain, "target": None,
            "days_left": weeks * 7 + 6, "kind": "trail"}
    return build_plan(today=TODAY, race=race, goal=goal, level="advanced", runs_per_week=6, start_km=90, vdot=50,
                      longest_recent_run_km=28, prior_km=100)


@pytest.mark.parametrize("goal, km, gain, weeks, cutoff_weeks", [("trail-l", 70, 4700, 22, 2),
                                                                 ("trail-xl", 120, 6000, 26, 3),
                                                                 ("trail-m", 50, 2500, 18, 2)])
def test_vertical_targets_and_descent_schedule(goal, km, gain, weeks, cutoff_weeks):
    """Targets in the payload; D+ ramp <= 15 % between load weeks and peak at the category share; recovery weeks at
    half the D+ in D-; first big descent 10-12 weeks out, then every 3 weeks, none inside the cut-off."""
    p = trail_plan(goal, km, gain, weeks)
    v = [w["vertical"] for w in p["weeks"]]
    assert max(x["gain_m"] for x in v) == pytest.approx(peak_gain(goal, gain), abs=10)
    load = [(w, x) for w, x in zip(p["weeks"], v, strict=True)
            if not w["recovery_week"] and w["phase"] != "taper" and not w["race_week"]]
    for (_, a), (_, b) in zip(load, load[1:]):
        assert b["gain_m"] <= a["gain_m"] * 1.15 + 10
    for w, x in zip(p["weeks"], v, strict=True):
        if w["recovery_week"] and not x["big_descent"]:
            assert x["descent_m"] == pytest.approx(x["gain_m"] * 0.5, abs=10)
    big = [w["weeks_to_race"] for w, x in zip(p["weeks"], v, strict=True) if x["big_descent"]]
    assert big and 10 <= big[0] <= 12
    assert min(big) >= cutoff_weeks
    assert all(a - b >= 3 for a, b in zip(big, big[1:]))


def test_no_first_big_descent_in_the_last_4_weeks():
    """A plan of 4 weeks has no big descent at all (no primer possible)."""
    frames = race_frames("trail-m", 4, False)
    assert big_descent_weeks("trail-m", frames) == set()


def test_long_run_carries_its_d_plus_and_the_big_descent():
    """The long run carries half of the week's D+ and comes back down as much (D- = D+); a big-descent week says so."""
    p = trail_plan("trail-l", 70, 4700, 22)
    for w in p["weeks"]:
        longs = [s for d in w["days"] for s in d["sessions"] if s["kind"] == "L" and not s.get("b2b")]
        for s in longs:
            assert s["gain_m"] == pytest.approx(w["vertical"]["gain_m"] * 0.5, abs=10)
            assert s["descent_m"] == s["gain_m"]
            assert ("Big descent this week" in s.get("description", "")) == (w["vertical"]["big_descent"] and s["gain_m"] > 0)
