"""Saved plans: creation, loading, update on request, versions, deletion.

A saved plan keeps its settings and the full generated plan, including its trajectory
(volumes and long runs planned for the whole prep, see app.plan.generator).

Live follow-up (follow): when the plan is opened after a new run, or after a change of the level or of the endurance
shown in the Analysis tab, its upcoming weeks are updated from them, in a new "automatic" version if something changes;
the Plan and Analysis tabs therefore read the same MAS and share of MAS. An endurance set by hand stays as set.

Update on request. Three kinds of update, all limited to the upcoming weeks: from the
completed runs (preview_update / apply_update), with other generation options (preview_options /
apply_options: quality workouts, weekly cap, runs per week), with the current tuning (preview_tuning /
apply_tuning: new trajectory for the upcoming weeks; the tuning values the plan was generated with are
kept in `tuning_snapshot` and compared with the current ones, see tuning_state). Each one first computes
a preview (km per week before / after, changed workouts), then the confirmation stores the result as a
new version (app.plan.versions); any version can be restored (restore_version), with the options and
the tuning it was computed with.

Recomputation: past weeks remain as they were planned, as do the days already passed
in the current week and the workouts already run on another day than planned; the rest is regenerated on the frozen trajectory: the planned
progression is held even if recent volume is lower than the target peak. Downward adaptation
only: if the actuals of the last 2 full weeks are below 75 % of planned, the rest
restarts from the volume actually run and rises back towards the trajectory (app.plan.volume.adapt_volumes);
never an automatic increase. The long runs of past weeks enter the
+10 % rule (the planned one if it was run at least 90 %, otherwise the longest run actually
completed). Race date changed: the trajectory is realigned on the new duration (same peak,
adaptations kept).

Schedule changes (app.plan.overrides): stored separately from the generated plan and applied
on top at each display, they survive updates (those that can no longer
apply are dropped with a note); for adaptation, the planned volume of past weeks
is that of the modified schedule.

Plan saved before trajectories (no `trajectory`): the 1st update computes it
from the highest of recent volume and the volume planned this week by the old plan, then
freezes it. Plan saved before versions: it becomes its version 1 on first access.
"""

import json
import logging
import threading
from datetime import date, datetime, timedelta

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.db.database import SessionLocal
from app.db.models import Activity, RaceEvent, SavedPlan, SavedPlanVersion
from app.fitness import physio_settings
from app.fitness.copying import fast_copy
from app.fitness.activity_types import RIDE_TYPES, RUN_TYPES
from app.fitness.cache import cached
from app.fitness.level import current_level
from app.fitness.race_prediction import share_today
from app.fitness.vdot import mas_kmh, vo2max_leger
from app.fitness.laps import EASY_INTENSITIES
from app.goals.service import event_to_dict, upcoming_events
from app.plan import double_threshold
from app.plan import feedback as fb
from app.plan import overrides as ov
from app.plan import urban
from app.plan import versions
from app.plan.easy_runs import adapt_plan
from app.plan.goal_profile import MAINTENANCE, PROFILES
from app.plan.sessions import week_totals
from app.plan.intensity import plan_intensity
from app.plan.live_estimate import live_estimate
from app.plan.meta import plan_meta
from app.plan.periodization import race_frames
from app.plan.placement import STRENGTH_PER_WEEK
from app.plan import quality_shift, tracking, tuning, tuning_store, tuning_tab
from app.plan import sessions as ss
from app.plan import interruption
from app.plan.trail_goals import is_trail_goal
from app.plan.week_layout import parse_days
from app.terrain import store as terrain_store
from app.plan.service import MAX_PAST_START_WEEKS, attach_done, base_payload, plan_payload, race_safety, race_trail_estimate, season_anchors, season_side_races, start_point, warm_cache
from app.plan.volume import ADAPT_WEEKS, adapt_volumes
from app.wellness.readiness import get_readiness

# payload fields specific to the plan (the rest, races in particular, is re-read at each load);
# fitness and history serve the explanation of the computation ("How this plan is computed")
STORED_KEYS = ("race", "reference", "plan", "target", "estimate", "fitness", "history", "level", "endurance")

log = logging.getLogger(__name__)


class VersionConflict(Exception):
    """The plan has changed (another update, restore) since the preview."""


# settings kept with the plan but without direct effect on the computation ("unwell" mode: its
# weeks are already in week_adjust; realignment offered and dismissed; effective tuning values the
# plan was generated with, compared with the current ones: see tuning_state; data the plan was last computed on: see follow)
UI_ONLY_PARAMS = ("unwell", "realign_dismissed", "tuning_snapshot", "followed")


def _stored(payload: dict) -> dict:
    """Part of the payload stored with the plan (without the efficiency series, which is bulky)."""
    out = {k: payload.get(k) for k in STORED_KEYS}
    if out.get("fitness"):
        out["fitness"] = {k: v for k, v in out["fitness"].items() if k != "series"}
    return out


# D+ / D- and kind of the race (V2-3.9): a saved trail plan keeps its category and its D+ targets when it is
# recomputed from the stored date and distance
RACE_TRAIL_KEYS = ("race_gain_m", "race_loss_m", "race_kind", "race_cutoff_h", "race_priority")


def _race_trail(event: dict) -> dict:
    return {k: v for k, v in (("race_gain_m", event.get("elevation_gain_m")), ("race_loss_m", event.get("elevation_loss_m")),
                              ("race_kind", event.get("kind")), ("race_cutoff_h", event.get("cutoff_h")),
                              ("race_priority", event.get("priority"))) if v is not None}


def _resolved_params(db: Session, params: dict) -> dict:
    """Settings with the race resolved to date + distance + name: the plan survives the
    deletion of the race, and follows its date if it is changed in Goals."""
    p = {k: v for k, v in params.items() if v is not None}
    p["tuning"] = tuning_store.load(db)  # frozen with the plan: later changes of the tuning never touch it
    for key in ("race_date", "start_date"):
        if isinstance(p.get(key), date):
            p[key] = p[key].isoformat()
    if p.get("maintenance"):  # without a race: no race to resolve
        for key in ("event_id", "race_date", "race_km", "race_name", "target_s", *RACE_TRAIL_KEYS):
            p.pop(key, None)
        return p
    if not p.get("race_date"):
        events = upcoming_events(db, limit=10)
        event = next((e for e in events if e["id"] == p.get("event_id")), events[0] if events else None)
        if event:
            p.update(event_id=event["id"], race_date=event["event_date"],
                     race_km=event["distance_km"], race_name=event["name"], **_race_trail(event))
    elif p.get("event_id") and (event := db.get(RaceEvent, p["event_id"])):
        p.update(_race_trail(event_to_dict(event)))
    return p


def _payload_for(db: Session, params: dict, week_offset: int = 0, today: date | None = None,
                 **context) -> dict:
    """Plan recomputed for resolved settings, following the race if it still exists.
    `context`: plan_payload arguments specific to recomputation (frozen trajectory, starting
    volume floor, history and fitness already computed)."""
    p = dict(params)
    event = db.get(RaceEvent, p["event_id"]) if p.get("event_id") else None
    if event:  # the race still exists: its current date / distance / target are followed
        e = event_to_dict(event)
        p.update(race_date=e["event_date"], race_km=e["distance_km"], race_name=e["name"], race_target=e["target"],
                 **_race_trail(e))
    p.pop("event_id", None)
    p["tuning_overrides"] = p.pop("tuning", None) or {}  # a plan saved before the tuning existed: the defaults
    p.pop("maintenance_types", None)  # now part of the tuning
    for key in UI_ONLY_PARAMS:  # display settings, not computation inputs
        p.pop(key, None)
    if p.get("race_date"):
        p["race_date"] = date.fromisoformat(p["race_date"])
    if p.get("start_date"):
        p["start_date"] = date.fromisoformat(p["start_date"])
    return plan_payload(db, week_offset=week_offset, today=today, adapt_easy=False, **context, **p)


def _summary(row: SavedPlan) -> dict:
    """Summary of a saved plan for the Plan menu list."""
    params = json.loads(row.params_json)
    return {"id": row.id, "name": row.name, "race_name": params.get("race_name"),
            "race_date": params.get("race_date"), "created_at": row.created_at.isoformat(timespec="seconds"),
            "updated_at": row.updated_at.isoformat(timespec="seconds"), "params": params}


def list_plans(db: Session) -> list[dict]:
    return [_summary(r) for r in db.query(SavedPlan).order_by(SavedPlan.updated_at.desc()).all()]


