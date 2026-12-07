"""Split of activity time between running, cycling, hiking (and swimming / other sports if given)."""

from datetime import datetime

from app.db.models import Activity
from app.fitness.period import period_start


def cross_training(runs: list[Activity], rides: list[Activity], hikes: list[Activity], now: datetime, weeks: int,
                   window_start: datetime | None = None, swims: list[Activity] | None = None,
                   others: list[Activity] | None = None) -> dict:
    """Summary per sport over the window (run / ride / hike, plus swim / other when given) + change in hourly
    volume vs the previous window of the same length. `now`: end of the window; `window_start`:
    its start (range chosen on the histogram), otherwise `weeks` calendar weeks (fitness/period.py). Hiking
    counts as base endurance load (lots of elevation gain at low intensity)."""
    window_start = window_start or period_start(now, weeks)
    prev_start = window_start - (now - window_start)

    def block(activities: list[Activity], start: datetime, end: datetime | None = now) -> dict:
        sel = [a for a in activities if a.start_date_local >= start and (end is None or a.start_date_local < end)]
        return {
            "count": len(sel),
            "km": round(sum(a.distance_m or 0 for a in sel) / 1000, 1),
            "hours": round(sum(a.moving_time_s or 0 for a in sel) / 3600, 1),
            "elevation_m": round(sum(a.total_elevation_gain or 0 for a in sel)),
        }

    sports = {}
    groups = [("run", "Running", runs), ("ride", "Cycling", rides), ("hike", "Hiking", hikes)]
    if swims is not None:
        groups.append(("swim", "Swimming", swims))
    if others is not None:
        groups.append(("other", "Other", others))  # strength, yoga, HIIT...: time only
    for key, label, acts in groups:
        cur = block(acts, window_start)
        prev = block(acts, prev_start, window_start)
        cur["label"] = label
        cur["hours_change_pct"] = round((cur["hours"] - prev["hours"]) / prev["hours"] * 100, 1) if prev["hours"] else None
        sports[key] = cur

    total_h = sum(s["hours"] for s in sports.values())
    if total_h == 0 and not any(s["km"] for s in sports.values()):
        return {"available": False}
    return {
        "available": True,
        "sports": sports,
        "total_hours": round(total_h, 1),
        "hours_share_pct": {k: round(v["hours"] / total_h * 100, 1) if total_h else 0 for k, v in sports.items()},
    }
