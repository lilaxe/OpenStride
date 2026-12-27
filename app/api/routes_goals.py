"""Calendar tab: training mode, races (target events) and monthly calendar."""

from datetime import date, datetime
from typing import Literal

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, Field, model_validator

from app.api.deps import DbSession
from app.db.models import Activity
from app.fitness.activity_types import sport_of
from app.season.race_estimates import race_estimates
from app.goals import courses, races, service
from app.goals.modes import MODES, SELECTABLE_MODE_KEYS
from app.imports import course_file
from app.imports.parse import ImportFileError
from app.plan import race_move
from app.season import spacing
from app.season.model import Season
from app.season.race_links import backfill_races

router = APIRouter(prefix="/api/goals")


class ModeRequest(BaseModel):
    mode: str


class EventRequest(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    event_date: date
    distance_km: float | None = Field(default=None, ge=0, le=1000)
    target: str | None = Field(default=None, max_length=80)  # free text shown as entered: "sub 1h20", "finish"...
    # season attributes (app.goals.races)
    kind: Literal["road", "trail", "other"] | None = None  # None: inferred (app.goals.races.infer_kind)
    priority: Literal["A", "B", "C"]  # asked for every race (decision 3 of the 2.0.0 proposal)
    elevation_gain_m: float | None = Field(default=None, ge=0, le=30000)
    elevation_loss_m: float | None = Field(default=None, ge=0, le=30000)
    target_kind: Literal["time", "finish"] | None = None
    target_s: int | None = Field(default=None, gt=0, le=200 * 3600)
    cutoff_h: float | None = Field(default=None, gt=0, le=200)
    status: Literal["planned", "dns", "dnf"] | None = None  # outcome given by the runner; None: unchanged

    @model_validator(mode="after")
    def _trail_has_its_climb(self):
        kind = self.kind or races.infer_kind(self.name, self.distance_km, self.elevation_gain_m)
        if kind == "trail" and self.elevation_gain_m is None:
            raise ValueError("a trail race needs its elevation gain (D+)")
        if self.target_kind == "time" and not self.target_s:
            raise ValueError("a time target needs the time")
        return self

    def attrs(self) -> dict:
        return self.model_dump(exclude={"name", "event_date", "distance_km", "target", "status"})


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


@router.get("/season")
def get_season(db: DbSession):
    """Season of the planned races (today up to the last A race, 12 months) and its spacing conflicts; nothing is
    changed (the athlete decides)."""
    season = Season.from_events(service.list_events(db), date.today())
    return {"races": [{"id": r.id, "name": r.name, "date": r.date.isoformat(), "priority": r.priority,
                       "kind": r.kind, "goal": r.goal, "category": r.category} for r in season.races],
            "conflicts": [c.to_dict() for c in spacing.check(season)]}


@router.get("/estimates")
def get_estimates(db: DbSession):
    """Time estimate and experience warnings of each upcoming race (app.fitness.race_estimates)."""
    return {"estimates": race_estimates(db, service.list_events(db))}


@router.get("/moves")
def get_moves(db: DbSession):
    """Saved plans not yet in step with a race changed in Calendar, by race, with the effect of their update."""
    return {"moves": race_move.pending(db, date.today())}


@router.get("/events/{event_id}/move")
def get_move(event_id: int, day: date, db: DbSession):
    """Effect of a new race date (`day`) on the saved plans that prepare the race; nothing is changed."""
    return {"plans": race_move.forecast(db, event_id, day, date.today())}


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
    return service.add_event(db, req.name, req.event_date, req.distance_km, req.target, **req.attrs())


@router.put("/events/{event_id}")
def put_event(event_id: int, req: EventRequest, db: DbSession):
    """Edit a race: every field of the form is replaced (kind inferred again when not given)."""
    event = service.update_event(db, event_id, req.name, req.event_date, req.distance_km, req.target, **req.attrs())
    if event is None:
        raise HTTPException(status_code=404, detail="race not found")
    if req.status:
        if req.status == "dnf" and req.event_date > date.today():
            raise HTTPException(status_code=400, detail="a race to come cannot be \"not finished\"")
        service.set_status(db, event_id, req.status)
        backfill_races(db)  # back to "as planned": linked to its run again
        event = next(e for e in service.list_events(db) if e["id"] == event_id)
    return event


@router.delete("/events/{event_id}")
def remove_event(event_id: int, db: DbSession):
    if not service.delete_event(db, event_id):
        raise HTTPException(status_code=404, detail="race not found")
    return {"deleted": event_id}


@router.post("/course/read")
async def read_course(request: Request, filename: str = Query(min_length=1, max_length=255)):
    """Distance, D+ and D- of a course file (raw request body), to fill the form of a new race; nothing is stored."""
    try:
        course = await run_in_threadpool(course_file.read_file, filename, await request.body())
    except ImportFileError as e:
        raise HTTPException(400, str(e)) from e
    return {k: course[k] for k in ("distance_km", "elevation_gain_m", "elevation_loss_m")}


@router.get("/events/{event_id}/course")
def get_course(event_id: int, db: DbSession):
    """Course of a race: its file, else the track of the run of that race, else `source` null."""
    return courses.get(db, event_id)


@router.put("/events/{event_id}/course")
async def put_course(event_id: int, request: Request, db: DbSession, filename: str = Query(min_length=1, max_length=255)):
    """Attach a course file (.gpx, .tcx, .fit, .kml; raw request body) to a race; replaces the previous one."""
    try:
        read = await run_in_threadpool(course_file.read_file, filename, await request.body())
    except ImportFileError as e:
        raise HTTPException(400, str(e)) from e
    course = await run_in_threadpool(courses.save, db, event_id, filename, read)
    if course is None:
        raise HTTPException(404, "race not found")
    return course


@router.delete("/events/{event_id}/course")
def remove_course(event_id: int, db: DbSession):
    if not courses.delete(db, event_id):
        raise HTTPException(404, "no course file")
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
        days.setdefault(e["event_date"], {"km": {}, "events": []})["events"].append(e["name"] + (" (cancelled)" if e["status"] == "dns" else ""))
    return {"year": year, "days": days, "months": months}
