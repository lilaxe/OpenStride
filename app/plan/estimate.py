"""Indicative success estimator for a target time.

Plan model (app.fitness.endurance): race speed = MAS × sustainable share of MAS. The target time
sets the target MAS (target speed ÷ END_PCT_MAS, 85 % for the half). Two improvements are expected by the
race, provided the plan is followed:
- MAS: current VDOT + plausible progression over the available training weeks, scaled by the quality
  workouts actually planned per week (2 = reference; 1 or 0 slow it down, 3 speeds it up) and by the
  intensity slider of each week (plan-wide, or the week's own);
- sustainable share of MAS: today's (predicted from the last weeks or set by
  the user) + progression pro rata of the core prep volume (last load
  weeks before the taper) when known, otherwise of the current volume.
The expected speed (expected MAS × expected share) is converted to VDOT and compared with the target MAS;
the probability follows a normal distribution of this gap, with an uncertainty that grows with duration.

Progression rates are orders of magnitude (Daniels: slower progress at a
high level), not a validated model: the estimate serves to situate the ambition (cautious,
realistic, very ambitious), not to predict a race time.
"""

import math

from app.fitness.vdot import vdot_from_mas, mas_kmh
from app.fitness import endurance as en
from app.plan.trail_goals import is_trail_goal
from app.plan.pace_ramp import MAX_GAIN_SHARE, gain_per_week

TAPER_WEEKS = 2
ESTIMATE_MAX_KM = 45  # road beyond (ultra): no road equivalence
# Today's prediction (app.fitness.race_prediction): weekly volume (km) from which the
# distance no longer penalises, and weight of the penalty
ENDURANCE_NEED = {"5k": (25, 0.25), "10k": (30, 0.5), "half": (40, 1.0), "marathon": (55, 1.5)}
ENDURANCE_MAX_PENALTY = 0.04
# Without a road run of 30 km or more in the history, the VDOT equivalence overestimates the
# marathon: the tables assume acquired specific endurance, and Riegel-type
# predictors are too optimistic for amateurs (Vickers & Vertosick 2016). Indicative
# discount of 2 % (~3-4 min over 2h55), not a validated value; here removed from the expected
# MAS share if the plan does not fill this gap.
NO_MARATHON_HISTORY_PENALTY = 0.02
MARATHON_HISTORY_KM = 30
# Intensity slider (feedback, app.plan.feedback), plan-wide or per week: expected progression modulated.
# Reported fatigue makes progression less likely, a confirmed margin a little more [INF]. The slider's
# own cut of the 2nd quality workout (-2) is counted by QUALITY_GAIN, hence the milder values here.
ADJUST_GAIN = {-2: 0.7, -1: 0.85, 0: 1.0, 1: 1.05, 2: 1.1}
# Quality workouts of a training week (intervals, threshold, test race) and the progression they allow,
# relative to the usual 2 per week (1.0): more high-intensity stimulus, faster MAS gain, diminishing
# returns beyond 3. Inference chosen by hand, no source publishes this dose-response; it only orders
# plans (0 < 1 < 2 < 3). Recovery weeks count as neutral: their lighter content is planned.
QUALITY_GAIN = {0: 0.4, 1: 0.75, 2: 1.0, 3: 1.15}
QUALITY_KINDS = ("Q", "T")
REFERENCE_QUALITY = 2


def quality_gain(n_quality: int) -> float:
    """Progression multiplier of a week with `n_quality` quality workouts (2 = reference)."""
    return QUALITY_GAIN[max(0, min(max(QUALITY_GAIN), int(n_quality)))]


