"""Gap between the target level and plausible progression: pace ramp and race-pace dose.

The target time sets a target VDOT (app.fitness.endurance). Without a safeguard, the paces of the
quality workouts rose linearly up to the start of the specific block, whatever the gap: a
VDOT 45 aiming for 50 in 8 weeks was imposed +0.6 VDOT/week, whereas ~0.2 is plausible.

- Pace ramp: quality workouts (MAS, threshold...) follow at most the plausible
  progression, same rule as the success estimator (app.plan.estimate), without exceeding the target
  VDOT. Race pace remains the target pace from the specific block (it is the goal).
- Race-pace dose (short road races: 5 km, 10 km, half): when the target VDOT exceeds the
  plausible VDOT on race day, familiarisation with the target pace counts more
  (specific endurance, Canova [INF]): race-pace workouts from the build phase (short
  blocks: start-of-block km) and start of the specific block raised towards the top of the range
  (lo → hi of the road_goals tables). The pace and the maximum per workout do not change: more
  exposures, not harder workouts.

Rates and thresholds: orders of magnitude (Daniels: slower progress at a high level), not a validated
model.
"""

MAX_GAIN_SHARE = 0.08  # total progression capped at 8 % of the starting VDOT
GAP_SPAN_VDOT = 2.0  # gap (target VDOT − plausible VDOT) from which the dose is maximal
LO_RAISE_MAX = 0.75  # start of the specific block raised up to 75 % of the lo → hi range
DEV_RP_MIN_DOSE = 1 / 3  # gap of at least ~0.7 VDOT: race pace from the build phase
DEV_RP_EVERY = 2  # one build load week out of two


def gain_per_week(vdot: float) -> float:
    """Plausible VDOT gain per training week, lower at a high level."""
    if vdot < 45:
        return 0.3
    if vdot < 55:
        return 0.2
    return 0.12


def plausible_gain(start: float, weeks: float) -> float:
    """Plausible VDOT gain in `weeks` training weeks from `start`."""
    return min(gain_per_week(start) * max(weeks, 0), start * MAX_GAIN_SHARE)


def ramp_vdot(start: float, target: float, linear: float, weeks: float) -> float:
    """VDOT of the quality workouts: the linear ramp towards the target (`linear`), at most the plausible
    level after `weeks` weeks. Target lower than the start: ramp unchanged."""
    if target <= start:
        return linear
    return min(linear, start + plausible_gain(start, weeks))


def race_pace_dose(start: float | None, target: float | None, training_weeks: int) -> dict:
    """Gap to close on race day and the resulting race-pace dose (0 to 1)."""
    if not start or not target:
        return {"plausible_vdot": None, "gap_vdot": 0.0, "dose": 0.0}
    plausible = start + plausible_gain(start, training_weeks)
    gap = target - plausible
    return {"plausible_vdot": round(plausible, 1), "gap_vdot": round(gap, 1),
            "dose": round(min(max(gap / GAP_SPAN_VDOT, 0.0), 1.0), 2)}


def raised_lo(lo: float, hi: float, dose: float) -> float:
    """Race-pace km at the start of the specific block, raised according to the dose."""
    return lo + (hi - lo) * LO_RAISE_MAX * dose


def development_every(base_every: int, dose: float) -> int:
    """Frequency of race-pace workouts in the build phase: that of the goal (0: never),
    one in DEV_RP_EVERY if the gap to close is large."""
    if dose >= DEV_RP_MIN_DOSE:
        return min(base_every, DEV_RP_EVERY) if base_every else DEV_RP_EVERY
    return base_every