def create_plan(db: Session, name: str, params: dict) -> dict | None:
    """Generate and save a plan (version 1); None if no plan is possible with these
    settings. Maintenance plan: cycle of `maintenance_weeks` weeks from the current
    week, weekly volume frozen at save time (recovery weeks, RPE and intensity slider as
    for a prep)."""
    resolved = _resolved_params(db, params)
    if not resolved.get("race_date") and not resolved.get("maintenance"):
        return None
    payload = _payload_for(db, resolved)
    if not payload.get("plan"):
        return None
    if payload.get("target"):
        resolved["target_s"] = payload["target"]["seconds"]
    if resolved.get("maintenance"):
        today = date.today()
        resolved["maintenance_weeks"] = len(payload["plan"]["weeks"])
        volume = payload["plan"]["maintenance_volume"]
        resolved["maintenance_km"], resolved["maintenance_from"] = volume["target"], {"week": 0, "km": volume["start"], "first": volume["first"]}
        resolved["start_date"] = (today - timedelta(days=today.weekday())).isoformat()
        payload = _payload_for(db, resolved)  # frozen cycle: recovery weeks aligned on its start
    else:
        resolved["race_name"] = payload["race"]["name"]
    resolved["tuning_snapshot"] = _tuning_snapshot(resolved, payload["plan"].get("goal"))
    resolved["followed"] = _data_state(db, resolved, payload["plan"].get("goal"), date.today())
    now = datetime.now()
    payload_json = json.dumps(_stored(payload))
    row = SavedPlan(name=name.strip(), params_json=json.dumps(resolved), payload_json=payload_json,
                    created_at=now, updated_at=now)
    db.add(row)
    db.commit()
    versions.add(db, row, versions.KIND_CREATED, "Plan created", payload_json, None)
    return _summary(row)


_follow_lock = threading.Lock()  # two tabs opening the plan together: one update


def _data_state(db: Session, params: dict, goal: str | None, today: date) -> dict:
    """What a plan is computed on, as compared by follow: runs and rides recorded, week in progress, level and share of
    MAS of the Analysis tab (None when the plan has its own: MAS or endurance entered, plan without a race)."""
    n, last = (db.query(func.count(Activity.id), func.max(Activity.start_date_local))
               .filter(Activity.type.in_(RUN_TYPES | RIDE_TYPES)).one())
    level = None if params.get("mas") else current_level(db, today)
    share = None if params.get("endurance_pct") or params.get("maintenance") or not goal else (
        share_today(db, goal, today, (params.get("race_pct") or 0) / 100 or None)["predicted"])
    return {"runs": n, "last_run": last.isoformat() if last else None, "week": _current_monday(today),
            "vdot": level["vdot"] if level else None, "share": share}


def _mark_followed(db: Session, row: SavedPlan, today: date) -> None:
    """Record the data the current version is in step with, without commit."""
    params = json.loads(row.params_json)
    params["followed"] = _data_state(db, params, json.loads(row.payload_json)["plan"].get("goal"), today)
    row.params_json = json.dumps(params)


def _endurance_set_by_hand(db: Session, row: SavedPlan) -> bool:
    """Plan saved before the live follow-up: its predicted endurance was frozen like one entered by hand; the version
    of the creation tells them apart (gone: taken as predicted)."""
    first = (db.query(SavedPlanVersion).filter(SavedPlanVersion.plan_id == row.id,
                                               SavedPlanVersion.kind == versions.KIND_CREATED).first())
    return bool(first) and (json.loads(first.payload_json).get("endurance") or {}).get("source") == "set"


def _follow_reason(before: dict | None, after: dict) -> str:
    """What changed in the data, start of the summary of an automatic version."""
    if not before:
        return "Level and endurance of the Analysis tab"
    new = after["runs"] - before["runs"]
    if new > 0:
        return f"{new} new run{'s' if new > 1 else ''}"
    if before["vdot"] != after["vdot"] or before["share"] != after["share"]:
        return "Level or endurance changed in the Analysis tab"
    return "New week" if before["week"] != after["week"] else "Activities changed"


def follow(db: Session, plan_id: int, today: date | None = None) -> None:
    """Bring a saved plan in step with the recorded runs and the Analysis tab, when they changed since its last
    computation: upcoming weeks only, workouts kept while they still fit (see _recompute)."""
    today = today or date.today()
    with _follow_lock:
        row = db.get(SavedPlan, plan_id)
        if not row:
            return
        db.refresh(row)
        params = json.loads(row.params_json)
        before = params.get("followed")
        if before is None and params.get("endurance_pct") and not _endurance_set_by_hand(db, row):
            params.pop("endurance_pct")
        after = _data_state(db, params, json.loads(row.payload_json)["plan"].get("goal"), today)
        if before != after:
            apply_update(db, plan_id, today=today, label=_follow_reason(before, after), kind=versions.KIND_AUTOMATIC, params=params)


def follow_all() -> None:
    """Computations of the Plan tab prepared, then every saved plan brought in step (after a start or a sync): the tab
    opens at once."""
    warm_cache()
    db = SessionLocal()
    try:
        for (plan_id,) in db.query(SavedPlan.id).order_by(SavedPlan.updated_at.desc()).all():
            follow(db, plan_id)
    except Exception:  # background help only: the plan is brought in step when it is opened
        log.warning("Saved plans not updated in the background", exc_info=True)
    finally:
        db.close()


def follow_all_in_background() -> None:
    threading.Thread(target=follow_all, name="plan-follow", daemon=True).start()


def _live_level(db: Session, stored: dict, params: dict, today: date) -> None:
    """Level and share of MAS of the displayed plan: those of the Analysis tab, also in a restored version whose weeks
    were computed on another level (its paces follow at the next update); those entered by hand stay."""
    level = None if params.get("mas") else current_level(db, today)
    if level and stored.get("level"):
        mas = mas_kmh(level["vdot"])
        stored["level"] = {**stored["level"], "vdot": level["vdot"], "mas": round(mas, 1), "vo2max_leger": round(vo2max_leger(mas), 1)}
    if stored.get("endurance") and not params.get("endurance_pct"):
        share = share_today(db, stored["plan"].get("goal"), today, (params.get("race_pct") or 0) / 100 or None)
        factors = share["factors"] + share.pop("drift")
        stored["endurance"] = {**share, "factors": factors, "value": share["predicted"], "source": "predicted"}


def _run_days(db: Session, overrides: dict, today: date) -> set[str]:
    """Plan days from today on whose workout is already behind the runner: moved to a day that is over (Tuesday's
    workout run on Monday), or to today / planned today once an activity of today is recorded."""
    iso, midnight = today.isoformat(), datetime.combine(today, datetime.min.time())
    run_today = (db.query(Activity.id).filter(
        Activity.type.in_(RUN_TYPES | RIDE_TYPES), Activity.start_date_local >= midnight,
        Activity.start_date_local < midnight + timedelta(days=1)).first()) is not None
    moves = [*overrides["days"].items(), *((day, v) for day, values in overrides["extra"].items() for v in values)]
    days = {v["from"] for day, v in moves if v.get("from") and (day < iso or (day == iso and run_today))}
    if run_today and iso not in overrides["days"]:
        days.add(iso)
    return days


def _merge_weeks(old_weeks: list[dict], new_weeks: list[dict], today: date, run_days: set[str] = frozenset()) -> list[dict]:
    """Past weeks of the old plan + recomputed rest; the days already passed of the current week and the days of
    `run_days` (workout already run on another day, see _run_days) keep the originally planned workouts."""
    current_monday = (today - timedelta(days=today.weekday())).isoformat()
    kept = [w for w in old_weeks if w["monday"] < current_monday]
    old_days = {d["date"]: d for w in old_weeks for d in w["days"]}
    for week in new_weeks:
        frozen = {d["date"] for d in week["days"]
                  if d["date"] in old_days and (d["date"] < today.isoformat() or d["date"] in run_days)}
        if frozen or (week["monday"] == current_monday and any(w["monday"] == current_monday for w in old_weeks)):
            week["days"] = [{**d, "sessions": old_days[d["date"]]["sessions"]} if d["date"] in frozen else d
                            for d in week["days"]]
            week.update(week_totals(d["sessions"] for d in week["days"]))
    return kept + new_weeks


LONG_RUN_DONE_RATIO = 0.9  # long run credited as planned if run at least 90 %


def _credited_long_run(week: dict) -> float | None:
    """Long run of a past week for the +10 % rule: the planned one if it was
    run at least LONG_RUN_DONE_RATIO, otherwise the longest run actually completed (km-effort in a road week,
    app.plan.tracking.run_km)."""
    planned = week.get("long_km") or 0
    done = max((tracking.run_km(r) for d in week["days"] for r in d.get("done", []) if r["sport"] == "run"), default=0.0)
    return planned if planned and done >= LONG_RUN_DONE_RATIO * planned else done


