"""Goals tab: training mode, races (target events) and monthly calendar."""

from datetime import date, datetime

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app.api.deps import DbSession
from app.db.models import Activity
from app.fitness.activity_types import sport_of
from app.goals import service
from app.goals.modes import MODES, SELECTABLE_MODE_KEYS

router = APIRouter(prefix="/api/goals")


class ModeRequest(BaseModel):
    mode: str


class EventRequest(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    event_date: date
    distance_km: float | None = Field(default=None, ge=0, le=1000)
    target: str | None = Field(default=None, max_length=80)  # texte libre : "sub 1h20", "finir"...


@router.get("")
def get_goals(db: DbSession):
    """Current mode, offered modes (plus the current one if not among them) and all races."""
    current = service.get_mode(db).key
    keys = SELECTABLE_MODE_KEYS if current in SELECTABLE_MODE_KEYS else (*SELECTABLE_MODE_KEYS, current)
    return {
        "mode": current,
        "modes": [{"key": k, "label": MODES[k].label, "description": MODES[k].description} for k in keys],
        "events": service.list_events(db),
    }


@router.put("/mode")
def put_mode(req: ModeRequest, db: DbSession):
    """Change the training mode (key of app.goals.modes.MODES)."""
    try:
        mode = service.set_mode(db, req.mode)
    except ValueError:
        raise HTTPException(status_code=400, detail="unknown mode") from None
    return {"mode": mode.key}


@router.post("/events")
def post_event(req: EventRequest, db: DbSession):
    return service.add_event(db, req.name, req.event_date, req.distance_km, req.target)


@router.delete("/events/{event_id}")
def remove_event(event_id: int, db: DbSession):
    if not service.delete_event(db, event_id):
        raise HTTPException(status_code=404, detail="race not found")
    return {"deleted": event_id}


def _calendar_items(db, start: datetime, end: datetime) -> dict:
    """Activities (run / ride / hike) and races between `start` (included) and `end` (excluded)."""
    rows = (
        db.query(Activity)
        .filter(Activity.start_date_local >= start, Activity.start_date_local < end)
        .order_by(Activity.start_date_local)
        .all()
    )
    activities = [
        {
            "date": a.start_date_local.date().isoformat(),
            "name": a.name,
            "sport": sport,
            "distance_km": round((a.distance_m or 0) / 1000, 1),
            "moving_time_min": round((a.moving_time_s or 0) / 60),
        }
        for a in rows
        if (sport := sport_of(a.type))  # other sports (tennis, strength...) not shown
    ]
    events = [e for e in service.list_events(db) if start.date() <= date.fromisoformat(e["event_date"]) < end.date()]
    return {"activities": activities, "events": events}


@router.get("/calendar")
def get_calendar(year: int, month: int, db: DbSession):
    """Activities (run / ride / hike) and races of a month, for the calendar grid."""
    if not (1900 <= year <= 2100 and 1 <= month <= 12):
        raise HTTPException(status_code=400, detail="invalid month")
    start = datetime(year, month, 1)
    end = datetime(year + (month == 12), month % 12 + 1, 1)  # 1st of the following month
    return {"year": year, "month": month, **_calendar_items(db, start, end)}


@router.get("/calendar/year")
def get_calendar_year(year: int, db: DbSession):
    """Year view (zoomed out): per day, km per sport and races; monthly totals."""
    if not 1900 <= year <= 2100:
        raise HTTPException(status_code=400, detail="invalid year")
    items = _calendar_items(db, datetime(year, 1, 1), datetime(year + 1, 1, 1))
    days: dict[str, dict] = {}
    months = [{"km": 0.0, "count": 0} for _ in range(12)]
    for a in items["activities"]:
        day = days.setdefault(a["date"], {"km": {}, "events": []})
        day["km"][a["sport"]] = round(day["km"].get(a["sport"], 0) + a["distance_km"], 1)
        m = months[int(a["date"][5:7]) - 1]
        m["km"] = round(m["km"] + a["distance_km"], 1)
        m["count"] += 1
    for e in items["events"]:
        days.setdefault(e["event_date"], {"km": {}, "events": []})["events"].append(e["name"])
    return {"year": year, "days": days, "months": months}
