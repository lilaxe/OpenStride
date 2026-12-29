"""Routes shared by all sources: connection status, sync, activity list."""

import json
import logging
import threading
from datetime import datetime, timezone
from typing import Literal

import requests
from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, Field
from sqlalchemy.exc import OperationalError

from app import sources
from app.api.deps import DbSession
from app.config import ATHLETE_NAME, ATHLETE_PHOTO_URL
from app.db.models import Activity, ActivityFeedback, SavedPlan
from app.fitness import cache as fitness_cache
from app.fitness.elevation import backfill_losses, estimable, set_choice
from app.fitness.activity_category import category_of, set_category
from app.fitness.activity_detail import activity_detail
from app.fitness.activity_playback import activity_playback
from app.fitness.activity_types import RUN_TYPES
from app.fitness import mas_test, mas_test_activity
from app.fitness.run_type import run_type_info
from app.fitness.streams_cache import stored_altitude
from app.garmin.client import GarminAuthError
from app.imports.service import import_upload
from app.plan.saved import follow_all_in_background
from app.sources import sync_progress
from app.sources.deadline import deadline as source_deadline
from app.sources.sync_state import (
    DEFAULT_FIRST_SYNC_WEEKS,
    IMPORT_SOURCE,
    history_start,
    is_first_sync,
    last_sync,
    set_history_weeks,
)
from app.tracks import activity_climb
from app.wellness.service import sync_wellness

log = logging.getLogger(__name__)

router = APIRouter(prefix="/api")

# Maximum duration of a sync (activities, then health): beyond it, clean stop with a message
# (see app.sources.deadline); the interface gives up on its side a little later.
SYNC_DEADLINE_S = 240
# Only one sync at a time: a second one (another window, a retry after the interface gave up
# while the server finishes the first) collided with the writes of the first
# (locked database) and ended in error.
_sync_lock = threading.Lock()
# Settings to check when a source refuses its credentials
AUTH_SETTINGS = {"garmin": "GARMIN_API_KEY"}


def _athlete(source) -> dict:
    """Source profile, name / photo replaced by ATHLETE_NAME / ATHLETE_PHOTO_URL if they
    are set in private/.env. A name set without a photo drops the source photo (initials shown): the profile
    is replaced as a whole, e.g. "Demo Runner" on the demo database never shows the account owner's photo."""
    athlete = source.athlete() or {"athlete_id": None, "firstname": None, "lastname": None, "profile_picture": None}
    if ATHLETE_NAME:
        athlete.update(firstname=ATHLETE_NAME, lastname=None, profile_picture=None)
    if ATHLETE_PHOTO_URL:
        athlete["profile_picture"] = ATHLETE_PHOTO_URL
    return athlete


@router.get("/source/status")
def source_status():
    """Configured source, connection, displayed profile and last sync date."""
    source = sources.current()
    connected = source.is_connected()
    return {
        "source": source.NAME,
        "connected": connected,
        "hint": None if connected else source.connect_hint(),
        "athlete": _athlete(source) if connected else None,
        "last_sync": last_sync(),
        "first_sync": is_first_sync(),
        "default_weeks": DEFAULT_FIRST_SYNC_WEEKS,
        "history_start": history_start(),
    }


@router.post("/sync")
def sync(db: DbSession, weeks: int | None = Query(default=None, ge=1, le=520)):
    """Activities, then health data. Saved plans are not recomputed: the Plan tab
    flags new runs and the update is done on request (versions).

    `weeks`: period to import, on any sync (the calendar button of the sidebar): it sets the start of
    the history for this and the subsequent syncs. A shorter period keeps the activities already
    imported; a longer one fetches the older ones. Any error comes back with a
    readable message (never a 500 error without detail)."""
    if not _sync_lock.acquire(blocking=False):
        raise HTTPException(409, "a sync is already running, wait a few moments")
    sync_progress.start()
    try:
        return _sync(db, weeks)
    except HTTPException:
        raise
    except requests.RequestException as e:  # network down, timeout, API error response
        log.warning("Sync: network error: %s", e)
        raise HTTPException(502, f"source unreachable or API error ({type(e).__name__}), try again") from e
    except OperationalError as e:  # database locked by another write
        log.warning("Sync: database busy: %s", e)
        raise HTTPException(503, "database busy, try again in a moment") from e
    except Exception as e:
        log.exception("Sync failed")
        raise HTTPException(500, f"unexpected error ({type(e).__name__}: {e})") from e
    finally:
        sync_progress.finish()
        _sync_lock.release()


