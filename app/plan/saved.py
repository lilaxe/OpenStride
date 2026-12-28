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
the tuning it was computed with. Weeks unticked in the preview stay as they were (`keep`), and are marked so in the
stored plan: the next updates, automatic ones included, leave them as they are until they are ticked in a preview.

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
from collections.abc import Collection
from datetime import date, datetime, timedelta

from sqlalchemy import func
from sqlalchemy.orm import Session, load_only

from app.db.database import SessionLocal
from app.db.models import Activity, RaceEvent, SavedPlan, SavedPlanVersion
from app.fitness import mas_test, physio_settings
from app.fitness.activity_types import RIDE_TYPES, RUN_TYPES
from app.fitness.cache import cached
from app.fitness.level import current_level
from app.fitness.race_prediction import share_today
from app.fitness.vdot import mas_kmh, vo2max_leger
from app.goals.races import infer_kind, road_goal_key
from app.goals.service import delete_event, event_to_dict, race_of_plan, upcoming_events
from app.plan import double_threshold
from app.plan import feedback as fb
from app.plan import overrides as ov
from app.plan import dplus, urban
from app.plan.terrain import COVERAGE_ALERT
from app.plan import versions
from app.plan.easy_runs import adapt_plan
from app.plan.live_estimate import live_estimate
from app.plan.meta import plan_meta
from app.plan.placement import refresh_circuits
from app.strength import journal
from app.plan import tracking, tuning, tuning_store, tuning_tab
from app.plan.trail_goals import is_trail_goal
from app.plan.service import (
    MAINTENANCE_GOAL, MAX_PAST_START_WEEKS, attach_done, base_payload, calendar_race, manual_race_name, plan_payload, race_safety,
    race_trail_estimate, start_point, warm_cache,
)
from app.wellness.readiness import get_readiness
from app.plan.saved_changes import (
    interruption_note,
    season_note,
    shift_note,
    interruption_change,
    race_change,
    season_change,
    terrain_change,
    trip_change,
)
from app.plan.saved_options import current_monday, options_label, options_state, with_options
from app.plan.saved_progress import (
    adapted_trajectory,
    fill_past_volumes,
    keep_done_circuit,
    keep_weeks,
    keepable_weeks,
    kept_weeks,
    merge_weeks,
    updated_quality_shift,
    run_days,
    stored_quality,
)
from app.plan.saved_view import completed_circuits, displayed, frozen_tuning, overrides_of, undo_steps

# payload fields specific to the plan (the rest, races in particular, is re-read at each load);
# fitness and history serve the explanation of the computation ("How this plan is computed")
STORED_KEYS = ("race", "reference", "plan", "target", "estimate", "fitness", "history", "level", "endurance")

log = logging.getLogger(__name__)


class VersionConflict(Exception):
    """The plan has changed (another update, restore) since the preview."""


# settings kept with the plan but without direct effect on the computation ("unwell" mode: its
# weeks are already in week_adjust; realignment offered and dismissed; effective tuning values the
# plan was generated with, compared with the current ones: see tuning_state; data the plan was last computed on: see follow)
UI_ONLY_PARAMS = ("unwell", "realign_dismissed", "tuning_snapshot", "followed", "auto_paused")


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
        event = calendar_race(upcoming_events(db, limit=None), p.get("event_id"))
        if event:
            p.update(event_id=event["id"], race_date=event["event_date"],
                     race_km=event["distance_km"], race_name=event["name"], **_race_trail(event))
    elif p.get("event_id") and (event := db.get(RaceEvent, p["event_id"])):
        p.update(_race_trail(event_to_dict(event)))
    return p


# settings entered for the distance of the race: they mean nothing for another one
DISTANCE_PARAMS = ("goal", "target_s", "race_pct", "endurance_pct")
DISTANCE_CHANGE = 0.05  # beyond this share of the distance, another race: the settings above are dropped


