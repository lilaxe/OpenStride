"""Plan inputs (race, recent volume, reference VO2) and activities actually
completed, for the Plan tab."""

import logging
import math
import re
from datetime import date, datetime, timedelta

from sqlalchemy.orm import Session

from app.db.database import SessionLocal
from app.db.models import Activity, ActivityFeedback
from app.fitness import physio_settings
from app.fitness.activity_types import RIDE_TYPES, RUN_TYPES
from app.fitness.cache import fitness_reference, training_history
from app.fitness.coach_analysis import intensity_needs
from app.fitness.history import longest_run_before, recent_running
from app.fitness.laps_cache import get_or_fetch_laps
from app.fitness.race_prediction import share_today
from app.fitness.run_type import run_type_info
from app.fitness.trail_estimate import estimate as trail_estimate
from app.fitness.trail_history import trail_history
from app.fitness.vdot import vdot_from_mas, mas_kmh, vo2max_leger
from app.goals.races import goal_key, infer_kind, km_effort
from app.goals.service import list_events, upcoming_events
from app.plan import effort as ef
from app.plan import interruption
from app.plan.chain import build_season
from app.terrain import store as terrain_store
from app.plan import season_advice
from app.season.model import SeasonRace
from app.season.safety import safety as trail_safety
from app.season.spacing import transition_end
from app.plan.trail_goals import is_trail_goal, limit_problem
from app.fitness import endurance as en
from app.plan import tracking, tuning, tuning_store, tuning_tab
from app.plan.easy_runs import adapt_plan
from app.plan.estimate import success_estimate, week_profile
from app.plan.generator import (
    MAINTENANCE_WEEKS,
    PLAN_GOALS,
    build_plan,
)
from app.plan.placement import strength_count, strength_layout
from app.plan.maintenance_focus import NEEDS_WEEKS, maintenance_focus
from app.plan import dplus, other_sports, urban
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
ROAD_ULTRA_KM = 45  # road race beyond: planned as an ultra by its km-effort (trail category), not as a marathon


def race_goal(race: dict) -> str | None:
    """Plan goal of a race: road key by distance, trail key by ITRA category (kind given in Calendar, else inferred
    from its name, distance and D+); None for another sport. A road ultra (> 45 km) takes the category of its
    km-effort: its long efforts and volume follow the trail rules (time), not the marathon's."""
    km, gain = race.get("distance_km"), race.get("elevation_gain_m")
    kind = race.get("kind") or infer_kind(race.get("name"), km, gain)
    if kind == "road" and (km or 0) > ROAD_ULTRA_KM:
        kind = "trail"
    return goal_key(kind, km, gain)


def history_inputs(db: Session, today: date) -> dict:
    """Plan inputs drawn from the whole loaded history:
    - `prior_km`: average volume of the best block if it ended less than a year ago (otherwise
      the discounted capacity); only used to raise the peak cap;
    - `capacity_km`: recoverable capacity (block discounted according to the break): threshold of the fast ramp;
    - `longest_recent_run_km`: longest run of the last 30 days (+10 % rule);
    - `longest_road_run_km`: longest road run of the whole history (marathon estimate);
    - `effort`: the first three and the block in km-effort (km + D+ / 100), read by the trail plans, whose volume is in
      km-effort (app.plan.effort)."""
    def figures(hist: dict) -> dict:
        block = hist.get("prior_block")
        prior_km = hist.get("prior_capacity_km")
        if block and (block.get("weeks_since") or 0) <= PRIOR_BLOCK_MAX_WEEKS:
            prior_km = max(prior_km or 0, block["mean_km"])
        return {"prior_km": round(prior_km, 1) if prior_km else None,
                "capacity_km": hist.get("prior_capacity_km"),
                "longest_recent_run_km": hist.get("longest_run_30d_km"),
                "prior_block": block}

    hist = training_history(db, today)
    return {**figures(hist),
            "longest_road_run_km": hist.get("longest_road_run_km"),
            "longest_road_run_12m_km": hist.get("longest_road_run_12m_km"),
            "effort": figures(hist["effort"])}


