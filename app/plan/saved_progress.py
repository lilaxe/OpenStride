"""What was run, carried into the update of a saved plan: past weeks and workouts already done kept as they were, long
runs credited, trajectory lowered when the last weeks fell short (rules: header of app.plan.saved)."""

from collections.abc import Collection
from datetime import date, datetime, timedelta

from sqlalchemy.orm import Session

from app.db.models import Activity
from app.fitness.activity_types import RIDE_TYPES, RUN_TYPES
from app.fitness.copying import fast_copy
from app.plan import quality_shift, tracking
from app.plan.effort import retotal
from app.plan.periodization import race_frames
from app.plan.placement import TRAIL_ENDURANCE_ID
from app.plan.service import attach_done
from app.plan.volume import ADAPT_WEEKS, adapt_volumes
from app.strength.vertical import CIRCUIT_ID


def run_days(db: Session, overrides: dict, today: date) -> set[str]:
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


def merge_weeks(old_weeks: list[dict], new_weeks: list[dict], today: date, run_days: set[str] = frozenset()) -> list[dict]:
    """Past weeks of the old plan + recomputed rest; the days already passed of the current week and the days of
    `run_days` (workout already run on another day, see run_days) keep the originally planned workouts."""
    current_monday = (today - timedelta(days=today.weekday())).isoformat()
    kept = [w for w in old_weeks if w["monday"] < current_monday]
    old_days = {d["date"]: d for w in old_weeks for d in w["days"]}
    for week in new_weeks:
        frozen = {d["date"] for d in week["days"]
                  if d["date"] in old_days and (d["date"] < today.isoformat() or d["date"] in run_days)}
        if frozen or (week["monday"] == current_monday and any(w["monday"] == current_monday for w in old_weeks)):
            week["days"] = [{**d, "sessions": old_days[d["date"]]["sessions"]} if d["date"] in frozen else d
                            for d in week["days"]]
            retotal(week)
    return kept + new_weeks


KEPT = "kept_as_is"  # stored week whose changes were refused in the preview: the next updates leave it as it is too


def kept_weeks(plan: dict) -> set[str]:
    """Mondays (ISO) of the weeks of a stored plan left out of the updates."""
    return {w["monday"] for w in plan["weeks"] if w.get(KEPT)}


def _fixed_events(week: dict) -> tuple:
    """What a week cannot refuse: its races and mountain trips."""
    return bool(week.get("race_week")), sorted(week.get("season_races") or []), sorted(t["start"] for t in week.get("trips") or [])


def keepable_weeks(stored: dict, new: dict, today: date) -> set[str]:
    """Mondays of the weeks to come that can stay as they were planned: none once the race has changed or with an
    interruption (injury, illness), nor a week whose races or trips changed. `stored`, `new`: plans with their `race`."""
    old_race, race = stored.get("race") or {}, new.get("race") or {}
    if (any((old_race.get(k) or None) != (race.get(k) or None) for k in ("event_date", "distance_km", "elevation_gain_m", "kind"))
            or stored["plan"].get("interruption") or new["plan"].get("interruption")):
        return set()
    monday = (today - timedelta(days=today.weekday())).isoformat()
    old = {w["monday"]: w for w in stored["plan"]["weeks"]}
    return {w["monday"] for w in new["plan"]["weeks"]
            if w["monday"] >= monday and w["monday"] in old and _fixed_events(old[w["monday"]]) == _fixed_events(w)}


def keep_weeks(stored: dict, new: dict, mondays: Collection[str], today: date) -> None:
    """The weeks `mondays` of the recomputed plan `new` take back their stored content, and are marked so."""
    held = keepable_weeks(stored, new, today) & set(mondays)
    old = {w["monday"]: w for w in stored["plan"]["weeks"]}
    weeks = [old[w["monday"]] if w["monday"] in held else w for w in new["plan"]["weeks"]]
    new["plan"]["weeks"] = [{**{k: v for k, v in w.items() if k != KEPT}, **({KEPT: True} if w["monday"] in held else {})}
                            for w in weeks]


