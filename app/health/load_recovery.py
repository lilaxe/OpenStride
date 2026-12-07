"""Health tab: sleep and HRV crossed with training load.

1. Nights after a hard day vs after an easy or rest day: overnight HRV, resting
   HR, sleep score and Body Battery on waking, on average. The night "after" day D
   is the health row dated D+1 (Garmin dates the night to the wake-up day).
2. Weekly trend: average HRV of the week and acute / chronic load ratio
   (7 days / average of the 4 weeks) at the end of each week.

Load of a day: app.fitness.daily_load (minutes × zone of the average HR). Hard day: quality workout or detected race (app.fitness.run_type), or load
in the top quarter of the active days of the period. Easy day: load below the median,
or rest.
"""

from datetime import date, timedelta
from statistics import mean, median

from sqlalchemy.orm import Session

from app.db.models import DailyWellness
from app.fitness.daily_load import daily_loads
from app.fitness.period import period_start_date

MIN_WEEKS = 8  # minimum history: a few nights after a hard workout are not enough to compare
HARD_QUANTILE = 0.75
CHRONIC_DAYS = 28
MIN_NIGHTS = 3  # nights per group to show a comparison

# (key, label, unit, DailyWellness attribute, favourable direction: +1 higher = better)
NIGHT_METRICS = (
    ("hrv", "Overnight HRV", "ms", "hrv_last_night", 1),
    ("resting_hr", "Resting HR", "bpm", "resting_hr", -1),
    ("sleep_score", "Sleep score", "/100", "sleep_score", 1),
    ("body_battery", "Body Battery on waking", "/100", "body_battery_max", 1),
)


def _quantile(values: list[float], q: float) -> float:
    s = sorted(values)
    return s[min(len(s) - 1, int(q * len(s)))]


def _night_comparison(wellness: dict[date, DailyWellness], loads: dict[date, float], hard_runs: set[date],
                      start: date, end: date) -> dict:
    active = [v for d, v in loads.items() if start <= d <= end and v > 0]
    if len(active) < 4:
        return {"available": False}
    hard_cut, easy_cut = _quantile(active, HARD_QUANTILE), median(active)
    groups: dict[str, list[DailyWellness]] = {"hard": [], "easy": []}
    day = start
    while day <= end:
        night = wellness.get(day + timedelta(days=1))
        if night is not None:
            load = loads.get(day, 0.0)
            if day in hard_runs or load >= hard_cut:
                groups["hard"].append(night)
            elif load <= easy_cut:
                groups["easy"].append(night)
        day += timedelta(days=1)
    metrics = []
    for key, label, unit, attr, better in NIGHT_METRICS:
        hard = [getattr(n, attr) for n in groups["hard"] if getattr(n, attr) is not None]
        easy = [getattr(n, attr) for n in groups["easy"] if getattr(n, attr) is not None]
        if len(hard) < MIN_NIGHTS or len(easy) < MIN_NIGHTS:
            continue
        h, e = mean(hard), mean(easy)
        diff = h - e
        metrics.append({
            "key": key, "label": label, "unit": unit,
            "after_hard": round(h, 1), "after_easy": round(e, 1),
            "diff": round(diff, 1), "diff_pct": round(diff / e * 100, 1) if e else None,
            "worse": diff * better < 0, "n_hard": len(hard), "n_easy": len(easy),
        })
    return {"available": bool(metrics), "metrics": metrics,
            "nights_hard": len(groups["hard"]), "nights_easy": len(groups["easy"])}


def _reading(comparison: dict) -> str | None:
    """Reading sentence: effect of a hard day on the following night."""
    by_key = {m["key"]: m for m in comparison.get("metrics", [])}
    hrv, rhr = by_key.get("hrv"), by_key.get("resting_hr")
    parts = []
    if hrv and hrv["diff_pct"] is not None:
        if hrv["diff_pct"] <= -5:
            parts.append(f"your HRV drops by {abs(hrv['diff_pct']):g} % the following night")
        elif hrv["diff_pct"] >= 5:
            parts.append(f"your HRV stays high (+{hrv['diff_pct']:g} %)")
        else:
            parts.append("your HRV changes little")
    if rhr and abs(rhr["diff"]) >= 1:
        parts.append(f"your resting HR {'rises' if rhr['diff'] > 0 else 'drops'} by {abs(rhr['diff']):g} bpm")
    bb = by_key.get("body_battery")
    if bb and bb["diff_pct"] is not None and bb["diff_pct"] <= -8:
        parts.append(f"your Body Battery on waking loses {abs(bb['diff']):g} points")
    if not parts:
        return None
    text = "After a hard day, " + " and ".join(parts) + "."
    if hrv and hrv["diff_pct"] is not None and hrv["diff_pct"] <= -10:
        text += " Marked difference: allow at least one easy day after a hard workout."
    elif hrv and hrv["diff_pct"] is not None and hrv["diff_pct"] > -5:
        text += " You absorb your hard workouts well."
    return text


def _weekly_trend(wellness: dict[date, DailyWellness], loads: dict[date, float], start: date, end: date) -> list[dict]:
    """Per week (Monday): measured average HRV and acute / chronic ratio on the last day."""
    out = []
    monday = start - timedelta(days=start.weekday())
    while monday <= end:
        last = min(monday + timedelta(days=6), end)
        days = [monday + timedelta(days=i) for i in range((last - monday).days + 1)]
        hrv = [wellness[d].hrv_last_night for d in days if d in wellness and wellness[d].hrv_last_night]
        acute = sum(loads.get(last - timedelta(days=i), 0.0) for i in range(7))
        chronic = sum(loads.get(last - timedelta(days=i), 0.0) for i in range(CHRONIC_DAYS)) / (CHRONIC_DAYS / 7)
        out.append({"week": monday.isoformat(), "hrv": round(mean(hrv), 1) if hrv else None,
                    "acwr": round(acute / chronic, 2) if chronic else None, "load": round(acute)})
        monday += timedelta(weeks=1)
    return out


def load_recovery(db: Session, weeks: int, today: date) -> dict:
    """Load / recovery cross-analysis for the Health tab (MIN_WEEKS weeks minimum)."""
    span = max(weeks, MIN_WEEKS)
    start = period_start_date(today, span)
    loads, hard_runs = daily_loads(db, start - timedelta(days=CHRONIC_DAYS), today)
    rows = db.query(DailyWellness).filter(DailyWellness.date >= start, DailyWellness.date <= today).all()
    wellness = {r.date: r for r in rows}
    if not wellness:
        return {"available": False}
    comparison = _night_comparison(wellness, loads, hard_runs, start, today - timedelta(days=1))
    return {
        "available": True,
        "weeks": span,
        "comparison": comparison,
        "reading": _reading(comparison),
        "trend": _weekly_trend(wellness, loads, start, today),
    }