def _with_race(params: dict, race: dict) -> dict:
    """Settings brought in step with a race: date, distance, name, kind, D+; the settings entered for its former
    distance are dropped when it changes."""
    p = {k: v for k, v in params.items() if k not in RACE_TRAIL_KEYS}
    old, new = p.get("race_km"), race.get("distance_km")
    changed_kind = params.get("race_kind") and params["race_kind"] != race.get("kind")
    if changed_kind or (old and new and abs(new - old) > DISTANCE_CHANGE * old):
        for key in DISTANCE_PARAMS:
            p.pop(key, None)
    return {**p, "race_date": race["event_date"], "race_km": new, "race_name": race["name"], **_race_trail(race)}


def _following_race(db: Session, params: dict) -> dict:
    """Settings following the race of Calendar if it still exists (unchanged otherwise)."""
    event = db.get(RaceEvent, params["event_id"]) if params.get("event_id") else None
    return _with_race(params, event_to_dict(event)) if event else params


def _payload_for(db: Session, params: dict, week_offset: int = 0, today: date | None = None,
                 **context) -> dict:
    """Plan recomputed for resolved settings, following the race if it still exists.
    `context`: plan_payload arguments specific to recomputation (frozen trajectory, starting
    volume floor, history and fitness already computed)."""
    p = _following_race(db, dict(params))
    event = db.get(RaceEvent, p["event_id"]) if p.get("event_id") else None
    if event:
        p["race_target"] = event.target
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


def _summary(row: SavedPlan, params: dict | None = None) -> dict:
    """Summary of a saved plan for the Plan menu list."""
    if params is None:
        params = json.loads(row.params_json)
    return {"id": row.id, "name": row.name, "race_name": params.get("race_name"),
            "race_date": params.get("race_date"), "created_at": row.created_at.isoformat(timespec="seconds"),
            "updated_at": row.updated_at.isoformat(timespec="seconds"), "params": params}


def planned_strength(db: Session, day: date) -> list[dict]:
    """Strength workouts the saved plans hold in the week of `day`, once each, those of that day first: what an activity
    tagged as strength can be."""
    monday = (day - timedelta(days=day.weekday())).isoformat()
    found: dict[str, dict] = {}
    for row in db.query(SavedPlan).all():
        shown, _ = displayed(json.loads(row.payload_json), overrides_of(row), date.today(), db)
        days = next((w["days"] for w in shown["plan"]["weeks"] if w["monday"] == monday), [])
        for d in sorted(days, key=lambda d: d["date"] != day.isoformat()):
            for s in d["sessions"]:
                if s["kind"] == "S":
                    found.setdefault(s["id"], {"session_id": s["id"], "name": s["name"], "date": d["date"],
                                                   "equiv_m": dplus.session_equiv(s)})
    return list(found.values())


def list_plans(db: Session) -> list[dict]:
    rows = db.query(SavedPlan).options(load_only(
        SavedPlan.id, SavedPlan.name, SavedPlan.created_at, SavedPlan.updated_at, SavedPlan.params_json))
    return [_summary(r) for r in rows.order_by(SavedPlan.updated_at.desc())]


RACE_NAMES = {"5k": (5, "5 km"), "10k": (10, "10 km"), "half": (21.0975, "Half marathon"), "marathon": (42.195, "Marathon")}


def _race_name(plan_name: str, day: date, km: float | None, kind: str) -> str:
    """Name in Calendar of a race entered in the plan: the name given to the plan, otherwise its distance."""
    if plan_name.strip() and plan_name.strip() != manual_race_name(day):
        return plan_name.strip()
    if not km:
        return "Race"
    usual, text = RACE_NAMES[road_goal_key(km)]
    if kind == "road" and abs(km - usual) <= 0.01 * usual:
        return text
    return f"{'Trail ' if kind == 'trail' else ''}{km:g} km"


def _race_in_calendar(db: Session, plan_name: str, params: dict) -> tuple[dict, bool]:
    """Settings of a new plan whose race was entered by hand, tied to that race in Calendar: the one already there,
    otherwise added. Returns (settings, added)."""
    if params.get("maintenance") or params.get("event_id") or not params.get("race_date"):
        return params, False
    day, km, gain = date.fromisoformat(params["race_date"]), params.get("race_km"), params.get("race_gain_m")
    kind = params.get("race_kind") or infer_kind(params.get("race_name"), km, gain)
    event, added = race_of_plan(
        db, params.get("race_name") or _race_name(plan_name, day, km, kind), day, km, kind,
        priority=params.get("race_priority") or "A", elevation_gain_m=gain, elevation_loss_m=params.get("race_loss_m"),
        cutoff_h=params.get("race_cutoff_h"))
    return {**_with_race(params, event), "event_id": event["id"]}, added


