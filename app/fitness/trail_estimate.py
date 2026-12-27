"""Trail race estimate (2.0.0, ticket V2-5.3): a time range from the runner's own trail results.

- Same ITRA category: T = race km-effort / v_ke, v_ke = km-effort per hour of the past trail results of that
  category, recency-weighted.
- Other category: Riegel-type extrapolation T2 = T1 * (E2 / E1) ** b on km-effort, with b calibrated on the
  runner's own results (log-log regression, recency-weighted); 1.15 until two results of distinct size exist.
- No trail result: from the MAS. Road time of the day over the km-effort (app.fitness.race_prediction.flat_time), by the
  same exponent beyond the marathon, plus UNTRAINED: endurance in climbs and descents is unknown, hence a wide range.
- Output: a range (not a single time), a cut-off margin when the race has a cut-off, and "finish" wording without a
  trail result nor a level.

A result is a trail race when the history has any, otherwise a long trail outing (the outings of
`app.fitness.trail_history`). Pure functions; the entry point takes the outings already extracted.
Owner's figures: Montcalm (69.3 km-effort, 6 h 19) to Hautacam
(117.2, 12 h 15) give an exponent of 1.26.
"""

import math
from datetime import date

from app.goals.races import itra_category

# [inference] Riegel's exponent for running is 1.06; trail time grows faster with km-effort (fatigue, night,
# terrain), so the default is higher; calibrated on the runner's results as soon as two exist
DEFAULT_EXPONENT = 1.15
MIN_RESULTS = 2
# [assumption] the exponent is kept within a plausible band; two results close in size do not calibrate it
EXPONENT_MIN, EXPONENT_MAX = 1.0, 1.5
MIN_LOG_SPREAD = 0.15  # ln(E_max / E_min): below it (about 16 %), the slope is noise and the default is kept
# [assumption] recency weight: halves every year
HALF_LIFE_DAYS = 365
# [assumption] uncertainty of the exponent (applied on the km-effort ratio) and of a single result (fraction of time)
EXPONENT_SPREAD_DEFAULT = 0.10
EXPONENT_SPREAD_CALIBRATED = 0.05
SAME_CATEGORY_SPREAD = 0.08
MAX_SPREAD = 0.35
# [assumption] no trail result: slower than the road time over the km-effort (climbs, descents and ground not trained); the
# fast end of the range is about that road time, the slow one 38 % above it
UNTRAINED = 1.15
LEVEL_SPREAD = 0.20
# [assumption] cut-off margin of the slow end of the range: comfortable from 15 % of the cut-off (the proposal's
# finish-goal margin), tight between 0 and 15 %, at risk beyond the cut-off
COMFORTABLE_MARGIN = 0.15


def _weight(result: dict, today: date) -> float:
    age = max((today - date.fromisoformat(result["date"])).days, 0)
    return 0.5 ** (age / HALF_LIFE_DAYS)


def results_of(outings: list[dict]) -> tuple[list[dict], str]:
    """Results usable for an estimate and their kind ("races", else "outings"): the trail races of the history, or
    its long trail outings when it holds no race. Entries without a time or a km-effort are dropped."""
    usable = [o for o in outings if o.get("elapsed_s") and o.get("km_effort")]
    races = [o for o in usable if o.get("race")]
    return (races, "races") if races else (usable, "outings")


def calibrate_exponent(results: list[dict], today: date) -> dict:
    """Riegel exponent of the runner: slope of ln(time) on ln(km-effort), recency-weighted, kept within
    [EXPONENT_MIN, EXPONENT_MAX]. Default (DEFAULT_EXPONENT, source "default") with fewer than MIN_RESULTS results
    or results of nearly the same size. Two results give the exact slope between them."""
    pts = [(math.log(r["km_effort"]), math.log(r["elapsed_s"]), _weight(r, today)) for r in results]
    if len(pts) >= MIN_RESULTS and max(x for x, _, _ in pts) - min(x for x, _, _ in pts) >= MIN_LOG_SPREAD:
        sw = sum(w for _, _, w in pts)
        mx = sum(w * x for x, _, w in pts) / sw
        my = sum(w * y for _, y, w in pts) / sw
        sxx = sum(w * (x - mx) ** 2 for x, _, w in pts)
        slope = sum(w * (x - mx) * (y - my) for x, y, w in pts) / sxx
        return {"value": round(min(max(slope, EXPONENT_MIN), EXPONENT_MAX), 2), "source": "calibrated",
                "results": len(pts)}
    return {"value": DEFAULT_EXPONENT, "source": "default", "results": len(pts)}


def cutoff_margin(low_s: float, mid_s: float, high_s: float, cutoff_h: float) -> dict:
    """Margin to the cut-off: seconds and share of the cut-off left at the middle and the slow end of the range;
    level "comfortable" (slow end >= 15 % under the cut-off), "tight" (under it) or "at_risk" (beyond)."""
    cut = cutoff_h * 3600
    margin_high = (cut - high_s) / cut
    level = "comfortable" if margin_high >= COMFORTABLE_MARGIN else "tight" if margin_high >= 0 else "at_risk"
    return {"cutoff_h": cutoff_h, "margin_mid_s": round(cut - mid_s), "margin_mid_pct": round((cut - mid_s) / cut * 100),
            "margin_slow_s": round(cut - high_s), "margin_slow_pct": round(margin_high * 100), "level": level}


