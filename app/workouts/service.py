"""Workouts tab: reference VO2 of the paces, rendered library and custom workouts."""

import json
from datetime import datetime

from sqlalchemy.orm import Session

from app.db.models import CustomWorkout
from app.fitness import cache, physio_settings
from app.fitness.level import current_level
from app.fitness.records import best_vdot, get_records
from app.fitness.training_status import estimate_vo2max
from app.fitness.vdot import mas_kmh
from app.workouts.intensities import intensity_table
from app.workouts.library import LIBRARY
from app.workouts.render import render_workout

VO2_MIN, VO2_MAX = 25.0, 90.0
MAS_MIN, MAS_MAX = 9.0, 25.0  # km/h, equivalent of the VO2 range


def _records_vdot(db: Session) -> dict | None:
    """Highest VDOT among the best race times (same rule as the Analysis tab);
    cached as long as the data does not change (reading of all streams)."""
    return cache.cached(db, ("records_vdot",), _compute_records_vdot)


def _compute_records_vdot() -> dict | None:
    best = best_vdot(get_records()["bests"])
    if best is None:
        return None
    vdot, record = best
    return {"value": round(vdot, 1), "mas": round(mas_kmh(vdot), 1), "activity": record["name"],
            "distance_km": record["distance_km"], "date": record["date"]}


def reference_vo2(db: Session, override: float | None = None) -> dict:
    """Reference VO2 for the paces, by order of priority:
    chosen value > MAS derived from the best race times > current estimated VO2max (28 d).
    A race time includes running economy, a VO2max (especially Garmin-calibrated) often gives
    faster paces than what it justifies -> both candidates are
    returned so that the UI offers the choice."""
    vo2 = estimate_vo2max(db, datetime.now(), 8)
    estimated = vo2.get("current") if vo2.get("available") else None
    records = _records_vdot(db)
    base = {"estimated_vo2max": estimated, "records_vdot": records}

    level = current_level(db)
    if override is not None:
        value, source = round(override, 1), "manual"
    elif level:
    # reference level of the app (discounted race time + recent efficiency, × calibration): same
    # paces as the plan, same MAS as the Analysis tab and the prediction
        value, source = level["vdot"], "level"
    elif records:
    # VO2max calibration from the Analysis tab, as for the plan and the prediction
        value, source = round(records["value"] * physio_settings.vo2max_factor(db), 1), "records"
    elif estimated is not None:
        value, source = estimated, "vo2max"
    else:
        return {**base, "level": None, "value": None, "mas": None, "source": None}
    level_info = {"vdot": level["vdot"], "mas": level["mas"], "calibration_pct": level["calibration_pct"]} if level else None
    return {**base, "level": level_info, "value": value, "mas": round(mas_kmh(value), 1), "source": source}


def _custom_to_dict(row: CustomWorkout) -> dict:
    """Custom workout in the same format as the library workouts."""
    return {
        "id": f"custom-{row.id}",
        "db_id": row.id,
        "name": row.name,
        "category": row.category,
        "goals": [],
        "level": None,
        "description": row.description or "",
        "benefits": [],
        "when": "",
        "source": "Custom",
        "blocks": json.loads(row.blocks_json),
        "custom": True,
    }


def list_workouts(db: Session, vdot: float) -> list[dict]:
    """Custom workouts (most recent first) then library, rendered for the VDOT."""
    customs = db.query(CustomWorkout).order_by(CustomWorkout.created_at.desc()).all()
    return [render_workout(w, vdot) for w in [*map(_custom_to_dict, customs), *LIBRARY]]


def workouts_payload(db: Session, override: float | None = None) -> dict:
    """Workouts tab data: reference VO2, pace table, workouts."""
    ref = reference_vo2(db, override)
    if ref["value"] is None:
        return {"reference": ref, "intensities": [], "workouts": []}
    vdot = ref["value"]
    return {
        "reference": ref,
        "intensities": intensity_table(vdot),
        "workouts": list_workouts(db, vdot),
    }


def add_custom(db: Session, name: str, category: str, description: str | None, blocks: list[dict]) -> dict:
    """Save a custom workout."""
    row = CustomWorkout(
        name=name.strip(),
        category=category,
        description=(description or "").strip() or None,
        blocks_json=json.dumps(blocks, ensure_ascii=False),
        created_at=datetime.now(),
    )
    db.add(row)
    db.commit()
    return _custom_to_dict(row)


def delete_custom(db: Session, workout_id: int) -> bool:
    """Delete a custom workout; False if it does not exist."""
    row = db.get(CustomWorkout, workout_id)
    if not row:
        return False
    db.delete(row)
    db.commit()
    return True