def create_plan(db: Session, name: str, params: dict) -> dict | None:
    """Generate and save a plan (version 1); None if no plan is possible with these
    settings. A race entered by hand joins Calendar (_race_in_calendar). Maintenance plan: cycle of `maintenance_weeks` weeks from the current
    week, weekly volume frozen at save time (recovery weeks, RPE and intensity slider as
    for a prep)."""
    resolved = _resolved_params(db, params)
    if not resolved.get("race_date") and not resolved.get("maintenance"):
        return None
    resolved, race_added = _race_in_calendar(db, name, resolved)
    payload = {}
    try:
        payload = _payload_for(db, resolved)
    finally:
        if race_added and not payload.get("plan"):
            delete_event(db, resolved["event_id"])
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
    resolved["tuning_snapshot"] = _tuning_snapshot(resolved, payload["plan"])
    resolved["followed"] = _data_state(db, resolved, payload["plan"].get("goal"), date.today())
    _date_break(payload["plan"], {}, date.today())
    now = datetime.now()
    payload_json = json.dumps(_stored(payload))
    row = SavedPlan(name=name.strip(), params_json=json.dumps(resolved), payload_json=payload_json,
                    created_at=now, updated_at=now)
    db.add(row)
    db.commit()
    versions.add(db, row, versions.KIND_CREATED, "Plan created", payload_json, None)
    return _summary(row)


_follow_lock = threading.Lock()  # two tabs opening the plan together: one update


def set_auto_update(db: Session, plan_id: int, enabled: bool) -> bool:
    """Pause background updates for an alternative plan. Manual updates and activity tracking stay available."""
    with _follow_lock:
        row = db.get(SavedPlan, plan_id, populate_existing=True)
        if not row:
            return False
        params = json.loads(row.params_json)
        if enabled:
            params.pop("auto_paused", None)
        else:
            params["auto_paused"] = True
        row.params_json = json.dumps(params)
        db.commit()
        return True


def _data_state(db: Session, params: dict, goal: str | None, today: date) -> dict:
    """What a plan is computed on, as compared by follow: runs and rides recorded, week in progress, level and share of
    MAS of the Analysis tab (None when the plan has its own: MAS or endurance entered, plan without a race)."""
    n, last = (db.query(func.count(Activity.id), func.max(Activity.start_date_local))
               .filter(Activity.type.in_(RUN_TYPES | RIDE_TYPES)).one())
    level = None if params.get("mas") else current_level(db, today)
    share = None if params.get("endurance_pct") or params.get("maintenance") or not goal else (
        share_today(db, goal, today, (params.get("race_pct") or 0) / 100 or None)["predicted"])
    return {"runs": n, "last_run": last.isoformat() if last else None, "week": current_monday(today),
            "vdot": level["vdot"] if level else None, "share": share,
            **({"trail_volume": "km-effort"} if goal and is_trail_goal(goal) else {})}  # rules the volume follows


def _mark_followed(db: Session, row: SavedPlan, today: date, plan: dict | None = None) -> None:
    """Record the data the current version is in step with, without commit. `plan`: that version, when it is not stored
    in the row yet (its goal changes with the distance of the race)."""
    params = json.loads(row.params_json)
    plan = plan or json.loads(row.payload_json)["plan"]
    params["followed"] = _data_state(db, params, plan.get("goal"), today)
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
        return "Now follows the level of Analysis"
    if before.get("trail_volume") != after.get("trail_volume"):
        return "Trail volume now counted in km-effort (km + D+ / 100)"
    new = after["runs"] - before["runs"]
    if new > 0:
        return f"{new} new run{'s' if new > 1 else ''}"
    if before["vdot"] != after["vdot"] or before["share"] != after["share"]:
        return "Level changed in Analysis" if before["vdot"] != after["vdot"] else "Endurance changed in Analysis"
    return "New week" if before["week"] != after["week"] else "Activities changed"


