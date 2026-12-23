"""Workouts tab: library, custom workouts and preview of a workout being edited."""

from typing import Literal

from fastapi import APIRouter, HTTPException, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field, model_validator

from app.api.deps import DbSession
from app.fitness.vdot import vdot_from_mas
from app.plan.export import fit_filename
from app.workouts import service
from app.workouts.fit_export import fit_blocks, workout_fit
from app.workouts.intensities import INTENSITIES
from app.workouts.library import CATEGORIES, GOALS, LEVELS
from app.workouts.render import render_workout

router = APIRouter(prefix="/api/workouts")


class Block(BaseModel):
    """Workout block (same format as the library, see app.workouts.library)."""

    label: str | None = Field(default=None, max_length=40)
    sets: int = Field(default=1, ge=1, le=20)
    reps: int = Field(default=1, ge=1, le=60)
    distance_m: float | None = Field(default=None, gt=0, le=60000)
    duration_s: float | None = Field(default=None, gt=0, le=6 * 3600)
    intensity: str
    pct_mas: float | None = Field(default=None, ge=50, le=130)
    recovery_s: float | None = Field(default=None, ge=0, le=1800)
    recovery_m: float | None = Field(default=None, ge=0, le=5000)
    recovery_kind: Literal["jog", "walk", "static"] = "jog"
    set_recovery_s: float | None = Field(default=None, ge=0, le=1800)
    note: str | None = Field(default=None, max_length=80)

    @model_validator(mode="after")
    def _check(self):
        if self.intensity not in INTENSITIES:
            raise ValueError("unknown intensity")
        if (self.distance_m is None) == (self.duration_s is None):
            raise ValueError("a block has either a distance or a duration")
        return self


class WorkoutRequest(BaseModel):
    """Custom workout sent by the Workouts tab editor."""

    name: str = Field(min_length=1, max_length=80)
    category: str
    description: str | None = Field(default=None, max_length=400)
    blocks: list[Block] = Field(min_length=1, max_length=40)

    @model_validator(mode="after")
    def _check(self):
        if self.category not in CATEGORIES:
            raise ValueError("unknown category")
        return self


def _blocks(req: WorkoutRequest) -> list[dict]:
    return [b.model_dump(exclude_none=True) for b in req.blocks]


@router.get("")
def get_workouts(db: DbSession, vo2: float | None = None, mas: float | None = None):
    """Library + custom workouts, paces computed for the reference VO2
    (default, or `vo2` / `mas` in km/h entered to simulate another fitness level)."""
    if vo2 is not None and not service.VO2_MIN <= vo2 <= service.VO2_MAX:
        raise HTTPException(status_code=400, detail="VO2max out of range")
    if mas is not None:
        if not service.MAS_MIN <= mas <= service.MAS_MAX:
            raise HTTPException(status_code=400, detail="MAS out of range")
        vo2 = vdot_from_mas(mas)
    return JSONResponse({  # plain data: the generic encoder of FastAPI took longer than the computation
        **service.workouts_payload(db, vo2),
        "categories": CATEGORIES,
        "goals": GOALS,
        "levels": LEVELS,
        "intensity_keys": [{"key": k, "label": v[0]} for k, v in INTENSITIES.items()],
    })


@router.post("/preview")
def preview_workout(req: WorkoutRequest, vo2: float = 50.0):
    """Rendering of a workout being edited, without saving it."""
    vdot = vo2 if service.VO2_MIN <= vo2 <= service.VO2_MAX else 50.0
    return render_workout({"name": req.name, "blocks": _blocks(req)}, vdot)


class FitRequest(BaseModel):
    """Workout to export to the watch: rendered blocks (Workouts tab) or `fit` of a plan workout."""
    name: str = Field(min_length=1, max_length=120)
    blocks: list[dict] = Field(min_length=1, max_length=60)
    date: str | None = Field(default=None, max_length=10)  # scheduled day (plan workout), in the file name


@router.post("/fit")
def export_fit(req: FitRequest):
    """.fit "workout" file of a workout (to copy onto the Garmin watch, GARMIN/NewFiles)."""
    data = workout_fit(req.name, fit_blocks({"blocks": req.blocks}))
    if not data:
        raise HTTPException(400, "workout cannot be exported (no structured step, or too many steps for the watch)")
    return Response(data, media_type="application/octet-stream",
                    headers={"Content-Disposition": f'attachment; filename="{fit_filename(req.name, req.date)}"'})


@router.post("/custom")
def post_custom(req: WorkoutRequest, db: DbSession):
    return service.add_custom(db, req.name, req.category, req.description, _blocks(req))


@router.delete("/custom/{workout_id}")
def remove_custom(workout_id: int, db: DbSession):
    if not service.delete_custom(db, workout_id):
        raise HTTPException(status_code=404, detail="workout not found")
    return {"deleted": workout_id}
