"""Strength tab: catalogue (muscles, equipment, levels), exercise suggestions, log."""

from datetime import date
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field

from app.api.deps import DbSession
from app.strength import journal, service

router = APIRouter(prefix="/api/strength")


@router.get("")
def get_catalog():
    """Muscles of the body chart, available equipment and levels."""
    return service.catalog()


@router.get("/suggest")
def get_suggestions(
    muscles: Annotated[list[str], Query()] = [],  # noqa: B006  (list never modified)
    equipment: Annotated[list[str], Query()] = [],  # noqa: B006
    level: str = "advanced",
):
    """Exercises, generated workout and template workouts for the selected muscles."""
    return service.suggest(muscles, equipment, level)


class StrengthLogBody(BaseModel):
    date: date
    name: str = Field(min_length=1, max_length=120)
    session_id: str | None = Field(default=None, max_length=60)
    minutes: int | None = Field(default=None, ge=1, le=300)


@router.get("/log")
def get_strength_log(db: DbSession):
    """Strength log: latest workouts and weekly total."""
    return journal.summary(db, date.today())


@router.post("/log")
def add_strength_log(body: StrengthLogBody, db: DbSession):
    return journal.add(db, body.date, body.name, body.session_id, body.minutes)


@router.delete("/log/{entry_id}")
def delete_strength_log(entry_id: int, db: DbSession):
    if not journal.delete(db, entry_id):
        raise HTTPException(404, "workout not found")
    return {"deleted": entry_id}
