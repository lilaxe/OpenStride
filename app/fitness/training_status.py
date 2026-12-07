"""Training status and estimated VO2max, inspired by Garmin (Firstbeat).

This is NOT the official (proprietary) algorithm: it takes up its principle, published in
the Firstbeat white papers. The status crosses two signals:
  - the VO2max trend (is fitness changing?);
  - the acute / chronic load ratio (cardio load of the last 7 days vs weekly average
    of the last 28 days, run + ride + hike, see `_combined_load_history`).

VO2max per run (HR / pace method, that of watches without a power sensor):
  - VO2 of the average pace via Daniels' equation (same basis as VDOT). Below
    COST_FLOOR_SPEED (5:00/km), O2 cost per km held constant: the equation, fitted on
    runners trained at race paces, lowers the cost per km as the pace slows
    (negative intercept), whereas it is roughly constant (~0.2 ml/kg/m, ACSM).
    Without this floor, a runner doing easy runs around 7:00/km saw their VO2max underestimated
    by ~3 points;
  - fraction of VO2max used ~= fraction of heart rate reserve (Swain & Leutholtz 1997):
    %VO2max ~= (avg HR - resting HR) / (max HR - resting HR);
  - VO2max ~= VO2 / %VO2max.
Only "clean" runs are kept (long enough, rather flat, steady endurance
effort): a hill or intervals distort the HR / pace ratio.
"""

from datetime import datetime, timedelta
from statistics import median

from app.config import HR_REST
from app.db.models import Activity
from app.fitness import physio_settings
from app.fitness.activity_types import RUN_TYPES, WORKOUT_TYPE_INTERVALS
from app.fitness.vdot import mas_kmh, vo2max_leger
from app.wellness.service import resting_hr_at, resting_hr_series

MIN_DURATION_S = 20 * 60
MAX_ELEVATION_M_PER_KM = 15
# Below this, HR responds poorly to pace (drift, walking); above, near-maximal effort.
MIN_HRR_FRACTION = 0.55
MAX_HRR_FRACTION = 0.95

WINDOW_DAYS = 28  # current VO2max = median of the estimates over this window
MIN_SAMPLES = 2
MIN_SERIES_WEEKS = 2
# Auto max HR: highest value "confirmed" by another within N bpm. An isolated peak
# (sensor artefact, e.g. 202 while the rest caps at 184) is discarded.
HR_MAX_CONFIRM_BPM = 3

# VO2max variation (ml/kg/min) below which it is considered stable: the
# HR / pace estimates are noisy, a 1-point difference is not significant.
VO2_TREND_THRESHOLD = 0.8

RATIO_OVERREACHING = 1.5
RATIO_PRODUCTIVE_MIN = 0.8
RATIO_RECOVERY_MAX = 0.6

STATUSES = {
    "productive": ("Productive", "Your current load is improving your fitness."),
    "peaking": ("Peaking", "Load decreasing and fitness increasing: ideal condition for a race."),
    "maintenance": ("Maintaining", "Your load is enough to maintain your fitness, without improving it."),
    "recovery": ("Recovery", "Light load: your body is recovering, fitness is holding."),
    "detraining": ("Detraining", "Clearly reduced load: your fitness is starting to decline."),
    "unproductive": ("Unproductive", "Adequate load but fitness declining: fatigue, sleep or recovery to monitor."),
    "overreaching": ("Overreaching", "Load well above your usual: risk of fatigue and injury."),
}


COST_FLOOR_SPEED = 200.0  # m/min (5:00/km), cf. docstring


def _daniels_vo2(speed_m_min: float) -> float:
    return -4.60 + 0.182258 * speed_m_min + 0.000104 * speed_m_min**2


def _o2_cost(speed_m_min: float) -> float:
    """VO2 (ml/kg/min) at this speed: Daniels, constant cost per km below COST_FLOOR_SPEED."""
    if speed_m_min >= COST_FLOOR_SPEED:
        return _daniels_vo2(speed_m_min)
    return _daniels_vo2(COST_FLOOR_SPEED) * speed_m_min / COST_FLOOR_SPEED


