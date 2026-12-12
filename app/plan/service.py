"""Plan inputs (race, recent volume, reference VO2) and activities actually
completed, for the Plan tab."""

import logging
import math
import re
import threading
from datetime import date, datetime, timedelta

from sqlalchemy.orm import Session

from app.db.database import SessionLocal
from app.db.models import Activity, ActivityFeedback
from app.fitness import physio_settings
from app.fitness.activity_types import RIDE_TYPES, RUN_TYPES
from app.fitness.cache import fitness_reference, training_history
from app.fitness.coach_analysis import intensity_needs
from app.fitness.history import recent_running
from app.fitness.laps_cache import get_or_fetch_laps
from app.fitness.run_type import run_type_info
from app.fitness.vdot import vdot_from_mas, mas_kmh, vo2max_leger
from app.goals.service import upcoming_events
from app.fitness import endurance as en
from app.plan import tracking, tuning, tuning_store, tuning_tab
from app.plan.easy_runs import adapt_plan
from app.plan.estimate import success_estimate, week_profile
from app.plan.generator import (
    MAINTENANCE_WEEKS,
    PLAN_GOALS,
    build_plan,
    goal_for_distance,
    is_trail,
)
from app.plan.maintenance_focus import NEEDS_WEEKS, maintenance_focus
from app.plan.overrides import warn_plan
from app.plan.week_layout import parse_days
from app.strength import journal
from app.workouts import intensities
from app.workouts.library import LEVELS
from app.workouts.service import reference_vo2

log = logging.getLogger(__name__)

MAX_PAST_START_WEEKS = 12  # new plan started at most 12 weeks back
MIN_TARGET_PACE_S = 150  # 2:30/km: below this, the entered time is surely an error
MAINTENANCE_GOAL = "10k"  # library workouts chosen for a maintenance plan
# A volume block held less than a year ago remains the peak reference: structural
# tolerance (tendons, bones) comes back faster than fitness, and a return towards a volume
# already held is faster than a first build-up. Beyond that, the discounted capacity is used.
PRIOR_BLOCK_MAX_WEEKS = 52


def history_inputs(db: Session, today: date) -> dict:
    """Plan inputs drawn from the whole loaded history:
    - `prior_km`: average volume of the best block if it ended less than a year ago (otherwise
      the discounted capacity); only used to raise the peak cap;
    - `capacity_km`: recoverable capacity (block discounted according to the break): threshold of the fast ramp;
    - `longest_recent_run_km`: longest run of the last 30 days (+10 % rule);
    - `longest_road_run_km`: longest road run of the whole history (marathon estimate)."""
    hist = training_history(db, today)
    block = hist.get("prior_block")
    prior_km = hist.get("prior_capacity_km")
    if block and (block.get("weeks_since") or 0) <= PRIOR_BLOCK_MAX_WEEKS:
        prior_km = max(prior_km or 0, block["mean_km"])
    return {"prior_km": round(prior_km, 1) if prior_km else None,
            "capacity_km": hist.get("prior_capacity_km"),
            "longest_recent_run_km": hist.get("longest_run_30d_km"),
            "longest_road_run_km": hist.get("longest_road_run_km"),
            "longest_road_run_12m_km": hist.get("longest_road_run_12m_km"),
            "prior_block": block}


def parse_target(text: str | None, distance_km: float | None) -> int | None:
    """Target time in seconds from the free text of the race: "1h20", "sub 1h20",
    "1:20:00", "3h05", "45:00", "1:20" (h:mm beyond 15 km, otherwise mm:ss)."""
    if not text:
        return None
    t = text.lower()
    if m := re.search(r"(\d{1,2})\s*h\s*(\d{1,2})?", t):
        return int(m[1]) * 3600 + int(m[2] or 0) * 60
    if m := re.search(r"(\d{1,2}):(\d{2}):(\d{2})", t):
        return int(m[1]) * 3600 + int(m[2]) * 60 + int(m[3])
    if m := re.search(r"(\d{1,3}):(\d{2})", t):
        a, b = int(m[1]), int(m[2])
        return a * 3600 + b * 60 if (distance_km or 0) >= 15 and a <= 9 else a * 60 + b
    if m := re.search(r"(\d{2,3})\s*min", t):
        return int(m[1]) * 60
    return None


