"""Overview, Analysis and Load tabs: aggregates, records, coach analysis and AI coach."""

from datetime import date, datetime

from fastapi import APIRouter, HTTPException
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import or_

from app.ai.coach_llm import (
    chat_stream,
    chat_system_prompt,
    generate_ai_analysis,
    llm_unavailable,
)
from app.api.deps import DbSession
from app.ai.llm_settings import active_model, installed_models, is_installed, set_model
from app.db.models import Activity
from app.fitness import cache as fitness_cache
from app.fitness import coach_settings, heat_weather, manual_races, physio_settings, race_exclusions
from app.fitness.activity_types import OVERVIEW_SPORT_TYPES, KNOWN_TYPES
from app.fitness.coach_analysis import get_coach_analysis, level_tile
from app.fitness.dashboard import get_dashboard, window_bounds
from app.fitness.form_curve import form_curve
from app.fitness.physio_auto import automatic
from app.fitness.period import clamp_weeks, history_weeks
from app.fitness.level import current_level
from app.fitness.race_prediction import predict_races, prediction_history
from app.fitness.records import get_records
from app.plan.training_week import training_week_facts
from app.strength import journal
from app.weather.cache import weather_of
from app.workouts import nutrition

router = APIRouter(prefix="/api/fitness")


@router.get("/summary")
def fitness_summary(weeks: int = 12, sport: str = "all", start: date | None = None, end: date | None = None):
    """`start` / `end`: range selected on the Overview histogram (instead of the last `weeks` weeks)."""
    return get_dashboard(weeks=weeks, sport=sport, start=start, end=end)


@router.get("/environment")
def fitness_environment(db: DbSession):
    """Effect of temperature on easy runs, read again while the weather of older runs is being fetched."""
    return {"filling": heat_weather.filling(), "environment": fitness_cache.heat_env(db, date.today())}


@router.get("/history-weeks")
def fitness_history_weeks(db: DbSession):
    """Longest period of the week slider: from the oldest activity to this week."""
    return history_weeks(db)


@router.get("/records")
def fitness_records():
    return get_records()


@router.get("/form")
def fitness_form(db: DbSession, weeks: int = 24):
    """Fitness / fatigue curve (CTL / ATL / TSB) over the period, today's state (app.fitness.form_curve)."""
    return form_curve(db, clamp_weeks(weeks), date.today())


@router.get("/prediction")
def fitness_prediction(db: DbSession):
    """Today's prediction (5 km to marathon): low / middle / high range, endurance
    corrections beyond 15 km (app.fitness.race_prediction)."""
    return predict_races(db)


@router.get("/prediction/history")
def fitness_prediction_history(db: DbSession, weeks: int = 24):
    """The same times week by week over the period, to draw one distance (app.fitness.race_prediction)."""
    return prediction_history(db, clamp_weeks(weeks))


def _coach_analysis(db: DbSession, weeks: int) -> dict:
    """Analysis of the period, plus, in the "Training comment" mode, the current week of the saved plan
    (planned vs done, app.plan.training_week): added here, the plan package depending on fitness."""
    def compute() -> dict:
        coach = get_coach_analysis(weeks=weeks)
        week = training_week_facts(db, date.today()) if coach["goal"]["mode"] == "training_comment" else None
        return {**coach, "training_week": week}
    return fitness_cache.same_moment(("coach", weeks, date.today()), compute)  # the tab asks for it twice at once: panels, AI text


@router.get("/coach")
def fitness_coach(db: DbSession, weeks: int = 8):
    # name of the local model shown in the panel on opening, before any generation
    return {**_coach_analysis(db, weeks), "llm_model": active_model()}


@router.get("/coach/llm")
def get_coach_llm():
    """Active local model and the models installed in Ollama (`models` None: server unreachable)."""
    return {"model": active_model(), "models": installed_models()}


class LlmModel(BaseModel):
    model: str


