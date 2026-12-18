"""Interruption of the plan (2.0.0, V2-5.5): the declared break, its cross-training modes and causes (app.plan.interruption)."""

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from app.api.deps import DbSession
from app.plan import interruption as ir

router = APIRouter(prefix="/api/plan/interruption")


class InterruptionBody(BaseModel):
    start: str
    end: str | None = None  # empty: open-ended
    cause: str = "injury"
    allowed: list[str] = []
    note: str = ""
    expected_days: int | None = None  # open-ended: days still expected without running (default 14)


def _view(value: dict | None) -> dict:
    return {"interruption": value, "causes": list(ir.CAUSES), "open_ended_days": ir.OPEN_ENDED_DAYS,
            "modes": [{"key": k, "label": m["label"], "climbs": bool(m["gain_m_h"])} for k, m in ir.MODES.items()]}


@router.get("")
def get_interruption(db: DbSession):
    return _view(ir.load(db))


@router.put("")
def put_interruption(body: InterruptionBody, db: DbSession):
    """Declare (or replace) the interruption; refused as a whole if a field is invalid. The plans change at their next update."""
    try:
        return _view(ir.save(db, body.model_dump()))
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.delete("")
def clear_interruption(db: DbSession):
    """Interruption over: nothing declared any more."""
    ir.clear(db)
    return _view(None)
