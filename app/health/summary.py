"""Health tab: aggregates of daily health data (daily_wellness table) over the
period chosen with the week slider, compared with the previous period of the same length,
and series for the charts (per day up to DAILY_MAX_WEEKS, per week beyond).
"""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, timedelta
from statistics import mean

from sqlalchemy.orm import Session

from app.db.models import DailyWellness
from app.fitness.period import period_start_date

DAILY_MAX_WEEKS = 12  # beyond this, one point per day becomes unreadable: weekly averages


def _intensity(r: DailyWellness) -> int | None:
    """Intensity minutes of a day, vigorous minutes counting double (WHO / Garmin)."""
    if r.intensity_moderate_min is None and r.intensity_vigorous_min is None:
        return None
    return (r.intensity_moderate_min or 0) + 2 * (r.intensity_vigorous_min or 0)


def _hours(seconds: int | None) -> float | None:
    return seconds / 3600 if seconds is not None else None


@dataclass(frozen=True)
class Metric:
    key: str
    label: str
    unit: str
    read: Callable[[DailyWellness], float | None]
    decimals: int = 0
    better: str | None = "up"  # sens favorable : "up", "down" ou None
    day_total: bool = False  # daily total: the current, incomplete day is excluded
    scale: int = 1  # 7 = daily average scaled to the week


METRICS = [
    Metric("steps", "steps / day", "", lambda r: r.steps, day_total=True),
    Metric("sleep_h", "sleep / night", "h", lambda r: _hours(r.sleep_s), decimals=1),
    Metric("sleep_score", "sleep score", "/100", lambda r: r.sleep_score),
    Metric("resting_hr", "resting HR", "bpm", lambda r: r.resting_hr, better="down"),
    Metric("hrv", "overnight HRV", "ms", lambda r: r.hrv_last_night),
    Metric("body_battery", "Body Battery on waking", "/100", lambda r: r.body_battery_max),
    Metric("stress", "average stress", "/100", lambda r: r.stress_avg, better="down"),
    # usual target (WHO, Garmin): 150 to 300 min per week
    Metric("intensity", "intensity minutes / wk", "min", _intensity, day_total=True, scale=7),
    Metric("active_kcal", "active calories / day", "kcal", lambda r: r.active_kcal, day_total=True),
    Metric("floors", "floors / day", "", lambda r: r.floors_ascended, day_total=True),
    Metric("respiration", "overnight respiration", "/min", lambda r: r.sleep_respiration, decimals=1, better=None),
]


def _avg(rows: list[DailyWellness], read: Callable[[DailyWellness], float | None]) -> tuple[float | None, int]:
    """Average of the measured days (a day without the watch does not count as 0) and their number."""
    values = [v for r in rows if (v := read(r)) is not None]
    return (mean(values) if values else None), len(values)


def _round(value: float | None, decimals: int) -> float | int | None:
    if value is None:
        return None
    return round(value, decimals) if decimals else round(value)


def _summary(current: list[DailyWellness], previous: list[DailyWellness], today: date) -> list[dict]:
    """One row per metric: average of the period, of the previous period, difference in %."""
    complete = [r for r in current if r.date < today]
    out = []
    for m in METRICS:
        value, days = _avg(complete if m.day_total else current, m.read)
        prev, _ = _avg(previous, m.read)
        value = value * m.scale if value is not None else None
        prev = prev * m.scale if prev is not None else None
        change = round((value - prev) / prev * 100, 1) if value is not None and prev else None
        out.append({"key": m.key, "label": m.label, "unit": m.unit, "value": _round(value, m.decimals),
                    "previous": _round(prev, m.decimals), "change_pct": change, "better": m.better, "days": days})
    return out


def _point(label_day: date, rows: list[DailyWellness]) -> dict:
    """Values of a chart point (one day, or the average of the measured days of a week)."""
    def avg(read, decimals=0):
        return _round(_avg(rows, read)[0], decimals)

    return {
        "date": label_day.isoformat(),
        "steps": avg(lambda r: r.steps),
        "steps_goal": avg(lambda r: r.steps_goal),
        "deep_h": avg(lambda r: _hours(r.deep_sleep_s), 2),
        "light_h": avg(lambda r: _hours(r.light_sleep_s), 2),
        "rem_h": avg(lambda r: _hours(r.rem_sleep_s), 2),
        "awake_h": avg(lambda r: _hours(r.awake_sleep_s), 2),
        "sleep_score": avg(lambda r: r.sleep_score),
        "resting_hr": avg(lambda r: r.resting_hr, 1),
        "hrv": avg(lambda r: r.hrv_last_night),
        "hrv_low": avg(lambda r: r.hrv_balanced_low),
        "hrv_high": avg(lambda r: r.hrv_balanced_upper),
        "body_battery_max": avg(lambda r: r.body_battery_max),
        "body_battery_min": avg(lambda r: r.body_battery_min),
        "stress": avg(lambda r: r.stress_avg),
        "intensity": avg(_intensity),
    }


def _series(rows: list[DailyWellness], start: date, end: date, daily: bool) -> list[dict]:
    """Points from `start` to `end`: one per day, or one per week (Monday) as the average of the
    measured days. Days without data remain present (None values = gap in the curve)."""
    by_date = {r.date: r for r in rows}
    if daily:
        days = (end - start).days + 1
        return [_point(d, [by_date[d]] if d in by_date else [])
                for d in (start + timedelta(days=i) for i in range(days))]
    points = []
    monday = start - timedelta(days=start.weekday())
    while monday <= end:
        week = [by_date[d] for d in (monday + timedelta(days=i) for i in range(7)) if d in by_date and start <= d <= end]
        points.append(_point(monday, week))
        monday += timedelta(weeks=1)
    return points


def get_health(db: Session, weeks: int, today: date) -> dict:
    """Health data of the last `weeks` calendar weeks (current week since Monday,
    today included) for the Health tab; comparison with the previous period of the same length."""
    start = period_start_date(today, weeks)
    prev_start = start - timedelta(days=(today - start).days + 1)
    rows = (
        db.query(DailyWellness)
        .filter(DailyWellness.date >= prev_start, DailyWellness.date <= today)
        .order_by(DailyWellness.date)
        .all()
    )
    current = [r for r in rows if r.date >= start]
    previous = [r for r in rows if r.date < start]
    if not current:
        return {"available": False, "weeks": weeks}

    with_goal = [r for r in current if r.date < today and r.steps is not None and r.steps_goal]
    daily = weeks <= DAILY_MAX_WEEKS
    return {
        "available": True,
        "weeks": weeks,
        "days_measured": len(current),
        "days_total": (today - start).days + 1,
        "today": today.isoformat(),
        "granularity": "day" if daily else "week",
        "summary": _summary(current, previous, today),
        "steps_goal_days": {"reached": sum(r.steps >= r.steps_goal for r in with_goal), "total": len(with_goal)},
        "series": _series(current, start, today, daily),
    }