def _adapted_trajectory(db: Session, stored_plan: dict, offset: int, today: date) -> dict | None:
    """Frozen trajectory of the plan, adapted downwards if the last full weeks were
    run clearly less than planned, with the credited long runs of past
    weeks; None for a saved plan without a trajectory."""
    trajectory = stored_plan.get("trajectory")
    if not trajectory:
        return None
    trajectory = fast_copy(trajectory)
    past_weeks = fast_copy([w for w in stored_plan["weeks"] if w["index"] <= offset])
    if past_weeks:
        attach_done(db, {"weeks": past_weeks, "goal": stored_plan.get("goal")}, today)
    season = trajectory.get("season")
    if not season:
        return _adapt(trajectory, past_weeks, offset, today)
    # season plan (app.plan.chain): the preparation running this week is adapted on its own weeks
    for part in season["parts"]:
        shift = part["start"] - 1
        if part["trajectory"] and shift < offset < shift + part["n"]:
            rows = [{**w, "index": w["index"] - shift} for w in past_weeks if w["index"] > shift]
            part["trajectory"] = _adapt(part["trajectory"], rows, min(offset - shift, len(part["trajectory"]["volumes"])),
                                        today)
    return trajectory


def _adapt(trajectory: dict, past_weeks: list[dict], offset: int, today: date) -> dict:
    """One preparation's trajectory with its credited long runs, lowered when the last weeks fell short."""
    past_weeks = [w for w in past_weeks if w["index"] <= offset]
    credited = [None] * offset
    for w in past_weeks:
        credited[w["index"] - 1] = _credited_long_run(w)
    trajectory["past_long_runs"] = credited
    # full weeks since the last adaptation (no double penalty for the same week)
    since = max((a["from_week"] for a in trajectory.get("adjustments") or []), default=1)
    recent = [w for w in past_weeks if w["index"] >= since][-ADAPT_WEEKS:]
    if len(recent) < ADAPT_WEEKS:
        return trajectory
    frames = race_frames(trajectory["goal"], trajectory["n_weeks"], priority=trajectory.get("priority") or "A")
    volumes, info = adapt_volumes(trajectory["volumes"], frames, offset,
                                  [(w["planned_km"], w["done_km"]) for w in recent])
    if info and volumes != trajectory["volumes"]:
        trajectory["volumes"] = volumes
        trajectory.setdefault("adjustments", []).append({"kind": "down", **info, "date": today.isoformat()})
    return trajectory


def _fill_past_volumes(plan: dict) -> None:
    """Frozen trajectory along the way: volumes of past weeks taken from the plan."""
    trajectory = plan.get("trajectory")
    if not trajectory:
        return
    for w in plan["weeks"]:
        g = w["index"] - 1
        if 0 <= g < len(trajectory["volumes"]) and trajectory["volumes"][g] is None:
            trajectory["volumes"][g] = w["target_km"]
        for part in (trajectory.get("season") or {}).get("parts", []):
            k = g - (part["start"] - 1)
            t = part["trajectory"]
            if t and 0 <= k < min(part["n"], len(t["volumes"])) and t["volumes"][k] is None:
                t["volumes"][k] = w["target_km"]


# --- Update on request and versions ------------------------------------------------------------

def _overrides(row: SavedPlan) -> dict:
    return ov.normalized(json.loads(row.overrides_json or "null"))


def _frozen(stored: dict):
    """Tuning the stored plan was computed with: its display-time re-rendering (schedule changes, easy-run
    adaptation) follows it, whatever the current tuning is."""
    return tuning.using(((stored.get("plan") or {}).get("tuning") or {}).get("overrides"))


def _fit_work_km(fit: list[dict]) -> float:
    """Km of work of a workout from its export blocks (views stored before `work_km`): reps x sets of
    the blocks other than warm-up, cool-down and easy / recovery parts; a timed block at the middle
    of its pace range."""
    metres = 0.0
    for b in fit:
        if b.get("label") in ("Warm-up", "Cool-down") or b.get("intensity") in EASY_INTENSITIES:
            continue
        mid = (b["pace_fast_s"] + b["pace_slow_s"]) / 2 if b.get("pace_fast_s") and b.get("pace_slow_s") else None
        one = b.get("distance_m") or (b["duration_s"] / mid * 1000 if b.get("duration_s") and mid else 0)
        metres += (b.get("reps") or 1) * (b.get("sets") or 1) * one
    return round(metres / 1000, 1)


def _complete_selections(plan: dict, q_share: float, road=None) -> None:
    """Quality workouts stored without their work target (weeks frozen before it was recorded,
    workouts chosen by hand): the target of the week's quality slot is added, so that every quality
    workout shows the same selection bubble. Size: that of a quality of the same week when one
    has it, otherwise the week's target volume x quality share (5 km / 10 km / half: the goal's share for
    the week's number of runs, as in the generator's week_profile)."""
    for week in plan.get("weeks", []):
        qs = [s for d in week["days"] for s in d["sessions"] if s.get("kind") == "Q"]
        sized = next((s["selection"]["size_km"] for s in qs if (s.get("selection") or {}).get("size_km")), None)
        runs = sum(1 for d in week["days"] for s in d["sessions"] if s.get("kind") in ("E", "Q", "L", "T"))
        share = road.quality_share(runs, q_share) if road else q_share
        size = sized or (round(week["target_km"] * share, 1) if week.get("target_km") else None)
        for s in qs:
            sel = s.get("selection")
            if size is None or (sel and (sel.get("size_km") or sel.get("metric") != "Work km")):
                continue
            work = s.get("work_km") or _fit_work_km(s.get("fit") or [])
            if not work:
                continue
            s["selection"] = {**(sel or {"metric": "Work km", "rules": []}), "value": work,
                              "target": round(ss.work_target(size, s), 1), "size_km": size,
                              "share": ss.work_share(s), "category": s.get("category")}


def _displayed(stored: dict, overrides: dict, today: date) -> tuple[dict, list[str]]:
    """Copy of the stored plan with the schedule changes applied (+ notes)."""
    shown = fast_copy(stored)
    with _frozen(stored):
        notes = ov.apply(shown["plan"], overrides, ov.context(shown), today)
        _complete_selections(shown["plan"], tuning.get("quality_share", shown["plan"].get("goal")),
                             ov.context(shown)["road"])
    if not ov.is_empty(overrides):
        urban.refresh(shown["plan"], (shown.get("race") or {}).get("event_date"))
    kept = {k: v for k, v in (shown["plan"].get("meta") or {}).items() if k in ("terrain", "recent_gain_per_km")}
    if not ov.is_empty(overrides):
        shown["plan"]["meta"] = {**plan_meta(shown["plan"]), **kept}
    elif "meta" in shown["plan"] and "intensity" not in shown["plan"]["meta"]:  # stored before the distribution
        shown["plan"]["meta"]["intensity"] = plan_intensity(shown["plan"])
    return shown, notes


def _stored_quality(plan: dict, today: date) -> dict[str, dict]:
    """Quality workouts of the stored plan from today on, `{ISO date: {"ids", "q_vdot"}}`: kept by
    the regeneration while they still fit (build_plan's `previous_quality`)."""
    out = {}
    for w in plan["weeks"]:
        if w.get("quality_vdot") is None:
            continue
        for d in w["days"]:
            ids = [s["id"] for s in d["sessions"] if s.get("kind") == "Q" and s.get("id")]
            if ids and d["date"] >= today.isoformat():
                out[d["date"]] = {"ids": ids, "q_vdot": w["quality_vdot"]}
    return out


def _quality_shift(db: Session, shown: dict, today: date) -> dict:
    """Quality pace shift updated from the quality workouts run since the last step (app.plan.quality_shift)."""
    plan = fast_copy(shown["plan"])
    attach_done(db, plan, today)  # runs done and tracking (km at pace, pace of the reps)
    state, _ = quality_shift.update(shown["plan"].get("quality_shift"), plan, today)
    return state


