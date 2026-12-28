"""On-demand double threshold day (Norwegian method, Bakken): two sub-threshold workouts the same day,
a morning one with long reps and an evening one with short reps, at controlled intensity.

Unlocked in the Tuning tab (setting kept in app_settings), advanced level only. The athlete picks the
day (e.g. a Sunday when the week was missed and they feel fresh); the plan adapts through ordinary
schedule changes (app.plan.overrides), each one tagged `double: <date>` so that removing the double
gives the days back to the plan:
- the day: quality = morning workout, plus an extra quality = evening workout;
- the next day: a hard workout (quality, long run, test race) becomes an easy run;
- the rest of the week: upcoming quality workouts become easy runs while the week counts more than
  its planned quality workouts + 1 (the double counts as one hard day: split sessions cost less than
  one long session, Talsnes et al. 2024 as reported by Bakken, but stay two quality stimuli).

Refused: past day, last MIN_DAYS_TO_RACE days before the race, taper week, hard workout the day
before, a double already in the same week, no room for an extra workout.
"""

import json
from datetime import date, timedelta

from sqlalchemy.orm import Session

from app.db.models import AppSetting
from app.plan import overrides as ov

SETTING_KEY = "double_threshold"
LEVEL = "advanced"
MIN_DAYS_TO_RACE = 10
HARD_KINDS = ("Q", "L", "T")
MAX_WEEK_QUALITY = 3  # quality workouts of the week, the two of the double included: above, a note says so
# morning: long reps (2000 m, 6 min); evening: short reps (1000 m, 400 m), ~15-20 s/km faster (Bakken)
MORNING_IDS = ("norw-5x2000", "norw-5x6min")
EVENING_IDS = ("norw-10x1000", "norw-25x400")


def is_enabled(db: Session) -> bool:
    row = db.get(AppSetting, SETTING_KEY)
    return bool(row and json.loads(row.value).get("enabled"))


def set_enabled(db: Session, enabled: bool) -> bool:
    db.merge(AppSetting(key=SETTING_KEY, value=json.dumps({"enabled": bool(enabled)})))
    db.commit()
    return bool(enabled)


def doubles(data: dict | None) -> list[str]:
    """Dates of the double threshold days among the schedule changes."""
    return sorted({v["double"] for v in ov.normalized(data)["days"].values() if v.get("double")})


def state(db: Session, plan: dict, data: dict | None, today: date, race_date: str | None) -> dict:
    """What the Plan tab needs: option on, level allowed, current doubles, and the upcoming days where a
    double can be placed (the "2×T" button is offered on those only)."""
    level = plan.get("level") or LEVEL
    enabled = is_enabled(db)
    eligible = []
    if enabled and level == LEVEL:
        eligible = [d for d in sorted(_days(plan)) if d >= _iso(today)
                    and problem(plan, data, d, today, race_date, enabled) is None]
    return {"enabled": enabled, "level_ok": level == LEVEL, "doubles": doubles(data), "eligible": eligible}


def _iso(d: date) -> str:
    return d.isoformat()


def _days(plan: dict) -> dict[str, dict]:
    return {d["date"]: d for w in plan["weeks"] for d in w["days"]}


def _week_of(plan: dict, day: str) -> dict | None:
    return next((w for w in plan["weeks"] if any(d["date"] == day for d in w["days"])), None)


def _quality_count(day: dict) -> int:
    return sum(1 for s in day["sessions"] if s["kind"] == "Q")


def _pick(ids: tuple[str, ...], day: str) -> str:
    """Alternate the workouts from one double to the next (by ISO week)."""
    return ids[date.fromisoformat(day).isocalendar()[1] % len(ids)]


