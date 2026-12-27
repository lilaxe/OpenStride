"""Reference level of the app: a single MAS everywhere (Analysis, Calendar, Plan, Workouts).

Level from the last runs (fallback to a reference race), corrected by the latest MAS test, then by the
calibration from the Analysis tab as the test fades. The
"Daniels" VO2max of the Analysis tab remains the HR / pace estimate, shown alongside for comparison.
"""

from datetime import date

from sqlalchemy.orm import Session

from app.fitness import physio_settings
from app.fitness.cache import fitness_reference, level_series
from app.fitness.vdot import mas_kmh, vo2max_leger


def pace_reference(db: Session, level: dict | None, record_vdot: float | None,
                   estimated: float | None) -> tuple[float | None, str | None]:
    """Same pace basis for coach suggestions, workouts and plans. Only a record still needs calibration."""
    if level:
        return level["vdot"], "level"
    if record_vdot is not None:
        return round(round(record_vdot, 1) * physio_settings.vo2max_factor(db), 1), "records"
    if estimated is not None:
        return estimated, "vo2max"
    return None, None


def current_level(db: Session, today: date | None = None) -> dict | None:
    """{"vdot", "raw_vdot", "mas", "leger", "calibration_pct", "fitness"} ; None without a level."""
    fitness = fitness_reference(db, today or date.today())
    raw = fitness.get("vdot")
    if not raw:
        return None
    factor = physio_settings.vo2max_factor(db, today)
    vdot = round(raw * factor, 1)
    mas = mas_kmh(vdot)
    return {"vdot": vdot, "raw_vdot": raw, "mas": round(mas, 1), "leger": round(vo2max_leger(mas), 1),
            "calibration_pct": round((factor - 1) * 100, 1), "fitness": fitness}


def level_history(db: Session, today: date, ends: list[date]) -> list[dict | None]:
    """Reference level at each date of `ends` (ascending): {"vdot", "mas", "leger"}, today's calibration
    setting with the share a MAS test leaves it that day, as in current_level; None on a day without a reference race."""
    factors = physio_settings.vo2max_factors(db, ends)
    out = []
    for raw, factor in zip(level_series(db, today, tuple(ends)), factors, strict=True):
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
                     "pace_at_ref_hr_anchor_s", "ref_hr", "runs", "mas_test")


def with_level_mas(vo2: dict, level: dict | None) -> dict:
    """VO2max tile of the Analysis tab: MAS and "Léger" VO2max of the reference level (same
    values as the plan and the prediction), the Daniels VO2max remaining the HR / pace estimate.
    `level_source`: where the MAS comes from (today's VDOT, its components and the calibration)."""
    if level:
        fitness = level["fitness"]
        source = {"vdot": level["vdot"], "raw_vdot": level["raw_vdot"], "calibration_pct": level["calibration_pct"],
                  **{k: fitness.get(k) for k in LEVEL_SOURCE_KEYS}}
        return {**vo2, "mas": level["mas"], "leger": level["leger"], "mas_source": "level", "level_source": source}
    return vo2