@router.post("/import")
async def import_activities(request: Request, db: DbSession, filename: str = Query(min_length=1, max_length=255)):
    """Add activities from a file: the raw request body is a `.fit`, `.tcx` or `.gpx` file (or a `.gz` /
    `.zip` of them), `filename` its name. Works with or without a connected source; a later sync never
    deletes what is imported here. Answer: one result per activity file (imported / duplicate / error)."""
    data = await request.body()
    if not data:
        raise HTTPException(400, "empty file")
    if not _sync_lock.acquire(blocking=False):  # same lock as the sync: one writer at a time
        raise HTTPException(409, "a sync or an import is already running, wait a few moments")
    try:
        results = await run_in_threadpool(import_upload, db, filename, data)
    except OperationalError as e:
        raise HTTPException(503, "database busy, try again in a moment") from e
    finally:
        _sync_lock.release()
    imported = sum(r["status"] == "imported" for r in results)
    if imported:
        backfill_losses(db)  # D- of files without an altitude profile (estimated)
        fitness_cache.invalidate()
    return {
        "imported": imported,
        "duplicates": sum(r["status"] == "duplicate" for r in results),
        "errors": sum(r["status"] == "error" for r in results),
        "results": results,
        "last_sync": last_sync(),
        "saved_plans": db.query(SavedPlan).count(),
    }


@router.get("/sync/progress")
def sync_progress_state():
    """Running sync: new activities stored so far (polled by the interface during a long sync)."""
    return sync_progress.snapshot()


def _sync(db, weeks: int | None) -> dict:
    """Sync body (see sync)."""
    source = sources.current()
    if not source.is_connected():
        raise HTTPException(400, source.connect_hint())
    if weeks:
        set_history_weeks(weeks)
    with source_deadline(SYNC_DEADLINE_S):
        try:
            count = source.sync_activities()
        except GarminAuthError as e:  # missing, refused or revoked credentials: readable message, no 500
            raise HTTPException(401, f"{e}. Check {AUTH_SETTINGS.get(source.NAME, 'the credentials')} in private/.env.") from e
        except RuntimeError as e:  # API quota reached or sync too long
            raise HTTPException(429, str(e)) from e
        finally:
            backfill_losses(db)  # D- of the new activities (device total, else D+ flagged estimated)
            fitness_cache.invalidate()  # race times, level and history recomputed on next access
        # Health data as a complement: a failure must not fail the activity sync
        try:
            wellness_days = sync_wellness()
        except Exception as e:
            log.warning("Health data sync failed: %s", e)
            wellness_days = 0
    follow_all_in_background()  # saved plans updated from the new runs, fast first display of the plan
    plans = db.query(SavedPlan).count()
    return {"synced": count, "wellness_days": wellness_days, "last_sync": last_sync(), "saved_plans": plans}


class FeedbackBody(BaseModel):
    rpe: int | None = Field(default=None, ge=1, le=10)  # session perceived effort (Foster 2001)
    pain: bool = False  # pain during or after the workout
    vertical_m: int | None = Field(default=None, ge=0, le=10000)  # D+ of an indoor session (stairs, treadmill)


@router.put("/activities/{activity_id}/feedback")
def set_activity_feedback(activity_id: int, body: FeedbackBody, db: DbSession):
    """Feedback on a completed workout (RPE 1-10, pain, D+ of an indoor session). Only the fields sent are
    changed; a row left empty is removed."""
    if not db.get(Activity, activity_id):
        raise HTTPException(404, "activity not found")
    row = db.get(ActivityFeedback, activity_id) or ActivityFeedback(activity_id=activity_id, pain=False)
    for field in body.model_fields_set:
        setattr(row, field, getattr(body, field))
    if row.is_empty():
        if row in db:
            db.delete(row)
    else:
        row.updated_at = datetime.now()
        db.add(row)
    db.commit()
    fitness_cache.invalidate()  # weekly D+ of the Overview reads the entered vertical
    return {"activity_id": activity_id, "rpe": row.rpe, "pain": bool(row.pain), "vertical_m": row.vertical_m}


class CategoryBody(BaseModel):
    category: Literal["run", "trail", "hike", "other"] | None = None  # None: back to the type of the source


@router.put("/activities/{activity_id}/category")
def set_activity_category(activity_id: int, body: CategoryBody, db: DbSession):
    """Category of a run, hike or other session (treadmill, stairs) chosen by the athlete; kept across syncs
    (app.fitness.activity_category). Rides, swims and the other sports are not re-categorised."""
    a = db.get(Activity, activity_id)
    if a is None:
        raise HTTPException(404, "activity not found")
    if category_of(a) is None:
        raise HTTPException(422, "only a run, a hike or an other session can change category")
    set_category(a, body.category)
    a.synced_at = datetime.now(timezone.utc)  # changes the data marker: cached computations follow the new type
    db.commit()
    fitness_cache.invalidate()
    return {"activity_id": activity_id, "category": category_of(a), "category_chosen": bool(a.category_override),
            "type": a.type}


class ElevationBody(BaseModel):
    choice: Literal["profile", "track"] | None = None  # None: back to the recorded D+ and D-


def _estimable(db: DbSession, activity_id: int) -> Activity:
    a = db.get(Activity, activity_id)
    if a is None:
        raise HTTPException(404, "activity not found")
    if not estimable(a):
        raise HTTPException(422, "only an outdoor activity with a GPS start can have its D+ read again")
    return a


def _climb(gain: float | None, loss: float | None, source: str | None = "profile") -> dict:
    return {"gain_m": gain, "loss_m": loss, "loss_source": source}