def follow(db: Session, plan_id: int, today: date | None = None) -> None:
    """Bring a saved plan in step with the recorded runs and the Analysis tab, when they changed since its last
    computation: upcoming weeks only, workouts kept while they still fit (see _recompute)."""
    today = today or date.today()
    with _follow_lock:
        row = db.get(SavedPlan, plan_id, populate_existing=True)
        if not row:
            return
        params = json.loads(row.params_json)
        if params.get("auto_paused"):
            return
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


def _date_break(plan: dict, before: dict, today: date) -> None:
    """Day from which the saved plan holds its interruption (`since`), kept by the next computations."""
    if plan.get("interruption"):
        plan["interruption"]["since"] = (before.get("interruption") or {}).get("since") or today.isoformat()


def _recompute(db: Session, row: SavedPlan, today: date, fitness: dict | None = None,
               history: dict | None = None, params: dict | None = None, replan: bool = False,
               keep: Collection[str] = (), terrain: dict | None = None) -> dict | None:
    """Stored plan recomputed for `today` (past weeks frozen, rest regenerated on the
    frozen trajectory); None if no plan is possible (race passed, VO2 unavailable).
    `params`: settings to compute with instead of the stored ones (generation options or tuning
    being previewed). `replan`: the upcoming weeks get a new trajectory (volumes and long runs
    recomputed with the current tuning from this week's planned volume), instead of the frozen one.
    The quality workouts of the stored plan are kept while they still fit (not with `replan`), and
    their paces follow the quality pace shift (app.plan.quality_shift). `keep`: Mondays of the weeks left as stored.
    `terrain`: terrain to compute with instead of that of Tuning."""
    params = json.loads(row.params_json) if params is None else params
    stored = json.loads(row.payload_json)
    old_weeks = stored["plan"]["weeks"]
    current_monday = (today - timedelta(days=today.weekday())).isoformat()
    offset = sum(1 for w in old_weeks if w["monday"] < current_monday)
    # planned volume of past weeks = schedule modified by the user
    shown, _ = displayed(stored, overrides_of(row), today, db)
    with tuning.using(params.get("tuning")):  # the frames of the adaptation follow the tuning of the plan
        trajectory = None if replan else adapted_trajectory(db, shown["plan"], offset, today)
    # old plan without trajectory, or new trajectory: do not restart lower than what it planned this week
    current = next((w for w in old_weeks if w["monday"] == current_monday), None)
    start_km_min = current["target_km"] if current and not trajectory else None
    shift = updated_quality_shift(db, shown, today)
    previous = None if replan else stored_quality(stored["plan"], today)
    payload = _payload_for(db, params, week_offset=offset, today=today, trajectory=trajectory,
                           start_km_min=start_km_min, fitness=fitness, history=history,
                           quality_shift=shift["vdot"], previous_quality=previous, terrain_profile=terrain)
    if not payload.get("plan"):
        return {"refused": NO_PLAN_TEXT.get(payload.get("reason")) or payload.get("reason_text") or "no plan possible"}
    plan = payload["plan"]
    _date_break(plan, stored["plan"], today)
    old_traj = stored["plan"].get("trajectory")
    if replan and plan.get("trajectory") and old_traj:
        # history of the trajectory kept, with the regeneration as an adjustment
        plan["trajectory"]["adjustments"] = [*(old_traj.get("adjustments") or []),
                                             {"kind": "tuning", "from_week": offset + 1, "date": today.isoformat()}]
    plan["weeks"] = merge_weeks(old_weeks, plan["weeks"], today, run_days(db, overrides_of(row), today))
    keep_weeks(stored, payload, keep, today)
    if plan.get("urban") and plan["weeks"]:
        entries = journal.by_dates(db, date.fromisoformat(plan["weeks"][0]["monday"]), today)
        completed = completed_circuits(entries)
        keep_done_circuit(old_weeks, plan["weeks"], completed, today)
        refresh_circuits(plan["weeks"], today.isoformat(), COVERAGE_ALERT, completed)
        urban.refresh_totals(plan["weeks"])
    for w in plan["weeks"]:  # completed runs: re-read at each display, not stored
        w.pop("done_km", None)
        w.pop("done_effort_km", None)
        w.pop("dplus", None)
        for d in w["days"]:
            d.pop("done", None)
            d.pop("strength_done", None)
            d.pop("past", None)
    tracking.clear(plan)  # display layer (plan/tracking.py), not stored
    if shift["runs"]:
        plan["quality_shift"] = shift
    fill_past_volumes(plan)
    plan["meta"] = plan_meta(plan)
    return _stored(payload)