@router.put("/coach/llm")
def put_coach_llm(body: LlmModel, db: DbSession):
    """Choose the Ollama model of the analysis and the chat (must be installed). The analysis
    cache is keyed by model: switching never shows an answer written by another one."""
    models = installed_models()
    if models is None:
        raise HTTPException(503, "Ollama unreachable")
    if not is_installed(body.model, models):
        raise HTTPException(400, f"Model not installed: ollama pull {body.model}")
    return {"model": set_model(db, body.model)}


class CoachSettings(BaseModel):
    bike: bool  # workouts offered with their bike alternative


@router.get("/coach/settings")
def get_coach_settings(db: DbSession):
    return {"bike": coach_settings.bike_suggestions(db)}


@router.put("/coach/settings")
def put_coach_settings(body: CoachSettings, db: DbSession):
    """AI coach settings; the next analysis takes them into account (different facts, separate cache)."""
    return {"bike": coach_settings.set_bike_suggestions(db, body.bike)}


class PhysioSettings(BaseModel):
    """Analysis tab settings; None = original value (.env, watch, derived from runs)."""
    hr_max: int | None = Field(default=None, ge=120, le=230)
    hr_rest: int | None = Field(default=None, ge=25, le=110)
    zones: list[int] | None = None  # upper bounds of Z1 to Z4 (bpm)
    vo2max_pct: float | None = Field(default=None, ge=-30, le=30)  # calibration of the estimated VO2max
    weight_kg: float | None = Field(default=None, ge=30, le=200)


@router.get("/physio-settings")
def get_physio_settings(db: DbSession):
    return physio_settings.get(db)


@router.get("/physio-settings/auto")
def get_physio_auto(db: DbSession):
    """What the empty fields stand for, with the source of each."""
    return automatic(db)


@router.put("/physio-settings")
def put_physio_settings(body: PhysioSettings, db: DbSession):
    values = body.model_dump()
    problem = physio_settings.problem(values, automatic(db)["hr_max"])
    if problem:
        raise HTTPException(400, problem)
    return physio_settings.save(db, values)  # fitness.cache observes committed profile changes


class NutritionBody(BaseModel):
    """A planned workout (`fit` steps) or a run done (distance, time, D+)."""
    blocks: list[dict] = Field(default_factory=list, max_length=60)
    km: float | None = Field(default=None, gt=0, le=500)
    seconds: float | None = Field(default=None, gt=0, le=400_000)
    gain_m: float = Field(default=0, ge=0, le=40_000)


@router.post("/nutrition")
def nutrition_estimate(body: NutritionBody, db: DbSession):
    """Energy and carbohydrate of a run at the current level; None without a level or a duration."""
    level, weight = current_level(db), physio_settings.get(db)["weight_kg"]
    try:
        found = nutrition.estimate(level["vdot"], weight, body.blocks, body.km, body.seconds, body.gain_m) if level else None
    except (KeyError, TypeError, ValueError):
        raise HTTPException(400, "unreadable steps") from None
    return {"weight_kg": weight, "estimate": found}


@router.get("/detected-races")
def get_detected_races(db: DbSession):
    """Detected races (near-maximal efforts usable as a reference race time, only without enough runs with heart rate)."""
    return {"races": fitness_cache.detected_races(db, date.today())}


class RaceExclusion(BaseModel):
    excluded: bool


@router.put("/detected-races/{activity_id}")
def put_race_exclusion(activity_id: int, body: RaceExclusion, db: DbSession):
    """Remove (or restore) a detected race: level, plan and prediction recomputed."""
    race_exclusions.set_excluded(db, activity_id, body.excluded)
    fitness_cache.invalidate()
    return get_detected_races(db)


class ManualRace(BaseModel):
    date: date
    distance_km: float = Field(gt=0)
    time_s: float = Field(gt=0)
    name: str | None = Field(default=None, max_length=80)


@router.post("/detected-races/manual")
def add_manual_race(body: ManualRace, db: DbSession):
    """Reference race entered manually (date, distance, time): level recomputed."""
    error = manual_races.validate(body.date, body.distance_km, body.time_s, date.today())
    if error:
        raise HTTPException(400, error)
    manual_races.add(db, body.date, body.distance_km, body.time_s, body.name)
    fitness_cache.invalidate()
    return get_detected_races(db)