def problem(plan: dict, data: dict | None, day: str, today: date, race_date: str | None, enabled: bool) -> str | None:
    """Reason to refuse a double threshold on `day` (`plan`: displayed plan, changes applied), or None."""
    if not enabled:
        return "double threshold is off: turn it on in the Tuning tab"
    if (plan.get("level") or LEVEL) != LEVEL:
        return "double threshold is for the advanced level only"
    try:
        d = date.fromisoformat(day)
    except ValueError:
        return "invalid date"
    if d < today:
        return "past day"
    days = _days(plan)
    if day not in days:
        return "day outside the plan"
    if race_date and (date.fromisoformat(race_date) - d).days < MIN_DAYS_TO_RACE:
        return f"not in the last {MIN_DAYS_TO_RACE} days before the race"
    for r in ov.season_race_days(plan):  # a B race governs its own race week (app.season.frames.governing_race)
        if r["priority"] == "B" and 0 <= (date.fromisoformat(r["date"]) - d).days < MIN_DAYS_TO_RACE:
            return f"not in the last {MIN_DAYS_TO_RACE} days before {r['name']}"
    if refused := ov.structural_problem(day, {"kind": "Q"}, set(days), race_date, ov.season_race_days(plan)):
        return refused  # quiet days before a C race, race days
    if refused := ov.break_problem(day, {"kind": "Q"}, ov.break_days(plan)):
        return refused
    week = _week_of(plan, day)
    if week and week.get("phase") == "taper":
        return "not during the taper"
    before = days.get(_iso(d - timedelta(days=1)))
    if before and any(s["kind"] in HARD_KINDS for s in before["sessions"]):
        return "hard workout the day before: keep at least one easy day before a double"
    same_week = [x for x in doubles(data) if ov._safe_same_week(x, day)]
    if same_week:
        return "one double threshold per week at most"
    if len(ov.normalized(data)["extra"].get(day, [])) >= ov.MAX_EXTRA:
        return f"{ov.MAX_EXTRA} extra workouts per day at most"
    return None


def _adapted(plan: dict, day: str, today: date) -> tuple[dict[str, dict], list[str]]:
    """Days changed around a double on `day`: the next hard day and the later quality workouts of the week become easy runs.
    (changes, notes)."""
    days, tag = _days(plan), {"double": day}
    main_before, notes, set_days = ov.main_kind(days[day]), [], {}
    nxt = _iso(date.fromisoformat(day) + timedelta(days=1))
    if nxt in days and ov.main_kind(days[nxt]) in HARD_KINDS:
        set_days[nxt] = {"kind": "E", **tag}
        notes.append("The next day becomes an easy run.")
    # quality budget of the week: planned quality workouts + 1 (the double day counts twice)
    week = _week_of(plan, day)
    planned = sum(_quality_count(x) for x in week["days"])
    count = planned - (1 if main_before == "Q" else 0) + 2
    if nxt in set_days and ov.main_kind(days[nxt]) == "Q" and ov._safe_same_week(nxt, day):
        count -= 1
    for x in (x for x in week["days"] if x["date"] > nxt and x["date"] >= _iso(today)):
        if count <= planned + 1:
            break
        if ov.main_kind(x) == "Q":
            set_days[x["date"]] = {"kind": "E", **tag}
            count -= 1
            notes.append(f"Quality of {ov._fr(x['date'])} becomes an easy run (week's quality budget).")
    if count > MAX_WEEK_QUALITY:  # the others are earlier in the week: kept, they may have been missed
        notes.append(f"That week then has {count} quality workouts: only if you missed one.")
    return set_days, notes


def changes(plan: dict, data: dict | None, day: str, today: date) -> tuple[dict[str, dict], dict[str, list[dict]], list[str]]:
    """Schedule changes of a double threshold on `day` (checked by `problem`): day changes, extra workouts
    of the day, and notes on what was adapted."""
    data = ov.normalized(data)
    days = _days(plan)
    tag = {"double": day}
    notes = []
    main_before = ov.main_kind(days[day])
    if main_before == "L":
        notes.append("The long run of that day is replaced by the double threshold.")
    set_days = {day: {"kind": "Q", "workout_id": _pick(MORNING_IDS, day), **tag}}
    extra = {day: [*data["extra"].get(day, []), {"kind": "Q", "workout_id": _pick(EVENING_IDS, day), **tag}]}

    around, more = _adapted(plan, day, today)
    set_days.update(around)
    notes += more
    return set_days, extra, notes


def removal(data: dict | None, day: str) -> tuple[dict[str, None], dict[str, list[dict]]]:
    """Changes that give back to the plan the days adapted for the double of `day`."""
    data = ov.normalized(data)
    set_days = {d: None for d, v in data["days"].items() if v.get("double") == day}
    extra = {d: [v for v in values if v.get("double") != day]
             for d, values in data["extra"].items() if any(v.get("double") == day for v in values)}
    return set_days, extra
