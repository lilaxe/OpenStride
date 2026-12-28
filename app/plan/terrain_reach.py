"""D+ a week a trail plan reaches with the places of Tuning > Terrain, against its outdoor places only, and with stairs, a stair
machine, a treadmill or both machines (a gym) added from Monday to Friday. Is the terrain enough for the race, and what would close the gap?

Nothing is estimated apart: for each case, the D+ is read in a plan (app.plan.urban.gauges: average week of the
specific phase). The race chosen (the next one at first) has a saved plan: that plan as its update would make it, so the figures are those
of its preview. It has none: a new plan, mountain trips left out. No trail race in Calendar: a reference race."""

import json
from datetime import date, timedelta

from sqlalchemy.orm import Session

from app.db.database import commits
from app.db.models import SavedPlan
from app.fitness.cache import cached
from app.goals.service import upcoming_events
from app.plan.meta import race_weeks
from app.plan.saved import plan_on_terrain, race_trail_plan
from app.plan.saved_options import current_monday, runs_now
from app.plan.service import plan_payload, race_goal
from app.plan.trail_goals import is_trail_goal, limit_problem
from app.plan.urban import placed_parts, typical_week
from app.terrain import store
from app.terrain.profile import MEANS, OUTDOOR, SCENARIOS, WEEKDAYS, is_default

SCENARIO_ANYWHERE = next(iter(SCENARIOS))
DEFAULT_RUNS = 5  # without any saved trail plan
WORKDAYS = 5  # days a place is added to: at the weekend, the long run
MIN_WEEKS = 16  # a race closer than this is moved: base, build and specific weeks are needed
REFERENCE = {"name": "50 km, 2,500 m D+", "distance_km": 50.0, "elevation_gain_m": 2500.0}
# case: (means kept from the settings, means added from Monday to Friday)
CASES = {"mine": (MEANS, ()), "terrain": (OUTDOOR, ()), "stairs": (MEANS, ("stairs",)), "stair_machine": (MEANS, ("stair_machine",)),
         "treadmill": (MEANS, ("treadmill",)), "gym": (MEANS, ("stair_machine", "treadmill"))}


def _trail_races(db: Session, today: date) -> list[dict]:
    """Trail races of Calendar a plan can prepare, from nearest to furthest; that of today is run, not prepared."""
    return [e for e in upcoming_events(db, limit=None) if e["event_date"] > today.isoformat() and e.get("elevation_gain_m") and is_trail_goal(race_goal(e) or "")
              and not limit_problem(e["distance_km"], e["elevation_gain_m"])]


def _asked_race(races: list[dict], race_id: int | None) -> dict:
    """Race the question is asked for: the one chosen, else A before B and C, then the nearest; none in Calendar: the reference."""
    chosen = next((e for e in races if e["id"] == race_id), None)
    return chosen or min(races, key=lambda e: (e.get("priority") or "A", e["event_date"]), default=REFERENCE)


def _usual_runs(db: Session, row: SavedPlan | None, today: date) -> int:
    """Runs a week of the saved plan of the race, else of the latest saved trail plan."""
    for row in [row] if row else db.query(SavedPlan).order_by(SavedPlan.updated_at.desc()).all():
        plan = json.loads(row.payload_json).get("plan") or {}
        if is_trail_goal(plan.get("goal") or ""):
            return runs_now(json.loads(row.params_json), plan, current_monday(today))
    return DEFAULT_RUNS


def case_profile(profile: dict, case: str) -> dict:
    """The terrain of a case; its height of stairs, treadmill incline and limits are those of the settings."""
    kept, added = CASES[case]
    days = {d: [m for m in MEANS if (m in added and int(d) < WORKDAYS) or (m in kept and m in profile["days"].get(d, []))]
            for d in WEEKDAYS}
    found = {**profile, "days": days}
    # a hilly loop every day looks like a terrain not described: named, it is one
    return {**found, "scenario": SCENARIO_ANYWHERE} if is_default(found) else found


def _plan_day(race: dict, today: date) -> date:
    return max(date.fromisoformat(race["event_date"]) if race.get("event_date") else today, today + timedelta(weeks=MIN_WEEKS))


def _new_plan(db: Session, race: dict, profile: dict, runs: int, today: date) -> dict | None:
    day = _plan_day(race, today)
    return plan_payload(db, race_date=day, race_km=race["distance_km"], race_name=race["name"], race_kind="trail",
                        race_gain_m=race["elevation_gain_m"], race_loss_m=race.get("elevation_loss_m"), runs_per_week=runs,
                        other_races=False, today=today, terrain_profile={**profile, "trips": []}).get("plan")


def _placed(db: Session, race: dict, row: SavedPlan | None, profile: dict, runs: int, today: date) -> dict | str:
    """D+ asked and placed in an average week, and by which sessions; else the reason: no plan possible, or a race too close to have
    build and specific weeks left."""
    plan = plan_on_terrain(db, row, profile, today) if row else _new_plan(db, race, profile, runs, today)
    if not plan:
        return "no_plan"
    gauges, weeks = (plan.get("urban") or {}).get("gauges"), race_weeks(plan)  # season: the preparation of this race
    if not gauges:
        return "close"
    return {"target_m": gauges["target_m_week"], "phase": gauges["phase"], "placed_m": gauges["placed_m_week"], "strength_m": gauges["equiv_m_week"],
            "week": typical_week(weeks, profile), **placed_parts(weeks, profile)}


def _compute(db: Session, race: dict, row: SavedPlan | None, profile: dict, runs: int, today: date) -> dict:
    ticked = {m for means in profile["days"].values() for m in means}
    shown = [c for c, (_, added) in CASES.items() if not ticked & set(added)]  # a place already there is not one to add
    cases = [_placed(db, race, row, case_profile(profile, c), runs, today) for c in shown]
    about = {"id": race.get("id"), "name": race["name"], "planned": race is not REFERENCE, "saved": bool(row),
             "moved": bool(not row and race.get("event_date") and _plan_day(race, today).isoformat() > race["event_date"])}
    if reason := next((c for c in cases if isinstance(c, str)), None):
        return {"available": False, "reason": reason, "race": about}
    # with your places: one target for every case
    week, target, phase = ([c.pop(k) for c in cases][0] for k in ("week", "target_m", "phase"))
    for c in cases:
        c["share"] = round(c["placed_m"] / target, 3) if target else 1.0
    return {"available": True, "race": about, "runs": runs, "target_m": target, "phase": phase, "week": week,
            "cases": [{"case": key, **case} for key, case in zip(shown, cases, strict=True)]}


def reach(db: Session, today: date | None = None, race_id: int | None = None) -> dict:
    """{"available", "races" (to choose from), "race", "runs", "target_m", "phase" of the average week, "week", "cases": [{"case",
    "placed_m", "share" of the target, "strength_m", "parts", "limited", "weeks"}]}; {"available": False, "reason"} without a terrain or a possible plan."""
    profile, today = store.load(db), today or date.today()
    if is_default(profile):
        return {"available": False, "reason": "terrain"}
    races = _trail_races(db, today)
    race = _asked_race(races, race_id)
    row = race_trail_plan(db, race.get("id"))
    runs = _usual_runs(db, row, today)
    # commits: edits of the plan, settings of Tuning and other races count too
    key = ("terrain_reach", today.isoformat(), runs, commits(), json.dumps([race, profile, row and row.id], sort_keys=True))
    choices = [{"id": e["id"], "name": e["name"], "date": e["event_date"]} for e in races]
    return {**cached(db, key, lambda: _compute(db, race, row, profile, runs, today)), "races": choices}
