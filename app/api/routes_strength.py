"""Strength tab: catalogue (muscles, equipment, levels), exercise suggestions, log."""

from datetime import date
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field, model_validator

from app.api.deps import DbSession
from app.db.models import Activity
from app.fitness.activity_types import RIDE_TYPES, RUN_TYPES
from app.plan.saved import planned_strength
from app.strength import anatomy, journal, service

router = APIRouter(prefix="/api/strength")


@router.get("")
def get_catalog():
    """Muscles of the body chart, available equipment and levels."""
    return service.catalog()


@router.get("/anatomy")
def get_anatomy():
    """Cards of the 3D anatomy: muscles, tendons, bones, movements; exercises that the body shows."""
    return {**anatomy.catalog(), "exercises": service.exercises()}


@router.get("/suggest")
def get_suggestions(
    muscles: Annotated[list[str], Query()] = [],  # noqa: B006  (list never modified)
    equipment: Annotated[list[str], Query()] = [],  # noqa: B006
    level: str = "advanced",
):
    """Exercises, generated workout and template workouts for the selected muscles."""
    return service.suggest(muscles, equipment, level)


# sets done of each exercise of a circuit
DoneSets = Annotated[dict[Annotated[str, Field(max_length=60)], Annotated[int, Field(ge=0, le=20)]], Field(max_length=20)]


class StrengthLogBody(BaseModel):
    date: date
    name: str = Field(min_length=1, max_length=120)
    session_id: str | None = Field(default=None, max_length=60)
    minutes: int | None = Field(default=None, ge=1, le=300)
    done_pct: int | None = Field(default=None, ge=1, le=100)
    done_sets: DoneSets | None = None


@router.get("/log")
def get_strength_log(db: DbSession):
    """Strength log: latest workouts and weekly total."""
    return journal.summary(db, date.today())


@router.post("/log")
def add_strength_log(body: StrengthLogBody, db: DbSession):
    return journal.add(db, body.date, body.name, body.session_id, body.minutes, body.done_pct, body.done_sets)


class StrengthPartBody(BaseModel):
    done_pct: int = Field(ge=0, le=100)
    done_sets: DoneSets | None = None

    @model_validator(mode="after")
    def zero_only_for_empty_sets(self):
        if self.done_pct == 0 and (not self.done_sets or any(self.done_sets.values())):
            raise ValueError("zero completion requires zero sets")
        return self


@router.put("/log/{entry_id}")
def set_strength_part(entry_id: int, body: StrengthPartBody, db: DbSession):
    """Part of the planned workout done."""
    entry = journal.set_part(db, entry_id, body.done_pct, body.done_sets)
    if entry is None:
        raise HTTPException(404, "workout not found")
    return entry


@router.delete("/log/{entry_id}")
def delete_strength_log(entry_id: int, db: DbSession):
    if not journal.delete(db, entry_id):
        raise HTTPException(404, "workout not found")
    return {"deleted": entry_id}


class StrengthTagBody(BaseModel):
    strength: bool
    entry_id: int | None = None  # link a manual log instead of creating another entry
    session_id: str | None = Field(default=None, max_length=60)  # workout of the plan it was
    done_pct: int | None = Field(default=None, ge=1, le=100)  # part of it done


@router.get("/activities/{activity_id}")
def get_strength_activity(activity_id: int, db: DbSession):
    """What an activity is as strength: its entry of the log (None: not strength) and the workouts planned that week."""
    activity = db.get(Activity, activity_id)
    if activity is None:
        raise HTTPException(404, "activity not found")
    day = (activity.start_date_local or activity.start_date).date()
    manual = [e for e in journal.by_dates(db, day, day).get(day.isoformat(), []) if e["activity_id"] is None]
    return {"entry": journal.of_activity(db, activity_id), "planned": planned_strength(db, day), "manual": manual}


@router.put("/activities/{activity_id}")
def tag_strength_activity(activity_id: int, body: StrengthTagBody, db: DbSession):
    """Tag or untag a synced activity as a strength workout (Overview tab): it then goes into the
    strength log and shows as done strength on its day of the plan. Runs and rides are refused:
    the plan already tracks them as such."""
    activity = db.get(Activity, activity_id)
    if activity is None:
        raise HTTPException(404, "activity not found")
    if activity.type in RUN_TYPES | RIDE_TYPES:
        raise HTTPException(400, "runs and rides cannot be tagged as strength")
    if body.strength and body.entry_id is not None:
        if not journal.link_manual(db, activity, body.entry_id):
            raise HTTPException(409, "strength entry unavailable for this activity")
        return {"activity_id": activity_id, "strength": True}
    if body.strength and body.done_pct is not None:
        journal.describe_activity(db, activity, body.session_id, body.done_pct)
        return {"activity_id": activity_id, "strength": True}
    return {"activity_id": activity_id, "strength": journal.tag_activity(db, activity, body.strength)}
