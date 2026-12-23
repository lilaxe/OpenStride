"""Tuning tab: parameters of the plan generation (app.plan.tuning), kept as overrides of the defaults."""

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel

from app.api.deps import DbSession
from app.plan import service, tuning, tuning_store, tuning_tab

router = APIRouter(prefix="/api/tuning")


class TuningBody(BaseModel):
    overrides: dict  # {key: value} or {key: {goal: value}}; the values equal to the default are dropped


def _view(overrides: dict, mas: float | None = None) -> dict:
    return {"groups": list(tuning.GROUPS), "goals": list(tuning.GOALS), "params": tuning_tab.describe(overrides),
            "matrix": tuning_tab.describe_matrix(overrides), "zones": tuning_tab.describe_zones(overrides, mas),
            "maintenance": tuning_tab.describe_types(overrides),
            "modified": len(overrides), "outside_advised": tuning_tab.outside_advised(overrides),
            "presets": [{"key": k, "label": p["label"], "hint": p["hint"]} for k, p in tuning.PRESETS.items()]}


Mas = Query(default=None, ge=8, le=26, description="MAS (km/h) in use, if imposed in the Plan tab; otherwise the estimated one")


def _mas(db, mas: float | None) -> float | None:
    return mas if mas else service.current_mas(db)


@router.get("")
def get_tuning(db: DbSession, mas: float | None = Mas):
    return _view(tuning_store.load(db), _mas(db, mas))


@router.put("")
def put_tuning(body: TuningBody, db: DbSession, mas: float | None = Mas):
    """Replace the overrides (the whole table is sent); refused as a whole if a value is invalid."""
    try:
        return _view(tuning_store.save(db, body.overrides), _mas(db, mas))
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.put("/preset/{name}")
def apply_preset(name: str, db: DbSession, mas: float | None = Mas):
    """Replace the overrides with a preset (Cautious / Default / Ambitious)."""
    preset = tuning.PRESETS.get(name)
    if preset is None:
        raise HTTPException(status_code=404, detail="Unknown preset")
    return _view(tuning_store.save(db, preset["overrides"]), _mas(db, mas))


@router.delete("")
def reset_tuning(db: DbSession, mas: float | None = Mas):
    """Back to the defaults."""
    return _view(tuning_store.save(db, {}), _mas(db, mas))