def _recompute(db: Session, row: SavedPlan, today: date, fitness: dict | None = None,
               history: dict | None = None, params: dict | None = None, replan: bool = False) -> dict | None:
    """Stored plan recomputed for `today` (past weeks frozen, rest regenerated on the
    frozen trajectory); None if no plan is possible (race passed, VO2 unavailable).
    `params`: settings to compute with instead of the stored ones (generation options or tuning
    being previewed). `replan`: the upcoming weeks get a new trajectory (volumes and long runs
    recomputed with the current tuning from this week's planned volume), instead of the frozen one.
    The quality workouts of the stored plan are kept while they still fit (not with `replan`), and
    their paces follow the quality pace shift (app.plan.quality_shift)."""
    params = json.loads(row.params_json) if params is None else params
    stored = json.loads(row.payload_json)
    old_weeks = stored["plan"]["weeks"]
    current_monday = (today - timedelta(days=today.weekday())).isoformat()
    offset = sum(1 for w in old_weeks if w["monday"] < current_monday)
    # planned volume of past weeks = schedule modified by the user
    shown, _ = _displayed(stored, _overrides(row), today)
    with tuning.using(params.get("tuning")):  # the frames of the adaptation follow the tuning of the plan
        trajectory = None if replan else _adapted_trajectory(db, shown["plan"], offset, today)
    # old plan without trajectory, or new trajectory: do not restart lower than what it planned this week
    current = next((w for w in old_weeks if w["monday"] == current_monday), None)
    start_km_min = current["target_km"] if current and not trajectory else None
    shift = _quality_shift(db, shown, today)
    previous = None if replan else _stored_quality(stored["plan"], today)
    payload = _payload_for(db, params, week_offset=offset, today=today, trajectory=trajectory,
                           start_km_min=start_km_min, fitness=fitness, history=history,
                           quality_shift=shift["vdot"], previous_quality=previous)
    if not payload.get("plan"):
        return None
    plan = payload["plan"]
    old_traj = stored["plan"].get("trajectory")
    if replan and plan.get("trajectory") and old_traj:
        # history of the trajectory kept, with the regeneration as an adjustment
        plan["trajectory"]["adjustments"] = [*(old_traj.get("adjustments") or []),
                                             {"kind": "tuning", "from_week": offset + 1, "date": today.isoformat()}]
    plan["weeks"] = _merge_weeks(old_weeks, plan["weeks"], today, _run_days(db, _overrides(row), today))
    for w in plan["weeks"]:  # completed runs: re-read at each display, not stored
        w.pop("done_km", None)
        for d in w["days"]:
            d.pop("done", None)
            d.pop("strength_done", None)
            d.pop("past", None)
    tracking.clear(plan)  # display layer (plan/tracking.py), not stored
    if shift["runs"]:
        plan["quality_shift"] = shift
    _fill_past_volumes(plan)
    plan["meta"] = plan_meta(plan)
    return _stored(payload)


def _candidate(db: Session, row: SavedPlan, today: date, **context) -> dict:
    """Possible update of the plan: new stored plan, changes kept, comparison
    with the plan displayed today. `context`: see _recompute (params, replan, fitness, history)."""
    stored = json.loads(row.payload_json)
    overrides = _overrides(row)
    new = _recompute(db, row, today, **context)
    if new is None:
        return {"possible": False, "changed": False,
                "summary": "No plan possible any more (race passed or reference VO2 unavailable): the plan stays as is."}
    kept, notes = ov.dropped(overrides, new["plan"], ov.context(new))
    before, _ = _displayed(stored, overrides, today)
    after, _ = _displayed(new, kept, today)
    diff = versions.plan_diff(before, after, today)
    season = _season_note(stored["plan"], new["plan"], today)
    if season:  # B / C races added, removed or moved in Goals (recorded in the version summary)
        diff.update(changed=True, summary="; ".join([season, *([diff["summary"]] if diff["changed"] else [])]))
    interruption = _interruption_note(stored["plan"], new["plan"])
    if interruption:  # a break declared, changed or over: the decision is shown with the preview
        diff.update(changed=True, summary="; ".join([interruption["summary"], *([diff["summary"]] if diff["changed"] else [])]))
    step = _shift_note(stored["plan"].get("quality_shift"), new["plan"].get("quality_shift"))
    if step:
        diff.update(changed=True, summary="; ".join([step, *([diff["summary"]] if diff["changed"] else [])]))
    if notes:
        parts = [diff["summary"]] if diff["changed"] else []
        diff.update(changed=True, summary="; ".join([*parts, f"{len(notes)} schedule change(s) dropped"]))
    n_kept = len(kept["days"]) + (1 if kept["pattern"] else 0)
    return {"possible": True, "stored": new, "overrides": kept, "notes": notes, "overrides_kept": n_kept, **diff,
            **({"interruption": {**new["plan"]["interruption"], **(interruption or {})}} if new["plan"].get("interruption") else {})}


def _season_set(plan: dict, today: date) -> set[tuple[str, str, str]]:
    """Upcoming B / C races of a plan: (date, name, priority)."""
    return {(r["date"], r["name"], r["priority"]) for r in ov.season_race_days(plan) if r["date"] >= today.isoformat()}


def _season_text(added: set, removed: set) -> str | None:
    parts = [f"+ {n} ({p}, {d})" for d, n, p in sorted(added)] + [f"− {n} ({p}, {d})" for d, n, p in sorted(removed)]
    return "season: " + ", ".join(parts) if parts else None


def _season_note(before: dict, after: dict, today: date) -> str | None:
    """B / C races placed differently between two stored plans, as a summary ("season: + City 10 km (B, ...)")."""
    old, new = _season_set(before, today), _season_set(after, today)
    return _season_text(new - old, old - new)


def season_change(db: Session, stored: dict, today: date) -> dict | None:
    """B / C races of Goals the stored plan does not have yet (or no longer has): those an update would place in
    its upcoming weeks (outside the taper and race week). None when the plan is in step."""
    race = stored.get("race")
    if not race:
        return None
    weeks = {w["monday"]: w for w in stored["plan"]["weeks"]}

    def placeable(day: date) -> bool:
        w = weeks.get((day - timedelta(days=day.weekday())).isoformat())
        return bool(w) and day >= today and w.get("phase") != "taper" and not w.get("race_week")

    if stored.get("params", {}).get("other_races") is False:
        return None
    # races with a preparation of their own (app.plan.chain): those of the stored plan against the season now
    first = date.fromisoformat(stored["plan"]["weeks"][0]["monday"]) if stored["plan"]["weeks"] else today
    anchors = season_anchors(db, race, first)
    now = {(a["event_date"], a.get("name") or "Race", a.get("priority") or "A") for a in anchors
           if a["event_date"] >= today.isoformat()}
    held = (stored["plan"].get("season_plan") or {}).get("races") or [
        {"date": race["event_date"], "name": race.get("name") or "Race", "priority": race.get("priority") or "A"}]
    was = {(r["date"], r["name"], r["priority"]) for r in held if r["date"] >= today.isoformat()}
    if now != was:
        return {"added": sorted(now - was), "removed": sorted(was - now),
                "summary": "season: " + ", ".join([f"+ {n} ({p}, {d}) prepared" for d, n, p in sorted(now - was)]
                                                  + [f"− {n} ({p}, {d}) prepared" for d, n, p in sorted(was - now)])}
    own = {(a["event_date"], a.get("name") or "Race") for a in anchors}
    goals = {(e["event_date"], e["name"], e["priority"]) for a in anchors for e in season_side_races(db, a)
             if placeable(date.fromisoformat(e["event_date"])) and (e["event_date"], e["name"]) not in own}
    plan = {g for g in _season_set(stored["plan"], today) if (g[0], g[1]) not in own}
    if goals == plan:
        return None
    return {"added": sorted(goals - plan), "removed": sorted(plan - goals), "summary": _season_text(goals - plan, plan - goals)}


def _interruption_note(before: dict, after: dict) -> dict | None:
    """Interruption declared, changed or lifted between two stored plans: {"summary", "lifted"}; None when unchanged."""
    old = (before.get("interruption") or {}).get("declared")
    new = (after.get("interruption") or {}).get("declared")
    if old == new:
        return None
    if new is None:
        return {"summary": "interruption over: running resumes", "lifted": True}
    decision = (after["interruption"].get("decision") or {}).get("title")
    return {"summary": f"interruption from {new['start']}: cross-training instead of runs, then a return ramp"
                       + (f" (goal: {decision.lower()})" if decision else ""), "lifted": False}


def interruption_change(db: Session, stored: dict) -> dict | None:
    """The declared interruption differs from the one the stored plan was built with: {"summary"}; None in step."""
    if stored.get("race") is None:
        return None
    declared = interruption.load(db)
    held = (stored["plan"].get("interruption") or {}).get("declared")
    if declared == held:
        return None
    return {"summary": "interruption " + ("declared or changed" if declared else "lifted") + " in the Plan tab"}


