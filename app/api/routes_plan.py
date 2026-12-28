"""Plan tab: plan generated on the fly and saved plans (update on
request with preview, versions, schedule changes)."""

from datetime import date, timedelta
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Query, Response
from fastapi.responses import HTMLResponse, JSONResponse
from pydantic import BaseModel, Field, field_validator

from app.api.deps import DbSession
from app.plan import double_threshold, other_sports, plan_settings, saved, saved_edits, saved_settings
from app.plan import sessions as ss
from app.plan import print_page
from app.plan.export import plan_zip
from app.plan.generator import PLAN_GOALS
from app.plan.service import plan_payload
from app.plan.session_detail import session_detail
from app.workouts.library import LEVELS

router = APIRouter(prefix="/api/plan")


class PlanParams(BaseModel):
    """Plan settings: GET /api/plan parameters, and settings stored with a saved
    plan. Calendar race (`event_id`) or entered race (`race_date` + `race_km`)."""

    event_id: int | None = None
    goal: str | None = None  # "5k", "10k", "half", "marathon"; deduced from the distance otherwise
    runs_per_week: int | None = Field(default=None, ge=2, le=7)  # 7: 5 km / 10 km / half (6 at most otherwise)
    strength: bool = True
    strength_per_week: int | None = Field(default=None, ge=1, le=3)  # None: 2
    strength_days: str | None = Field(default=None, pattern=r"^[0-6](,[0-6]){0,2}$")  # strength days: "0,3"
    sports: str | None = Field(default=None, max_length=200)  # other sports of every week: "5:ski:180,2:tennis:90"
    target_s: int | None = Field(default=None, ge=60, le=48 * 3600)
    bike_easy: bool = False  # easy runs done by bike
    test_races: bool = True  # test races of the prep (marathon, half, 10 km), instead of the long run of a recovery week
    hours_per_week: float | None = Field(default=None, ge=1, le=25)  # bike complement up to this time
    race_date: date | None = None
    race_km: float | None = Field(default=None, gt=0, le=300)
    # attributes of an entered race (a calendar race carries its own)
    race_kind: Literal["road", "trail"] | None = None
    race_gain_m: float | None = Field(default=None, ge=0, le=30000)
    race_loss_m: float | None = Field(default=None, ge=0, le=30000)
    race_priority: Literal["A", "B", "C"] | None = None
    other_races: bool = True  # False: the plan ignores the other races of the Calendar tab
    maintenance: bool = False  # fitness maintenance plan, without a race
    maintenance_weeks: int | None = Field(default=None, ge=2, le=52)  # duration of the maintenance cycle
    long_run: bool | None = None  # False: no long run (road, maintenance); None: automatic
    start_date: date | None = None  # start of the plan if it starts later than today
    mas: float | None = Field(default=None, ge=8, le=26)  # imposed MAS (km/h): level of the paces
    adjust: int = Field(default=0, ge=-2, le=2)  # intensity slider (perceived effort), app.plan.feedback
    # quality workouts: -2 none, -1 one, 0 two (normal), +1 three (a 3rd placed on an easy run)
    quality_delta: int = Field(default=0, ge=-2, le=1)
    long_day: int | None = Field(default=None, ge=0, le=6)  # long run day (0 = Monday)
    quality_days: str | None = Field(default=None, pattern=r"^[0-6](,[0-6])?$")  # quality days: "1,3"
    easy_days: str | None = Field(default=None, pattern=r"^[0-6](,[0-6]){0,5}$")  # easy run days: "1,3,5"
    q3_day: int | None = Field(default=None, ge=0, le=6)  # day of the 3rd quality (quality_delta +1)
    endurance_pct: float | None = Field(default=None, ge=60, le=100)  # % of MAS sustainable today (slider)
    race_pct: float | None = Field(default=None, ge=60, le=100)  # % MAS targeted on race day (override)
    max_week_km: float | None = Field(default=None, ge=15, le=250)  # cap of the weekly volume (biggest week)
    # entered sector paces: "5k=3:35;easy=4:50-5:10" (app.workouts.intensities.parse_paces)
    paces: str | None = Field(default=None, max_length=300)

    @field_validator("sports")
    @classmethod
    def _known_sports(cls, value: str | None) -> str | None:
        other_sports.parse(value)
        return value or None