def _weighted_std(values: list[float], weights: list[float]) -> float:
    sw = sum(weights)
    mean = sum(w * v for v, w in zip(values, weights, strict=True)) / sw
    return math.sqrt(sum(w * (v - mean) ** 2 for v, w in zip(values, weights, strict=True)) / sw)


def _same_category(results: list[dict], effort: float, today: date) -> tuple[float, float]:
    """(time, half-width as a fraction) from the km-effort per hour of the results of the category. The width is
    the spread of those speeds (at least SAME_CATEGORY_SPREAD, the day-to-day variation of a single result)."""
    weights = [_weight(r, today) for r in results]
    speeds = [r["km_effort"] / (r["elapsed_s"] / 3600) for r in results]
    v_ke = sum(w * v for v, w in zip(speeds, weights, strict=True)) / sum(weights)
    spread = _weighted_std([math.log(v) for v in speeds], weights) if len(speeds) > 1 else 0.0
    return effort / v_ke * 3600, max(SAME_CATEGORY_SPREAD, spread)


def _extrapolated(results: list[dict], effort: float, exponent: dict, today: date) -> tuple[float, float]:
    """(time, half-width) by T = t * (E / e) ** b from each result, combined by a geometric mean weighted by recency
    and by closeness in size. The width combines the exponent uncertainty over the size ratio of the nearest
    result and the same-category spread."""
    weights, logs = [], []
    for r in results:
        gap = abs(math.log(effort / r["km_effort"]))
        weights.append(_weight(r, today) / (1 + gap))
        logs.append(math.log(r["elapsed_s"]) + exponent["value"] * math.log(effort / r["km_effort"]))
    seconds = math.exp(sum(w * v for v, w in zip(logs, weights, strict=True)) / sum(weights))
    db = EXPONENT_SPREAD_CALIBRATED if exponent["source"] == "calibrated" else EXPONENT_SPREAD_DEFAULT
    nearest = min(abs(math.log(effort / r["km_effort"])) for r in results)
    return seconds, min(MAX_SPREAD, SAME_CATEGORY_SPREAD + db * nearest)


def _from_level(road: dict, effort: float) -> tuple[float, float]:
    """(time, half-width) from a road time `road` ({"km", "seconds"}), the longest one known up to the km-effort."""
    ratio = effort / road["km"]
    return road["seconds"] * ratio ** DEFAULT_EXPONENT * UNTRAINED, min(MAX_SPREAD, LEVEL_SPREAD + EXPONENT_SPREAD_DEFAULT * abs(math.log(ratio)))


def estimate(outings: list[dict], km_effort: float | None, today: date, cutoff_h: float | None = None,
             exponent: float | None = None, road: dict | None = None) -> dict:
    """Estimate of a trail race of `km_effort` from the trail results in `outings` (trail_history format, only those
    before `today`). `exponent`: imposed Riegel exponent (default: calibrated on the results, else 1.15). `road`: road
    time of the day (app.fitness.race_prediction.flat_time), read only without a trail result.

    Returns `available` False without a km-effort; otherwise `kind` "range" (`low_s`, `mid_s`, `high_s`, `method`
    "category" / "extrapolation" / "level", `category`, `exponent`, `results`, `basis`) or "finish" (no trail result
    nor `road`: no time, finishing is the goal), with `cutoff` (margin to the cut-off, range only) when `cutoff_h` is given."""
    if not km_effort:
        return {"available": False, "reason": "The race needs a distance and a D+ for a trail estimate."}
    category = itra_category(km_effort)
    out = {"available": True, "km_effort": km_effort, "category": category}
    past = [o for o in outings if o["date"] < today.isoformat()]
    results, basis = results_of(past)
    if not results and not road:
        return {**out, "kind": "finish", "method": "none", "results": 0, "cutoff_h": cutoff_h,
                "reason": "No trail result in the history and no MAS yet: finishing is the goal, no time is estimated."}
    cal = calibrate_exponent(results, today)
    if exponent is not None:
        cal = {"value": exponent, "source": "imposed", "results": len(results)}
    same = [r for r in results if r.get("category") == category]
    if not results:
        seconds, spread = _from_level(road, km_effort)
        method = basis = "level"
    elif same:
        seconds, spread = _same_category(same, km_effort, today)
        method = "category"
    else:
        seconds, spread = _extrapolated(results, km_effort, cal, today)
        method = "extrapolation"
    low, high = seconds / (1 + spread), seconds * (1 + spread)
    out.update(kind="range", method=method, low_s=round(low), mid_s=round(seconds), high_s=round(high),
               spread_pct=round(spread * 100), exponent=cal, results=len(results), basis=basis)
    if cutoff_h:
        out["cutoff"] = cutoff_margin(low, seconds, high, cutoff_h)
    return out