def _shift_note(before: dict | None, after: dict | None) -> str | None:
    """Summary of a quality pace step between two stored plans, None without one."""
    old, new = (before or {}).get("vdot", 0.0), (after or {}).get("vdot", 0.0)
    if old == new:
        return None
    last = (after or {}).get("history", [{}])[-1]
    return f"quality paces {new - old:+.1f} VDOT ({last.get('reason', 'quality workouts')})"


def _public(candidate: dict, base_version: int) -> dict:
    return {"base_version": base_version, **{k: v for k, v in candidate.items() if k not in ("stored", "overrides")}}


def preview_update(db: Session, plan_id: int, today: date | None = None, **context) -> dict | None:
    """Preview of an update (nothing is stored); None if the plan does not exist. `context`: see
    _recompute (`params` / `replan`: generation options or tuning being previewed)."""
    row = db.get(SavedPlan, plan_id)
    if not row:
        return None
    head = versions.head(db, row)
    return _public(_candidate(db, row, today or date.today(), **context), head.number)


def apply_update(db: Session, plan_id: int, base_version: int | None = None, today: date | None = None,
                 label: str | None = None, kind: str = versions.KIND_UPDATED, **context) -> dict | None:
    """Recompute the plan and store it as a new version if it changes (otherwise the current
    version is realigned, without a new entry); `base_version`: version seen in the preview
    (VersionConflict if the plan has changed since). `context["params"]`: new settings, stored
    with the result; `label`: what was changed, at the start of the version summary. None if the
    plan does not exist."""
    row = db.get(SavedPlan, plan_id)
    if not row:
        return None
    today = today or date.today()
    head = versions.head(db, row)
    if base_version is not None and base_version != head.number:
        raise VersionConflict()
    read = (row.params_json, row.payload_json, row.overrides_json)
    cand = _candidate(db, row, today, **context)
    if kind == versions.KIND_AUTOMATIC:  # in the background: an edit made during the computation is never overwritten
        db.commit()
        db.refresh(row)
        if read != (row.params_json, row.payload_json, row.overrides_json):
            return None  # brought in step at the next opening
    if not cand["possible"]:
        _mark_followed(db, row, today)  # not tried again at each opening
        db.commit()
        return {**_public(cand, head.number), "version": head.number}
    if context.get("params") is not None:
        row.params_json = json.dumps(context["params"])
    _mark_followed(db, row, today)
    payload_json = json.dumps(cand["stored"])
    overrides_json = None if ov.is_empty(cand["overrides"]) else json.dumps(cand["overrides"])
    if cand["changed"]:
        details = {k: cand[k] for k in ("weeks", "sessions_changed", "vdot", "peak_km", "mp_km_last10w", "notes")}
        summary = f"{label}: {cand['summary']}" if label else cand["summary"]
        number = versions.add(db, row, kind, summary, payload_json, overrides_json,
                              details).number
    else:  # nothing visible changes: the current version is realigned (computation date, trajectory)
        now = datetime.now()
        head.payload_json = row.payload_json = payload_json
        head.overrides_json = row.overrides_json = overrides_json
        head.computed_at = row.updated_at = now
        db.commit()
        number = head.number
    return {**_public(cand, head.number), "version": number}


def refresh_plan(db: Session, plan_id: int, today: date | None = None, fitness: dict | None = None,
                 history: dict | None = None) -> bool:
    """Update without preview (new version if the plan changes); False if it does not exist."""
    return apply_update(db, plan_id, today=today, fitness=fitness, history=history) is not None


# --- Generation options and tuning: the upcoming weeks regenerated -------------------------------
# Three kinds of update (Plan tab, "Update" panel): from the completed runs (preview_update / apply_update
# with the stored settings), with other generation options (quality workouts, weekly cap, runs per week),
# with the current tuning. Past weeks and the days already passed of the current week never change.

QUALITY_LABELS = {-2: "0", -1: "1", 0: "2", 1: "3"}


def _current_monday(today: date) -> str:
    return (today - timedelta(days=today.weekday())).isoformat()


def _runs_now(params: dict, plan: dict, monday: str) -> int:
    """Runs per week of the week of `monday` (last change from that week or before, else the plan's)."""
    changes = [c for c in params.get("runs_changes") or [] if c["from"] <= monday]
    return int(changes[-1]["runs"] if changes else params.get("runs_per_week") or plan.get("runs_per_week") or 4)


def options_state(params: dict, plan: dict, today: date) -> dict:
    """Generation options of the upcoming weeks, as the Update panel shows them."""
    profile = PROFILES.get(plan.get("goal"), MAINTENANCE)  # plan without a race: maintenance rules
    return {"quality_delta": int(params.get("quality_delta") or 0), "max_week_km": params.get("max_week_km"),
            "runs": _runs_now(params, plan, _current_monday(today)), "max_runs": profile.max_runs,
            "other_races": params.get("other_races") is not False, "strength": params.get("strength") is not False,
            "strength_per_week": int(params.get("strength_per_week") or STRENGTH_PER_WEEK),
            # trail: always a long run; maintenance on Auto: when the volume leaves room for it
            "long_run": params.get("long_run") is not False}


def _with_options(params: dict, plan: dict, options: dict, today: date) -> dict:
    """Copy of the settings with the generation options of `options` (missing key: unchanged; runs per
    week: from the current week, later changes replaced)."""
    p = fast_copy(params)
    if "other_races" in options:  # the races of the preparation period placed (or ignored: the race alone)
        p["other_races"] = bool(options["other_races"])
    if "strength" in options:  # strength sessions of the upcoming weeks (past weeks keep theirs)
        p["strength"] = bool(options["strength"])
    if options.get("strength_per_week"):
        n = p["strength_per_week"] = int(options["strength_per_week"])
        if p.get("strength_days"):  # fewer sessions than chosen days: the first ones are kept
            p["strength_days"] = ",".join(str(d) for d in parse_days(p["strength_days"])[:n])
    if "quality_delta" in options:
        delta = max(-2, min(1, int(options["quality_delta"] or 0)))
        if delta:
            p["quality_delta"] = delta
        else:
            p.pop("quality_delta", None)
    if "long_run" in options:
        if options["long_run"]:
            p.pop("long_run", None)  # back to the usual rule
        else:
            p["long_run"] = False
    if "max_week_km" in options:
        if plan.get("maintenance") and (options["max_week_km"] or None) != p.get("max_week_km"):
            # the volume climbs to the new one from the week in progress
            weeks = [w for w in plan["weeks"] if w["monday"] <= _current_monday(today)] or plan["weeks"][:1]
            load = next((w for w in reversed(weeks) if not w["recovery_week"]), weeks[-1])
            p["maintenance_from"] = {**(p.get("maintenance_from") or {}), "week": weeks[-1]["index"] - 1, "km": load["target_km"]}
        if options["max_week_km"]:
            p["max_week_km"] = float(options["max_week_km"])
        else:
            p.pop("max_week_km", None)
    if options.get("runs"):
        monday = _current_monday(today)
        kept = [c for c in p.get("runs_changes") or [] if c["from"] < monday]
        before = kept[-1]["runs"] if kept else p.get("runs_per_week") or plan.get("runs_per_week")
        changes = kept + ([{"from": monday, "runs": int(options["runs"])}] if int(options["runs"]) != before else [])
        if changes:
            p["runs_changes"] = changes
        else:
            p.pop("runs_changes", None)
    return p


def _options_label(before: dict, after: dict) -> str:
    """What changed among the generation options, for the version summary."""
    parts = []
    if before["quality_delta"] != after["quality_delta"]:
        parts.append(f"quality workouts {QUALITY_LABELS[before['quality_delta']]} → {QUALITY_LABELS[after['quality_delta']]}")
    if before["max_week_km"] != after["max_week_km"]:
        fmt = lambda v: f"{v:g} km" if v else "none"  # noqa: E731
        parts.append(f"weekly cap {fmt(before['max_week_km'])} → {fmt(after['max_week_km'])}")
    if before["runs"] != after["runs"]:
        parts.append(f"runs per week {before['runs']} → {after['runs']}")
    if before["other_races"] != after["other_races"]:
        parts.append("other races " + ("taken into account" if after["other_races"] else "ignored"))
    if before["long_run"] != after["long_run"]:
        parts.append("long run " + ("on" if after["long_run"] else "off"))
    if before["strength"] != after["strength"]:
        parts.append("strength " + ("on" if after["strength"] else "off"))
    if after["strength"] and before["strength_per_week"] != after["strength_per_week"]:
        parts.append(f"strength {before['strength_per_week']} → {after['strength_per_week']} a week")
    return f"Generation options ({', '.join(parts)})" if parts else "Generation options"