def week_profile(plan: dict, first_monday: str | None = None) -> list[dict]:
    """Per plan week, from `first_monday` (ISO) on: planned quality workouts, intensity slider level
    (the week's own, otherwise the plan's) and recovery flag. Read from the generated plan, so that every
    setting that changes the workouts (plan-wide or weekly slider, quality count, edits) moves the estimate."""
    level, per_week = int(plan.get("adjust") or 0), plan.get("week_adjust") or {}
    return [{
        "quality": sum(1 for d in w["days"] for s in d["sessions"] if s["kind"] in QUALITY_KINDS),
        "adjust": int(per_week.get(w["monday"], level)),
        "recovery": bool(w.get("recovery_week")),
    } for w in plan["weeks"] if (first_monday is None or w["monday"] >= first_monday)
        and (not plan.get("season_plan") or w.get("part") == plan["season_plan"]["main"])]


def _training_factors(profile: list[dict] | None, training_weeks: int, adjust: int) -> tuple[float, float, float]:
    """Mean (quality factor, slider factor, workouts per week) over the training weeks.
    Without a profile (inputs stored earlier): reference quality and the plan-wide slider."""
    rows = (profile or [])[:training_weeks]
    if not rows:
        return 1.0, ADJUST_GAIN[max(-2, min(2, int(adjust or 0)))], float(REFERENCE_QUALITY)
    n = len(rows)
    q = sum(1.0 if r["recovery"] else quality_gain(r["quality"]) for r in rows) / n
    a = sum(ADJUST_GAIN[max(-2, min(2, int(r["adjust"])))] for r in rows) / n
    return q, a, sum(r["quality"] for r in rows if not r["recovery"]) / max(1, sum(1 for r in rows if not r["recovery"]))


def _phi(x: float) -> float:
    """Cumulative distribution function of the standard normal distribution."""
    return 0.5 * (1 + math.erf(x / math.sqrt(2)))


def _pct(x: float) -> str:
    """Readable MAS share: 0.825 -> "82.5 %", 0.85 -> "85 %"."""
    return f"{x * 100:.1f}".replace(".0", "") + " %"