def target_pace_s(distance_km: float, target_s: float) -> int:
    """Target pace (s/km) with margin: rounded down to the second, to get under the target
    time (3 h for the marathon = 4:15.96/km -> 4:15, not 4:16 which gives 3:00:01)."""
    return math.floor(target_s / distance_km)


def target_level(goal: str, distance_km: float, target_s: float, end: float | None = None) -> float:
    """Level (VDOT) of the plan's target MAS: the one at which endurance.END_PCT_MAS (85 % for the half), or
    the set `end` share, gives the target pace (with margin), rounded up to the tenth: the
    resulting paces are never slower than the target."""
    mas = 3600 / target_pace_s(distance_km, target_s) / en.end_fraction(goal, end)
    return math.ceil(vdot_from_mas(mas) * 10) / 10


def _done_by_day(db: Session, first_monday: date, last_day: date) -> dict[str, list[dict]]:
    """Runs and rides already completed over the plan period, per day."""
    rows = (
        db.query(Activity)
        .filter(
            Activity.type.in_(RUN_TYPES | RIDE_TYPES),
            Activity.start_date_local >= datetime.combine(first_monday, datetime.min.time()),
            Activity.start_date_local < datetime.combine(last_day + timedelta(days=1), datetime.min.time()),
        )
        .order_by(Activity.start_date_local)
        .all()
    )
    feedback = {f.activity_id: f for f in db.query(ActivityFeedback).filter(
        ActivityFeedback.activity_id.in_([a.id for a in rows])).all()} if rows else {}
    done: dict[str, list[dict]] = {}
    for a in rows:
        fb = feedback.get(a.id)
        done.setdefault(a.start_date_local.date().isoformat(), []).append(
            {"id": a.id, "name": a.name, "distance_km": round((a.distance_m or 0) / 1000, 1),
             "sport": "ride" if a.type in RIDE_TYPES else "run", "moving_time_s": a.moving_time_s or 0,
             "rpe": fb.rpe if fb else None, "pain": bool(fb and fb.pain),
             **({"run_type": run_type_info(a)} if a.type in RUN_TYPES else {})}
        )
    return done


def base_payload(db: Session, today: date) -> dict:
    """Context shared by a generated or saved plan: races, recent volume, goals."""
    return {"events": upcoming_events(db, limit=10), "recent": recent_running(db, today), "goals": list(PLAN_GOALS)}


def plan_payload(db: Session, *args, paces: str | None = None, tuning_overrides: dict | None = None, **kwargs) -> dict:
    """_plan_payload with the entered sector paces (`paces`, see intensities.parse_paces; plus the paces fixed in the Tuning tab):
    imposed on the whole plan rendering, kept in the plan (`pace_overrides`) for workouts
    modified by hand and adaptation to feedback, and listed in `sectors`. `tuning_overrides`: tuning of the
    computation (app.plan.tuning); None: the current tuning of the application, {} the defaults (saved plans
    keep the tuning they were created with)."""
    overrides = tuning_store.load(db) if tuning_overrides is None else tuning_overrides
    # paces chosen by hand: in the Tuning tab (fixed, as a parameter), then those of the request
    table = {k: tuple(v) for k, v in ((overrides or {}).get(tuning.PACES_KEY) or {}).items()}
    table.update(intensities.parse_paces(paces))
    with tuning.using(overrides), intensities.pace_overrides(table):
        out = _plan_payload(db, *args, **kwargs)
        plan = out.get("plan")
        if plan:
            ignored = plan.pop("tuning_ignored", None)
            if overrides:
                plan["tuning"] = {"overrides": overrides, "outside_advised": tuning_tab.outside_advised(overrides),
                                  "ignored": [tuning.BY_KEY[k].label for k in ignored or []]}
            if table:
                plan["pace_overrides"] = {k: list(v) for k, v in table.items()}
            out["sectors"] = intensities.sector_table(plan["vdot"], table)  # zones of the plan, not the defaults
    return out