def _options_context(row: SavedPlan, options: dict, today: date) -> tuple[dict, str]:
    params = json.loads(row.params_json)
    plan = json.loads(row.payload_json)["plan"]
    new = _with_options(params, plan, options, today)
    return new, _options_label(options_state(params, plan, today), options_state(new, plan, today))


def preview_options(db: Session, plan_id: int, options: dict, today: date | None = None) -> dict | None:
    """Preview of the plan with other generation options (nothing is stored)."""
    row = db.get(SavedPlan, plan_id)
    if not row:
        return None
    today = today or date.today()
    params, label = _options_context(row, options, today)
    result = preview_update(db, plan_id, today, params=params)
    return {**result, "label": label}


def apply_options(db: Session, plan_id: int, options: dict, base_version: int | None = None,
                  today: date | None = None) -> dict | None:
    """Store the generation options and regenerate the upcoming weeks (new version if they change)."""
    row = db.get(SavedPlan, plan_id)
    if not row:
        return None
    today = today or date.today()
    params, label = _options_context(row, options, today)
    return apply_update(db, plan_id, base_version, today, label=label, params=params)


def _tuning_snapshot(params: dict, goal: str | None) -> dict:
    """Effective tuning values of a plan computed with these settings (see tuning_tab.snapshot)."""
    with tuning.using(params.get("tuning")):
        return tuning_tab.snapshot(goal, bool(params.get("maintenance")))


def tuning_state(db: Session, row: SavedPlan) -> dict:
    """Tuning the plan was generated with compared with the current one: {changed, changes: [{label,
    plan, current}]}. A plan saved before the snapshot existed: its stored overrides, read with the
    current defaults."""
    params = json.loads(row.params_json)
    goal = json.loads(row.payload_json)["plan"].get("goal")
    old = params.get("tuning_snapshot") or _tuning_snapshot(params, goal)
    changes = tuning_tab.snapshot_changes(old, _tuning_snapshot({**params, "tuning": tuning_store.load(db)}, goal))
    return {"changed": bool(changes), "changes": changes}


def _tuned_params(db: Session, row: SavedPlan) -> dict:
    params = json.loads(row.params_json)
    params["tuning"] = tuning_store.load(db)
    params["tuning_snapshot"] = _tuning_snapshot(params, json.loads(row.payload_json)["plan"].get("goal"))
    return params


def preview_tuning(db: Session, plan_id: int, today: date | None = None) -> dict | None:
    """Preview of the plan regenerated with the current tuning: upcoming weeks on a new trajectory
    (nothing is stored); `changes`: the tuning values that differ."""
    row = db.get(SavedPlan, plan_id)
    if not row:
        return None
    state = tuning_state(db, row)
    result = preview_update(db, plan_id, today, params=_tuned_params(db, row), replan=True)
    return {**result, "changes": state["changes"]}


def apply_tuning(db: Session, plan_id: int, base_version: int | None = None, today: date | None = None) -> dict | None:
    """Regenerate the upcoming weeks with the current tuning and store it with the plan (new version if
    they change)."""
    row = db.get(SavedPlan, plan_id)
    if not row:
        return None
    n = len(tuning_state(db, row)["changes"])
    label = f"Tuning applied ({n} value{'s' if n != 1 else ''} changed)" if n else "Tuning applied"
    return apply_update(db, plan_id, base_version, today, label=label, params=_tuned_params(db, row), replan=True)


def restore_version(db: Session, plan_id: int, version_id: int) -> bool:
    """Restore a version: new current version, copy of the old one (plan and
    schedule changes); False if the plan or the version does not exist."""
    row = db.get(SavedPlan, plan_id)
    v = db.get(SavedPlanVersion, version_id)
    if not row or not v or v.plan_id != plan_id:
        return False
    if v.number == versions.head(db, row).number:
        return True
    # intensity slider: that of the restored version (otherwise the next update
    # would reapply the current slider to a plan computed without it)
    old_plan = json.loads(v.payload_json)["plan"]
    _set_param_adjust(row, int(old_plan.get("adjust") or 0))
    _set_param_runs_changes(row, old_plan.get("runs_changes") or [])  # same for workouts / week
    # same for the generation options and the tuning the version was computed with
    params = json.loads(row.params_json)
    params = _with_options(params, old_plan, {"quality_delta": old_plan.get("quality_delta") or 0,
                                              "max_week_km": old_plan.get("max_week_km")}, date.today())
    params["tuning"] = (old_plan.get("tuning") or {}).get("overrides") or {}
    params["tuning_snapshot"] = _tuning_snapshot(params, old_plan.get("goal"))
    row.params_json = json.dumps(params)
    _mark_followed(db, row, date.today())  # shown as it was, until the next run or change of level
    versions.add(db, row, versions.KIND_RESTORED, f"Restored v{v.number} ({v.kind} of {v.created_at:%d %b %H:%M})",
                 v.payload_json, v.overrides_json, {"restored_from": v.number}, computed_at=v.computed_at)
    return True


def delete_version(db: Session, plan_id: int, version_id: int) -> bool | None:
    """Delete an old version: True if deleted, False if it is the current version
    (kept), None if the plan or the version does not exist."""
    row = db.get(SavedPlan, plan_id)
    v = db.get(SavedPlanVersion, version_id)
    if not row or not v or v.plan_id != plan_id:
        return None
    return versions.delete_version(db, row, v)


def delete_old_versions(db: Session, plan_id: int) -> int | None:
    """Delete every version except the current one; None if the plan does not exist."""
    row = db.get(SavedPlan, plan_id)
    return versions.delete_old(db, row) if row else None


def renumber_versions(db: Session, plan_id: int) -> int | None:
    """Number the kept versions again from 1; the current version's new number, None if no plan."""
    row = db.get(SavedPlan, plan_id)
    return versions.renumber(db, row) if row else None


def list_versions(db: Session, plan_id: int) -> list[dict] | None:
    row = db.get(SavedPlan, plan_id)
    return versions.list_versions(db, row) if row else None


def version_view(db: Session, plan_id: int, version_id: int, today: date | None = None) -> dict | None:
    """A read-only version (plan displayed with its schedule changes and the
    completed runs) and its comparison with the current version (`diff`: before = this
    version, after = current version, both with the current schedule changes), without restoring anything;
    None if not found."""
    row = db.get(SavedPlan, plan_id)
    v = db.get(SavedPlanVersion, version_id)
    if not row or not v or v.plan_id != plan_id:
        return None
    today = today or date.today()
    head = versions.head(db, row)
    stored = json.loads(v.payload_json)
    shown, notes = _displayed(stored, ov.normalized(json.loads(v.overrides_json or "null")), today)
    overrides = _overrides(row)
    current, _ = _displayed(json.loads(row.payload_json), overrides, today)
    # compared with the current schedule changes on both sides (like an update preview): the diff shows what the
    # recomputations changed, not the athlete's own edits made since (a workout moved or swapped for the one run)
    kept, _ = ov.dropped(overrides, stored["plan"], ov.context(stored))
    base, _ = _displayed(stored, kept, today)
    attach_done(db, shown["plan"], today)
    return {"version": versions.version_dict(v, head.number), "current_number": head.number,
            "today": today.isoformat(), "race": shown["race"], "plan": shown["plan"],
            "override_notes": notes, "diff": versions.plan_diff(base, current, today)}


# --- Schedule edits ----------------------------------------------------------------

def _save_overrides(db: Session, row: SavedPlan, data: dict) -> None:
    """Schedule changes stored in the plan and in its current version."""
    text = None if ov.is_empty(data) else json.dumps(data)
    head = versions.head(db, row)
    row.overrides_json = head.overrides_json = text
    db.commit()


def _plan_dates(stored: dict) -> set[str]:
    return {d["date"] for w in stored["plan"]["weeks"] for d in w["days"]}


def set_overrides(db: Session, plan_id: int, changes: dict[str, dict | None], today: date | None = None,
                  extra: dict[str, list[dict]] | None = None, removed: dict[str, list[str]] | None = None) -> str | None:
    """Store day changes (date -> value, None = back to the plan), extra
    workouts (date -> list, empty = removed) and deleted plan workouts (date ->
    types, empty = restored); return the reason for a refusal, None if done. Non-existent plan:
    KeyError."""
    row = db.get(SavedPlan, plan_id)
    if not row:
        raise KeyError(plan_id)
    today = today or date.today()
    stored = json.loads(row.payload_json)
    ctx = ov.context(stored)
    plan_dates = _plan_dates(stored)
    moved_in = ov.moved_in_dates(_overrides(row), today)
    for day, value in changes.items():
        problem = ov.edit_problem(day, value, plan_dates, ctx["race_date"], today, moved_in, ctx["races"])
        if problem:
            return f"{day} : {problem}"
    for day, values in (extra or {}).items():
        problem = ov.extra_problem(day, values, plan_dates, ctx["race_date"], today, moved_in, ctx["races"])
        if problem:
            return f"{day} : {problem}"
    for day, kinds in (removed or {}).items():
        problem = ov.removed_problem(day, kinds, plan_dates, ctx["race_date"], today, ctx["races"])
        if problem:
            return f"{day} : {problem}"
    with _frozen(stored):
        merged = ov.merged(_overrides(row), changes, stored["plan"], ctx, extra, removed)
    _save_overrides(db, row, merged)
    return None