class SavePlanBody(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    params: PlanParams


class UpdateBody(BaseModel):
    base_version: int | None = None  # version seen in the preview (refused if the plan has changed since)
    keep: list[date] | None = Field(default=None, max_length=104)  # Mondays of the weeks left as they are; none given: those already kept

    def kept(self) -> list[str] | None:
        return None if self.keep is None else [d.isoformat() for d in self.keep]


class OptionsBody(UpdateBody):
    """Generation options of the upcoming weeks; missing field: unchanged."""
    quality_delta: int | None = Field(default=None, ge=-2, le=1)  # -2: 0, -1: 1, 0: 2, +1: 3 quality workouts
    max_week_km: float | None = Field(default=None, ge=0, le=250)  # 0: no cap
    runs: int | None = Field(default=None, ge=2, le=7)  # runs per week from the current week
    other_races: bool | None = None  # the other races of the Calendar tab placed in the plan (False: ignored)
    strength: bool | None = None  # strength sessions in the plan (False: none)
    strength_per_week: int | None = Field(default=None, ge=1, le=3)
    long_run: bool | None = None  # False: no long run in the upcoming weeks
    target_s: int | None = Field(default=None, ge=0, le=48 * 3600)  # target time of the race; 0: none

    def options(self) -> dict:
        return self.model_dump(exclude_none=True, exclude={"base_version", "keep"})


DayKind = Literal["E", "Q", "L", "T", "V", "S", "O", "rest"]


class DayOverride(BaseModel):
    """Workout wanted on a day (see app.plan.overrides)."""

    kind: DayKind
    from_: date | None = Field(default=None, alias="from")  # original date of a moved workout
    like: date | None = None  # day the content is copied from (that day keeps its workout)
    workout_id: str | None = Field(default=None, max_length=60)
    km: float | None = None
    long_variant: str | None = Field(default=None, max_length=30)  # long run format (swap, app.plan.alternatives)
    minutes: int | None = None
    sport: str | None = Field(default=None, max_length=20)  # other sport (kind "O", app.plan.other_sports)
    moved: bool | None = None  # rest on a past day whose workout was postponed (see overrides.is_moved_away)
    double: date | None = None  # change made by a double threshold of that date (app.plan.double_threshold)

    def value(self) -> dict:
        v = self.model_dump(exclude_none=True, by_alias=True)
        for key in ("from", "like", "double"):
            if key in v:
                v[key] = v[key].isoformat()
        return v


class OverridesBody(BaseModel):
    set: dict[date, DayOverride | None] = {}  # None: the day goes back to the plan
    extra: dict[date, list[DayOverride]] = {}  # extra workouts of a day (empty list: removed)
    removed: dict[date, list[Literal["S", "O"]]] = {}  # plan workouts deleted from a day (empty: restored)
    restore: list[date] = Field(default=[], max_length=7)  # back to the plan, with the days holding their workout


class AdjustBody(BaseModel):
    level: int = Field(ge=-2, le=2)  # intensity slider (perceived effort), see app.plan.feedback


class WeekSettingsBody(BaseModel):
    """Settings of a week; missing field: unchanged, explicit `null`: back to the plan."""
    monday: date
    adjust: int | None = Field(default=None, ge=-2, le=2)
    recovery: bool | None = None


class RealignBody(BaseModel):
    action: Literal["skip", "shift", "soft"]


class UnwellBody(BaseModel):
    level: int = Field(ge=-2, le=0)  # 0: mode removed
    days: int = Field(default=7, ge=1, le=14)


class QualityBody(BaseModel):
    delta: int = Field(ge=-2, le=1)


class RunsFromBody(BaseModel):
    from_: date = Field(alias="from")  # Monday of the 1st week concerned
    runs: int = Field(ge=2, le=7)


class PatternBody(BaseModel):
    from_: date = Field(alias="from")  # Monday of the first week concerned
    days: dict[Literal["0", "1", "2", "3", "4", "5", "6"], DayKind]


def _saved_plan(db, plan_id: int) -> JSONResponse:
    """Saved plan as displayed. Plain data sent as is: the walk of FastAPI through every value takes as long as the
    computation of the plan."""
    return JSONResponse(saved.load_plan(db, plan_id))


@router.get("")
def get_plan(params: Annotated[PlanParams, Query()], db: DbSession):
    """Preparation plan towards a calendar race or an entered date,
    recomputed from recent volume."""
    return JSONResponse(plan_payload(db, **params.model_dump()))


def _zip_response(payload: dict | None, all_weeks: bool) -> Response:
    """.zip archive of the workouts (app.plan.export), downloaded by the browser."""
    result = plan_zip(payload or {}, all_weeks=all_weeks)
    if result is None:
        raise HTTPException(404, "no plan to export")
    filename, data = result
    return Response(data, media_type="application/zip",
                    headers={"Content-Disposition": f'attachment; filename="{filename}"'})


class ExportParams(PlanParams):
    """Plan settings + `all_weeks` (past weeks included): a single model, otherwise FastAPI
    no longer reads the model as URL parameters."""

    all_weeks: bool = False


@router.get("/export")
def export_plan(params: Annotated[ExportParams, Query()], db: DbSession):
    """Workouts of the unsaved plan (same settings as GET /api/plan): .fit, .ics, .txt."""
    values = params.model_dump()
    all_weeks = values.pop("all_weeks")
    return _zip_response(plan_payload(db, **values), all_weeks)


ColourSet = Annotated[str, Field(pattern=r"^[a-z-]{1,30}$")]


class PrintParams(PlanParams):
    """Plan settings + colour set of the page (a set of Light paper, colors.js)."""

    colours: ColourSet = "forest"


def _print_response(payload: dict | None, colours: str) -> HTMLResponse:
    page = print_page.render(payload or {}, date.today(), colours)
    if page is None:
        raise HTTPException(404, "no plan to print")
    return HTMLResponse(page)


@router.get("/print")
def print_plan(params: Annotated[PrintParams, Query()], db: DbSession):
    """Coming weeks of a plan not saved, on one printable page."""
    values = params.model_dump()
    colours = values.pop("colours")
    return _print_response(plan_payload(db, **values), colours)


@router.get("/saved/{plan_id}/print")
def print_saved_plan(plan_id: int, db: DbSession, colours: ColourSet = "forest"):
    """Coming weeks of a saved plan, with its changes, on one printable page."""
    return _print_response(saved.load_plan(db, plan_id), colours)


@router.get("/saved/{plan_id}/export")
def export_saved_plan(plan_id: int, db: DbSession, all_weeks: bool = False):
    """Workouts of the saved plan as displayed (changes included): .fit, .ics, .txt."""
    saved.follow(db, plan_id)
    payload = saved.load_plan(db, plan_id)
    if payload is None:
        raise HTTPException(404, "plan not found")
    return _zip_response(payload, all_weeks)


@router.get("/saved")
def list_saved_plans(db: DbSession):
    return saved.list_plans(db)


@router.post("/saved")
def save_plan(body: SavePlanBody, db: DbSession):
    """Save the plan generated with these settings."""
    result = saved.create_plan(db, body.name, body.params.model_dump())
    if result is None:
        raise HTTPException(400, "plan cannot be generated with these settings")
    return result


@router.get("/saved/{plan_id}")
def get_saved_plan(plan_id: int, db: DbSession):
    """Saved plan, first brought in step with the recorded runs and the Analysis tab (saved.follow)."""
    saved.follow(db, plan_id)
    payload = saved.load_plan(db, plan_id)
    if payload is None:
        raise HTTPException(404, "plan not found")
    return JSONResponse(payload)


@router.put("/saved/{plan_id}/auto-update")
def auto_update_plan(plan_id: int, enabled: bool, db: DbSession):
    """Control automatic updates for this plan only. Resuming catches up on the next read."""
    if not saved.set_auto_update(db, plan_id, enabled):
        raise HTTPException(404, "plan not found")
    return {"enabled": enabled}


@router.post("/saved/{plan_id}/refresh")
def refresh_saved_plan(plan_id: int, db: DbSession):
    """Update without preview (new version if the plan changes)."""
    if not saved.refresh_plan(db, plan_id):
        raise HTTPException(404, "plan not found")
    return _saved_plan(db, plan_id)


@router.get("/saved/{plan_id}/update")
def preview_saved_plan_update(plan_id: int, db: DbSession):
    """Update preview: km per week before / after, changed workouts, summary."""
    result = saved.preview_update(db, plan_id)
    if result is None:
        raise HTTPException(404, "plan not found")
    return result


@router.post("/saved/{plan_id}/update")
def update_saved_plan(plan_id: int, body: UpdateBody, db: DbSession):
    """Recompute the plan and store it as a new version; return the update
    summary and the reloaded plan."""
    try:
        result = saved.apply_update(db, plan_id, body.base_version, keep=body.kept())
    except saved.VersionConflict as e:
        raise HTTPException(409, "the plan has changed since the preview: run the update again") from e
    if result is None:
        raise HTTPException(404, "plan not found")
    return JSONResponse({"update": result, "plan": saved.load_plan(db, plan_id)})


def _applied(plan_id: int, db, run) -> dict:
    try:
        result = run()
    except saved.VersionConflict as e:
        raise HTTPException(409, "the plan has changed since the preview: run the update again") from e
    if result is None:
        raise HTTPException(404, "plan not found")
    return JSONResponse({"update": result, "plan": saved.load_plan(db, plan_id)})


@router.post("/saved/{plan_id}/update/options/preview")
def preview_saved_plan_options(plan_id: int, body: OptionsBody, db: DbSession):
    """Preview of the upcoming weeks with other generation options (nothing is stored)."""
    result = saved.preview_options(db, plan_id, body.options())
    if result is None:
        raise HTTPException(404, "plan not found")
    return result


@router.post("/saved/{plan_id}/update/options")
def update_saved_plan_options(plan_id: int, body: OptionsBody, db: DbSession):
    """Store the generation options and regenerate the upcoming weeks (new version if they change)."""
    return _applied(plan_id, db, lambda: saved.apply_options(db, plan_id, body.options(), body.base_version, keep=body.kept()))


@router.get("/saved/{plan_id}/update/tuning")
def preview_saved_plan_tuning(plan_id: int, db: DbSession):
    """Preview of the upcoming weeks regenerated with the current tuning, and the values that differ."""
    result = saved.preview_tuning(db, plan_id)
    if result is None:
        raise HTTPException(404, "plan not found")
    return result


@router.post("/saved/{plan_id}/update/tuning")
def update_saved_plan_tuning(plan_id: int, body: UpdateBody, db: DbSession):
    """Regenerate the upcoming weeks with the current tuning (new version if they change)."""
    return _applied(plan_id, db, lambda: saved.apply_tuning(db, plan_id, body.base_version, keep=body.kept()))


@router.get("/saved/{plan_id}/versions")
def list_saved_plan_versions(plan_id: int, db: DbSession):
    result = saved.list_versions(db, plan_id)
    if result is None:
        raise HTTPException(404, "plan not found")
    return result


@router.get("/saved/{plan_id}/versions/{version_id}")
def view_saved_plan_version(plan_id: int, version_id: int, db: DbSession):
    """Read-only version and comparison with the current version (nothing is restored)."""
    result = saved.version_view(db, plan_id, version_id)
    if result is None:
        raise HTTPException(404, "plan or version not found")
    return result


@router.post("/saved/{plan_id}/versions/{version_id}/restore")
def restore_saved_plan_version(plan_id: int, version_id: int, db: DbSession):
    """Restore a version (creates a new version, a copy of it)."""
    if not saved.restore_version(db, plan_id, version_id):
        raise HTTPException(404, "plan or version not found")
    return _saved_plan(db, plan_id)


@router.delete("/saved/{plan_id}/versions")
def delete_old_saved_plan_versions(plan_id: int, db: DbSession):
    """Delete every version except the current one."""
    n = saved.delete_old_versions(db, plan_id)
    if n is None:
        raise HTTPException(404, "plan not found")
    return {"deleted": n}


@router.post("/saved/{plan_id}/versions/renumber")
def renumber_saved_plan_versions(plan_id: int, db: DbSession):
    """Number the kept versions again from 1 (oldest = v1); nothing is deleted."""
    n = saved.renumber_versions(db, plan_id)
    if n is None:
        raise HTTPException(404, "plan not found")
    return {"current": n}


@router.delete("/saved/{plan_id}/versions/{version_id}")
def delete_saved_plan_version(plan_id: int, version_id: int, db: DbSession):
    """Delete an old version (the current version cannot be deleted)."""
    result = saved.delete_version(db, plan_id, version_id)
    if result is None:
        raise HTTPException(404, "plan or version not found")
    if not result:
        raise HTTPException(409, "the current version cannot be deleted")
    return {"deleted": version_id}


@router.post("/saved/{plan_id}/overrides")
def set_saved_plan_overrides(plan_id: int, body: OverridesBody, db: DbSession):
    """Schedule changes of a few days (move, type, distance, rest, extra workouts)."""
    changes = {d.isoformat(): (v.value() if v else None) for d, v in body.set.items()}
    extra = {d.isoformat(): [v.value() for v in vs] for d, vs in body.extra.items()}
    removed = {d.isoformat(): list(ks) for d, ks in body.removed.items()}
    try:
        problem = saved_edits.set_overrides(db, plan_id, changes, extra=extra, removed=removed,
                                      restore=[d.isoformat() for d in body.restore])
    except KeyError as e:
        raise HTTPException(404, "plan not found") from e
    if problem:
        raise HTTPException(400, problem)
    return _saved_plan(db, plan_id)


@router.post("/saved/{plan_id}/undo")
def undo_saved_plan_edit(plan_id: int, db: DbSession):
    """Undo the last schedule change of the day."""
    done = saved_edits.undo(db, plan_id)
    if done is None:
        raise HTTPException(404, "plan not found")
    if not done:
        raise HTTPException(409, "nothing to undo")
    return _saved_plan(db, plan_id)


class DoubleThresholdBody(BaseModel):
    day: date
    on: bool = True  # False: the double is removed, the adapted days go back to the plan


@router.put("/saved/{plan_id}/double-threshold")
def set_saved_plan_double_threshold(plan_id: int, body: DoubleThresholdBody, db: DbSession):
    """Double threshold on a day (or removed): morning + evening sub-threshold, the next days adapted."""
    try:
        problem, notes = saved_edits.set_double_threshold(db, plan_id, body.day.isoformat(), body.on)
    except KeyError as e:
        raise HTTPException(404, "plan not found") from e
    if problem:
        raise HTTPException(400, problem)
    return JSONResponse({**saved.load_plan(db, plan_id), "double_notes": notes})


class DoubleThresholdSetting(BaseModel):  # also the body of the other on/off plan settings
    enabled: bool


@router.get("/double-threshold")
def get_double_threshold_setting(db: DbSession):
    """On-demand double threshold option (Tuning tab)."""
    return {"enabled": double_threshold.is_enabled(db)}


@router.put("/double-threshold")
def put_double_threshold_setting(body: DoubleThresholdSetting, db: DbSession):
    return {"enabled": double_threshold.set_enabled(db, body.enabled)}


@router.get("/bike-alternatives")
def get_bike_alternatives_setting(db: DbSession):
    """Bike alternative shown in the workout detail (Tuning tab)."""
    return {"enabled": plan_settings.bike_alternatives(db)}


@router.put("/bike-alternatives")
def put_bike_alternatives_setting(body: DoubleThresholdSetting, db: DbSession):
    return {"enabled": plan_settings.set_bike_alternatives(db, body.enabled)}


@router.delete("/saved/{plan_id}/overrides")
def reset_saved_plan_overrides(plan_id: int, db: DbSession):
    """Remove the upcoming schedule changes (and the template layout)."""
    if not saved_edits.reset_overrides(db, plan_id):
        raise HTTPException(404, "plan not found")
    return _saved_plan(db, plan_id)


@router.put("/saved/{plan_id}/adjust")
def set_saved_plan_adjust(plan_id: int, body: AdjustBody, db: DbSession):
    """Intensity slider of the plan: upcoming weeks are recomputed."""
    if saved_settings.set_adjust(db, plan_id, body.level) is None:
        raise HTTPException(404, "plan not found")
    return _saved_plan(db, plan_id)


@router.put("/saved/{plan_id}/week")
def set_saved_plan_week(plan_id: int, body: WeekSettingsBody, db: DbSession):
    """Intensity specific to a week and recovery week imposed / removed: the rest is recomputed."""
    monday = body.monday - timedelta(days=body.monday.weekday())
    sent = body.model_fields_set
    result = saved_settings.set_week_settings(
        db, plan_id, monday.isoformat(), adjust=body.adjust, recovery=body.recovery,
        clear_adjust="adjust" in sent and body.adjust is None,
        clear_recovery="recovery" in sent and body.recovery is None,
    )
    if result is None:
        raise HTTPException(404, "plan not found")
    if isinstance(result, str):
        raise HTTPException(400, result)
    return _saved_plan(db, plan_id)


@router.put("/saved/{plan_id}/realign")
def realign_saved_plan(plan_id: int, body: RealignBody, db: DbSession):
    """Return after missed workouts: skip, shift by one week, or resume gently."""
    if saved_settings.realign(db, plan_id, body.action) is None:
        raise HTTPException(404, "plan not found")
    return _saved_plan(db, plan_id)


@router.put("/saved/{plan_id}/unwell")
def set_saved_plan_unwell(plan_id: int, body: UnwellBody, db: DbSession):
    """"Unwell" mode: slider -1 / -2 for a few days, automatic return afterwards."""
    if saved_settings.set_unwell(db, plan_id, body.level, body.days) is None:
        raise HTTPException(404, "plan not found")
    return _saved_plan(db, plan_id)


@router.put("/saved/{plan_id}/quality")
def set_saved_plan_quality(plan_id: int, body: QualityBody, db: DbSession):
    """Number of quality workouts of the upcoming weeks (-2: 0, -1: 1, 0: 2, +1: 3)."""
    if saved_settings.set_quality_delta(db, plan_id, body.delta) is None:
        raise HTTPException(404, "plan not found")
    return _saved_plan(db, plan_id)


@router.put("/saved/{plan_id}/runs")
def set_saved_plan_runs(plan_id: int, body: RunsFromBody, db: DbSession):
    """Number of workouts per week from a given week: the rest of the plan is recomputed."""
    monday = body.from_ - timedelta(days=body.from_.weekday())
    result = saved_settings.set_runs_from(db, plan_id, monday.isoformat(), body.runs)
    if result is None:
        raise HTTPException(404, "plan not found")
    if isinstance(result, str):
        raise HTTPException(400, result)
    return _saved_plan(db, plan_id)


@router.put("/saved/{plan_id}/pattern")
def set_saved_plan_pattern(plan_id: int, body: PatternBody, db: DbSession):
    """Template layout of a week applied to all following weeks."""
    pattern = {"from": body.from_.isoformat(), "days": dict(body.days)}
    try:
        problem = saved_edits.set_pattern(db, plan_id, pattern)
    except KeyError as e:
        raise HTTPException(404, "plan not found") from e
    if problem:
        raise HTTPException(400, problem)
    return _saved_plan(db, plan_id)


@router.delete("/saved/{plan_id}/pattern")
def delete_saved_plan_pattern(plan_id: int, db: DbSession):
    try:
        saved_edits.set_pattern(db, plan_id, None)
    except KeyError as e:
        raise HTTPException(404, "plan not found") from e
    return _saved_plan(db, plan_id)


class SessionDetailBody(BaseModel):
    """Workout of a plan day: its structure (`fit` of the workout), to compare it with the laps."""
    date: date
    blocks: list[dict] = Field(default_factory=list, max_length=60)


@router.post("/session-detail")
def plan_session_detail(body: SessionDetailBody, db: DbSession):
    """Planned / done of a workout: runs of the day, watch laps, compared reps."""
    return session_detail(db, body.date, body.blocks)


QUALITY_CATEGORIES = ["Threshold", "VO2max / MAS", "Speed", "Hills", "Race pace", "Mixed", "MAS test"]


@router.get("/library")
def quality_library(goal: str = "marathon"):
    """Quality workouts that can be offered for a goal (choice of a workout in Organise mode)."""
    if goal not in PLAN_GOALS:
        raise HTTPException(400, "unknown goal")
    return [{"id": w["id"], "name": w["name"], "category": w["category"], "phases": list(w.get("phases") or [])}
            for w in ss.pool(QUALITY_CATEGORIES, goal, LEVELS[-1], drawable_only=False)]


@router.delete("/saved")
def delete_all_saved_plans(db: DbSession):
    """Delete all saved plans and their versions."""
    return {"deleted": saved.delete_all_plans(db)}


@router.delete("/saved/{plan_id}")
def delete_saved_plan(plan_id: int, db: DbSession):
    if not saved.delete_plan(db, plan_id):
        raise HTTPException(404, "plan not found")
    return {"deleted": plan_id}