def _auto_hr_max(runs: list[Activity]) -> float | None:
    """Max HR derived from runs: highest value confirmed by another within
    HR_MAX_CONFIRM_BPM (discards an isolated sensor peak); None with fewer than 5 runs."""
    values = sorted((a.max_heartrate for a in runs if a.max_heartrate and 120 <= a.max_heartrate <= 225), reverse=True)
    if len(values) < 5:
        return None
    for hi, nxt in zip(values, values[1:], strict=False):  # pairs of neighbouring values
        if hi - nxt <= HR_MAX_CONFIRM_BPM:
            return hi
    return values[len(values) // 2]


def _run_vo2max(a: Activity, hr_max: float, hr_rest: float) -> float | None:
    """VO2max estimated on a run (HR / pace method), None if the run is not usable."""
    if not (a.average_heartrate and a.moving_time_s and a.distance_m):
        return None
    if a.moving_time_s < MIN_DURATION_S or a.workout_type == WORKOUT_TYPE_INTERVALS:
        return None
    km = a.distance_m / 1000
    if (a.total_elevation_gain or 0) / km > MAX_ELEVATION_M_PER_KM:
        return None
    hrr = (a.average_heartrate - hr_rest) / (hr_max - hr_rest)
    if not MIN_HRR_FRACTION <= hrr <= MAX_HRR_FRACTION:
        return None
    speed_m_min = a.distance_m / (a.moving_time_s / 60)
    return _o2_cost(speed_m_min) / hrr


def _median_between(samples: list[tuple[datetime, float]], start: datetime, end: datetime) -> float | None:
    vals = [v for d, v in samples if start <= d < end]
    return round(median(vals), 1) if len(vals) >= MIN_SAMPLES else None


def estimate_vo2max(db, now: datetime, weeks: int) -> dict:
    """Current VO2max (last 28 days, independent of the slider) + weekly curve over the
    selected period. Auto max HR derived from the whole history: a true effort peak
    may date from well before the displayed period."""
    series_weeks = max(weeks, MIN_SERIES_WEEKS)
    all_runs = db.query(Activity).filter(Activity.type.in_(RUN_TYPES)).all()
    hr_max_set = physio_settings.hr_max_override(db)  # Analysis tab, otherwise HR_MAX (.env)
    hr_max = hr_max_set or _auto_hr_max(all_runs)
    factor = physio_settings.vo2max_factor(db)  # calibration on the watch (%), otherwise VO2MAX_FACTOR
    history_start = now - timedelta(days=series_weeks * 7 + 2 * WINDOW_DAYS)
    runs = [a for a in all_runs if a.start_date_local and a.start_date_local >= history_start]
    if not hr_max:
        return {"available": False, "reason": "hr_max_unknown"}

    # Resting HR measured by the watch around each run (7-day median); HR_REST otherwise.
    rhr = resting_hr_series(db)
    samples = []
    for a in runs:
        v = _run_vo2max(a, hr_max, resting_hr_at(rhr, a.start_date_local.date()) or HR_REST)
        if v is not None and 25 <= v <= 90:  # guard: physiologically absurd values
            samples.append((a.start_date_local, v * factor))

    window = timedelta(days=WINDOW_DAYS)
    current = _median_between(samples, now - window, now + timedelta(days=1))
    previous = _median_between(samples, now - 2 * window, now - window)

    series = []
    for w in range(series_weeks - 1, -1, -1):
        end = now - timedelta(days=7 * w)
        series.append({"week_ending": end.date().isoformat(), "vo2max": _median_between(samples, end - window, end)})

    recent_count = sum(1 for d, _ in samples if d >= now - window)
    hr_rest_now = resting_hr_at(rhr, now.date())
    return {
        "available": current is not None,
        "reason": None if current is not None else "not_enough_recent_runs",
        "current": current,
        # same value read differently: MAS (speed at this VO2, Daniels' equation) and VO2max of
        # this MAS according to Léger (3.5 × MAS, average running economy), see app.fitness.vdot
        "mas": round(mas_kmh(current), 1) if current is not None else None,
        "leger": round(vo2max_leger(mas_kmh(current)), 1) if current is not None else None,
        "previous": previous,
        "delta": round(current - previous, 1) if current is not None and previous is not None else None,
        "recent_samples": recent_count,
        "hr_max": round(hr_max),
        "hr_max_source": "config" if hr_max_set else "auto",
        "hr_rest": round(hr_rest_now) if hr_rest_now else HR_REST,
        "hr_rest_source": "measured" if hr_rest_now else "config",
        "factor": factor,
        "series": series,
    }


def training_status(vo2: dict, latest_load: dict | None) -> dict:
    """Cross VO2max trend and load ratio (last rolling week)."""
    ratio = latest_load.get("ratio") if latest_load else None
    if ratio is None:
        return {"available": False, "reason": "insufficient_load"}

    delta = vo2.get("delta") if vo2.get("available") else None
    trend = "unknown" if delta is None else "up" if delta >= VO2_TREND_THRESHOLD else "down" if delta <= -VO2_TREND_THRESHOLD else "stable"

    if ratio > RATIO_OVERREACHING:
        key = "overreaching"
    elif ratio >= RATIO_PRODUCTIVE_MIN:
        key = {"up": "productive", "down": "unproductive"}.get(trend, "maintenance")
    elif ratio >= RATIO_RECOVERY_MAX:
        key = {"up": "peaking", "down": "detraining"}.get(trend, "maintenance")
    else:
        key = "detraining" if trend == "down" else "recovery"

    label, description = STATUSES[key]
    return {
        "available": True,
        "key": key,
        "label": label,
        "description": description,
        "load_ratio": ratio,
        "vo2_trend": trend,
        "vo2_delta": delta,
    }