def _week_dplus(plan: dict) -> int | None:
    """D+ of an average build or specific week of a trail plan, as displayed."""
    return (((plan.get("urban") or {}).get("gauges")) or {}).get("placed_m_week")


def _candidate(db: Session, row: SavedPlan, today: date, keep: Collection[str] | None = None, **context) -> dict:
    """Possible update of the plan: new stored plan, changes kept, comparison
    with the plan displayed today. `keep`: Mondays of the weeks left as they are (None: those already kept).
    `context`: see _recompute (params, replan, fitness, history)."""
    stored = json.loads(row.payload_json)
    overrides = overrides_of(row)
    new = _recompute(db, row, today, keep=kept_weeks(stored["plan"]) if keep is None else keep, **context)
    if "refused" in new:
        return {"possible": False, "changed": False, "summary": f"No update possible: {new['refused'].rstrip('.')}. The plan stays as is."}
    before, _ = displayed(stored, overrides, today, db)
    kept, notes = ov.dropped(ov.with_past_fixed(overrides, before["plan"], today), new["plan"], ov.context(new))
    kept = ov.with_copies(kept, new["plan"], ov.context(new))  # a moved workout gone from the new plan: its stand-in no longer changes
    after, _ = displayed(new, kept, today, db)
    diff = versions.plan_diff(before, after, today)
    diff["dplus_week"] = {"before": _week_dplus(before["plan"]), "after": _week_dplus(after["plan"])}
    season = season_note(stored["plan"], new["plan"], today)
    if season:  # B / C races added, removed or moved in Goals (recorded in the version summary)
        diff.update(changed=True, summary="; ".join([season, *([diff["summary"]] if diff["changed"] else [])]))
    interruption = interruption_note(stored["plan"], new["plan"])
    if interruption:  # a break declared, changed or over: the decision is shown with the preview
        diff.update(changed=True, summary="; ".join([interruption["summary"], *([diff["summary"]] if diff["changed"] else [])]))
    step = shift_note(stored["plan"].get("quality_shift"), new["plan"].get("quality_shift"))
    if step:
        diff.update(changed=True, summary="; ".join([step, *([diff["summary"]] if diff["changed"] else [])]))
    if notes:
        parts = [diff["summary"]] if diff["changed"] else []
        diff.update(changed=True, summary="; ".join([*parts, "1 of your edits no longer fits and was removed" if len(notes) == 1 else
                                                         f"{len(notes)} of your edits no longer fit and were removed"]))
    left = [w["index"] for w in new["plan"]["weeks"] if w["monday"] in kept_weeks(new["plan"])]
    if left and diff["changed"]:
        diff["summary"] += f"; {versions.week_ranges(left)} left as planned"
    n_kept = len(kept["days"]) + (1 if kept["pattern"] else 0)
    return {"possible": True, "stored": new, "shown": after["plan"], "overrides": kept, "notes": notes, "overrides_kept": n_kept, **diff,
            **({"interruption": {**new["plan"]["interruption"], **(interruption or {})}} if new["plan"].get("interruption") else {})}


# why the generator gives no plan (service.plan_payload `reason`); beyond the planned range: its own text
NO_PLAN_TEXT = {"past_date": "the race is over", "no_vo2": "no reference VO2 (runs with heart rate, or a race time)",
                "other": "this sport is not prepared"}


def _public(candidate: dict, base_version: int) -> dict:
    return {"base_version": base_version, **{k: v for k, v in candidate.items() if k not in ("stored", "shown", "overrides")}}