def _plan_payload(
    db: Session,
    event_id: int | None = None,
    goal: str | None = None,
    runs_per_week: int | None = None,
    strength: bool = True,
    target_s: int | None = None,
    bike_easy: bool = False,
    test_races: bool = True,
    hours_per_week: float | None = None,
    race_date: date | None = None,
    race_km: float | None = None,
    race_name: str | None = None,
    race_target: str | None = None,
    maintenance: bool = False,
    start_date: date | None = None,
    week_offset: int = 0,
    today: date | None = None,
    prior_km: float | None = None,
    longest_recent_run_km: float | None = None,
    trajectory: dict | None = None,
    capacity_km: float | None = None,
    start_km_min: float | None = None,
    fitness: dict | None = None,
    history: dict | None = None,
    mas: float | None = None,
    adjust: int = 0,
    runs_changes: list[dict] | None = None,
    week_adjust: dict[str, int] | None = None,
    recovery_weeks: dict[str, bool] | None = None,
    quality_delta: int = 0,
    shift_weeks: list[str] | None = None,
    maintenance_weeks: int | None = None,
    maintenance_km: float | None = None,
    long_day: int | None = None,
    quality_days: str | list[int] | None = None,
    easy_days: str | list[int] | None = None,
    q3_day: int | None = None,
    endurance_pct: float | None = None,
    race_pct: float | None = None,
    max_week_km: float | None = None,
    adapt_easy: bool = True,
    quality_shift: float = 0.0,
    previous_quality: dict[str, dict] | None = None,
) -> dict:
    """Plan towards the race `event_id` (Goals tab calendar) or, if `race_date`
    is given, towards a manually entered race (date + distance, optional text target `race_target`
    ). `start_date`: start of the plan (week of this date) if it starts later
    than today. `maintenance` (or nothing chosen, no race): fitness
    maintenance plan without a race (`race` None). `week_offset`, `trajectory`: see build_plan (continuation
    of a saved plan). `prior_km`, `capacity_km`, `longest_recent_run_km`: history (see
    history_inputs and build_plan), read from `history` if not given. `start_km_min`:
    floor of the starting volume (see build_plan). `fitness` (fitness_reference) and `history`
    (history_inputs): already computed for the same day, they avoid re-reading the whole history
    (recomputation of several saved plans). Without a possible plan, `plan` is None and `reason`
    says why (past_date, no_vo2). `mas`: imposed MAS (km/h); all paces derive
    from it (level = VDOT of this MAS, Daniels' equation) instead of the estimated level.
    `runs_changes`: number of workouts changed from a given week (see build_plan).
    `week_adjust`, `recovery_weeks`, `quality_delta`: per-week settings and number of quality
    workouts (see build_plan). `maintenance_weeks`, `maintenance_km`: duration and frozen volume of a
    maintenance cycle (see build_plan); cycle finished (saved plan): `plan` None, reason
    "finished". `long_day`, `quality_days`, `easy_days` ("1,3" or list, 0 = Monday): week
    layout (app.plan.week_layout). `endurance_pct`: share of MAS sustainable today over the
    distance (%), set by the user; None: predicted from the last weeks
    (app.fitness.endurance). `race_pct`: share of MAS targeted on race day (%), set by
    the user instead of that of the distance (target MAS, estimate, race pace). `quality_shift`,
    `previous_quality`: plan update (see build_plan)."""
    today = today or date.today()
    race_end = race_pct / 100 if race_pct else None
    base = base_payload(db, today)
    events, recent = base["events"], base["recent"]
    # default (neither race chosen nor date): maintenance without a race
    default_maintenance = not race_date and event_id is None and not events
    if maintenance or default_maintenance:
        race = None
    elif race_date:
        if race_date <= today:
            return {**base, "plan": None, "reason": "past_date"}
        race = {"id": None, "name": race_name or f"Race on {race_date:%d %b %Y}", "event_date": race_date.isoformat(),
                "distance_km": race_km, "target": race_target, "days_left": (race_date - today).days}
    else:
        race = next((e for e in events if e["id"] == event_id), events[0])

    ref = reference_vo2(db)
    if ref["value"] is None and mas:  # entered MAS: it is enough, even without race time nor estimated VO2max
        ref = {**ref, "value": round(vdot_from_mas(mas), 1), "mas": round(mas, 1), "source": "manual"}
    if ref["value"] is None:
        return {**base, "race": race, "plan": None, "reason": "no_vo2"}

    if goal not in PLAN_GOALS:
        if race is not None and is_trail(race.get("distance_km"), race["name"]):
            return {**base, "race": race, "plan": None, "reason": "trail"}  # Trail / Triathlon plan not yet supported
        goal = MAINTENANCE_GOAL if race is None else goal_for_distance(race.get("distance_km"), race["name"])
    level = LEVELS[-1]  # the whole workout library (advanced level)
    runs = runs_per_week or recent["runs_per_week"] or 4

    # target time: entered in the tab, otherwise read from the race target (not applicable for maintenance)
    distance = race.get("distance_km") if race else None
    if race is None:
        target_s = None
    target_source = "entered" if target_s else None
    if race and not target_s and (target_s := parse_target(race.get("target"), distance)):
        target_source = "race"
    if target_s and distance and target_s / distance < MIN_TARGET_PACE_S:
        target_s, target_source = None, None
    target_vdot = target_level(goal, distance, target_s, race_end) if target_s and distance else None

    # race level: VDOT of the race times (includes running economy) rather than the
    # estimated VO2max, which often overestimates possible times
    race_vdot = (ref.get("records_vdot") or {}).get("value") or ref["value"]
    # current level: recent aerobic efficiency + race time discounted with age (easy runs, MP,
    # estimate). Quality workouts start from the more cautious of the two as long as no
    # recent fast effort measures top speed.
    fitness = fitness if fitness is not None else fitness_reference(db, today)
    easy_vdot = fitness.get("vdot") or ref["value"]
    quality_vdot = fitness.get("speed_vdot") or min(easy_vdot, race_vdot)
    current_vdot = fitness.get("vdot") or race_vdot
    # VO2max calibration from the Analysis tab (%): applied to all levels, as to VO2max,
    # MAS and today's prediction (a single setting for the whole app)
    factor = physio_settings.vo2max_factor(db)
    if factor != 1:
        easy_vdot, quality_vdot, current_vdot, race_vdot = (
            round(v * factor, 1) for v in (easy_vdot, quality_vdot, current_vdot, race_vdot))
    if mas:  # imposed MAS: it sets the level of all paces
        easy_vdot = quality_vdot = current_vdot = round(vdot_from_mas(mas), 1)
    history = history if history is not None else history_inputs(db, today)
    if prior_km is None:
        prior_km = history["prior_km"]
    if capacity_km is None:
        capacity_km = history.get("capacity_km")
    if longest_recent_run_km is None:
        longest_recent_run_km = history["longest_recent_run_km"]
    # start date (maintenance excluded): later than today, or in a week already passed
    # (new plan only: MAX_PAST_START_WEEKS at most; its past weeks are compared
    # with the completed runs). Saved plan recomputed (`week_offset`): the rest starts from today.
    plan_start = today
    if start_date and race:
        plan_start = start_date if week_offset == 0 else max(today, start_date)
        plan_start = max(plan_start, today - timedelta(weeks=MAX_PAST_START_WEEKS))
    start_km = recent["weekly_km"]
    if plan_start < today - timedelta(days=today.weekday()):
        start_km = recent_running(db, plan_start)["weekly_km"]  # volume before the start of the plan
    if race and plan_start >= date.fromisoformat(race["event_date"]):
        return {**base, "race": race, "plan": None, "reason": "past_date"}
    if race is None and week_offset >= (maintenance_weeks or MAINTENANCE_WEEKS):
        return {**base, "race": None, "plan": None, "reason": "finished"}
    focus = recent_focus(db, today) if race is None else None
    # share of MAS sustainable today over the distance: predicted, or set (slider)
    endurance = None
    if race is not None:
        endurance = en.predict(goal, start_km, longest_recent_run_km, race_end)
        endurance.update(value=en.clamp(goal, endurance_pct / 100, race_end) if endurance_pct else endurance["predicted"],
                         source="set" if endurance_pct else "predicted")
    plan = build_plan(
        today=plan_start, race=race, goal=goal, level=level, runs_per_week=runs,
        start_km=start_km, vdot=easy_vdot, strength=strength,
        target_vdot=target_vdot, bike_easy=bike_easy, test_races=test_races, quality_start_vdot=quality_vdot,
        hours_per_week=hours_per_week, week_offset=week_offset,
        prior_km=prior_km, longest_recent_run_km=longest_recent_run_km, trajectory=trajectory,
        target_s=target_s if target_vdot else None, capacity_km=capacity_km, start_km_min=start_km_min,
        maintenance_focus=focus, adjust=adjust, runs_changes=runs_changes,
        week_adjust=week_adjust, recovery_weeks=recovery_weeks, quality_delta=quality_delta, shift_weeks=shift_weeks,
        maintenance_weeks=maintenance_weeks, maintenance_km=maintenance_km,
        long_day=long_day,
        quality_days=quality_days if isinstance(quality_days, list) else parse_days(quality_days),
        easy_days=easy_days if isinstance(easy_days, list) else parse_days(easy_days),
        q3_day=q3_day,
        endurance_now=endurance["value"] if endurance else None,
        race_fraction=race_end if race is not None else None,
        max_week_km=max_week_km,
        quality_shift=quality_shift,
        previous_quality=previous_quality,
    )
    estimate = success_estimate(
        goal=goal, distance_km=distance, target_s=target_s, current_vdot=current_vdot,
        weeks=len(plan["weeks"]), weekly_km=recent["weekly_km"],
        planned_km=plan["meta"]["core_km"], taper_weeks=plan["meta"]["taper_weeks"] or None,
        longest_road_run_km=history["longest_road_run_km"],
        planned_longest_km=plan["meta"]["longest_long_run_km"], adjust=adjust,
        fraction_now=endurance["value"] if endurance else None, fraction_end=race_end,
        profile=week_profile(plan),  # same weeks as `weeks` above
    ) if target_s else None
    if estimate and estimate.get("available"):
        estimate["vdot_source"] = (fitness.get("method") if fitness.get("vdot") else None) or (
            "race times" if ref.get("records_vdot") else "estimated VO2max")
    target = {"seconds": target_s, "source": target_source, "vdot": target_vdot} if target_s else None
    attach_done(db, plan, today)
    warn_plan(plan, today)
    if adapt_easy:  # not for a recomputed saved plan: adaptation remains a display layer
        adapt_plan(plan, today)  # easy runs of the next days according to the latest RPE (app.plan.easy_runs)
    level = level_summary(easy_vdot, mas, fitness, ref)
    if factor != 1 and not mas:
        level["calibration_pct"] = round((factor - 1) * 100, 1)
    return {**base, "race": race, "reference": ref, "today": today.isoformat(), "plan": plan,
            "target": target, "estimate": estimate, "fitness": fitness, "history": history,
            "level": level, "endurance": endurance}


