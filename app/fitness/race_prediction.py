"""Day-to-day race prediction (Calendar tab): 5 km, 10 km, half marathon, marathon.

Same model as the Plan tab (app.fitness.endurance): time = distance ÷ (MAS × share of MAS
sustainable over the distance).
- MAS: that of today's level (app.fitness.level: reference race time discounted with age and
  corrected by the HR / pace efficiency of recent runs, × VO2max calibration of the Analysis
  tab), recomputed every day.
- Estimated: share of MAS predicted today for the distance (volume of the last 4 full
  weeks, longest run of the last 30 days), the same as the "Endurance" slider
  of a new plan.
- Fast / cautious: upper / lower bounds of this slider for the distance (end-of-plan share
  + 3 points / − 15 points): what the same MAS would give with endurance at its maximum
  plausible, or without specific endurance.
Order of magnitude, not a statistical interval.
"""

from datetime import date

from sqlalchemy.orm import Session

from app.fitness.cache import training_history
from app.fitness.history import recent_running
from app.fitness.level import current_level
from app.fitness.vdot import race_time_s, mas_kmh
from app.fitness import endurance as en

DISTANCES = (("5k", "5 km", 5.0), ("10k", "10 km", 10.0), ("half", "Half", 21.0975), ("marathon", "Marathon", 42.195))


def _time_s(km: float, mas: float, fraction: float) -> int:
    return round(km / (mas * fraction) * 3600)


def predict_races(db: Session, today: date | None = None) -> dict:
    """Today's predictions: range (MAS share bounds) and predicted share per distance."""
    today = today or date.today()
    level = current_level(db, today)  # reference level × calibration from the Analysis tab
    if not level:
        return {"available": False}
    fitness, raw_vdot, vdot = level["fitness"], level["raw_vdot"], level["vdot"]
    factor = 1 + level["calibration_pct"] / 100
    mas = mas_kmh(vdot)
    recent = recent_running(db, today)  # last 4 full weeks, like the plan
    weekly_km = recent["weekly_km"]
    longest_km = training_history(db, today).get("longest_run_30d_km")  # as in the plan
    races = []
    for key, label, km in DISTANCES:
        pred = en.predict(key, weekly_km, longest_km)
        fraction = pred["predicted"]
        limited = fraction < pred["end"]
        races.append({
            "key": key, "label": label, "distance_km": km,
            "low_s": _time_s(km, mas, pred["max"]), "mid_s": _time_s(km, mas, fraction),
            "high_s": _time_s(km, mas, pred["min"]),
            "pace_s": round(3600 / (mas * fraction), 1),
            "fraction": fraction, "fraction_min": pred["min"], "fraction_max": pred["max"], "fraction_end": pred["end"],
            "corrections": [f for f in pred["factors"] if "no limit" not in f] if limited else [],
            "factors": pred["factors"],  # all terms of the estimate, for the information bubble
            "equivalent_s": round(race_time_s(vdot, km)) if limited else None,
        })
    return {
        "available": True,
        "date": today.isoformat(),
        "vdot": vdot,
        "raw_vdot": raw_vdot,
        "mas": round(mas, 1),
        "calibration_pct": round((factor - 1) * 100, 1),
        "confidence": fitness.get("confidence"),
        "method": fitness.get("method"),
        "reference": fitness.get("race_label"),
        "weekly_km": weekly_km,
        "longest_km": longest_km,
        "races": races,
    }