def preview_update(db: Session, plan_id: int, today: date | None = None, **context) -> dict | None:
    """Preview of an update (nothing is stored); None if the plan does not exist. `context`: see
    _recompute (`params` / `replan`: generation options or tuning being previewed). Every changed week is shown, with
    `kept` (left as it is until now) and `keepable` (its changes can be refused)."""
    row = db.get(SavedPlan, plan_id)
    if not row:
        return None
    head = versions.head(db, row)
    today = today or date.today()
    cand = _candidate(db, row, today, keep=(), **context)
    if cand["possible"]:
        stored = json.loads(row.payload_json)
        kept, keepable = kept_weeks(stored["plan"]), keepable_weeks(stored, cand["stored"], today)
        for w in cand["weeks"]:
            w.update(kept=w["monday"] in kept & keepable, keepable=w["monday"] in keepable)
    return _public(cand, head.number)


def race_trail_plan(db: Session, race_id: int | None) -> SavedPlan | None:
    """Latest saved trail plan of a race of Calendar."""
    for row in db.query(SavedPlan).order_by(SavedPlan.updated_at.desc()).all() if race_id else []:
        plan = json.loads(row.payload_json).get("plan") or {}
        if json.loads(row.params_json).get("event_id") == race_id and is_trail_goal(plan.get("goal") or ""):
            return row
    return None


def plan_on_terrain(db: Session, row: SavedPlan, terrain: dict, today: date) -> dict | None:
    """Saved plan as shown after an update with this terrain, edits and weeks left as planned included. None when no update is
    possible. Nothing is stored."""
    return _candidate(db, row, today, terrain=terrain).get("shown")


def _terrain_effect(db: Session, row: SavedPlan, today: date) -> dict | None:
    """What the terrain of Tuning would change in a trail plan built with another one: D+ of an average specific
    week, workouts changed. None when an update is refused or changes neither: nothing to signal."""
    stored = json.loads(row.payload_json)
    change = terrain_change(db, stored, today)
    new = _candidate(db, row, today) if change else {"possible": False}
    if not new["possible"]:
        return None
    before, after = new["dplus_week"]["before"], new["dplus_week"]["after"]
    if not new["sessions_changed"] and before == after:
        return None
    return {**change, "id": row.id, "name": row.name, "before_m": before, "after_m": after, "sessions_changed": new["sessions_changed"]}


def terrain_effects(db: Session, today: date | None = None) -> list[dict]:
    """Effect of the terrain of Tuning on each saved trail plan it would change. Nothing is stored."""
    rows = db.query(SavedPlan).order_by(SavedPlan.updated_at.desc()).all()
    return [e for row in rows if (e := _terrain_effect(db, row, today or date.today()))]


def upcoming_phases(db: Session, plan_id: int, today: date) -> str:
    """Weeks to come an update would add to or take from each phase ("+1 base, +3 build"); empty when none."""
    row = db.get(SavedPlan, plan_id)
    new = _candidate(db, row, today)
    return versions.phase_changes(json.loads(row.payload_json), new["stored"], today) if new["possible"] else ""


def apply_update(db: Session, plan_id: int, base_version: int | None = None, today: date | None = None,
                 label: str | None = None, kind: str = versions.KIND_UPDATED, keep: Collection[str] | None = None,
                 **context) -> dict | None:
    """Recompute the plan and store it as a new version if it changes (otherwise the current
    version is realigned, without a new entry); `base_version`: version seen in the preview
    (VersionConflict if the plan has changed since). `context["params"]`: new settings, stored
    with the result; `label`: what was changed, at the start of the version summary; `keep`: see
    _candidate. None if the plan does not exist."""
    row = db.get(SavedPlan, plan_id)
    if not row:
        return None
    today = today or date.today()
    head = versions.head(db, row)
    if base_version is not None and base_version != head.number:
        raise VersionConflict()
    read = (row.params_json, row.payload_json, row.overrides_json)
    cand = _candidate(db, row, today, keep=keep, **context)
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
    row.params_json = json.dumps(_following_race(db, json.loads(row.params_json)))  # its date, also if it is deleted later
    _mark_followed(db, row, today, cand["stored"]["plan"])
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


