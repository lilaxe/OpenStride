"""Terrain profile (2.0.0, V2-4.1): means per weekday, local climbs, treadmill, stairs, mountain trips (app.terrain)."""

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from app.api.deps import DbSession
from app.plan.saved import terrain_effects
from app.plan.terrain_reach import reach
from app.plan.urban import climb_means
from app.terrain import store
from app.terrain.profile import (
    HILL_CLIMB_M, HILL_REPEATS, MEANS, MEANS_LABELS, SCENARIOS, STAIRS_CLIMB_M, default_profile, is_default, scenario_days,
)

router = APIRouter(prefix="/api/terrain")


class TerrainBody(BaseModel):
    profile: dict  # see app.terrain.profile; missing fields keep their default


def _view(profile: dict) -> dict:
    return {"profile": profile, "default": default_profile(), "is_default": is_default(profile),
            "means": [{"key": m, "label": MEANS_LABELS[m]} for m in MEANS],
            "scenarios": [{"key": k, "label": s["label"], "hint": s["hint"], "days": scenario_days(k)} for k, s in SCENARIOS.items()],
            "assumed": {"road_hills_m": HILL_CLIMB_M, "stairs_m": STAIRS_CLIMB_M, "repeats": HILL_REPEATS},
            "climb_means": climb_means(profile)}


@router.get("")
def get_terrain(db: DbSession):
    return _view(store.load(db))


@router.get("/reach")
def get_reach(db: DbSession, race: int | None = None):
    """D+ a week the plan of a trail race of Calendar (its id; the next one by default) places with the terrain as it is, outdoors only, and with each other means added."""
    return reach(db, race_id=race)


@router.get("/plans")
def get_plans(db: DbSession):
    """Effect of the current terrain on the saved trail plans built with another one (nothing is stored)."""
    return terrain_effects(db)


@router.put("")
def put_terrain(body: TerrainBody, db: DbSession):
    """Replace the profile; refused as a whole if a field is invalid."""
    try:
        return _view(store.save(db, body.profile))
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.delete("")
def reset_terrain(db: DbSession):
    """Back to a terrain that is not described."""
    return _view(store.reset(db))