def start_point(db: Session, plan_start: date, today: date) -> dict:
    """The runner before the plan ("Your starting point" of How this plan is computed), read like the
    generation reads it: volume of the 4 full weeks and longest run of the 30 days before the plan. A start
    today or later: the history up to `today` included; a start in the past: before that start, so that
    the runs of the plan (a long run of its first weeks) do not count. `_effort_km`: the same in km-effort."""
    ref = min(plan_start, today)
    recent, longest = recent_running(db, ref), longest_run_before(db, ref if plan_start < today else today + timedelta(days=1))
    return {"start_weekly_km": recent["weekly_km"], "start_longest_run_km": longest["km"],
            "start_weekly_effort_km": recent["weekly_effort_km"], "start_longest_effort_km": longest["effort_km"]}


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
             # D+ / D- done (V2-3.8): recorded D+, else the D+ entered by hand (stairs, treadmill)
             "gain_m": round(a.total_elevation_gain) if a.total_elevation_gain else (fb.vertical_m if fb else None),
             "descent_m": round(a.elevation_loss_m) if a.elevation_loss_m is not None else None,
             **({"run_type": run_type_info(a)} if a.type in RUN_TYPES else {})}
        )
    return done


def _climbed_elsewhere(db: Session, first_monday: date, last_day: date) -> dict[str, int]:
    """D+ entered by hand on the other activities (stairs, treadmill recorded as "Other"), per day."""
    rows = (db.query(Activity.start_date_local, ActivityFeedback.vertical_m)
            .join(ActivityFeedback, ActivityFeedback.activity_id == Activity.id)
            .filter(Activity.type.notin_(RUN_TYPES | RIDE_TYPES), ActivityFeedback.vertical_m > 0,
                    Activity.start_date_local >= datetime.combine(first_monday, datetime.min.time()),
                    Activity.start_date_local < datetime.combine(last_day + timedelta(days=1), datetime.min.time())))
    out: dict[str, int] = {}
    for start, metres in rows:
        day = start.date().isoformat()
        out[day] = out.get(day, 0) + metres
    return out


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


def season_side_races(db: Session, race: dict | None) -> list[dict]:
    """B / C races of the Calendar tab before the race of a plan (planned, not another sport): the build places
    those of the upcoming weeks (app.plan.season_races). The plan period drives everything: a race after the plan's
    race never acts on it."""
    if race is None:
        return []
    end = race["event_date"]
    first_a = (date.fromisoformat(end) - timedelta(weeks=_macrocycle_weeks(race))).isoformat()

    def placed(e: dict) -> bool:
        day, priority = e["event_date"], e.get("priority")
        if priority in ("B", "C"):
            return day < end
        return priority == "A" and first_a < day < end  # earlier A race of a double peak

    return [e for e in list_events(db) if e.get("kind") != "other" and (e.get("status") or "planned") == "planned"
            and placed(e)]


SEASON_DAYS = 365  # races up to this far from the plan start belong to its season (Calendar tab band: 12 months)


def _same(a: dict, b: dict) -> bool:
    if a.get("id") is not None and b.get("id") is not None:
        return a["id"] == b["id"]
    return a["event_date"] == b["event_date"] and (a.get("name") or "") == (b.get("name") or "")


def _season_pool(db: Session | None, race: dict, plan_first: date) -> list[dict]:
    """Planned races from the first week of the plan to its race, in date order."""
    last = min((plan_first + timedelta(days=SEASON_DAYS)).isoformat(), race["event_date"])
    pool = [e for e in (list_events(db) if db is not None else [])
            if e.get("kind") != "other" and (e.get("status") or "planned") == "planned" and race_goal(e)
            and plan_first.isoformat() <= e["event_date"] <= last
            and not limit_problem(e.get("distance_km"), e.get("elevation_gain_m"))]
    if not any(_same(e, race) for e in pool):
        pool.append(race)
    return sorted(pool, key=lambda e: e["event_date"])


def _spaced(a_races: list[dict]) -> list[dict]:
    """A races without the ones followed by another A race within its macrocycle."""
    def weeks_between(e: dict, later: dict) -> float:
        return (date.fromisoformat(later["event_date"]) - date.fromisoformat(e["event_date"])).days / 7

    following = [*a_races[1:], None] if a_races else []
    return [e for e, later in zip(a_races, following, strict=True)
            if later is None or weeks_between(e, later) >= _macrocycle_weeks(later)]


def _one_a_week(anchors: list[dict], race: dict) -> list[dict]:
    """One preparation at most ends in a week. Of two races in the same week, the one the plan was asked for is kept,
    then the higher priority, then the later; the other is a race placed inside the preparation."""
    def rank(e: dict) -> tuple:
        return _same(e, race), -"ABC".index(e.get("priority") or "A"), e["event_date"]

    best: dict[tuple, dict] = {}
    for e in anchors:
        week = date.fromisoformat(e["event_date"]).isocalendar()[:2]
        if week not in best or rank(e) > rank(best[week]):
            best[week] = e
    return sorted(best.values(), key=lambda e: e["event_date"])