def _options_context(row: SavedPlan, options: dict, today: date) -> tuple[dict, str]:
    params = json.loads(row.params_json)
    plan = json.loads(row.payload_json)["plan"]
    new = with_options(params, plan, options, today)
    return new, options_label(options_state(params, plan, today), options_state(new, plan, today))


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
                  today: date | None = None, keep: Collection[str] | None = None) -> dict | None:
    """Store the generation options and regenerate the upcoming weeks (new version if they change)."""
    row = db.get(SavedPlan, plan_id)
    if not row:
        return None
    today = today or date.today()
    params, label = _options_context(row, options, today)
    return apply_update(db, plan_id, base_version, today, label=label, params=params, keep=keep)


def _tuning_snapshot(params: dict, plan: dict) -> dict:
    """Effective tuning values of a plan computed with these settings (see tuning_tab.snapshot); `others`: those of the
    other races it prepares, and of the maintenance weeks between them."""
    goal, season = plan.get("goal"), plan.get("season_plan") or {}
    goals = {r["goal"] for r in season.get("races", []) if r.get("goal") and r["goal"] != goal and r.get("weeks")}
    with tuning.using(params.get("tuning")):
        out = tuning_tab.snapshot(goal, bool(params.get("maintenance")))
        others = {g: tuning_tab.snapshot(g) for g in sorted(goals)}
        if season.get("transitions"):
            others["maintenance"] = tuning_tab.snapshot(MAINTENANCE_GOAL, True)
    return {**out, "others": others} if others else out


def tuning_state(db: Session, row: SavedPlan) -> dict:
    """Tuning the plan was generated with compared with the current one: {changed, changes: [{label,
    plan, current}]}. A plan saved before the snapshot existed: its stored overrides, read with the
    current defaults."""
    return _tuning_changes(db, json.loads(row.params_json), json.loads(row.payload_json)["plan"])


def _tuning_changes(db: Session, params: dict, plan: dict) -> dict:
    old = params.get("tuning_snapshot") or _tuning_snapshot(params, plan)
    changes = tuning_tab.snapshot_changes(old, _tuning_snapshot({**params, "tuning": tuning_store.load(db)}, plan))
    return {"changed": bool(changes), "changes": changes}


def _tuned_params(db: Session, row: SavedPlan) -> dict:
    params = json.loads(row.params_json)
    params["tuning"] = tuning_store.load(db)
    params["tuning_snapshot"] = _tuning_snapshot(params, json.loads(row.payload_json)["plan"])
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


