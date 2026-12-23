"""Reference level of the app: a single MAS everywhere (Analysis, Calendar, Plan, Workouts).

Effective VDOT of the day (app.fitness.aerobic_fitness: reference race time discounted with age and
corrected by recent HR / pace efficiency) × VO2max calibration from the Analysis tab. The
"Daniels" VO2max of the Analysis tab remains the HR / pace estimate, shown alongside for comparison.
"""

from datetime import date

from sqlalchemy.orm import Session

from app.fitness import physio_settings
from app.fitness.cache import fitness_reference, level_series
from app.fitness.vdot import mas_kmh, vo2max_leger


def current_level(db: Session, today: date | None = None) -> dict | None:
    """{"vdot", "raw_vdot", "mas", "leger", "calibration_pct", "fitness"} ; None without a level."""
    fitness = fitness_reference(db, today or date.today())
    raw = fitness.get("vdot")
    if not raw:
        return None
    factor = physio_settings.vo2max_factor(db)
    vdot = round(raw * factor, 1)
    mas = mas_kmh(vdot)
    return {"vdot": vdot, "raw_vdot": raw, "mas": round(mas, 1), "leger": round(vo2max_leger(mas), 1),
            "calibration_pct": round((factor - 1) * 100, 1), "fitness": fitness}


def level_history(db: Session, today: date, ends: list[date]) -> list[dict | None]:
    """Reference level at each date of `ends` (ascending): {"vdot", "mas", "leger"}, same calibration as
    current_level (today's setting applied to the whole curve); None on a day without a reference race."""
    factor = physio_settings.vo2max_factor(db)
    out = []
    for raw in level_series(db, today, tuple(ends)):
        if not raw:
            out.append(None)
            continue
        vdot = round(raw * factor, 1)
        mas = mas_kmh(vdot)
        out.append({"vdot": vdot, "mas": round(mas, 1), "leger": round(vo2max_leger(mas), 1)})
    return out


# Components of today's level shown in the Analysis tab (where the MAS comes from)
LEVEL_SOURCE_KEYS = ("method", "race_label", "race_date", "race_vdot", "race_age_weeks", "aerobic_vdot",
                     "aerobic_ratio", "race_share_pct", "n_runs_current", "confidence", "pace_at_ref_hr_now_s",
                     "pace_at_ref_hr_anchor_s", "ref_hr", "runs")


def with_level_mas(vo2: dict, level: dict | None) -> dict:
    """VO2max tile of the Analysis tab: MAS and "Léger" VO2max of the reference level (same
    values as the plan and the prediction), the Daniels VO2max remaining the HR / pace estimate.
    `level_source`: where the MAS comes from (today's VDOT, its components and the calibration)."""
    if level and vo2.get("available"):
        fitness = level["fitness"]
        source = {"vdot": level["vdot"], "raw_vdot": level["raw_vdot"], "calibration_pct": level["calibration_pct"],
                  **{k: fitness.get(k) for k in LEVEL_SOURCE_KEYS}}
        return {**vo2, "mas": level["mas"], "leger": level["leger"], "mas_source": "level", "level_source": source}
    return vo2
