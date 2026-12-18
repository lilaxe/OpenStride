"""Specific endurance: share of MAS sustainable over the goal distance.

Plan model: race speed = MAS × fraction. MAS gives the engine size, the fraction what
endurance (volume, long run) allows to hold of it over the distance.

- End of plan: the target time must be run at END_PCT_MAS of MAS (85 % for the half). The target
  MAS of the plan is therefore target speed ÷ END_PCT_MAS; quality workouts rise towards it.
- End share overridable (`end`, new plan setting): some runners can hold
  more (or less) than the default value; a race time can improve through this share without a MAS
  gain. It replaces END_PCT_MAS everywhere (target MAS, prediction cap, progression) and
  widens the distance range if it falls outside it.
- Today: fraction predicted from the last weeks (weekly volume, longest
  run), at most END_PCT_MAS, at least END_PCT_MAS − FRACTION_SPAN without any endurance,
  all within the distance range (RANGE_PCT_MAS).
  The user can correct it (new plan slider, same bounds): it then serves as the basis.
- Effects of today's fraction on the plan: starting race pace (current MAS ×
  fraction, rising towards the target pace at the start of the specific block) and endurance dosage
  (target peak volume raised when the gap to close is large).

Guides [INF]: fractions held in races by trained runners (10 km ~90 %, half
~85 %, marathon ~80 %; amateurs with little endurance: 5 to 10 points less). Ranges per
distance (slider bounds, fast / cautious times of the Calendar tab): 5 km 95-98 %,
10 km 88-92 %, half 75-85 %, marathon 70-85 %. App calibration, not a validated model.
"""

END_PCT_MAS = {"5k": 0.95, "10k": 0.90, "half": 0.85, "marathon": 0.80}
FRACTION_SPAN = 0.12  # without volume nor long run: end fraction − 12 points
# Range of the sustainable MAS fraction per distance (cautious, fast): bounds of the slider of the
# new plan and of the Calendar tab times; the end fraction (END_PCT_MAS) is included
RANGE_PCT_MAS = {"5k": (0.95, 0.98), "10k": (0.88, 0.92), "half": (0.75, 0.85), "marathon": (0.70, 0.85)}
# Endurance guides per distance: weekly volume (km) and longest recent run (km)
# beyond which the fraction is no longer limited
VOLUME_NEED_KM = {"5k": 25, "10k": 30, "half": 40, "marathon": 55}
LONG_NEED_KM = {"5k": 8, "10k": 12, "half": 16, "marathon": 28}
VOLUME_WEIGHT = 0.5  # share of volume in the deficit (the rest: long run)
# Plausible progression of the fraction per useful training week, at the guide volume
GAIN_PER_WEEK = 0.006
# Target peak volume raised up to +DOSE_MAX when the fraction gap equals FRACTION_SPAN
DOSE_MAX = 0.15
STEP = 0.005


def end_fraction(goal: str, override: float | None = None) -> float:
    """Share of MAS targeted on race day: `override` (set by the user), otherwise
    END_PCT_MAS of the distance."""
    return override if override else END_PCT_MAS.get(goal, END_PCT_MAS["marathon"])


def bounds(goal: str, end: float | None = None) -> tuple[float, float]:
    """Range (low, high) of the sustainable MAS fraction over the distance, widened to
    contain a set end share `end` outside the range."""
    lo, hi = RANGE_PCT_MAS.get(goal, RANGE_PCT_MAS["marathon"])
    if end:
        lo, hi = min(lo, end), max(hi, end)
    return lo, hi


def clamp(goal: str, value: float, end: float | None = None) -> float:
    lo, hi = bounds(goal, end)
    return round(min(max(value, lo), hi), 3)


def _round_step(x: float) -> float:
    return round(round(x / STEP) * STEP, 3)


def _pt(x: float) -> str:
    """Drop in MAS points: 0.009 -> "-0.9 pt"."""
    return f"-{x * 100:.1f} pt"


def predict(goal: str, weekly_km: float | None, longest_run_km: float | None, end: float | None = None) -> dict:
    """Fraction of MAS sustainable today over the distance, from recent volume and the longest
    recent run; `factors`: plain reading. `end`: set end share."""
    custom = bool(end)
    end = end_fraction(goal, end)
    vol_need, long_need = VOLUME_NEED_KM.get(goal, 55), LONG_NEED_KM.get(goal, 28)
    vol, long = weekly_km or 0.0, longest_run_km or 0.0
    vol_gap = 1 - min(vol / vol_need, 1.0)
    long_gap = 1 - min(long / long_need, 1.0)
    deficit = FRACTION_SPAN * (VOLUME_WEIGHT * vol_gap + (1 - VOLUME_WEIGHT) * long_gap)
    lo, hi = bounds(goal, end if custom else None)
    value = min(max(_round_step(end - deficit), lo), hi)
    factors = [
        f"Volume {vol:.0f} km/wk (guide {vol_need}): "
        + (_pt(FRACTION_SPAN * VOLUME_WEIGHT * vol_gap) if vol_gap else "no limit"),
        f"Longest recent run {long:.0f} km (guide {long_need}): "
        + (_pt(FRACTION_SPAN * (1 - VOLUME_WEIGHT) * long_gap) if long_gap else "no limit"),
    ]
    return {"predicted": value, "end": end, "end_default": end_fraction(goal), "end_custom": custom,
            "min": lo, "max": hi, "factors": factors}


def week_fraction(now: float, end: float, g: int, spec_start: int) -> float:
    """Race pace fraction of week `g`: from today's towards the end one,
    reached at the start of the specific block (like the quality paces)."""
    if g >= spec_start:
        return end
    return now + (end - now) * g / max(spec_start, 1)


def volume_boost(now: float, end: float) -> float:
    """Target peak volume factor: endurance to build = more volume (volume
    progression caps unchanged)."""
    gap = min(max((end - now) / FRACTION_SPAN, 0.0), 1.0)
    return 1 + DOSE_MAX * gap


def expected_fraction(goal: str, now: float, training_weeks: int, volume_km: float | None,
                      end: float | None = None) -> float:
    """Expected fraction on race day: today's + plausible progression (pro
    rata of the core prep volume below the guide), at most the end fraction (`end`: set)."""
    end = end_fraction(goal, end)
    if now >= end:
        return now
    ratio = min((volume_km or 0) / VOLUME_NEED_KM.get(goal, 55), 1.0)
    return min(end, now + GAIN_PER_WEEK * training_weeks * ratio)