def season_anchors(db: Session | None, race: dict, plan_first: date) -> list[dict]:
    """Races of the season that end a preparation of their own (app.plan.chain), in date order, from `plan_first`
    (Monday of the plan's first week) to the plan's race (`race`, the race the plan was asked for, always counts,
    a race entered by hand too): the plan ends with its race, the races after it are left out; the priorities of
    the races of that period build the plan.
    - every A race, except one followed by another A race within that race's macrocycle (double peak: it is run
      inside the later preparation) or within the spacing minimum (run like a C race);
    - after the last A race (or without one), every B race: each gets its own preparation;
    - a C race after all of them closes the season;
    - one preparation at most ends in a week (_one_a_week).
    The B / C races before the last A race are placed inside the preparations by their own rules."""
    pool = _season_pool(db, race, plan_first)
    by_priority = {p: [e for e in pool if (e.get("priority") or "A") == p] for p in ("A", "B", "C")}
    kept = _spaced(by_priority["A"])
    tail_from = kept[-1]["event_date"] if kept else ""
    anchors = kept + [e for e in by_priority["B"] if e["event_date"] > tail_from]
    anchors.sort(key=lambda e: e["event_date"])
    end = anchors[-1]["event_date"] if anchors else ""
    anchors += [e for e in by_priority["C"] if e["event_date"] > end][-1:]
    if not any(_same(e, race) for e in anchors):  # the race asked for gets its own preparation
        anchors.append(race)
    return _one_a_week(anchors, race)


def season_parts(db: Session | None, anchors: list[dict], main_race: dict) -> list[dict]:
    """The preparations of a season plan: for each anchor, its goal, target and the B / C races placed inside it
    (those after the previous anchor; the anchors themselves are not side races)."""
    parts, previous = [], ""
    for a in anchors:
        goal = race_goal(a)
        target_s, _, target_vdot = _target_time(a, goal, None, None)
        sides = [e for e in season_side_races(db, a)
                 if not any(_same(e, x) for x in anchors) and (e["event_date"] > previous or e["event_date"] > a["event_date"])]
        parts.append({"race": a, "goal": goal, "target_s": target_s if target_vdot else None,
                      "target_vdot": target_vdot, "season_races": sides})
        previous = a["event_date"]
    return parts


def _season_race(race: dict) -> SeasonRace:
    """The plan's A race as a season race (trail by its goal)."""
    kind = "trail" if is_trail_goal(race_goal(race) or "") else "road"
    return SeasonRace.from_event({"name": "", **race, "priority": "A", "kind": kind})


def _macrocycle_weeks(race: dict) -> int:
    return _season_race(race).macrocycle_weeks


def transition_start(db: Session, race: dict | None, today: date) -> date | None:
    """Start of a plan whose A race follows another A race of the season by more than one macrocycle: the Monday
    after the transition of that earlier race (two macrocycles, app.season.spacing.transition_end); None when
    there is none, or it is over."""
    if race is None:
        return None
    end = date.fromisoformat(race["event_date"])
    limit = end - timedelta(weeks=_macrocycle_weeks(race))
    earlier = [SeasonRace.from_event(e) for e in list_events(db)
               if e.get("priority") == "A" and e.get("kind") != "other" and (e.get("status") or "planned") == "planned"
               and today <= date.fromisoformat(e["event_date"]) <= limit]
    return max((transition_end(r) for r in earlier), default=None)


def _target_time(race: dict | None, goal: str, target_s: int | None, race_end: float | None
                 ) -> tuple[int | None, str | None, float | None]:
    """Target time (s), its source ("entered" / "race") and its level (VDOT): entered in the tab, otherwise read from
    the race target (not applicable for maintenance)."""
    distance = race.get("distance_km") if race else None
    if race is None:
        target_s = None
    target_source = "entered" if target_s else None
    if race and not target_s and (target_s := parse_target(race.get("target"), distance)):
        target_source = "race"
    if target_s and distance and target_s / distance < MIN_TARGET_PACE_S:
        target_s, target_source = None, None
    if is_trail_goal(goal):  # a trail time is not a road equivalence: no target level (trail estimate: later)
        target_s, target_source = None, None
    target_vdot = target_level(goal, distance, target_s, race_end) if target_s and distance else None
    return target_s, target_source, target_vdot


