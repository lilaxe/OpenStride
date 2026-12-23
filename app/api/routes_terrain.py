"""Terrain profile (2.0.0, V2-4.1): means per weekday, local climbs, treadmill, stairs, mountain trips (app.terrain)."""

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from app.api.deps import DbSession
from app.plan.urban import climb_means
from app.terrain import store
from app.terrain.profile import MEANS, MEANS_LABELS, default_profile, is_default

router = APIRouter(prefix="/api/terrain")


class TerrainBody(BaseModel):
    profile: dict  # see app.terrain.profile; missing fields keep their default


def _view(profile: dict) -> dict:
    return {"profile": profile, "default": default_profile(), "is_default": is_default(profile),
            "means": [{"key": m, "label": MEANS_LABELS[m]} for m in MEANS],
            "climb_means": climb_means(profile)}


@router.get("")
def get_terrain(db: DbSession):
    return _view(store.load(db))


@router.put("")
def put_terrain(body: TerrainBody, db: DbSession):
    """Replace the profile; refused as a whole if a field is invalid."""
    try:
        return _view(store.save(db, body.profile))
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.delete("")
def reset_terrain(db: DbSession):
    """Back to the defaults: nature terrain every day."""
    return _view(store.reset(db))