def keep_done_circuit(old_weeks: list[dict], new_weeks: list[dict], completed: set[str], today: date) -> None:
    """Climbing circuit of this week done today, or before its day: the planned one stays, as it was done."""
    iso, monday = today.isoformat(), (today - timedelta(days=today.weekday())).isoformat()
    old, new = (next((w for w in weeks if w["monday"] == monday), None) for weeks in (old_weeks, new_weeks))
    if not old or not new:
        return
    planned = {d["date"]: s for d in old["days"] for s in d["sessions"] if s.get("id") == CIRCUIT_ID}
    left = sum(1 for day in completed if day >= monday) - sum(1 for day in planned if day < iso)
    if left <= 0:
        return
    for d in new["days"]:
        if d["date"] >= iso and d["date"] in planned:
            d["sessions"] = [fast_copy(planned[d["date"]]) if s.get("id") in (CIRCUIT_ID, TRAIL_ENDURANCE_ID) or (s["kind"] == "S" and s.get("climb")) else s
                             for s in d["sessions"]]

LONG_RUN_DONE_RATIO = 0.9  # long run credited as planned if run at least 90 %


def credited_long_run(week: dict) -> float | None:
    """Long run of a past week for the +10 % rule: the planned one if it was
    run at least LONG_RUN_DONE_RATIO, otherwise the longest run actually completed (app.plan.tracking.run_km: km-effort
    in a trail week, and in a road week beyond 200 m of D+)."""
    runs = [r for d in week["days"] for r in d.get("done", []) if r["sport"] == "run"]
    planned = week.get("long_effort_km") or week.get("long_km") or 0
    done = max((tracking.run_km(r) for r in runs), default=0.0)
    if planned and done >= LONG_RUN_DONE_RATIO * planned:
        return planned
    # trail: its km run on flatter ground credit it too
    if week.get("long_effort_km") and max((r["distance_km"] for r in runs), default=0.0) >= LONG_RUN_DONE_RATIO * week["long_km"] > 0:
        return planned
    return done


def planned_done(week: dict) -> tuple[float, float]:
    """Planned and done volume of a week: km; trail: km-effort, the done one at least its share of the km (a flat
    runner lacks D+, not volume)."""
    if "done_effort_km" not in week:
        return week["planned_km"], week["done_km"]
    planned = week["planned_effort_km"]
    share = week["done_km"] / week["planned_km"] if week["planned_km"] else 0.0
    return planned, round(max(week["done_effort_km"], planned * share), 1)


def adapted_trajectory(db: Session, stored_plan: dict, offset: int, today: date) -> dict | None:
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
        credited[w["index"] - 1] = credited_long_run(w)
    trajectory["past_long_runs"] = credited
    # full weeks since the last adaptation (no double penalty for the same week)
    since = max((a["from_week"] for a in trajectory.get("adjustments") or []), default=1)
    recent = [w for w in past_weeks if w["index"] >= since][-ADAPT_WEEKS:]
    if len(recent) < ADAPT_WEEKS:
        return trajectory
    frames = race_frames(trajectory["goal"], trajectory["n_weeks"], priority=trajectory.get("priority") or "A")
    volumes, info = adapt_volumes(trajectory["volumes"], frames, offset,
                                  [planned_done(w) for w in recent])
    if info and volumes != trajectory["volumes"]:
        trajectory["volumes"] = volumes
        trajectory.setdefault("adjustments", []).append({"kind": "down", **info, "date": today.isoformat()})
    return trajectory


def fill_past_volumes(plan: dict) -> None:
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


def stored_quality(plan: dict, today: date) -> dict[str, dict]:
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


def updated_quality_shift(db: Session, shown: dict, today: date) -> dict:
    """Quality pace shift updated from the quality workouts run since the last step (app.plan.quality_shift)."""
    plan = fast_copy(shown["plan"])
    attach_done(db, plan, today)  # runs done and tracking (km at pace, pace of the reps)
    state, _ = quality_shift.update(shown["plan"].get("quality_shift"), plan, today)
    return state