def apply_tuning(db: Session, plan_id: int, base_version: int | None = None, today: date | None = None,
                 keep: Collection[str] | None = None) -> dict | None:
    """Regenerate the upcoming weeks with the current tuning and store it with the plan (new version if
    they change)."""
    row = db.get(SavedPlan, plan_id)
    if not row:
        return None
    n = len(tuning_state(db, row)["changes"])
    label = f"Tuning applied ({n} value{'s' if n != 1 else ''} changed)" if n else "Tuning applied"
    return apply_update(db, plan_id, base_version, today, label=label, params=_tuned_params(db, row), replan=True, keep=keep)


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
    old = json.loads(v.payload_json)
    old_plan = old["plan"]
    set_param_adjust(row, int(old_plan.get("adjust") or 0))
    set_param_runs_changes(row, old_plan.get("runs_changes") or [])  # same for workouts / week
    # same for the generation options and the tuning the version was computed with
    params = json.loads(row.params_json)
    params = with_options(params, old_plan, {"quality_delta": old_plan.get("quality_delta") or 0,
                                              "max_week_km": old_plan.get("max_week_km")}, date.today())
    if old.get("race"):  # race as it was in that version (race_change then tells it has moved since)
        params = _with_race(params, old["race"])
        params.pop("target_s", None)
        if (old.get("target") or {}).get("source") == "entered":
            params["target_s"] = old["target"]["seconds"]
    params["tuning"] = (old_plan.get("tuning") or {}).get("overrides") or {}
    params["tuning_snapshot"] = _tuning_snapshot(params, old_plan)
    row.params_json = json.dumps(params)
    versions.add(db, row, versions.KIND_RESTORED, f"Restored v{v.number} ({v.kind} of {v.created_at:%d/%m %H:%M})",
                 v.payload_json, v.overrides_json, {"restored_from": v.number}, computed_at=v.computed_at)
    _mark_followed(db, row, date.today())  # shown as it was, until the next run or change of level
    db.commit()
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
    row = db.get(SavedPlan, plan_id, options=[load_only(SavedPlan.id)])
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
    shown, notes = displayed(stored, ov.normalized(json.loads(v.overrides_json or "null")), today, db)
    overrides = overrides_of(row)
    current, _ = displayed(json.loads(row.payload_json), overrides, today, db)
    # compared with the current schedule changes on both sides (like an update preview): the diff shows what the
    # recomputations changed, not the athlete's own edits made since (a workout moved or swapped for the one run)
    kept, _ = ov.dropped(overrides, stored["plan"], ov.context(stored))
    base, _ = displayed(stored, kept, today, db)
    attach_done(db, shown["plan"], today, since=row.created_at.date())
    return {"version": versions.version_dict(v, head.number), "current_number": head.number,
            "today": today.isoformat(), "race": shown["race"], "plan": shown["plan"],
            "override_notes": notes, "diff": versions.plan_diff(base, current, today)}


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
    if the plan has an imposed MAS (it sets all paces), nor while a MAS test gives the calibration back little by little:
    the level then reaches the plan like any other change of level. Plan computed before the calibration
    was stored in the plan: 0 %."""
    plan_pct = (stored.get("level") or {}).get("calibration_pct") or 0.0
    current = round((physio_settings.vo2max_factor(db) - 1) * 100, 1)
    applies = not params.get("mas") and not mas_test.current(db)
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


def load_plan(db: Session, plan_id: int, today: date | None = None) -> dict | None:
    """Plan as saved (current version + schedule changes), with the completed
    runs and the races re-read live."""
    row = db.get(SavedPlan, plan_id)
    if not row:
        return None
    today = today or date.today()
    head = versions.head(db, row)
    overrides = overrides_of(row)
    original = json.loads(row.payload_json)
    params = json.loads(row.params_json)
    stored, notes = displayed(original, overrides, today, db)
    attach_done(db, stored["plan"], today, since=row.created_at.date())
    # easy runs of the next days adapted to the latest RPE: display layer, stored plan unchanged
    with frozen_tuning(stored):
        adapt_plan(stored["plan"], today)
    _live_level(db, stored, params, today)
    stored["estimate"] = live_estimate(db, stored, today)  # actuals of past weeks, today's level
    race = stored["race"]
    stored["trail_estimate"] = race_trail_estimate(db, race, stored["plan"].get("goal"), today)  # results up to today
    stored["safety"] = race_safety(db, race, stored["plan"].get("goal"), today)
    if race:  # maintenance plan: no race
        race["days_left"] = (date.fromisoformat(race["event_date"]) - today).days
    n_versions = db.query(SavedPlanVersion).filter(SavedPlanVersion.plan_id == row.id).count()
    saved = {**_summary(row, params), "version": versions.version_dict(head, head.number), "versions_count": n_versions,
             "undo": len(undo_steps(row, head)),
             "pending": _pending(db, head.computed_at),
             "race_change": race_change(db, original, params, today),
             "season_change": season_change(db, {**original, "params": params}, today),
             "interruption_change": interruption_change(db, original),
             "trip_change": trip_change(db, original, today),
             "terrain_change": _terrain_effect(db, row, today)}
    level = int(stored["plan"].get("adjust") or 0)  # that of the displayed plan (see set_adjust, restore_version)
    readiness = get_readiness(db, today)
    feedback = fb.review(stored["plan"], readiness.get("history", []), level, today)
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
            "update_state": {"options": options_state(params, stored["plan"], today),
                             "tuning": _tuning_changes(db, params, original["plan"])},
            "readiness": {k: readiness.get(k) for k in ("available", "score", "level", "date")}}


def set_param_adjust(row: SavedPlan, level: int) -> None:
    """Intensity slider in the plan settings (absent = 0), without commit."""
    params = json.loads(row.params_json)
    if level:
        params["adjust"] = level
    else:
        params.pop("adjust", None)
    row.params_json = json.dumps(params)


def set_param_runs_changes(row: SavedPlan, changes: list[dict]) -> None:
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
