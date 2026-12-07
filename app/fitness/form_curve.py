"""Fitness / fatigue curve (Load tab): CTL, ATL and TSB of the Banister / Coggan model.

- CTL (fitness): exponential average of the daily load over 42 days;
- ATL (fatigue): exponential average over 7 days;
- TSB (form) = CTL - ATL of the previous day: negative = ongoing fatigue, positive = fresh.

Daily load: app.fitness.daily_load (minutes × zone of the average HR), not the TSS of
cycling software: absolute values are not comparable with TrainingPeaks, only the
trends matter. The averages start WARMUP_DAYS before the period to converge.
"""

from datetime import date, timedelta

from sqlalchemy.orm import Session

from app.fitness.daily_load import daily_loads
from app.fitness.period import period_start_date

CTL_DAYS, ATL_DAYS = 42, 7
WARMUP_DAYS = 120
# TSB markers as a share of CTL (the in-house load does not have the TSS scale)
TSB_ZONES = (  # (lower bound in % of CTL, key, label, explanation)
    (0.10, "fresh", "Fresh", "fatigue absorbed: good time for a race or a test"),
    (-0.10, "neutral", "Balanced", "load and recovery balance out"),
    (-0.30, "productive", "Productive fatigue", "load increasing, fitness is building; keep easy days"),
    (float("-inf"), "overload", "Overload", "fatigue clearly above fitness: ease off for a few days"),
)


def _zone(tsb: float, ctl: float) -> tuple[str, str, str]:
    ratio = tsb / ctl if ctl else 0.0
    for low, key, label, text in TSB_ZONES:
        if ratio >= low:
            return key, label, text
    return TSB_ZONES[-1][1:]


def form_curve(db: Session, weeks: int, today: date) -> dict:
    """Daily CTL / ATL / TSB series over the period (calendar weeks) and today's state."""
    start = period_start_date(today, weeks)
    first = start - timedelta(days=WARMUP_DAYS)
    loads, _ = daily_loads(db, first, today)
    if not loads:
        return {"available": False}
    ka, kc = 1 - pow(2.718281828, -1 / ATL_DAYS), 1 - pow(2.718281828, -1 / CTL_DAYS)
    ctl = atl = 0.0
    series = []
    day = first
    while day <= today:
        tsb = ctl - atl  # morning form: loads up to the previous day
        load = loads.get(day, 0.0)
        ctl += (load - ctl) * kc
        atl += (load - atl) * ka
        if day >= start:
            series.append({"date": day.isoformat(), "load": round(load), "ctl": round(ctl, 1),
                           "atl": round(atl, 1), "tsb": round(tsb, 1)})
        day += timedelta(days=1)
    last = series[-1]
    key, label, text = _zone(last["tsb"], last["ctl"])
    four_weeks = next((p for p in series if p["date"] >= (today - timedelta(days=28)).isoformat()), series[0])
    return {
        "available": True,
        "series": series,
        "today": {**last, "state": key, "label": label, "text": text,
                  "ctl_change_28d": round(last["ctl"] - four_weeks["ctl"], 1)},
    }