def success_estimate(
    *, goal: str, distance_km: float | None, target_s: int, current_vdot: float,
    weeks: int, weekly_km: float, planned_km: float | None = None, taper_weeks: int | None = None,
    longest_road_run_km: float | None = None, planned_longest_km: float | None = None, adjust: int = 0,
    planned_done_weeks: int = 0, fraction_now: float | None = None, fraction_end: float | None = None,
    profile: list[dict] | None = None,
) -> dict:
    """Indicative probability of achieving `target_s` over the distance on race day.
    `planned_km`: weekly volume planned at the core of the prep; `taper_weeks`: taper duration
    of the plan (TAPER_WEEKS by default). `longest_road_run_km`: longest road run of
    the history (marathon discount if < MARATHON_HISTORY_KM; ignored if None); `planned_longest_km`:
    longest run of the plan, which fills this gap if it reaches MARATHON_HISTORY_KM;
    `planned_done_weeks`: core prep weeks already run (actuals in `planned_km`);
    `fraction_now`: share of MAS sustainable today (app.fitness.endurance; None: inputs
    stored earlier, derived from the current volume only); `fraction_end`: share of MAS targeted on
    race day, set by the user (None: that of the distance); `profile`: per remaining week, quality workouts and
    slider level (week_profile; None: 2 quality per week and the plan-wide `adjust`)."""
    if not distance_km or is_trail_goal(goal) or distance_km > ESTIMATE_MAX_KM:
        return {"available": False,
                "reason": "No road time equivalence for trail and ultra (see the trail estimate): the time depends mostly on elevation gain and "
                          "terrain."}

    end = en.end_fraction(goal, fraction_end)
    if fraction_now is None:
        fraction_now = en.predict(goal, weekly_km, en.LONG_NEED_KM.get(goal), fraction_end)["predicted"]
    target_mas = distance_km / target_s * 3600 / end
    target_vdot = vdot_from_mas(target_mas)
    training_weeks = max(weeks - (taper_weeks or TAPER_WEEKS), 0)
    factors = []

    per_week = gain_per_week(current_vdot)
    quality_factor, slider_factor, quality_per_week = _training_factors(profile, training_weeks, adjust)
    gain = min(per_week * training_weeks, current_vdot * MAX_GAIN_SHARE) * quality_factor * slider_factor
    current_mas, expected_mas = mas_kmh(current_vdot), mas_kmh(current_vdot + gain)
    factors.append(f"MAS: {training_weeks} useful wk, +{expected_mas - current_mas:.1f} km/h expected "
                   f"(fixed rule {per_week:g} VDOT/wk, cap {MAX_GAIN_SHARE:.0%})")
    factors.append(f"Quality workouts: {quality_per_week:.1f}/wk planned (reference {REFERENCE_QUALITY}), "
                   f"progression × {quality_factor:.2f}"
                   + (f"; intensity sliders × {slider_factor:.2f}" if slider_factor != 1 else ""))

    need_km = en.VOLUME_NEED_KM.get(goal, 55)
    volume, volume_label = (planned_km, "core prep") if planned_km else (weekly_km, "current volume")
    if planned_km and planned_done_weeks:
        volume_label += f", {planned_done_weeks} wk run"
    fraction = en.expected_fraction(goal, fraction_now, training_weeks, volume, fraction_end)
    factors.append(f"Endurance: {_pct(fraction_now)} of MAS sustainable today, {_pct(fraction)} expected "
                   f"(target {_pct(end)}; {volume_label} {volume:.0f} km/wk, guide {need_km})")

    no_long_run = goal == "marathon" and longest_road_run_km is not None and longest_road_run_km < MARATHON_HISTORY_KM
    if no_long_run and (planned_longest_km or 0) < MARATHON_HISTORY_KM:
        cut = fraction * NO_MARATHON_HISTORY_PENALTY
        fraction -= cut
        factors.append(f"No run ≥ {MARATHON_HISTORY_KM} km (max {longest_road_run_km:.0f}): "
                       f"-{cut * 100:.1f} pt of sustainable MAS")
    elif no_long_run:
        factors.append(f"Long run up to {planned_longest_km:.0f} km in the plan: no marathon discount")

    # expected speed scaled to the end share: VDOT comparable to that of the target MAS
    effective_vdot = vdot_from_mas(expected_mas * fraction / end)
    # the uncertainty stops growing when the planned gain is capped: otherwise a very long prep
    # (gain blocked, uncertainty rising) would lower the probability
    capped_weeks = min(training_weeks, current_vdot * MAX_GAIN_SHARE / per_week)
    sigma = 1.2 + 0.08 * capped_weeks
    probability = _phi((effective_vdot - target_vdot) / sigma)
    pct = round(probability * 100)
    verdict = "realistic" if pct >= 70 else "ambitious" if pct >= 40 else "very ambitious" if pct >= 15 else "out of reach"
    return {
        "available": True,
        "probability_pct": max(1, min(99, pct)),
        "verdict": verdict,
        "target_mas": round(target_mas, 1),
        "current_mas": round(current_mas, 1),
        "expected_mas": round(expected_mas, 1),
        "mas_gain_needed": round(target_mas - current_mas, 1),
        "fraction_now": round(fraction_now, 3),
        "fraction_end": end,
        "fraction_expected": round(fraction, 3),
        "predicted_now_s": round(distance_km / (current_mas * fraction_now) * 3600),
        "factors": factors,
        "quality_per_week": round(quality_per_week, 1),
        "quality_factor": round(quality_factor, 2),
        "slider_factor": round(slider_factor, 2),
        "inputs": {"goal": goal, "distance_km": distance_km, "target_s": target_s, "current_vdot": current_vdot,
                   "weeks": weeks, "weekly_km": weekly_km, "planned_km": planned_km, "taper_weeks": taper_weeks,
                   "longest_road_run_km": longest_road_run_km, "planned_longest_km": planned_longest_km,
                   "adjust": adjust, "planned_done_weeks": planned_done_weeks, "fraction_now": fraction_now,
                   "fraction_end": fraction_end, "profile": profile},
        "intensity_note": (f"Intensity sliders (plan and weeks): planned progression × {slider_factor:.2f}"
                           if slider_factor != 1 else None),
    }