def _levels(db: Session, ref: dict, fitness: dict | None, mas: float | None, today: date
            ) -> tuple[dict, float, float, float, float, float]:
    """Levels of the plan: (fitness, race, easy, quality and current VDOT, VO2max calibration factor)."""
    # race level: VDOT of the race times (includes running economy) rather than the
    # estimated VO2max, which often overestimates possible times
    race_vdot = (ref.get("records_vdot") or {}).get("value") or ref["value"]
    # current level: that of the last runs, for all paces. Without enough heart rate data, race time discounted with
    # age: quality workouts then start from the more cautious of the two as long as no recent fast effort measures
    # top speed.
    fitness = fitness if fitness is not None else fitness_reference(db, today)
    easy_vdot = fitness.get("vdot") or ref["value"]
    quality_vdot = fitness.get("speed_vdot") or (easy_vdot if fitness.get("runs") else min(easy_vdot, race_vdot))
    current_vdot = fitness.get("vdot") or race_vdot
    # VO2max calibration from the Analysis tab (%): applied to all levels, as to VO2max,
    # MAS and today's prediction (a single setting for the whole app)
    factor = physio_settings.vo2max_factor(db)
    if factor != 1:
        easy_vdot, quality_vdot, current_vdot, race_vdot = (
            round(v * factor, 1) for v in (easy_vdot, quality_vdot, current_vdot, race_vdot))
    if mas:  # imposed MAS: it sets the level of all paces
        easy_vdot = quality_vdot = current_vdot = round(vdot_from_mas(mas), 1)
    return fitness, race_vdot, easy_vdot, quality_vdot, current_vdot, factor


def _plan_start(db: Session, race: dict | None, start_date: date | None, week_offset: int, today: date, recent: dict,
                chained: bool = False) -> tuple[date, dict]:
    """Start of the plan and the runs before it (app.fitness.history.recent_running)."""
    # start date (maintenance excluded): later than today, or in a week already passed
    # (new plan only: MAX_PAST_START_WEEKS at most; its past weeks are compared
    # with the completed runs). Saved plan recomputed (`week_offset`): the rest starts from today.
    plan_start = today
    if not chained and not start_date and race and week_offset == 0 and (after := transition_start(db, race, today)):
        start_date = after  # a plan after an earlier A race, a macrocycle or more before: starts after its transition
    if start_date and race:
        plan_start = start_date if week_offset == 0 else max(today, start_date)
        plan_start = max(plan_start, today - timedelta(weeks=MAX_PAST_START_WEEKS))
    if plan_start < today - timedelta(days=today.weekday()):
        recent = recent_running(db, plan_start)  # volume before the start of the plan
    return plan_start, recent


def _endurance(db: Session, race: dict | None, goal: str, today: date, race_end: float | None,
               endurance_pct: float | None) -> dict | None:
    """Share of MAS sustainable today over the distance: that of the Analysis tab, or set (slider); None for maintenance."""
    endurance = None
    if race is not None:
        endurance = share_today(db, goal, today, race_end)
        endurance["factors"] = endurance["factors"] + endurance.pop("drift")
        endurance.update(value=en.clamp(goal, endurance_pct / 100, race_end) if endurance_pct else endurance["predicted"],
                         source="set" if endurance_pct else "predicted")
    return endurance


def _day_list(days: str | list[int] | None) -> list[int] | None:
    """Days of the week as a list (entered as "1,3" or already a list)."""
    return days if isinstance(days, list) else parse_days(days)


def _success_estimate(plan: dict, *, goal: str, distance: float | None, target_s: int | None, current_vdot: float,
                      recent: dict, history: dict, adjust: int, endurance: dict | None, race_end: float | None,
                      fitness: dict, ref: dict) -> dict | None:
    """Success estimate of the target time on the planned weeks (None without a target time)."""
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
    return estimate


def _requested_race(events: list[dict], event_id: int | None, manual: dict | None, maintenance: bool, today: date) -> dict | None:
    """Race of the plan: entered by hand (`manual`), chosen in the calendar, or the next A race; None: maintenance."""
    if maintenance or (not manual and not events):  # no race left, or the one asked for cancelled
        return None
    if manual:
        day = manual["event_date"]
        # trail race of a saved plan: its D+ / D- and kind travel with the date and distance
        extra = {k: manual[k] for k in ("elevation_gain_m", "elevation_loss_m", "kind", "cutoff_h", "priority") if manual[k] is not None}
        return {"id": None, "name": manual["name"] or f"Race on {day:%d/%m/%Y}", "event_date": day.isoformat(),
                "distance_km": manual["distance_km"], "target": manual["target"], "days_left": (day - today).days, **extra}
    # no race chosen: the next A race (a B / C race is placed inside the season of its A race)
    return next((e for e in events if e["id"] == event_id),
                next((e for e in events if e.get("priority") == "A"), events[0]))