def set_double_threshold(db: Session, plan_id: int, day: str, on: bool, today: date | None = None) -> tuple[str | None, list[str]]:
    """Add (on) or remove a double threshold day (app.plan.double_threshold); return the reason for a
    refusal (None if done) and the notes on what was adapted. Non-existent plan: KeyError."""
    row = db.get(SavedPlan, plan_id)
    if not row:
        raise KeyError(plan_id)
    today = today or date.today()
    data = _overrides(row)
    if not on:
        set_days, extra = double_threshold.removal(data, day)
        if not set_days and not extra:
            return "no double threshold on that day", []
        return set_overrides(db, plan_id, set_days, today, extra=extra), []
    stored = json.loads(row.payload_json)
    shown, _ = _displayed(stored, data, today)
    problem = double_threshold.problem(shown["plan"], data, day, today, ov.context(stored)["race_date"],
                                       double_threshold.is_enabled(db))
    if problem:
        return problem, []
    set_days, extra, notes = double_threshold.changes(shown["plan"], data, day, today)
    return set_overrides(db, plan_id, set_days, today, extra=extra), notes


def set_pattern(db: Session, plan_id: int, pattern: dict | None, today: date | None = None) -> str | None:
    """Template layout (weekday -> type) of the weeks from `pattern["from"]`;
    it replaces the day changes of these weeks. None: removes the template layout.
    Return the reason for a refusal, None if done. Non-existent plan: KeyError."""
    row = db.get(SavedPlan, plan_id)
    if not row:
        raise KeyError(plan_id)
    today = today or date.today()
    data = _overrides(row)
    if pattern is not None:
        problem = ov.pattern_problem(pattern, _plan_dates(json.loads(row.payload_json)), today)
        if problem:
            return problem
        pattern = {"from": pattern["from"], "days": {str(k): v for k, v in pattern["days"].items()}}
        # changes of these weeks removed, as well as those of upcoming earlier days that take
        # their workout from them (half of a swap with these weeks: otherwise the workout of the earlier
        # day would be lost); past days kept (history)
        data["days"] = {d: v for d, v in data["days"].items() if d < pattern["from"] and (
            d < today.isoformat() or (v.get("from") or "") < pattern["from"])}
    data["pattern"] = pattern
    _save_overrides(db, row, data)
    return None


def reset_overrides(db: Session, plan_id: int, today: date | None = None) -> bool:
    """Remove the upcoming schedule changes and the template layout (past days
    remain: history); False if the plan does not exist."""
    row = db.get(SavedPlan, plan_id)
    if not row:
        return False
    first = (today or date.today()).isoformat()
    data = _overrides(row)
    _save_overrides(db, row, {"days": {d: v for d, v in data["days"].items() if d < first}, "pattern": None,
                              "extra": {d: v for d, v in data["extra"].items() if d < first},
                              "removed": {d: v for d, v in data["removed"].items() if d < first}})
    return True


# --- Chargement -------------------------------------------------------------------------------

def _pending(db: Session, since: datetime) -> dict:
    """Runs (run, ride) completed after the last computation of the plan."""
    n = (db.query(Activity)
         .filter(Activity.type.in_(RUN_TYPES | RIDE_TYPES), Activity.start_date_local > since)
         .count())
    return {"new_activities": n, "since": since.isoformat(timespec="seconds")}


def _calibration_state(db: Session, stored: dict, params: dict) -> dict:
    """VO2max / MAS calibration (Analysis tab) with which the displayed version was computed,
    compared with the current setting: different -> "Update › From performed workouts" to apply it. Not applicable
    if the plan has an imposed MAS (it sets all paces). Plan computed before the calibration
    was stored in the plan: 0 %."""
    plan_pct = (stored.get("level") or {}).get("calibration_pct") or 0.0
    current = round((physio_settings.vo2max_factor(db) - 1) * 100, 1)
    applies = not params.get("mas")
    return {"plan_pct": plan_pct, "current_pct": current,
            "changed": applies and abs(current - plan_pct) >= 0.05}


def _freeze_start_point(db: Session, stored: dict, params: dict, row: SavedPlan) -> None:
    """"Your starting point" (How this plan is computed) describes the runner before the plan, as at its
    creation (service.start_point, same start date as the generation: clamped to MAX_PAST_START_WEEKS).
    Each update re-reads the history at its own date (the generation keeps the +10 % long-run rule on the
    real latest runs): without this, a long run of the plan would replace the starting one. Display only."""
    created = row.created_at.date()
    start = date.fromisoformat(params["start_date"]) if params.get("start_date") else created
    start = max(start, created - timedelta(weeks=MAX_PAST_START_WEEKS))
    point = cached(db, ("start_point", start, created), lambda: start_point(db, start, created))
    stored["history"] = {**(stored.get("history") or {}), **point}


def trip_change(db: Session, stored: dict, today: date) -> dict | None:
    """Upcoming mountain trips / shock weekends of Calendar differ from those the stored trail plan was built with:
    {"summary"}; None in step or for another plan."""
    race = stored.get("race")
    weeks = stored["plan"].get("weeks") or []
    if not race or not is_trail_goal(stored["plan"].get("goal") or "") or not weeks:
        return None
    last = race["event_date"]
    held = {t["start"] for w in weeks for t in w.get("trips") or () if t["start"] >= today.isoformat()}
    declared = {t["start"] for t in terrain_store.load(db).get("trips", []) if today.isoformat() <= t["start"] < last}
    if held == declared:
        return None
    return {"summary": "mountain trips or shock weekends changed in the Calendar tab"}


def load_plan(db: Session, plan_id: int, today: date | None = None) -> dict | None:
    """Plan as saved (current version + schedule changes), with the completed
    runs and the races re-read live."""
    row = db.get(SavedPlan, plan_id)
    if not row:
        return None
    today = today or date.today()
    head = versions.head(db, row)
    overrides = _overrides(row)
    stored, notes = _displayed(json.loads(row.payload_json), overrides, today)
    attach_done(db, stored["plan"], today)
    # easy runs of the next days adapted to the latest RPE: display layer, stored plan unchanged
    with _frozen(stored):
        adapt_plan(stored["plan"], today)
    _live_level(db, stored, json.loads(row.params_json), today)
    stored["estimate"] = live_estimate(db, stored, today)  # actuals of past weeks, today's level
    race = stored["race"]
    stored["trail_estimate"] = race_trail_estimate(db, race, stored["plan"].get("goal"), today)  # results up to today
    stored["safety"] = race_safety(db, race, stored["plan"].get("goal"), today)
    if race:  # maintenance plan: no race
        race["days_left"] = (date.fromisoformat(race["event_date"]) - today).days
    n_versions = db.query(SavedPlanVersion).filter(SavedPlanVersion.plan_id == row.id).count()
    saved = {**_summary(row), "version": versions.version_dict(head, head.number), "versions_count": n_versions,
             "pending": _pending(db, head.computed_at),
             "season_change": season_change(db, {**json.loads(row.payload_json), "params": json.loads(row.params_json or "{}")}, today),
             "interruption_change": interruption_change(db, json.loads(row.payload_json)),
             "trip_change": trip_change(db, json.loads(row.payload_json), today)}
    level = int(stored["plan"].get("adjust") or 0)  # that of the displayed plan (see set_adjust, restore_version)
    readiness = get_readiness(db, today)
    feedback = fb.review(stored["plan"], readiness.get("history", []), level, today)
    params = json.loads(row.params_json)
    _freeze_start_point(db, stored, params, row)
    unwell = params.get("unwell")
    if unwell and unwell["until"] < today.isoformat():
        unwell = None  # period passed: automatic return to the plan slider
    return {**base_payload(db, today), "today": today.isoformat(), **stored, "saved": saved,
            "overrides": overrides, "override_notes": notes, "feedback": feedback, "unwell": unwell,
            "realign_dismissed": params.get("realign_dismissed"),
            "calibration": _calibration_state(db, stored, params),
            "double_threshold": double_threshold.state(db, stored["plan"], overrides, today,
                                                       (stored.get("race") or {}).get("event_date")),
            "update_state": {"options": options_state(params, stored["plan"], today), "tuning": tuning_state(db, row)},
            "readiness": {k: readiness.get(k) for k in ("available", "score", "level", "date")}}