@router.get("/activities/{activity_id}/elevation")
def get_elevation(activity_id: int, db: DbSession):
    """D+ and D- of the activity: as recorded, read again on its altitude profile and on the ground along its track (null
    when it cannot be read), and the one in use. Slow the first time: the profile and the tiles are downloaded."""
    a = _estimable(db, activity_id)
    found = {key: activity_climb.reading(db, a, key) for key in ("profile", "track")}
    recorded = json.loads(a.elevation_recorded_json) if a.elevation_choice else (
        a.total_elevation_gain, a.elevation_loss_m, a.elevation_loss_source)
    return {"choice": a.elevation_choice, "recorded": _climb(*recorded),
            **{key: _climb(*climb) if climb else None for key, climb in found.items()}}


@router.put("/activities/{activity_id}/elevation")
def set_elevation(activity_id: int, body: ElevationBody, db: DbSession):
    """D+ and D- used for the activity everywhere: a reading or, without `choice`, the recorded ones. Kept across syncs."""
    a = _estimable(db, activity_id)
    climb = activity_climb.reading(db, a, body.choice) if body.choice else None
    if body.choice and climb is None:
        raise HTTPException(409, "this reading is not available")
    set_choice(a, body.choice, climb, stored_altitude(a, db))
    a.synced_at = datetime.now(timezone.utc)  # changes the data marker, as for the category
    db.commit()
    fitness_cache.invalidate()
    return {"activity_id": activity_id, "elevation_choice": a.elevation_choice, "elevation_m": a.total_elevation_gain,
            "elevation_loss_m": a.elevation_loss_m, "elevation_loss_source": a.elevation_loss_source}


class MasTestBody(BaseModel):
    test: Literal["half_cooper", "cooper", "5k", "vameval", "other"] | None = None  # None: not a test
    mas_kmh: float | None = Field(default=None, ge=mas_test.MAS_RANGE[0], le=mas_test.MAS_RANGE[1])  # None: read on the recording


def _testable(db: DbSession, activity_id: int) -> Activity:
    a = db.get(Activity, activity_id)
    if a is None:
        raise HTTPException(404, "activity not found")
    if not mas_test_activity.allowed(a):
        raise HTTPException(422, "only a run can be a MAS test")
    return a


@router.get("/activities/{activity_id}/mas-test")
def get_mas_test(activity_id: int, db: DbSession):
    """MAS tests the activity can be tagged with, and the MAS its recording gives for each."""
    return mas_test_activity.options(db, _testable(db, activity_id))


@router.put("/activities/{activity_id}/mas-test")
def set_mas_test(activity_id: int, body: MasTestBody, db: DbSession):
    """Tag the activity as a MAS test (or remove the tag): the level of the app follows the test."""
    a = _testable(db, activity_id)
    problem = mas_test_activity.save(db, a, body.test, body.mas_kmh)
    if problem:
        raise HTTPException(400, problem)
    return mas_test_activity.options(db, a)


@router.get("/activities/{activity_id}/detail")
def get_activity_detail(activity_id: int, db: DbSession):
    """Activity detail (Overview tab window): summary and watch laps."""
    detail = activity_detail(db, activity_id)
    if detail is None:
        raise HTTPException(404, "activity not found")
    return detail


@router.get("/activities/{activity_id}/playback")
def get_activity_playback(activity_id: int, db: DbSession):
    """Distance, time, altitude and heart rate along the activity (flyover of the Overview map); null without a stored stream."""
    return activity_playback(db, activity_id)


@router.get("/activities")
def get_activities(db: DbSession, limit: int = 50, offset: int = 0, q: str = "", type: str = ""):
    """Most recent activities first, all sports (Database tab), paginated; `origin`: "sync" or "import".
    `q`: name contains (case ignored); `type`: activity type (Run, Ride…), all when empty."""
    query = db.query(Activity)
    if q.strip():
        # literal text: "%" and "_" typed in the search are not wildcards
        query = query.filter(Activity.name.icontains(q.strip(), autoescape=True))
    if type:
        query = query.filter(Activity.type == type)
    rows = query.order_by(Activity.start_date_local.desc()).offset(max(offset, 0)).limit(limit).all()
    tests = {id_ for (id_,) in db.query(ActivityFeedback.activity_id).filter(ActivityFeedback.mas_test.isnot(None))}
    return [
        {
            "id": a.id,
            "name": a.name,
            "type": a.type,
            "start_date_local": a.start_date_local.isoformat() if a.start_date_local else None,
            "distance_km": round((a.distance_m or 0) / 1000, 2),
            "moving_time_min": round((a.moving_time_s or 0) / 60, 1),
            "average_heartrate": a.average_heartrate,
            "total_elevation_gain": a.total_elevation_gain,
            "elevation_loss_m": a.elevation_loss_m,
            "elevation_loss_source": a.elevation_loss_source,
            "run_type": "MAS test" if a.id in tests else run_type_info(a)["label"] if a.type in RUN_TYPES else None,
            "category": category_of(a),
            "source": a.source or "strava",  # NULL = Strava (synced before Garmin was added)
            "origin": "import" if a.source == IMPORT_SOURCE else "sync",
        }
        for a in rows
    ]