def _season_plan(db: Session, build_args: dict, anchors: list[dict], race: dict) -> dict:
    """Season plan: each race of the season with its own preparation (app.plan.chain)."""
    parts = season_parts(db, anchors, race)
    main = next((i for i, a in enumerate(anchors) if a["event_date"] >= race["event_date"]), len(anchors) - 1)
    if _same(anchors[main], race):  # the race asked for: the settings of the request
        # its side races: those after the previous preparation, or after the race itself
        since = None if main == 0 else min(anchors[main - 1]["event_date"], race["event_date"])
        parts[main].update({k: build_args[k] for k in ("goal", "target_s", "target_vdot", "endurance_now", "race_fraction")})
        parts[main]["season_races"] = [e for e in build_args["season_races"] if not any(_same(e, x) for x in anchors)
                                       and (since is None or e["event_date"] > since)]
    return build_season(build_plan, build_args, parts, main, MAINTENANCE_GOAL)


def _reference(db: Session, mas: float | None) -> dict:
    """Current level; an entered MAS is enough, even without race time nor estimated VO2max."""
    ref = reference_vo2(db)
    if ref["value"] is None and mas:
        ref = {**ref, "value": round(vdot_from_mas(mas), 1), "mas": round(mas, 1), "source": "manual"}
    return ref


def _goal_or_refusal(goal: str | None, race: dict | None) -> tuple[str | None, dict | None]:
    """Goal of the plan, or why the race has no plan."""
    if goal in PLAN_GOALS:
        return goal, None
    if race is None:
        return MAINTENANCE_GOAL, None
    goal = race_goal(race)
    if goal is None:  # triathlon, swim, ride...: no running plan
        return None, {"reason": "other"}
    problem = is_trail_goal(goal) and limit_problem(race.get("distance_km"), race.get("elevation_gain_m"))
    if problem:  # beyond 170 km / 10,000 m D+
        return None, {"reason": "limit", "reason_text": problem}
    return goal, None


def _race_args(db: Session, race: dict, goal: str, race_end: float | None, today: date) -> dict:
    """Share of MAS targeted, declared interruption and the training done before it (race plans only)."""
    broken = interruption.load(db)
    return {"race_fraction": race_end, "interruption": broken,
            "prior_training": (interruption.prior_training(db, broken, today, goal, race.get("elevation_gain_m"))
                               if broken else None)}


def _race_answer(db: Session, race: dict | None, goal: str, today: date) -> dict:
    """Race of the plan as shown: its goal, its trail estimate, its safety warnings."""
    return {"race": race, "race_goal": race_goal(race) if race else None,
            "trail_estimate": race_trail_estimate(db, race, goal, today), "safety": race_safety(db, race, goal, today)}


def _nothing_left(race: dict | None, anchors: list[dict], plan_start: date, week_offset: int,
                  maintenance_weeks: int | None) -> str | None:
    """Reason why no week is left to plan: race already there, maintenance cycle finished."""
    if race is None:
        return "finished" if week_offset >= (maintenance_weeks or MAINTENANCE_WEEKS) else None
    return "past_date" if plan_start >= date.fromisoformat((anchors[-1] if anchors else race)["event_date"]) else None


def _auto_runs(recent: dict, race: dict | None) -> int:
    """The recent number of runs, 3 at least towards a race and 2 in maintenance."""
    return max(recent["runs_per_week"] or 4, 2 if race is None else 3)


def _with_history(history: dict, **given: float | None) -> dict:
    """Figures of the history, unless given."""
    return {key: history.get(key) if value is None else value for key, value in given.items()}


def _first_monday(start_date: date | None, week_offset: int, today: date) -> date:
    """Monday of the first week of the plan."""
    if week_offset:
        return today - timedelta(days=today.weekday(), weeks=week_offset)
    first = max(start_date, today - timedelta(weeks=MAX_PAST_START_WEEKS)) if start_date else today
    return first - timedelta(days=first.weekday())