def set_adjust(db: Session, plan_id: int, level: int, today: date | None = None) -> dict | None:
    """Intensity slider of the plan (-2..+2, see app.plan.feedback): stored in its settings,
    upcoming weeks are recomputed (new version if the plan changes). None if the plan
    does not exist."""
    row = db.get(SavedPlan, plan_id)
    if not row:
        return None
    previous = int(json.loads(row.params_json).get("adjust") or 0)
    _set_param_adjust(row, max(-2, min(2, int(level))))
    db.commit()
    result = apply_update(db, plan_id, today=today)
    if result is not None and not result.get("possible", True):
        _set_param_adjust(row, previous)  # plan not recomputable: the slider stays that of the displayed plan
        db.commit()
    return result


def _set_param_adjust(row: SavedPlan, level: int) -> None:
    """Intensity slider in the plan settings (absent = 0), without commit."""
    params = json.loads(row.params_json)
    if level:
        params["adjust"] = level
    else:
        params.pop("adjust", None)
    row.params_json = json.dumps(params)


def set_runs_from(db: Session, plan_id: int, monday: str, runs: int, today: date | None = None) -> str | dict | None:
    """Number of workouts per week from the week of Monday `monday` (ISO): replaces the
    changes of this week and the following ones, then recomputes the plan (new version if it
    changes). Return the update result, a message if the request is refused, None if
    the plan does not exist."""
    row = db.get(SavedPlan, plan_id)
    if not row:
        return None
    today = today or date.today()
    current_monday = (today - timedelta(days=today.weekday())).isoformat()
    plan = json.loads(row.payload_json)["plan"]
    mondays = [w["monday"] for w in plan["weeks"]]
    if monday not in mondays:
        return "Week outside the plan."
    if monday < current_monday:
        return "Past week: its number of workouts no longer changes."
    params = json.loads(row.params_json)
    previous = list(params.get("runs_changes") or [])
    kept = [c for c in previous if c["from"] < monday]
    before = kept[-1]["runs"] if kept else params.get("runs_per_week") or plan.get("runs_per_week")
    changes = kept + ([{"from": monday, "runs": int(runs)}] if int(runs) != before else [])
    _set_param_runs_changes(row, changes)
    db.commit()
    result = apply_update(db, plan_id, today=today)
    if result is not None and not result.get("possible", True):
        _set_param_runs_changes(row, previous)  # plan not recomputable: previous setting
        db.commit()
    return result


def _update_params(db: Session, plan_id: int, mutate, today: date | None = None) -> dict | None:
    """Change the plan settings (`mutate(params)` in place), then recompute the upcoming weeks
    (new version if the plan changes); previous settings restored if the plan is no longer computable.
    None if the plan does not exist."""
    row = db.get(SavedPlan, plan_id)
    if not row:
        return None
    previous = row.params_json
    params = json.loads(previous)
    mutate(params)
    row.params_json = json.dumps(params)
    db.commit()
    result = apply_update(db, plan_id, today=today)
    if result is not None and not result.get("possible", True):
        row.params_json = previous
        db.commit()
    return result


def _upcoming_monday(db: Session, plan_id: int, monday: str, today: date | None) -> str | None:
    """Message if `monday` is not a current or upcoming week of the plan, otherwise None."""
    row = db.get(SavedPlan, plan_id)
    if not row:
        return None
    today = today or date.today()
    current_monday = (today - timedelta(days=today.weekday())).isoformat()
    if monday not in {w["monday"] for w in json.loads(row.payload_json)["plan"]["weeks"]}:
        return "Week outside the plan."
    if monday < current_monday:
        return "Past week: it no longer changes."
    return None


def set_week_settings(db: Session, plan_id: int, monday: str, adjust: int | None = None,
                      recovery: bool | None = None, *, clear_adjust: bool = False,
                      clear_recovery: bool = False, today: date | None = None) -> str | dict | None:
    """Settings of a current or upcoming week: own intensity slider (-2..+2, instead
    of the plan's) and recovery week imposed (True) or removed (False), even against the
    structure. `clear_*`: the week goes back to the plan setting. Return the update
    result, a message if the request is refused, None if the plan does not exist."""
    if db.get(SavedPlan, plan_id) is None:
        return None
    problem = _upcoming_monday(db, plan_id, monday, today)
    if problem:
        return problem

    def mutate(params: dict) -> None:
        for key, value, clear in (("week_adjust", adjust, clear_adjust), ("recovery_weeks", recovery, clear_recovery)):
            values = dict(params.get(key) or {})
            if clear:
                values.pop(monday, None)
            elif value is not None:
                values[monday] = max(-2, min(2, int(value))) if key == "week_adjust" else bool(value)
            if values:
                params[key] = values
            else:
                params.pop(key, None)

    return _update_params(db, plan_id, mutate, today)


def set_unwell(db: Session, plan_id: int, level: int, days: int, today: date | None = None) -> dict | None:
    """"Unwell" mode (Runna): slider `level` (-1 / -2) on the weeks covering the next
    `days` days, then automatic return to the plan slider (the following weeks are not
    touched). `level` 0: mode removed, weeks returned to the plan slider."""
    today = today or date.today()

    def mutate(params: dict) -> None:
        week_adjust = dict(params.get("week_adjust") or {})
        for monday in (params.get("unwell") or {}).get("weeks", []):  # previous mode removed
            week_adjust.pop(monday, None)
        params.pop("unwell", None)
        if level:
            until = today + timedelta(days=max(1, days) - 1)
            monday = today - timedelta(days=today.weekday())
            weeks = []
            while monday <= until:
                week_adjust[monday.isoformat()] = max(-2, min(-1, int(level)))
                weeks.append(monday.isoformat())
                monday += timedelta(weeks=1)
            params["unwell"] = {"level": int(level), "from": today.isoformat(), "until": until.isoformat(), "weeks": weeks}
        if week_adjust:
            params["week_adjust"] = week_adjust
        else:
            params.pop("week_adjust", None)

    return _update_params(db, plan_id, mutate, today)


def realign(db: Session, plan_id: int, action: str, today: date | None = None) -> dict | None:
    """Return after missed workouts (Runna), for the current week:
    - "skip": missed workouts left aside, plan unchanged;
    - "shift": the week takes over the content of the previous one, and so on until the
      next recovery week (see build_plan, `shift_weeks`);
    - "soft": plan unchanged, current week at -1.
    In all cases, the offer is no longer made for this week."""
    today = today or date.today()
    monday = (today - timedelta(days=today.weekday())).isoformat()

    def mutate(params: dict) -> None:
        params["realign_dismissed"] = monday
        if action == "shift":
            params["shift_weeks"] = sorted(set(params.get("shift_weeks") or []) | {monday})
        elif action == "soft":
            params["week_adjust"] = {**(params.get("week_adjust") or {}), monday: -1}

    return _update_params(db, plan_id, mutate, today)


def set_quality_delta(db: Session, plan_id: int, delta: int, today: date | None = None) -> dict | None:
    """Number of quality workouts of the upcoming weeks: -2 none, -1 one, 0 two (normal),
    +1 three; past weeks stay frozen."""
    def mutate(params: dict) -> None:
        if delta:
            params["quality_delta"] = max(-2, min(1, int(delta)))
        else:
            params.pop("quality_delta", None)

    return _update_params(db, plan_id, mutate, today)


def _set_param_runs_changes(row: SavedPlan, changes: list[dict]) -> None:
    """Changes of the number of workouts in the plan settings (absent = none), without commit."""
    params = json.loads(row.params_json)
    if changes:
        params["runs_changes"] = changes
    else:
        params.pop("runs_changes", None)
    row.params_json = json.dumps(params)


def delete_all_plans(db: Session) -> int:
    """Delete all saved plans and their versions; return the number deleted."""
    rows = db.query(SavedPlan).all()
    for row in rows:
        versions.delete_all(db, row.id)
        db.delete(row)
    db.commit()
    return len(rows)


def delete_plan(db: Session, plan_id: int) -> bool:
    """Delete a saved plan and its versions; False if it does not exist."""
    row = db.get(SavedPlan, plan_id)
    if not row:
        return False
    versions.delete_all(db, plan_id)
    db.delete(row)
    db.commit()
    return True