def current_mas(db: Session, today: date | None = None) -> float | None:
    """MAS (km/h) that sets the paces of a plan without an imposed MAS (same level as `_plan_payload`)."""
    today = today or date.today()
    ref = reference_vo2(db)
    if ref["value"] is None:
        return None
    vdot = fitness_reference(db, today).get("vdot") or ref["value"]
    factor = physio_settings.vo2max_factor(db)
    return round(mas_kmh(round(vdot * factor, 1) if factor != 1 else vdot), 1)


def level_summary(vdot: float, mas: float | None, fitness: dict, ref: dict) -> dict:
    """Level that sets the paces, in its three forms: VDOT (Daniels), MAS (speed at the VDOT,
    Daniels' equation), "equivalent" VO2max (Léger's rule, 3.5 × MAS). Plus the VO2max
    estimated by the watch / the app (HR / pace method), for comparison."""
    speed = mas or mas_kmh(vdot)
    return {
        "vdot": round(vdot, 1),
        "mas": round(speed, 1),
        "vo2max_leger": round(vo2max_leger(speed), 1),
        "source": "entered MAS" if mas else (fitness.get("method") if fitness.get("vdot") else "race times"),
        "race_label": None if mas else fitness.get("race_label"),
        # confidence: share of the race time (race / major workout) and of recent runs
        "race_share_pct": None if mas else fitness.get("race_share_pct"),
        "race_age_weeks": None if mas else fitness.get("race_age_weeks"),
        "n_runs": None if mas else fitness.get("n_runs_current"),
        "estimated_vo2max": ref.get("estimated_vo2max"),
    }


