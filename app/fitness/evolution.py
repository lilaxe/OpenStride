"""One-year evolution: same indicators recorded at several dates (today, 3,
6 and 12 months ago), to answer "have I progressed / regressed since...".

Each record covers 4 weeks ending at the target date:
- volume: running km per week;
- easy runs: median pace and HR of easy road runs (average HR in Z1-Z2,
  20 min or more, little elevation gain, neither intervals nor race). Same HR and faster pace =
  better base endurance;
- estimated VO2max (same computation as the VO2max tile, see training_status.estimate_vo2max).

Computed in Python: the AI coach only reads these numbers.
"""

from datetime import datetime, timedelta
from statistics import median

from app.db.models import Activity
from app.fitness.activity_types import WORKOUT_TYPE_INTERVALS, WORKOUT_TYPE_RACE
from app.fitness.training_status import estimate_vo2max
from app.fitness.vdot import fmt_pace_s

# (weeks before today, label); 52 weeks of history at most
POINTS = [(0, "last 4 weeks"), (13, "3 months ago"), (26, "6 months ago"), (52, "12 months ago")]
WINDOW_DAYS = 28
EASY_MIN_DURATION_S = 20 * 60
EASY_MAX_ELEVATION_M_PER_KM = 15
EASY_MIN_RUNS = 3  # below this, median pace / HR too dependent on a single run


def _is_easy(a: Activity, z2_max: float) -> bool:
    if a.type != "Run" or not (a.average_heartrate and a.moving_time_s and a.distance_m):
        return False
    if a.moving_time_s < EASY_MIN_DURATION_S or a.workout_type in (WORKOUT_TYPE_INTERVALS, WORKOUT_TYPE_RACE):
        return False
    if (a.total_elevation_gain or 0) / (a.distance_m / 1000) > EASY_MAX_ELEVATION_M_PER_KM:
        return False
    return a.average_heartrate <= z2_max


def long_term_evolution(db, runs: list[Activity], now: datetime, hr_zones: list[dict] | None) -> dict:
    """Records at each date of POINTS + differences between today and 12 months ago.
    `runs`: running activities covering at least the last 52 weeks + 4."""
    z2_max = hr_zones[1]["max"] if hr_zones and len(hr_zones) > 1 and hr_zones[1].get("max", -1) > 0 else None
    vo2_series = estimate_vo2max(db, now, POINTS[-1][0] + 1).get("series", [])

    points = []
    for weeks_ago, label in POINTS:
        end = now - timedelta(weeks=weeks_ago)
        start = end - timedelta(days=WINDOW_DAYS)
        window = [a for a in runs if a.start_date_local and start <= a.start_date_local < end]
        point = {
            "period": label,
            "km_per_week": round(sum((a.distance_m or 0) for a in window) / 1000 / (WINDOW_DAYS / 7), 1),
            "runs": len(window),
        }
        easy = [a for a in window if z2_max and _is_easy(a, z2_max)]
        if len(easy) >= EASY_MIN_RUNS:
            pace_s = median(a.moving_time_s / (a.distance_m / 1000) for a in easy)
            point["easy_runs"] = {
                "count": len(easy),
                "median_pace_s_km": round(pace_s),
                "median_pace_min_km": fmt_pace_s(pace_s),
                "median_hr_bpm": round(median(a.average_heartrate for a in easy)),
            }
        idx = len(vo2_series) - 1 - weeks_ago
        if 0 <= idx < len(vo2_series) and vo2_series[idx]["vo2max"] is not None:
            point["vo2max"] = vo2_series[idx]["vo2max"]
        points.append(point)

    return {"available": any(p["runs"] for p in points), "points": points,
            "vs_12_months": _compare(points[0], points[-1])}


def _compare(now_p: dict, old_p: dict) -> dict | None:
    """Differences today - 12 months ago, signed; pace in s/km (negative = faster)."""
    out = {}
    if old_p["runs"]:
        out["km_per_week"] = round(now_p["km_per_week"] - old_p["km_per_week"], 1)
    f_now, f_old = now_p.get("easy_runs"), old_p.get("easy_runs")
    if f_now and f_old:
        out["easy_pace_s_km"] = f_now["median_pace_s_km"] - f_old["median_pace_s_km"]
        out["easy_hr_bpm"] = f_now["median_hr_bpm"] - f_old["median_hr_bpm"]
        out["easy_run_reading"] = _easy_verdict(out["easy_pace_s_km"], out["easy_hr_bpm"])
    if now_p.get("vo2max") is not None and old_p.get("vo2max") is not None:
        out["vo2max"] = round(now_p["vo2max"] - old_p["vo2max"], 1)
    return out or None


def _easy_verdict(d_pace_s: int, d_hr: int) -> str:
    """Qualitative reading: faster at equal or lower HR = better, etc. (thresholds: 5 s/km, 3 bpm)."""
    faster, slower = d_pace_s <= -5, d_pace_s >= 5
    lower, higher = d_hr <= -3, d_hr >= 3
    if (faster and not higher) or (lower and not slower):
        return "easy runs better than a year ago (faster and/or lower heart rate)"
    if (slower and not lower) or (higher and not faster):
        return "easy runs worse than a year ago (slower and/or higher heart rate)"
    if faster and higher:
        return "easy runs faster but higher heart rate: inconclusive comparison"
    if slower and lower:
        return "easy runs slower but lower heart rate: run more easily"
    return "easy runs comparable to a year ago"