@router.delete("/detected-races/manual/{race_id}")
def delete_manual_race(race_id: int, db: DbSession):
    """Delete a manually entered race: level recomputed."""
    if not manual_races.delete(db, race_id):
        raise HTTPException(404, "race not found")
    fitness_cache.invalidate()
    return get_detected_races(db)


@router.get("/vo2max")
def fitness_vo2max(db: DbSession, weeks: int = 8):
    """VO2max tile alone (after a calibration change): without recomputing the whole analysis."""
    return level_tile(db, datetime.now(), clamp_weeks(weeks))


@router.get("/coach/ai")
def fitness_coach_ai(db: DbSession, weeks: int = 8, refresh: bool = False, cached_only: bool = False):
    """Separate from /coach: local inference takes from a few seconds to a minute, the
    panel must not wait. Sync route -> executed in the FastAPI threadpool.
    `refresh`: new generation even if an analysis of the same facts is cached.
    `cached_only`: tab display, never starting the model (cache only)."""
    return generate_ai_analysis(_coach_analysis(db, weeks), refresh=refresh, cached_only=cached_only)


@router.get("/coach/prompt")
def fitness_coach_prompt(db: DbSession, weeks: int = 8):
    """Chat pre-prompt for the period, shown read-only in the Analysis tab."""
    return {"prompt": chat_system_prompt(_coach_analysis(db, weeks))}


class ChatMessage(BaseModel):
    role: str
    content: str


class ChatRequest(BaseModel):
    weeks: int = 8
    messages: list[ChatMessage]


@router.post("/coach/chat")
def fitness_coach_chat(req: ChatRequest, db: DbSession):
    """Chat with the local coach, response streamed as raw text. Sync route -> threadpool,
    so the analysis computation and inference do not block the asyncio loop."""
    problem = llm_unavailable()
    if problem:
        return JSONResponse(problem, status_code=503)
    coach = _coach_analysis(db, req.weeks)
    return StreamingResponse(
        chat_stream(coach, [m.model_dump() for m in req.messages]),
        media_type="text/plain; charset=utf-8",
    )


@router.get("/recent")
def fitness_recent(db: DbSession, weeks: int = 12, sport: str = "all", start: date | None = None,
                   end: date | None = None):
    """Activities of the selected period (same window as /summary, histogram range
    included): the count shown on the map must stay consistent with the period total,
    not a fixed top-N disconnected from the week selector."""
    cutoff, window_end = window_bounds(weeks, start, end)

    query = db.query(Activity).filter(Activity.start_date_local >= cutoff, Activity.start_date_local < window_end)
    if sport in OVERVIEW_SPORT_TYPES:
        query = query.filter(Activity.type.in_(OVERVIEW_SPORT_TYPES[sport]))
    elif sport == "other":
        query = query.filter(or_(Activity.type.is_(None), Activity.type.notin_(KNOWN_TYPES)))
    rows = query.order_by(Activity.start_date_local.desc()).all()
    strength = journal.tagged_activity_ids(db, [a.id for a in rows])
    weather = weather_of(db, rows)
    activities = [
        {
            "id": a.id,
            "name": a.name,
            "type": a.type,
            "start_date_local": a.start_date_local.isoformat() if a.start_date_local else None,
            "distance_km": round((a.distance_m or 0) / 1000, 2),
            "moving_time_s": round(a.moving_time_s or 0),
            "elevation_m": round(a.total_elevation_gain or 0),
            "elevation_loss_m": round(a.elevation_loss_m) if a.elevation_loss_m is not None else None,
            "elevation_loss_source": a.elevation_loss_source,
            "average_heartrate": a.average_heartrate,
            "start_lat": a.start_lat,
            "start_lng": a.start_lng,
            "summary_polyline": a.summary_polyline or None,  # "" = FIT read, no GPS
            "weather": weather[a.id],
            "strength": a.id in strength,  # tagged as strength (Strength log, plan)
        }
        for a in rows
    ]
    return {"count": len(activities), "activities": activities}