def recent_focus(db: Session, today: date) -> dict:
    """Maintenance plan: what is missing in the last weeks (app.plan.maintenance_focus);
    if the analysis fails, usual alternation."""
    now = datetime.combine(today, datetime.max.time()) if today != date.today() else datetime.now()
    try:
        return maintenance_focus(intensity_needs(db, now, NEEDS_WEEKS))
    except Exception:
        log.exception("Analysis of missing workouts failed")
        return maintenance_focus({"available": False, "reason": "error"})


def warm_cache() -> None:
    """Precompute in the background what the plan re-reads from the whole history (race times, level,
    history: app.fitness.cache), so that the first display of the plan is fast."""
    db = SessionLocal()
    try:
        today = date.today()
        reference_vo2(db)
        fitness_reference(db, today)
        training_history(db, today)
    except Exception:  # simple preloading: the display will recompute
        log.exception("Plan cache preloading failed")
    finally:
        db.close()


def warm_cache_in_background() -> None:
    threading.Thread(target=warm_cache, name="plan-cache-warmup", daemon=True).start()


def attach_done(db: Session, plan: dict, today: date) -> None:
    """Add to each day the runs actually completed and, per week, the km run."""
    if not plan["weeks"]:
        return
    first = date.fromisoformat(plan["weeks"][0]["monday"])
    done = _done_by_day(db, first, today)
    strength = journal.by_dates(db, first, today)  # strength ticked as done
    for week in plan["weeks"]:
        for day in week["days"]:
            day["done"] = done.get(day["date"], [])
            day["strength_done"] = strength.get(day["date"], [])
            day["past"] = day["date"] < today.isoformat()
        week["done_km"] = round(sum(r["distance_km"] for d in week["days"] for r in d["done"] if r["sport"] == "run"))
    # workout by workout: planned vs done (quality: km at pace, from the watch laps), adherence
    tracking.attach_tracking(plan, today, lambda run_id: _laps(db, run_id))


def _laps(db: Session, activity_id: int) -> list[dict] | None:
    """Watch laps of a run (cache, downloaded once otherwise); None if unavailable."""
    activity = db.get(Activity, activity_id)
    return get_or_fetch_laps(activity, db) if activity is not None else None
