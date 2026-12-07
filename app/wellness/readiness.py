"""Daily recovery indicator (0-100), from the night's health data.

Inspired by Garmin "Training Readiness", not the official algorithm: four classic
recovery signals, each scaled to 100 then weighted.
  - overnight HRV vs personal baseline ("balanced" bounds computed by Garmin): the
    most sensitive marker of autonomic nervous system fatigue (Plews 2013);
  - sleep: Garmin score, otherwise duration vs 8 h;
  - Body Battery on waking;
  - resting HR vs its median of the previous 30 days: +5 bpm sustained = fatigue / illness.
Missing signal (no HRV before the compatible watch...) = weight spread over the others.
"""

from datetime import date, timedelta
from statistics import median

from sqlalchemy.orm import Session

from app.db.models import DailyWellness

WEIGHTS = {"hrv": 0.35, "sleep": 0.25, "body_battery": 0.20, "resting_hr": 0.20}

# HRV: each % below the lower bound of the balanced zone removes 3 points (-10 % -> 70)
HRV_PENALTY_PER_PCT = 3
HRV_ABOVE_RANGE_SCORE = 85  # above the zone: often a rebound after a heavy load
SLEEP_TARGET_S = 8 * 3600
# Resting HR: tolerance of 1 bpm then 15 points per bpm (+3 -> 70, +5 -> 40)
RHR_TOLERANCE_BPM = 1
RHR_PENALTY_PER_BPM = 15
RHR_BASELINE_DAYS = 30
RHR_BASELINE_MIN_VALUES = 7

LEVEL_READY = 70
LEVEL_MODERATE = 45
LEVELS = {
    "ready": ("Ready", "Well recovered: a quality workout is possible."),
    "moderate": ("Partial recovery", "Easy or moderate workout, no intensity today."),
    "rest": ("Marked fatigue", "Active recovery or rest."),
}
HISTORY_DAYS = 14


def _clamp(v: float) -> float:
    return max(0.0, min(100.0, v))


def _fmt_duration(seconds: int) -> str:
    h, m = divmod(round(seconds / 60), 60)
    return f"{h}h{m:02d}"


def _hrv(row: DailyWellness) -> dict | None:
    """HRV signal: night vs balanced zone of the Garmin personal baseline."""
    if row.hrv_last_night is None or row.hrv_balanced_low is None:
        return None
    low, high, value = row.hrv_balanced_low, row.hrv_balanced_upper, row.hrv_last_night
    if value < low:
        score = _clamp(100 - (1 - value / low) * 100 * HRV_PENALTY_PER_PCT)
        note = "below your usual zone"
    elif high is not None and value > high:
        score, note = HRV_ABOVE_RANGE_SCORE, "above your usual zone"
    else:
        score, note = 100.0, "within your usual zone"
    return {"value": f"{value} ms", "note": f"{note} ({low}-{high} ms)", "score": score}


def _sleep(row: DailyWellness) -> dict | None:
    """Sleep signal: Garmin score, otherwise duration vs 8 h."""
    if not row.sleep_s:
        return None
    duration = _fmt_duration(row.sleep_s)
    if row.sleep_score is not None:
        return {"value": f"{row.sleep_score}/100", "note": f"{duration} de sommeil", "score": float(row.sleep_score)}
    return {"value": duration, "note": "duration vs 8 h", "score": _clamp(row.sleep_s / SLEEP_TARGET_S * 100)}


def _body_battery(row: DailyWellness) -> dict | None:
    if row.body_battery_max is None:
        return None
    return {"value": f"{row.body_battery_max}/100", "note": "max level of the day (≈ waking)", "score": float(row.body_battery_max)}


def _resting_hr(row: DailyWellness, previous: list[int]) -> dict | None:
    """Resting HR signal: difference from the median of the previous 30 days (`previous`)."""
    if row.resting_hr is None or len(previous) < RHR_BASELINE_MIN_VALUES:
        return None
    baseline = median(previous)
    delta = row.resting_hr - baseline
    score = 100.0 if delta <= RHR_TOLERANCE_BPM else _clamp(100 - (delta - RHR_TOLERANCE_BPM) * RHR_PENALTY_PER_BPM)
    sign = "+" if delta > 0 else ""
    return {"value": f"{row.resting_hr} bpm", "note": f"{sign}{delta:g} vs 30-day median ({baseline:g})", "score": score}


LABELS = {"hrv": "Overnight HRV", "sleep": "Sleep", "body_battery": "Body Battery", "resting_hr": "Resting HR"}


def _score_day(row: DailyWellness, rows_by_date: dict[date, DailyWellness]) -> dict | None:
    """Score of the day and detail of the signals; None without measured HRV nor sleep."""
    previous = [
        r.resting_hr
        for d in (row.date - timedelta(days=i) for i in range(1, RHR_BASELINE_DAYS + 1))
        if (r := rows_by_date.get(d)) is not None and r.resting_hr is not None
    ]
    parts = {
        "hrv": _hrv(row),
        "sleep": _sleep(row),
        "body_battery": _body_battery(row),
        "resting_hr": _resting_hr(row, previous),
    }
    available = {k: v for k, v in parts.items() if v is not None}
    # Without HRV nor sleep, resting HR / Body Battery alone say little about the night
    if "hrv" not in available and "sleep" not in available:
        return None
    total_weight = sum(WEIGHTS[k] for k in available)
    score = round(sum(v["score"] * WEIGHTS[k] for k, v in available.items()) / total_weight)
    level = "ready" if score >= LEVEL_READY else "moderate" if score >= LEVEL_MODERATE else "rest"
    return {
        "score": score,
        "level": level,
        "components": [
            {"key": k, "label": LABELS[k], "value": v["value"], "note": v["note"], "score": round(v["score"])}
            for k, v in available.items()
        ],
    }


def get_readiness(db: Session, today: date) -> dict:
    """Recovery of the day (otherwise of the previous day if the watch has not yet synced
    the night) + history of the last 14 days."""
    since = today - timedelta(days=HISTORY_DAYS + RHR_BASELINE_DAYS)
    rows = db.query(DailyWellness).filter(DailyWellness.date >= since, DailyWellness.date <= today).all()
    by_date = {r.date: r for r in rows}

    history = []
    for i in range(HISTORY_DAYS - 1, -1, -1):
        d = today - timedelta(days=i)
        day = _score_day(by_date[d], by_date) if d in by_date else None
        history.append({"date": d.isoformat(), "score": day["score"] if day else None, "level": day["level"] if day else None})

    for d in (today, today - timedelta(days=1)):
        current = _score_day(by_date[d], by_date) if d in by_date else None
        if current:
            label, advice = LEVELS[current["level"]]
            return {"available": True, "date": d.isoformat(), "is_today": d == today, "label": label, "advice": advice, **current, "history": history}
    return {"available": False, "history": history}