def _complete_plan(db: Session, plan: dict, *, race: dict | None, goal: str, anchors: list[dict], strength: bool,
                   strength_per_week: int | None, chosen: list[int] | None, sports: str | None, today: date) -> None:
    """Strength days shown in the layout, other sports, advice, runs done and warnings."""
    if plan.get("layout"):
        plan["layout"]["strength"] = (strength_layout(plan["layout"]["template"], strength_count(strength_per_week, chosen),
                                                      is_trail_goal(goal), chosen) if strength else [])
    other_sports.place(plan, sports, today, race["event_date"] if race else None)
    plan["advice"] = _advice(db, plan, race, goal, anchors, strength, today)
    attach_done(db, plan, today, since=today)  # a draft: nothing missed yet
    warn_plan(plan, today)


def _level(easy_vdot: float, mas: float | None, fitness: dict, ref: dict, factor: float) -> dict:
    level = level_summary(easy_vdot, mas, fitness, ref)
    if factor != 1 and not mas:
        level["calibration_pct"] = round((factor - 1) * 100, 1)
    return level


def _plan_payload(
    db: Session,
    event_id: int | None = None,
    goal: str | None = None,
    runs_per_week: int | None = None,
    strength: bool = True,
    strength_per_week: int | None = None,
    strength_days: str | list[int] | None = None,
    sports: str | None = None,
    target_s: int | None = None,
    bike_easy: bool = False,
    test_races: bool = True,
    hours_per_week: float | None = None,
    race_date: date | None = None,
    race_km: float | None = None,
    race_name: str | None = None,
    race_target: str | None = None,
    race_gain_m: float | None = None,
    race_loss_m: float | None = None,
    race_kind: str | None = None,
    race_cutoff_h: float | None = None,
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
    maintenance_from: dict | None = None,
    long_run: bool | None = None,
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
    race_priority: str | None = None,
    other_races: bool = True,
) -> dict:
    """`race_priority` (A / B / C): priority of a race entered by hand. `other_races` False: the plan prepares its
    race alone (no B / C race, no earlier A race, no transition). The plan ends with its race: the races after it are
    not prepared (choose the last race to plan a season).

    Plan towards the race `event_id` (Calendar tab calendar) or, if `race_date`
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
    if race_date and race_date <= today and not maintenance:
        return {**base, "plan": None, "reason": "past_date"}
    manual = race_date and {"event_date": race_date, "name": race_name, "distance_km": race_km, "target": race_target,
                            "elevation_gain_m": race_gain_m, "elevation_loss_m": race_loss_m, "kind": race_kind,
                            "cutoff_h": race_cutoff_h, "priority": race_priority}
    race = _requested_race(base["events"], event_id, manual, maintenance, today)

    ref = _reference(db, mas)
    if ref["value"] is None:
        return {**base, "race": race, "plan": None, "reason": "no_vo2"}
    goal, refusal = _goal_or_refusal(goal, race)
    if refusal:
        return {**base, "race": race, "plan": None, **refusal}

    target_s, target_source, target_vdot = _target_time(race, goal, target_s, race_end)

    fitness, race_vdot, easy_vdot, quality_vdot, current_vdot, factor = _levels(db, ref, fitness, mas, today)
    history = history if history is not None else history_inputs(db, today)
    past = _with_history(history, prior_km=prior_km, capacity_km=capacity_km, longest_recent_run_km=longest_recent_run_km)
    anchors = season_anchors(db, race, _first_monday(start_date, week_offset, today)) if race and other_races else []
    plan_start, before = _plan_start(db, race, start_date, week_offset, today, base["recent"], chained=True)
    if reason := _nothing_left(race, anchors, plan_start, week_offset, maintenance_weeks):
        return {**base, "race": race, "plan": None, "reason": reason}
    if week_offset == 0:  # new plan or preview (a saved plan gets it at each load: saved._freeze_start_point)
        history = {**history, **start_point(db, plan_start, today)}
    # share of MAS sustainable today over the distance: predicted, or set (slider)
    endurance = _endurance(db, race, goal, today, race_end, endurance_pct)
    chosen = _day_list(strength_days)
    build_args = dict(
        today=plan_start, race=race, goal=goal, level=LEVELS[-1],  # the whole workout library (advanced level)
        runs_per_week=runs_per_week or _auto_runs(base["recent"], race),
        start_km=before["weekly_km"], vdot=easy_vdot, strength=strength,
        strength_per_week=strength_per_week, strength_days=chosen,
        target_vdot=target_vdot, bike_easy=bike_easy, test_races=test_races, quality_start_vdot=quality_vdot,
        hours_per_week=hours_per_week, week_offset=week_offset,
        trajectory=trajectory, **past,
        target_s=target_s if target_vdot else None, start_km_min=start_km_min,
        effort_start={"start_km": before["weekly_effort_km"],
                      **{k: history["effort"][k] for k in ("prior_km", "capacity_km", "longest_recent_run_km")}},
        adjust=adjust, runs_changes=runs_changes,
        week_adjust=week_adjust, recovery_weeks=recovery_weeks, quality_delta=quality_delta, shift_weeks=shift_weeks,
        maintenance_weeks=maintenance_weeks, maintenance_km=maintenance_km,
        maintenance_from=maintenance_from, long_run=long_run,
        long_day=long_day,
        quality_days=_day_list(quality_days),
        easy_days=_day_list(easy_days),
        q3_day=q3_day,
        endurance_now=endurance["value"] if endurance else None,
        max_week_km=max_week_km,
        quality_shift=quality_shift,
        previous_quality=previous_quality,
        season_races=season_side_races(db, race) if other_races else [],
        terrain_profile=terrain_store.load(db),
        recent_gain_per_km=urban.recent_gain_per_km(db, today),
        **(_race_args(db, race, goal, race_end, today) if race else {"maintenance_focus": recent_focus(db, today)}),
    )
    plan = _season_plan(db, build_args, anchors, race) if len(anchors) > 1 else build_plan(**build_args)
    _complete_plan(db, plan, race=race, goal=goal, anchors=anchors, strength=strength, strength_per_week=strength_per_week,
                   chosen=chosen, sports=sports, today=today)
    if adapt_easy:  # not for a recomputed saved plan: adaptation remains a display layer
        adapt_plan(plan, today)  # easy runs of the next days according to the latest RPE (app.plan.easy_runs)
    estimate = _success_estimate(plan, goal=goal, distance=race.get("distance_km") if race else None, target_s=target_s,
                                 current_vdot=current_vdot, recent=base["recent"], history=history, adjust=adjust,
                                 endurance=endurance, race_end=race_end, fitness=fitness, ref=ref)
    return {**base, **_race_answer(db, race, goal, today), "reference": ref, "today": today.isoformat(), "plan": plan,
            "target": {"seconds": target_s, "source": target_source, "vdot": target_vdot} if target_s else None,
            "estimate": estimate, "fitness": fitness, "history": history,
            "level": _level(easy_vdot, mas, fitness, ref, factor), "endurance": endurance}


def _advice(db: Session, plan: dict, race: dict | None, goal: str, anchors: list[dict], strength: bool,
            today: date) -> list[dict]:
    """Warnings on the choices behind the plan (app.plan.season_advice); none for a maintenance plan."""
    if race is None or plan.get("maintenance"):
        return []
    weeks = plan["weeks"]
    season = plan.get("season_plan")
    if season:
        races = [{**r, "prep_start": season_advice.week_monday(weeks, r["weeks"][0]) if r["weeks"] else None,
                  "prep_weeks": r["weeks"][1] - r["weeks"][0] + 1 if r["weeks"] else 0} for r in season["races"]]
        warnings = season["warnings"]
    else:
        races = [{"name": race.get("name") or "Race", "date": race["event_date"], "priority": race.get("priority") or "A",
                  "goal": goal, "prep_start": season_advice.week_monday(weeks, 1),
                  "prep_weeks": len(plan.get("trajectory", {}).get("volumes") or weeks),
                  "coverage": plan.get("vertical_coverage"), "suggestions": plan.get("shock_suggestions") or []}]
        warnings = []
    merged = []
    if anchors:  # A races of the season run inside a later preparation (double peak)
        first, last = weeks[0]["monday"] if weeks else today.isoformat(), anchors[-1]["event_date"]
        merged = [{"name": e.get("name") or "Race", "date": e["event_date"]} for e in list_events(db)
                  if e.get("priority") == "A" and first <= e["event_date"] <= last and race_goal(e)
                  and (e.get("status") or "planned") == "planned" and not any(_same(e, a) for a in anchors)]
    return season_advice.advise(races, merged=merged, warnings=warnings, profile=terrain_store.load(db),
                                strength=strength, today=today, long_run=plan.get("long_run") is not False,
                                runs=plan.get("runs_per_week") or 3)


def race_trail_estimate(db: Session, race: dict | None, goal: str | None, today: date) -> dict | None:
    """Trail race estimate (V2-5.3: range, cut-off margin or "finish") from the trail results of the history; None
    for a road goal or without a race."""
    if not race or not is_trail_goal(goal):
        return None
    return trail_estimate(trail_history(db, today)["outings"], km_effort(race.get("distance_km"), race.get("elevation_gain_m")),
                          today, race.get("cutoff_h"))


def race_safety(db: Session, race: dict | None, goal: str | None, today: date) -> dict | None:
    """Safety gates and race-week checklist of a trail goal (V2-5.4, app.season.safety); None for a road goal or
    without a race. Warnings only: the plan is built anyway."""
    if not race or not is_trail_goal(goal):
        return None
    seasons = [SeasonRace.from_event(e) for e in list_events(db)
               if e.get("kind") == "trail" and (e.get("status") or "planned") == "planned"
               and e["event_date"] >= today.isoformat()]
    mine = _season_race(race)  # the plan's race counts even when it is not in the table (custom race)
    if not any(r.date == mine.date and r.name == (race.get("name") or "") for r in seasons):
        seasons.append(mine)
    return trail_safety(goal.removeprefix("trail-").upper(), trail_history(db, today)["outings"], seasons, today)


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


def _done_day(day: dict, done: dict, strength: dict, road: bool, today: str, since: str | None) -> None:
    """Runs and strength done on a day; the km-effort of a run when it differs from its km."""
    day["done"] = done.get(day["date"], [])
    day["strength_done"] = strength.get(day["date"], [])
    day["past"] = day["date"] < today
    if since and day["date"] < since:
        day["before_plan"] = True
    for r in day["done"]:
        if r["sport"] == "run" and r["distance_km"]:
            counted = tracking.effort_km(r) if road else ef.run_effort(r)
            if counted != r["distance_km"]:
                r["effort_km"] = counted


def _done_week(week: dict, road: bool, elsewhere: dict, today: str) -> None:
    """Km run in the week, km-effort and D+ / D- of a trail week."""
    runs = [r for d in week["days"] for r in d["done"] if r["sport"] == "run"]
    counted = round(sum(tracking.run_km(r) for r in runs))
    week["done_km"] = counted if road else round(sum(r["distance_km"] for r in runs))
    if not road:
        week["done_effort_km"] = counted
        if "planned_effort_km" not in week:  # stored before the volume was in km-effort
            week.update(ef.week_fields([d["sessions"] for d in week["days"]]))
    if week.get("vertical"):  # trail week: D+ / D- done against its targets (V2-3.8)
        week["vertical_done"] = tracking.week_vertical(runs, week["vertical"])
        climbed = (week["vertical_done"]["gain_m"] or 0) + sum(elsewhere.get(d["date"], 0) for d in week["days"])
        if parts := dplus.week_parts(week, climbed, today):
            week["dplus"] = parts


def attach_done(db: Session, plan: dict, today: date, since: date | None = None) -> None:
    """Add to each day the runs actually completed and, per week, the km run (and the km-effort of a trail week). `since`:
    day the plan was created (`before_plan` on the earlier days: nothing was missed there)."""
    if not plan["weeks"]:
        return
    first = date.fromisoformat(plan["weeks"][0]["monday"])
    done = _done_by_day(db, first, today)
    strength = journal.by_dates(db, first, today)  # strength ticked as done
    trail = any(w.get("vertical") for w in plan["weeks"])
    elsewhere = _climbed_elsewhere(db, first, today) if trail else {}
    for week in plan["weeks"]:
        # goal of its own preparation in a season plan. Road week: a run with more than 200 m of D+ counts in km-effort
        # (app.plan.tracking.effort_km); trail week: every run does, its volume being in km-effort (app.plan.effort)
        road = not ef.is_trail_week(plan, week)
        for day in week["days"]:
            _done_day(day, done, strength, road, today.isoformat(), since and since.isoformat())
        _done_week(week, road, elsewhere, today.isoformat())
    # workout by workout: planned vs done (quality: km at pace, from the watch laps), adherence
    tracking.attach_tracking(plan, today, lambda run_id: _laps(db, run_id), since)


def _laps(db: Session, activity_id: int) -> list[dict] | None:
    """Watch laps of a run (cache, downloaded once otherwise); None if unavailable."""
    activity = db.get(Activity, activity_id)
    return get_or_fetch_laps(activity, db) if activity is not None else None
