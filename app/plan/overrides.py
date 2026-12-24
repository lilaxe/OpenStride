"""Schedule changes of a saved plan (Plan tab, "Organise" mode).

Format, stored as JSON with the plan and each of its versions:
    {"days": {"2027-01-16": {"kind": "L", "from": "2027-01-17"}, ...},
     "pattern": {"from": "2027-01-18", "days": {"0": "E", "1": "Q", ..., "6": "rest"}} | None,
     "extra": {"2027-01-16": [{"kind": "E", "km": 8}, {"kind": "S"}], ...},
     "removed": {"2027-01-14": ["S"], ...}}

Key = date of the day (ISO), not week index + day: the week index depends on the
prep duration (race date changed, frozen weeks of a recomputed plan), the date does not.
The user's constraints are calendar-based ("not available Friday 12 March").

A day change carries the TYPE of the main workout wanted that day (`kind`:
E easy run, Q quality, L long run, T test race, V bike, S strength only, rest rest) and:
- `from`: original date of the moved workout (drag and drop): the day receives the workout that
  the plan schedules on that date, recomputed at each update (distance, paces, content);
- or explicit settings: `workout_id` (library quality workout or dosed variant), `km`
  (easy run, long run), `long_variant` (long run format, app.plan.long_runs.alternative_variants),
  `minutes` (bike): the workout is built with these settings. A workout swapped for one of its
  alternatives (app.plan.alternatives) is such a change on its own day: it keeps the alternatives of
  the planned workout, the planned one among them; with `from` too, it is a moved workout with settings: its
  original day is freed all the same;
- or nothing: the day takes a copy of the workout of this type planned in the week, which also stays
  on its own day (failing that, a template workout built for the week).
`from` always frees its day, whatever the type chosen since: a workout moved, then changed or replaced by rest,
does not bring the planned one back to its original day.
- `like`: day the content is copied from, without freeing it (written by `merged` for a change of the previous
  kind, by the page for a workout with settings): the copy stays the same workout when it is moved to another week
  or when the copied one moves.
A day emptied by a move (or whose moved workout was deleted) holds `{"kind": "rest", "moved": true}`: no run, its
strength kept.

Application rules (at each display, hence also after each plan update):
- the chosen day and type always win; the content (distance, paces, library
  workout) remains that of the recomputed plan, unless set explicitly;
- if the original workout no longer has the wanted type (recomputed plan), the workout of this type
  is copied from the original week, then from that of the day, otherwise a template workout;
- only a moved workout (`from`) leaves its original day: a type change never empties
  a day other than the one modified; strength and optional
  cycling stay on their day, except "rest" which empties the day;
- template layout (`pattern`, weekday -> type): applied to the weeks from
  `from`, outside the last PATTERN_FREE_DAYS days before the race (dated taper); it only
  reorganises the planned workouts of the week, without creating or deleting any; the
  per-day changes override it;
- dropped with a note: day outside the plan, race day or after, hard workout (quality,
  long run, test race) at D-1 / D-2;
- past day: the change remains (history of what was planned), not editable, with two exceptions:
  a workout of a past day of the current week can be moved (`from`) to an upcoming day (workout not
  done on Monday, postponed to Tuesday: the past day is freed); and the days of a week can be
  reorganised within that same week, past weeks included, to match what was actually done (Tuesday's
  workout done on Wednesday and the reverse: swap). Between two weeks, a past workout cannot be moved.

Extra workouts (`extra`, date -> list): workouts added to a day in addition to its main
workout (double, easy run + strength...). Same format as a day change, without `rest` nor
test race (EXTRA_KINDS). With `from`, the workout planned on that date is moved here (it leaves
its day, like a drag and drop; strength: that of the original day is removed from that day); otherwise explicit settings, or a copy of the workout of this type
from the week, failing that a template workout. Same drops as a day change. They
are displayed after the main workout, marked `extra` (index in the list) for editing. An extra run left alone on its
day (the main workout went elsewhere) becomes the main workout of the day.
An extra workout whose `from` is its own day makes no sense (the workout is already there): ignored.

Double threshold (app.plan.double_threshold): its day changes and extra workout carry `double: <date of
the double>`, so that removing the double gives all the adapted days back to the plan.

Removed workouts (`removed`, date -> types): workouts planned by the plan deleted from that day
(for now strength only, REMOVABLE_KINDS); the extra workouts of the day are not touched.
"""

import itertools
from collections import Counter
from datetime import date, timedelta

from app.fitness.copying import fast_copy
from app.fitness.vdot import race_time_s
from app.plan import effort as ef
from app.plan import long_runs as lr
from app.plan import other_sports
from app.plan import season_races as sr
from app.plan.alternatives import after_swap
from app.plan import sessions as ss
from app.plan import terrain as pt
from app.plan import trail_long as tl
from app.plan.trail_goals import is_trail_goal
from app.plan.bike import endurance_ride
from app.plan.trajectory import MIN_EASY_KM
from app.plan.periodization import PHASE_QUALITY, quality_table
from app.plan import tuning
from app.plan.placement import PHASE_STRENGTH, TRAIL_ENDURANCE_ID, TRAIL_PHASE_STRENGTH, strength_view, trail_strength_view
from app.plan.road_goals import road_goal
from app.workouts.intensities import pace_overrides
from app.workouts.library import LEVELS
from app.workouts.render import RacePace

LONG_VARIANTS = frozenset(v for goal in ("5k", "10k", "half", "marathon") for v in lr.alternative_variants(goal, LEVELS[-1]))

KINDS = ("E", "Q", "L", "T", "V", "S", "rest")
HARD_KINDS = ("Q", "L", "T")
RUN_KINDS = ("E", "Q", "L", "T", "V")  # main workout of a day
EXTRA_KINDS = ("E", "Q", "L", "V", "S", "O")  # O: other sport, never the main workout of a day
MAX_EXTRA = 3  # extra workouts per day
REMOVABLE_KINDS = ("S", "O")  # plan workouts that can be deleted from a day
KIND_LABELS = {"E": "easy run", "Q": "quality", "L": "long run", "T": "test race", "V": "bike",
               "S": "strength", "O": "other sport", "rest": "rest"}
PRE_RACE_HARD_FREE_DAYS = 2  # neither quality, nor long run, nor test race at D-1 / D-2
PATTERN_FREE_DAYS = 14  # the template layout does not touch the last 2 weeks (dated taper)
KM_RANGE = (3.0, 45.0)
MINUTES_RANGE = (20, 300)
DEFAULT_RIDE_MIN = 60
WEEK_KM_TOLERANCE = 0.15  # gap from the target volume reported beyond this
MARATHON_KM = 42.195
DEFAULT_TEST = {"key": "10k", "distance_km": 10.0, "name": "10 km test race"}
DAY_NAMES = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]


# --- Lecture / validation ---------------------------------------------------------------------

def empty() -> dict:
    return {"days": {}, "pattern": None, "extra": {}, "removed": {}}


def normalized(data: dict | None) -> dict:
    """Changes in full format (missing or old value: nothing)."""
    data = data or {}
    # extra workout "moved" onto its own day: not applicable (old bug when moving back a strength workout)
    extra = {d: kept for d, v in (data.get("extra") or {}).items() if (kept := [x for x in v if x.get("from") != d])}
    removed = {d: list(v) for d, v in (data.get("removed") or {}).items() if v}
    return {"days": dict(data.get("days") or {}), "pattern": data.get("pattern") or None, "extra": extra,
            "removed": removed}


def is_empty(data: dict | None) -> bool:
    data = normalized(data)
    return not data["days"] and not data["pattern"] and not data["extra"] and not data["removed"]


def is_moved_away(value: dict | None) -> bool:
    """Day emptied by a move: no run, strength kept. On a past day of the current week whose workout was postponed
    to an upcoming day, it is the only change allowed (the workout is no longer "missed")."""
    return bool(value) and value.get("kind") == "rest" and bool(value.get("moved"))


def has_settings(value: dict) -> bool:
    """Explicit settings (built workout) rather than the workout planned by the plan."""
    return any(value.get(k) for k in ("workout_id", "km", "long_variant", "minutes"))


def break_days(plan: dict, today: date | None = None) -> tuple[str, str, str] | None:
    """First affected day, end of the break and last easy day, from the day the plan first held it (`since`; plans
    saved before it was kept: from `today` on): the days already past by then are not rewritten."""
    it = plan.get("interruption") or {}
    if not it.get("start") or not it.get("end"):
        return None
    until = date.fromisoformat(it["end"]) + timedelta(days=it.get("easy_days") or 0)
    return max(it["start"], it.get("since") or (today.isoformat() if today else "")), it["end"], until.isoformat()


def break_problem(day: str, value: dict | None, off: tuple[str, str, str] | None) -> str | None:
    """Check both edit requests and the sessions they resolve to, including copies and patterns."""
    if not off or not value or not off[0] <= day <= off[2] or value.get("kind") not in ("E", "Q", "L", "T"):
        return None
    if day <= off[1]:
        return f"interruption declared until {_fr(off[1])}, no run before it ends"
    variant = value.get("long_variant") or (value.get("long_spec") or {}).get("variant")
    if (value["kind"] in ("Q", "T") or variant not in (None, "easy") or value.get("mp_km") or value.get("rp_km")
            or value.get("id") == "easy-strides" or value.get("role") == "strides"):
        return f"easy running only through {_fr(off[2])} after the interruption"
    return None


def context(payload: dict, today: date | None = None) -> dict:
    """What is needed to build a workout outside the generator, taken from the stored plan."""
    plan = payload["plan"]
    race = payload.get("race") or {}
    goal = plan.get("goal") or "marathon"
    target_vdot = plan.get("target_vdot")
    target = payload.get("target") or {}
    road = None if plan.get("maintenance") else road_goal(goal)
    # target pace: that of the plan; plan stored earlier (without `target_pace_s`): marathon
    # only, deduced from the target level as at the time
    target_pace = plan.get("target_pace_s")
    if target_pace is None and goal == "marathon" and target_vdot and "endurance_now" not in plan:
        target_pace = race_time_s(target_vdot, MARATHON_KM) / MARATHON_KM
    return {
        "goal": goal,
        "level": plan.get("level") or LEVELS[-1],
        "vdot": plan.get("vdot"),
        "race_key": None if plan.get("maintenance") else ss.RACE_INTENSITY.get(goal),
        "target_pace": target_pace,
        "race_date": race.get("event_date"),
        # every race day of the plan: the A race and the B / C races of the season (refused edits name them)
        "races": ([{"date": race["event_date"], "name": race.get("name") or "the race", "priority": "A"}]
                  if race.get("event_date") else []) + season_race_days(plan),
        "race_km": race.get("distance_km"),
        "target_s": target.get("seconds"),
        # 5 km / 10 km / half: goal rules (workouts per phase, test race, race-pace km)
        "road": road,
        "race_intensity": road.race_intensity if road else None,
        "terrain": (plan.get("meta") or {}).get("terrain"),  # profile the plan was drawn with (app.plan.terrain)
        "break": break_days(plan, today),
    }


def season_race_days(plan: dict) -> list[dict]:
    """Other races of a stored plan: B / C races (sessions carrying `season_race`) and the earlier A race of a
    season plan (`chain_race`): date, name, priority."""
    return [{"date": d["date"], "name": s["name"], "priority": s.get("season_race") or "A"}
            for w in plan.get("weeks", []) for d in w["days"] for s in d["sessions"]
            if s.get("season_race") or s.get("chain_race")]


def _days_to_race(day: str, race_date: str | None) -> int | None:
    return (date.fromisoformat(race_date) - date.fromisoformat(day)).days if race_date else None


def structural_problem(day: str, value: dict, plan_dates: set[str], race_date: str | None,
                       races: list[dict] | tuple = ()) -> str | None:
    """Reason why a change cannot apply to the plan, or None. `races`: race days of the plan (context "races"),
    named in the reason; a B / C race also refuses hard workouts in its quiet days before."""
    named = next((r for r in races if r["date"] == day), None)
    if named:
        return f"race day ({named['name']})"
    for r in races:
        k = _days_to_race(day, r["date"])
        quiet = sr.QUIET_BEFORE_DAYS.get(r["priority"], 0)
        if k is not None and 0 < k <= quiet and value.get("kind") in HARD_KINDS:
            return f"no {KIND_LABELS[value['kind']]} at D-{k} of {r['name']}"
    j = _days_to_race(day, race_date)
    if j is not None and j <= 0:
        return "race day or after"
    if day not in plan_dates:
        return "day outside the plan"
    if j is not None and j <= PRE_RACE_HARD_FREE_DAYS and value.get("kind") in HARD_KINDS:
        return f"no {KIND_LABELS[value['kind']]} at D-{j}"
    return None


def _same_week(a: str, b: str) -> bool:
    return date.fromisoformat(a).isocalendar()[:2] == date.fromisoformat(b).isocalendar()[:2]


def _past_day_problem(day: str, value: dict | None) -> str | None:
    """Allowed on a past day: back to the plan (undo), a workout freed by a move, a postponed workout of the current week,
    and the reorganisation of a week (move within the same week)."""
    if value is None or is_moved_away(value) or (value.get("from") and _safe_same_week(day, value["from"])):
        return None
    return "past day: not editable"


def _content_problem(value: dict) -> str | None:
    """Type, library workout, format, distance or duration that cannot be planned."""
    kind = value.get("kind")
    if kind == "O":
        if refused := other_sports.problem(value.get("sport"), value.get("minutes")):
            return refused
    elif kind not in KINDS:
        return "unknown workout type"
    if value.get("workout_id") and (kind != "Q" or not ss.known_id(value["workout_id"])):
        return "unknown library workout"
    if value.get("long_variant") and (kind != "L" or value["long_variant"] not in LONG_VARIANTS):
        return "unknown long run format"
    if value.get("km") is not None and (kind not in ("E", "L") or not KM_RANGE[0] <= value["km"] <= KM_RANGE[1]):
        return f"distance between {KM_RANGE[0]:g} and {KM_RANGE[1]:g} km (easy run or long run)"
    if value.get("minutes") is not None and kind != "O" and (kind != "V" or not MINUTES_RANGE[0] <= value["minutes"] <= MINUTES_RANGE[1]):
        return f"bike duration between {MINUTES_RANGE[0]} and {MINUTES_RANGE[1]} min"
    return None


def _origin_problem(day: str, source: str, today: date, moved_in: set[str] | frozenset) -> str | None:
    """Day a workout is moved from: a workout of a past week stays in its week."""
    try:
        origin = date.fromisoformat(source)
    except ValueError:
        return "invalid origin date"
    if origin < today - timedelta(days=today.weekday()) and source not in moved_in and not _same_week(day, source):
        return "workout of a past week: cannot be moved to another week"
    return None


def edit_problem(day: str, value: dict | None, plan_dates: set[str], race_date: str | None,
                 today: date, moved_in: set[str] | frozenset = frozenset(), races: list[dict] | tuple = ()) -> str | None:
    """Reason to refuse an entered change (None value = back to the plan), or None.
    `moved_in`: original dates of workouts already moved to the current week or later
    (they remain movable, even if their origin is a past week)."""
    try:
        past = date.fromisoformat(day) < today
    except ValueError:
        return "invalid date"
    if past and (refused := _past_day_problem(day, value)):
        return refused
    if value is None:
        named = next((r for r in races if r["date"] == day), None)
        return f"race day ({named['name']})" if named else None
    return (_content_problem(value) or (value.get("from") and _origin_problem(day, value["from"], today, moved_in))
            or structural_problem(day, value, plan_dates, race_date, races))


def _safe_same_week(a: str, b: str) -> bool:
    try:
        return _same_week(a, b)
    except ValueError:
        return False


def extra_problem(day: str, values: list[dict], plan_dates: set[str], race_date: str | None,
                  today: date, moved_in: set[str] | frozenset = frozenset(), races: list[dict] | tuple = ()) -> str | None:
    """Reason to refuse the extra workouts of a day (empty list = all removed), or None."""
    if len(values) > MAX_EXTRA:
        return f"{MAX_EXTRA} extra workouts per day at most"
    if any(v.get("kind") not in EXTRA_KINDS for v in values):
        return "extra workout: easy run, quality, long run, bike, strength or other sport"
    for v in values or [None]:
        problem = edit_problem(day, v, plan_dates, race_date, today, moved_in, races)
        if problem:
            return problem
    return None


def removed_problem(day: str, kinds: list[str], plan_dates: set[str], race_date: str | None,
                    today: date, races: list[dict] | tuple = ()) -> str | None:
    """Reason to refuse the removed workouts of a day (empty list = restored), or None."""
    if any(k not in REMOVABLE_KINDS for k in kinds):
        return "only strength and other sports can be deleted"
    return edit_problem(day, None, plan_dates, race_date, today, races=races) or (
        None if day in plan_dates else "day outside the plan")


def moved_in_dates(data: dict, today: date) -> set[str]:
    """Original dates of workouts already moved (day or extra workout) to the current week
    or later: they remain movable even if their origin is a past week."""
    monday = (today - timedelta(days=today.weekday())).isoformat()
    data = normalized(data)
    out = {v["from"] for d, v in data["days"].items() if v and v.get("from") and d >= monday}
    for d, values in data["extra"].items():
        if d >= monday:
            out |= {v["from"] for v in values if v.get("from")}
    return out


def clean_value(value: dict) -> dict:
    """Useful fields of a change (the rest is ignored)."""
    out = {"kind": value["kind"]}
    for k in ("from", "like", "workout_id", "km", "long_variant", "minutes", "sport", "moved", "double"):
        if value.get(k) not in (None, ""):
            out[k] = value[k]
    return out


def pattern_problem(pattern: dict, plan_dates: set[str], today: date) -> str | None:
    days = pattern.get("days") or {}
    if set(days) - {str(i) for i in range(7)} or any(k not in KINDS for k in days.values()):
        return "invalid template layout"
    try:
        start = date.fromisoformat(pattern["from"])
    except (KeyError, ValueError):
        return "invalid start date"
    if start.weekday() != 0 or start < today:  # Monday of the current week passed: past days frozen
        return "the template layout starts on an upcoming Monday"
    if start.isoformat() not in plan_dates:
        return "start date outside the plan"
    return None


# --- Workouts ---------------------------------------------------------------------------------

def main_session(day: dict) -> dict | None:
    """Main workout of a day: the run (easy run, quality, long run, test race) or
    the ride replacing an easy run; strength, optional cycling and the race-day run are not."""
    for s in day["sessions"]:
        if s["kind"] in ("E", "Q", "L", "T") or (s["kind"] == "V" and str(s.get("id", "")).startswith("bike-")):
            return s
    return None


def main_kind(day: dict) -> str:
    s = main_session(day)
    return s["kind"] if s else "rest"


def _easy_km(week: dict, mains: list[dict]) -> float:
    """Template easy run of the week: average of its easy runs, otherwise ~15 % of the target volume."""
    kms = [s["total_km"] for s in mains if s["kind"] == "E" and s.get("total_km")]
    if kms:
        return round(sum(kms) / len(kms), 1)
    return max(MIN_EASY_KM, min(0.15 * (week.get("target_km") or 40), 12.0))


def _long_km(week: dict, mains: list[dict]) -> float:
    kms = [s["total_km"] for s in mains if s["kind"] == "L" and s.get("total_km")]
    return max(kms) if kms else max(float(lr.LONG_MIN_KM), round(0.3 * (week.get("target_km") or 40)))


def _of_preparation(week: dict, ctx: dict) -> dict:
    """Context of the preparation the week belongs to: in a season plan, its race can have another goal than the plan."""
    goal = week.get("part_goal") or ctx["goal"]
    if goal == ctx["goal"]:
        return ctx
    road = road_goal(goal)
    km = road.distance_km if road else MARATHON_KM if goal == "marathon" else None
    return {**ctx, "goal": goal, "race_key": ss.RACE_INTENSITY.get(goal), "road": road,
            "race_intensity": road.race_intensity if road else None, "race_km": km, "target_pace": None, "target_s": None}


def week_race_pace(week: dict, ctx: dict) -> RacePace | None:
    """Race pace of the week (see generator.race_pace_for), otherwise the target pace."""
    pace = week.get("race_pace_s") or ctx.get("target_pace")
    return RacePace(ctx["race_key"], pace) if pace and ctx.get("race_key") else None


def _easy_session(value: dict, week: dict, mains: list[dict], ctx: dict) -> dict:
    """Easy run added by hand: assimilation (base endurance), like the plan's easy runs."""
    km, vdot = value.get("km") or _easy_km(week, mains), ctx["vdot"]
    view = ss.session_view("E", ss.role_easy_run("assimilation", km, vdot, min_minutes=20), vdot,
                           race_intensity=ctx.get("race_intensity"))
    view.update(role="assimilation", role_cap_km=round(km, 1))
    return view


def _trail_long_session(value: dict, week: dict, mains: list[dict], ctx: dict, planned: dict | None) -> dict:
    """A distance with the D+ of the long run it stands for: the one of that day (second day of a back-to-back weekend,
    day of a trip), otherwise the longest of the week. Never steeper than usual, or than that run (app.plan.trail_long)."""
    longs = [s for s in mains if s["kind"] == "L" and s.get("total_km")]
    own = planned if planned in longs else max(longs, key=lambda s: s["total_km"], default={})
    km, vdot, gain = value.get("km") or own.get("total_km") or _long_km(week, mains), ctx["vdot"], own.get("gain_m") or 0
    slope = max(tl.MAX_SLOPE_M_KM, gain / own["total_km"]) if own else tl.MAX_SLOPE_M_KM
    w = tl.render(km, int(round(min(gain, km * slope), -1)), vdot, own.get("id") == "trail-b2b")
    view = ss.session_view("L", w, week.get("quality_vdot") or vdot, race_intensity=ctx.get("race_intensity"))
    view.update({k: w[k] for k in ("trail_hours", "gain_m", "descent_m")})
    view.update({k: own[k] for k in ("b2b", "trip", "means") if own.get(k)})
    view["selection"] = {"metric": "Km-effort", "value": ef.session_effort(view), "target": None,
                         "rules": ["distance entered by you" if value.get("km") else "distance of the planned long run",
                                   "D+ of the planned long run"]}
    return view


def _long_session(value: dict, week: dict, mains: list[dict], ctx: dict) -> dict:
    """Long run of the distance and format entered, otherwise steady over the distance of the week's long run."""
    km, vdot = value.get("km") or _long_km(week, mains), ctx["vdot"]
    q_vdot, race_pace = week.get("quality_vdot") or vdot, week_race_pace(week, ctx)
    run, w = lr.LongRun(km), None
    if value.get("long_variant"):
        run = lr.variant_run(ctx["goal"], km, value["long_variant"], ctx["level"])
        w = lr.render_variant(ctx["goal"], run, vdot, q_vdot, race_pace)
        if w is None:  # format not possible at this distance: steady long run
            run = lr.LongRun(km)
    w = w or lr.render_long_run(ctx["goal"], run, vdot, q_vdot, race_pace)
    view = ss.session_view("L", w, q_vdot, race_intensity=ctx.get("race_intensity"))
    view["long_spec"] = lr.asdict(run)  # adaptation to perceived effort (app.plan.easy_runs)
    view["selection"] = {"metric": "Distance", "value": km, "target": None,
                         "rules": ["format chosen by you" if value.get("long_variant") else "distance of the week's long run"]}
    if race_pace:
        view["race_pace"] = [race_pace.intensity, race_pace.pace_s]
    return view


def _chosen_quality(value: dict, mains: list[dict], planned: dict | None, q_vdot: float, race_pace: RacePace | None) -> dict:
    """Library workout chosen by the runner, with the work target of the week's quality slot (size x share of work of its
    category): that of the workout it replaces, otherwise that of the plan's own quality workout of the week."""
    w = ss.by_id(value["workout_id"], q_vdot, race_pace)
    rule = "double threshold day (Norwegian method), placed by you" if value.get("double") else "workout chosen by you"
    own = (planned.get("selection") or {}) if planned and planned.get("kind") == "Q" and not value.get("double") else {}
    size = share = category = target = None
    if own.get("size_km") and own.get("share") and own.get("target"):
        size, share, category, target = own["size_km"], own["share"], own.get("category"), own["target"]
    elif sized := next((m["selection"] for m in mains if m.get("kind") == "Q" and (m.get("selection") or {}).get("size_km")), None):
        size, share, category = sized["size_km"], ss.work_share(w), w.get("category")
        target = size * share
    w["selection"] = ss.selection(w, "work_km", target, [rule])
    if size:
        w["selection"].update(size_km=size, share=share, category=category)
    return w


def _drawn_quality(week: dict, ctx: dict, day: str | None, q_vdot: float, race_pace: RacePace | None) -> dict:
    """Quality workout of the first category of the phase, among those the means of the day allow (app.plan.terrain)."""
    goal, phase, road, terrain = ctx["goal"], week.get("phase"), ctx.get("road"), ctx.get("terrain")
    if goal in tuning.GOALS and phase in tuning.PHASES:
        table = quality_table(goal, phase)  # categories of the Tuning tab
    else:
        phases = road.quality if road else PHASE_QUALITY
        table = phases.get(phase) or phases["base"]
    means = pt.day_means(terrain, day, road=not is_trail_goal(goal)) if day else None
    cands = (pt.keep_allowed(ss.pool(table[0], goal, ctx["level"], phase), means, terrain)
             or pt.keep_allowed(ss.pool(["Threshold"], goal, ctx["level"], phase), means, terrain))
    return ss.Rotation().pick(cands, q_vdot, (week.get("target_km") or 40) * tuning.get("quality_share"), race_pace=race_pace)


def _quality_session(value: dict, week: dict, mains: list[dict], ctx: dict, day: str | None, planned: dict | None) -> dict:
    q_vdot, race_pace = week.get("quality_vdot") or ctx["vdot"], week_race_pace(week, ctx)
    w = (_chosen_quality(value, mains, planned, q_vdot, race_pace) if value.get("workout_id")
         else _drawn_quality(week, ctx, day, q_vdot, race_pace))
    view = ss.session_view("Q", w, q_vdot, race_intensity=ctx.get("race_intensity"))
    if is_trail_goal(ctx["goal"]):  # means, D+ and D- of the vertical work (app.plan.terrain)
        pt.add_vertical(view, pt.day_means(ctx.get("terrain"), day) if day else None, ctx.get("terrain"))
    return view


def build_session(kind: str, value: dict, week: dict, mains: list[dict], ctx: dict, day: str | None = None,
                  planned: dict | None = None) -> dict:
    """Workout built for a change (explicit settings or template workout of the week); `day`: its date (a
    quality workout drawn for it is one the day's means allow, app.plan.terrain); `planned`: the plan's own workout
    of that day (a quality workout chosen instead keeps its work target)."""
    ctx = _of_preparation(week, ctx)
    if kind == "E":
        return _easy_session(value, week, mains, ctx)
    if kind == "L":
        if is_trail_goal(ctx["goal"]):
            return _trail_long_session(value, week, mains, ctx, planned)
        return _long_session(value, week, mains, ctx)
    if kind == "Q":
        return _quality_session(value, week, mains, ctx, day, planned)
    if kind == "T":
        road = ctx.get("road")
        test = road.tests[0] if road and road.tests else DEFAULT_TEST
        return ss.test_session(test, ctx["race_km"] or test["distance_km"], ctx["target_s"],
                               week.get("quality_vdot") or ctx["vdot"], ctx["goal"])
    if kind == "V":
        ride = endurance_ride(int(value.get("minutes") or DEFAULT_RIDE_MIN))
        return {"kind": "V", "id": "bike-perso", "name": ride["name"], "total_text": ride["total_text"],
                "total_km": 0, "total_s": ride["total_s"], "steps": ride["steps"],
                "description": "Endurance ride instead of running (schedule change)."}
    raise ValueError(kind)


def _strength_for(week: dict) -> dict:
    if week.get("vertical"):  # trail week: D+ target
        sessions = TRAIL_PHASE_STRENGTH.get(week.get("phase")) or TRAIL_PHASE_STRENGTH["base"]
        return trail_strength_view(sessions[0])
    sessions = PHASE_STRENGTH.get(week.get("phase")) or PHASE_STRENGTH["base"]
    return strength_view(sessions[0])


# --- Organisation type ------------------------------------------------------------------------

def _pattern_applies(week: dict, pattern: dict | None, race_date: str | None) -> bool:
    if not pattern or week["monday"] < pattern["from"]:
        return False
    for d in week["days"]:
        j = _days_to_race(d["date"], race_date)
        if j is not None and j <= PATTERN_FREE_DAYS:
            return False
    return True


def _pattern_layout(week: dict, pattern: dict, base_main: dict) -> dict[str, tuple]:
    """Planned workouts of the week distributed according to the template layout: date -> reference."""
    dates = [d["date"] for d in week["days"]]
    wanted = {dates[int(i)]: k for i, k in pattern["days"].items()}
    sessions = {d: base_main[d]["kind"] for d in dates if base_main.get(d)}
    if "L" not in sessions.values():  # test race week: the test race takes the place of the long run
        wanted = {d: ("T" if k == "L" else k) for d, k in wanted.items()}
    placed: dict[str, str] = {}  # day -> planned day its workout comes from
    for kind in ("T", "L", "Q", "V", "E"):
        slots = [d for d in dates if wanted.get(d) == kind]
        srcs = [d for d, k in sessions.items() if k == kind]
        placed.update({d: d for d in slots if d in srcs})  # already on the right day
        free = [d for d in srcs if d not in placed.values()]
        placed.update(zip([d for d in slots if d not in placed], free, strict=False))
    _place_left_over(dates, wanted, sessions, placed)
    return {d: ("base", placed[d]) if d in placed else ("none",) for d in dates}


def _place_left_over(dates: list[str], wanted: dict[str, str], sessions: dict[str, str], placed: dict[str, str]) -> None:
    """Workouts without a place in the layout: their own day, else the first free one (rather not a rest day, nor next to
    a hard workout)."""
    hard = {d for d, src in placed.items() if sessions[src] in HARD_KINDS}

    def score(d: str) -> tuple:
        i = dates.index(d)
        near_hard = (i > 0 and dates[i - 1] in hard) or (i < 6 and dates[i + 1] in hard)
        return (wanted.get(d, "rest") == "rest", near_hard, i)

    for src in sessions:
        if src not in placed.values():
            placed[src if src not in placed else min((d for d in dates if d not in placed), key=score)] = src


# --- Application ------------------------------------------------------------------------------

def apply(plan: dict, data: dict | None, ctx: dict, today: date) -> list[str]:
    """Apply the changes to the plan (weeks, totals, editing info, alerts); return
    the notes of the dropped changes. Modifies `plan` in place. Workouts rebuilt with
    the plan's entered sector paces (`pace_overrides`)."""
    with pace_overrides(plan.get("pace_overrides")):
        return _apply(plan, data, ctx, today)


def _apply(plan: dict, data: dict | None, ctx: dict, today: date) -> list[str]:
    edits = _Edits(plan["weeks"], normalized(data), ctx)
    edits.lay_out_pattern()
    edits.resolve_days()
    edits.add_extras()
    edits.release_taken_days()
    for week in plan["weeks"]:
        edits.rebuild(week)
    _warn(plan["weeks"], today, plan.get("max_week_km"), plan.get("runs_per_week"))
    return edits.notes


class _Edits:
    """User changes laid over the generated weeks, in the order of _apply.

    `final`: what each day holds: ("base", day) the plan workout of a day, ("new", session) a built one,
    ("strength",), ("rest",) or ("none",). `claimed`: days whose workout was moved to another day."""

    def __init__(self, weeks: list[dict], data: dict, ctx: dict):
        self.data, self.ctx = data, ctx
        self.weeks = weeks
        days = [(w, d) for w in weeks for d in w["days"]]
        self.day_week = {d["date"]: w for w, d in days}
        self.base_main = {d["date"]: main_session(d) for _, d in days}
        self.base_strength = {d["date"]: s for _, d in days for s in d["sessions"] if s["kind"] == "S"}
        self.week_mains = {w["monday"]: [m for d in w["days"] if (m := self.base_main[d["date"]])] for w in weeks}
        self.final: dict[str, tuple] = {day: ("base", day) for day in self.day_week}
        self.patterned: set[str] = set()  # days changed by the weekly pattern
        self.explicit: dict[str, dict] = {}  # valid changes, by day
        self.added: dict[str, list[dict]] = {}  # extra workouts, by day
        self.claimed: set[str] = set()
        self.replaced: dict[str, str | None] = {}  # changed day -> origin of the workout it showed before the change
        self.moved_from: set[str] = set()  # days whose workout is asked elsewhere, extra workouts included
        self.copies: dict[str, str] = {}  # changed day -> day whose workout (or week) gives its content, see `like`
        self.extra_copies: dict[tuple[str, int], str] = {}  # same for the extra workouts: (day, index)
        self.strength_taken: set[str] = set()  # days whose strength is moved elsewhere (extra workout `from`)
        self.notes: list[str] = []

    def lay_out_pattern(self) -> None:
        """1. Default layout: that of the plan, or the template layout."""
        for w in self.weeks:
            if _pattern_applies(w, self.data["pattern"], self.ctx.get("race_date")):
                layout = _pattern_layout(w, self.data["pattern"], self.base_main)
                problem = next((p for d, ref in layout.items() if ref[0] == "base"
                                and (p := break_problem(d, self.base_main[ref[1]], self.ctx.get("break")))), None)
                if problem:
                    self.notes.append(f"Template of {_fr(w['monday'])} paused: {problem}.")
                    continue
                self.patterned |= {d for d, ref in layout.items()
                                   if ref != ("base", d) and not (ref == ("none",) and not self.base_main[d])}
                self.final.update(layout)

    def _problem(self, day: str, value: dict) -> str | None:
        return structural_problem(day, value, set(self.day_week), self.ctx.get("race_date"), self.ctx.get("races", ()))

    def _paused(self, day: str, value: dict) -> bool:
        """A run placed on a day of the interruption: not shown, but kept; it is back if the interruption is lifted.
        Its original day stays free."""
        if not (problem := break_problem(day, value, self.ctx.get("break"))):
            return False
        if value.get("from") and self._free(value["from"], value["kind"]):
            self.claimed.add(value["from"])
        self.notes.append(f"Change of {_fr(day)} paused: {problem}.")
        return True

    def resolve_days(self) -> None:
        """2. Per-day changes: first the days keeping their own workout, then the moves (original workout known),
        then the types alone."""
        for day, value in sorted(self.data["days"].items()):
            if problem := self._problem(day, value):
                self.notes.append(f"Change of {_fr(day)} dropped: {problem}.")
            elif not self._paused(day, value):
                self.explicit[day] = value

        def priority(day: str) -> tuple:
            src = self.explicit[day].get("from")
            return (0 if src == day else 1 if src else 2, day)

        default = dict(self.final)
        elsewhere = {v["from"] for d, v in self.explicit.items() if v.get("from") not in (None, d)}
        elsewhere |= {v["from"] for d, vs in self.data["extra"].items() for v in vs if v.get("from") and v["kind"] != "S"}
        self.moved_from = elsewhere
        self.replaced = {day: default[day][1] if default[day][0] == "base" and self.base_main.get(default[day][1])
                         and default[day][1] not in elsewhere else None for day in self.explicit}
        for day in sorted(self.explicit, key=priority):
            ref = self._resolve(day, self.explicit[day], default[day])
            session = self.base_main.get(ref[1]) if ref[0] == "base" else ref[1] if ref[0] == "new" else None
            if session and self._paused(day, session):
                del self.explicit[day]
                self.copies.pop(day, None)
                continue
            self.final[day] = ref

    def _resolve(self, day: str, value: dict, default: tuple) -> tuple:
        """What a changed day holds."""
        kind, src = value["kind"], value.get("from")
        whole = bool(src) and self._free(src, kind)  # the planned workout itself, not another one put in its place
        if src:  # its original day is freed, whatever became of the workout
            self.claimed.add(src)
        if kind == "rest":
            return ("rest",)
        if kind == "S":
            return ("strength",)
        if not has_settings(value):
            here = default[1] if default[0] == "base" else None
            if not whole and not src and not value.get("like") and here and here not in self.moved_from and self._free(here, kind):
                src, whole = here, True  # workout of the day
                self.claimed.add(here)
            if whole:
                return ("base", src)
            if found := self._copied(day, value):  # it also stays on its day
                self.copies[day] = found
                return ("base", found)
            self.copies[day] = self._source(day, value)
        return ("new", self._build(day, value))

    def _copied(self, day: str, value: dict) -> str | None:
        """Day of the planned workout a change copies: `like` (None: a template workout of that week), otherwise the
        first one of this type still in place in the week of its original day, then in its own week."""
        like, kind = value.get("like"), value["kind"]
        if like in self.day_week:
            return like if (self.base_main[like] or {}).get("kind") == kind else None
        weeks = [self.day_week[d] for d in dict.fromkeys((self._source(day, value), day))]
        return next((d["date"] for w in weeks for d in w["days"] if self._free(d["date"], kind)), None)

    def _free(self, day: str, kind: str) -> bool:
        """The plan has a workout of this type on `day`, not moved elsewhere."""
        main = self.base_main.get(day)
        return bool(main) and day not in self.claimed and main["kind"] == kind

    def _build(self, day: str, value: dict) -> dict:
        src = self._source(day, value)  # moved workout: week and target of its original day
        w = self.day_week[src]
        return build_session(value["kind"], value, w, self.week_mains[w["monday"]], self.ctx, day, self.base_main.get(src))

    def _source(self, day: str, value: dict) -> str:
        """Day whose planned workout and week a change stands for: the original day of a moved workout, the day a
        copy was made on, otherwise its own."""
        return next((d for d in (value.get("from"), value.get("like")) if d in self.day_week), day)

    def add_extras(self) -> None:
        """Extra workouts: a moved workout (`from`) is taken if it is still free."""
        for day, values in sorted(self.data["extra"].items()):
            for i, value in enumerate(values):
                if value.get("from") == day:  # workout "moved" onto its own day: already there
                    continue
                problem = self._problem(day, value)
                if problem or value.get("kind") not in EXTRA_KINDS:
                    self.notes.append(f"Extra workout of {_fr(day)} dropped: {problem or 'invalid type'}.")
                    continue
                if self._paused(day, value):
                    continue
                session = self._extra(day, value, i)
                if self._paused(day, session):
                    self.extra_copies.pop((day, i), None)
                    continue
                self.added.setdefault(day, []).append({**session, "extra": i})

    def _extra(self, day: str, value: dict, i: int) -> dict:
        """Extra workout of a day: moved workout, built, or copy of the same type from the week."""
        kind, src = value["kind"], value.get("from")
        if kind == "O":
            return other_sports.session(value["sport"], value["minutes"])
        w = self.day_week[self._source(day, value)]
        if kind == "S":
            if src:  # strength moved: planned, or put there in place of the run
                self.strength_taken.add(src)
            if src in self.base_strength:
                return fast_copy(self.base_strength[src])
            return {**self._added_strength(day, w), "by_phase": True}
        whole = bool(src) and self._free(src, kind)
        if src:
            self.claimed.add(src)
        if has_settings(value):
            built = self._build(day, value)
            if value.get("workout_id") or value.get("long_variant"):
                after_swap(self.base_main.get(self._source(day, value)), built)
            return built
        if whole:
            return fast_copy(self.base_main[src])
        found = self._copied(day, value)
        self.extra_copies[(day, i)] = found or self._source(day, value)
        return fast_copy(self.base_main[found]) if found else self._build(day, value)

    def _added_strength(self, day: str, week: dict) -> dict:
        """Strength of the phase asked by hand on `day`. One that may become a climbing circuit has the rank after the
        circuits planned before it, wherever they were moved since: its version does not change with them."""
        view = _strength_for(week)
        if view["id"] == TRAIL_ENDURANCE_ID:
            view["number"] = 1 + max((s["number"] for d, s in self.base_strength.items() if d < day and s.get("number")), default=0)
        return view

    def release_taken_days(self) -> None:
        """A workout taken by another day leaves its day."""
        for day, ref in self.final.items():
            if day not in self.explicit and ref[0] == "base" and ref[1] in self.claimed:
                self.final[day] = ("none",)

    def rebuild(self, week: dict) -> None:
        """3. Sessions of the modified days, then the totals of a week that changed."""
        changed = [self._rebuild_day(week, d) for d in week["days"]]
        changed += [self._add_and_remove(d) for d in week["days"]]
        for d in week["days"]:  # without a run: strength of the plan alone, or rest (type shown by the editor)
            if d["edit"]["kind"] in ("rest", "S"):
                d["edit"]["kind"] = "S" if any(s["kind"] == "S" and s.get("extra") is None for s in d["sessions"]) else "rest"
        if any(changed):
            _retotal(week)

    def _rebuild_day(self, week: dict, d: dict) -> bool:
        day, ref, own = d["date"], self.final[d["date"]], self.base_main[d["date"]]
        if self._as_planned(day, ref, own):
            d["edit"] = {"kind": own["kind"] if own else "rest", "origin": day if own else None,
                         "override": None, "pattern": False}
            return False
        change = self.explicit.get(day)
        extras = [s for s in d["sessions"] if s is not own]
        main = None
        if ref[0] == "rest":
            if not is_moved_away(change):
                extras = [s for s in extras if s["kind"] == "R"]
        elif ref[0] == "strength" and not any(s["kind"] == "S" and not self._strength_left(day, s) for s in extras):
            extras.append(self._added_strength(day, week))
        else:
            main = self._chosen_main(day, ref, change)
        if main and main["kind"] == "V":
            extras = [s for s in extras if s["kind"] != "V"]
        d["sessions"] = ([main] if main else []) + extras
        d["edit"] = {"kind": main["kind"] if main else "rest", "origin": self._origin(day, ref, change) if main else None,
                     "override": change, "pattern": day in self.patterned and day not in self.explicit}
        return True

    def _as_planned(self, day: str, ref: tuple, own: dict | None) -> bool:
        return day not in self.explicit and (ref == ("base", day) or (ref == ("none",) and not own))

    def _chosen_main(self, day: str, ref: tuple, change: dict | None) -> dict | None:
        """Main workout of a changed day: the new one, or a copy of the planned one it takes."""
        if ref[0] == "new":
            if change and (change.get("workout_id") or change.get("long_variant")):
                after_swap(self.base_main.get(self._source(day, change)), ref[1])  # swapped for an alternative: the planned workout among them
            return ref[1]
        return fast_copy(self.base_main[ref[1]]) if ref[0] == "base" and self.base_main.get(ref[1]) else None

    def _origin(self, day: str, ref: tuple, change: dict | None) -> str | None:
        """Day freed if this workout is moved again (that of a copy is not)."""
        if change:
            return change.get("from") or self.replaced.get(day)
        return ref[1] if ref[0] == "base" else None

    def _strength_left(self, day: str, s: dict) -> bool:
        """The planned strength of this day was moved to another one."""
        return day in self.strength_taken and s is self.base_strength.get(day)

    def _add_and_remove(self, d: dict) -> bool:
        """Plan workouts deleted from the day or moved away, then its extra workouts (before a race)."""
        day, before = d["date"], len(d["sessions"])
        gone = set(self.data["removed"].get(day, []))
        kept = [s for s in d["sessions"]
                if (s["kind"] not in gone or s.get("extra") is not None) and not self._strength_left(day, s)]
        added = self.added.get(day, [])
        if added:
            kept = [s for s in kept if s["kind"] != "R"] + added + [s for s in kept if s["kind"] == "R"]
        d["sessions"] = kept
        return bool(added) or len(kept) < before


def _retotal(week: dict) -> None:
    sessions = [s for d in week["days"] for s in d["sessions"]]
    ef.retotal(week)
    week["mp_km"] = round(sum(s.get("mp_km", 0) for s in sessions), 1)
    if "rp_km" in week:  # short road races: race-pace km
        week["rp_km"] = round(sum(s.get("rp_km", 0) for s in sessions), 1)
    week["long_km"] = max((s.get("total_km", 0) for s in sessions if s["kind"] in ("L", "T")), default=0)
    week["edited"] = True


UNEDITED_KM_TOLERANCE = 0.06  # generated week: planned volume above the target by more than this (+ 1 km)


# Preparation shorter than this (weeks, per goal) is flagged: usual minimum of 6 / 8 / 10 / 12 weeks.
MIN_PREP_WEEKS = {"5k": 6, "10k": 8, "half": 10, "marathon": 12}


def warn_plan(plan: dict, today: date) -> None:
    """Alerts of a generated plan (preview or saved, before any edit)."""
    _warn(plan["weeks"], today, plan.get("max_week_km"), plan.get("runs_per_week"))
    minimum = MIN_PREP_WEEKS.get(plan.get("goal"))
    weeks = [w for w in plan["weeks"] if any(d["date"] >= today.isoformat() for d in w["days"])]
    if minimum and not plan.get("maintenance") and weeks and len(weeks) < minimum:
        weeks[0]["warnings"].insert(0, f"Short preparation: {len(weeks)} weeks left, "
                                       f"{minimum} weeks recommended for this distance")


def _planned_pair(first: dict, second: dict) -> bool:
    """Two consecutive long days planned as such: a back-to-back weekend (trail plans) or the days of a shock weekend."""
    return bool(first.get("b2b") or second.get("b2b") or (first.get("trip") and second.get("trip")))


def _day_warnings(weeks: list[dict], today: date) -> None:
    """Hard workouts on two days in a row, upcoming days only."""
    days = [(w, d) for w in weeks for d in w["days"]]
    for (_, prev), (w, d) in itertools.pairwise(days):
        if d["date"] < today.isoformat():
            continue
        a, b = main_kind(prev), main_kind(d)
        if a not in HARD_KINDS or b not in HARD_KINDS:
            continue
        if a == b == "L" and _planned_pair(main_session(prev), main_session(d)):
            continue  # trail back-to-back weekend (or shock weekend): two long days in a row by design
        msg = {("L", "Q"): "long run the day before a quality workout",
               ("Q", "L"): "quality workout the day before the long run"}.get((a, b), "2 consecutive hard workouts")
        w["warnings"].append(f"{msg} ({prev['day']}-{d['day']})")


def _runs_short_warning(w: dict, target: float, trail: bool, runs: int | None) -> str:
    """Easy runs left out of a week whose volume is too low for the number of runs."""
    n = w["runs_short"]
    left = f"{n} easy run{'s' if n > 1 else ''} left out: "
    shortest = f"(easy run of {w.get('min_easy_km', 0):g} km at least)"
    if trail:
        hard = round(sum(ef.session_effort(s) for d in w["days"] for s in d["sessions"] if s["kind"] in ("Q", "L", "T")))
        return f"{left}the long run and the quality workouts take {hard} of the {target} km-effort targeted {shortest}"
    return (f"{left}{target} km targeted is too low for {runs or 'the'} runs per week {shortest}; "
            f"fewer runs per week, or a higher volume cap, advised")


def _volume_warning(w: dict, km: float, unit: str, target: float, max_week_km: float | None, runs: int | None) -> str | None:
    """Planned volume far from the target after a change, or above it in a generated week."""
    if not target:
        return None
    planned = f"{km} {unit} planned for {target} {unit} targeted"
    if w.get("edited"):
        return planned if abs(km - target) > WEEK_KM_TOLERANCE * target else None
    if km <= target * (1 + UNEDITED_KM_TOLERANCE) + 1 or w.get("phase") == "taper" or w.get("race_week") or w.get("test"):
        return None
    over_cap = f" (cap {max_week_km:g} {unit})" if max_week_km and km > max_week_km else ""
    return f"{planned}{over_cap}: minimum volume of {runs or 'the'} runs per week"


def _week_warnings(w: dict, max_week_km: float | None, runs: int | None) -> list[str]:
    """Too much quality, volume above the cap, runs left out, volume far from the target."""
    out = []
    n_q = sum(1 for d in w["days"] if main_kind(d) == "Q")
    if n_q > 2:
        out.append(f"{n_q} quality workouts in the week")
    target = w.get("target_km") or 0
    trail = "planned_effort_km" in w  # its volume, target and planned, is in km-effort (app.plan.effort)
    km, unit = (w["planned_effort_km"], "km-effort") if trail else (w["planned_km"], "km")
    if trail and max_week_km and not (w.get("race_week") or w.get("test")):
        actual = ef.total_effort(s for d in w["days"] for s in d["sessions"])
        if actual > max_week_km + 1e-6:
            out.append(f"{actual:g} km-effort scheduled above the {max_week_km:g} km-effort cap")
    if w.get("q2_dropped") and not w.get("edited"):
        out.append(f"2nd quality workout replaced by an easy run: {target} {unit} targeted is too low "
                   f"for {runs or 'the'} runs per week with 2 quality workouts and a long run")
    if w.get("runs_short") and not w.get("edited"):
        out.append(_runs_short_warning(w, target, trail, runs))
    if volume := _volume_warning(w, km, unit, target, max_week_km, runs):
        out.append(volume)
    return out


def _warn(weeks: list[dict], today: date, max_week_km: float | None = None, runs: int | None = None) -> None:
    """Light (non-blocking) alerts on upcoming days: consecutive hard workouts,
    too much quality, week volume far from the target volume after a change. Generated weeks
    (not edited): planned volume above the target, or above the user's weekly cap (minimum volume of
    the week's runs: long run + quality workouts)."""
    for w in weeks:
        w["warnings"] = []
    _day_warnings(weeks, today)
    for w in weeks:
        if any(d["date"] >= today.isoformat() for d in w["days"]):
            w["warnings"] += _week_warnings(w, max_week_km, runs)


def dropped(data: dict | None, plan: dict, ctx: dict) -> tuple[dict, list[str]]:
    """Changes without the days that can no longer apply (after an update:
    race moved, D-1 / D-2...), and the corresponding notes."""
    data = normalized(data)
    plan_dates = {d["date"] for w in plan["weeks"] for d in w["days"]}
    kept, notes = {}, []
    for day, value in sorted(data["days"].items()):
        problem = structural_problem(day, value, plan_dates, ctx.get("race_date"), ctx.get("races", ()))
        if problem:
            notes.append(f"Change of {_fr(day)} dropped: {problem}.")
        else:
            kept[day] = value
    extra = {}
    for day, values in sorted(data["extra"].items()):
        ok = [v for v in values if not structural_problem(day, v, plan_dates, ctx.get("race_date"), ctx.get("races", ()))]
        if len(ok) < len(values):
            notes.append(f"Extra workout of {_fr(day)} dropped: day outside the plan or too close to the race.")
        if ok:
            extra[day] = ok
    removed = {d: v for d, v in data["removed"].items() if d in plan_dates}
    pattern = data["pattern"]
    if pattern and pattern["from"] not in plan_dates and pattern["from"] > max(plan_dates, default=""):
        notes.append("Template layout dropped: it starts after the end of the plan.")
        pattern = None
    return {"days": kept, "pattern": pattern, "extra": extra, "removed": removed}, notes


def with_past_fixed(data: dict, shown: dict, today: date) -> dict:
    """Copies made on days now over: their content written as settings, so that a new computation of the copied
    day does not rewrite the past. `shown`: plan displayed before that computation."""
    data, past = normalized(data), today.isoformat()
    sessions = {d["date"]: d["sessions"] for w in shown["weeks"] for d in w["days"] if d["date"] < past}

    def fixed(value: dict, s: dict | None) -> dict:
        if not s or (value.get("like") or "") < past or has_settings(value) or s["kind"] != value["kind"]:
            return value
        if s["kind"] == "Q" and ss.known_id(s["id"]):
            return {**value, "workout_id": s["id"]}
        if s["kind"] in ("E", "L") and KM_RANGE[0] <= (s.get("total_km") or 0) <= KM_RANGE[1]:
            variant = (s.get("long_spec") or {}).get("variant")
            return {**value, "km": s["total_km"], **({"long_variant": variant} if variant in LONG_VARIANTS else {})}
        return value

    days = {d: fixed(v, main_session({"sessions": sessions[d]})) if d in sessions else v for d, v in data["days"].items()}
    extra = {d: [fixed(v, next((s for s in sessions[d] if s.get("extra") == i), None)) for i, v in enumerate(vs)]
             if d in sessions else vs for d, vs in data["extra"].items()}
    return {**data, "days": days, "extra": extra}


def _origins(days: dict, extras: dict) -> set[str]:
    """Days freed by the runs placed elsewhere."""
    values = [*days.values(), *(v for vs in extras.values() for v in vs if v["kind"] != "S")]
    return {v["from"] for v in values if v.get("from")}


def _restored(days: dict, extras: dict, restore: list[str]) -> tuple[dict, dict]:
    """Days given back to the plan, with the days that hold their workouts (the other half of a swap...)."""
    days, extras, todo = dict(days), dict(extras), list(restore)
    while todo:
        day = todo.pop()
        days.pop(day, None)
        todo += [d for d, v in days.items() if v.get("from") == day and d not in todo]
        extras = {d: kept for d, vs in extras.items() if (kept := [v for v in vs if v.get("from") != day or v["kind"] == "S"])}
    return days, extras


def _beside(value: dict, day: str) -> dict:
    """A run back on its original day, next to the workout that took its place: shown as an extra workout."""
    if value.get("from") != day:
        return value
    return {"like": day, **{k: v for k, v in value.items() if k != "from"}}


def _moved_strength(extras: dict) -> Counter:
    """Day -> number of its strength workouts moved to another day."""
    return Counter(v["from"] for vs in extras.values() for v in vs if v["kind"] == "S" and v.get("from"))


def _with_extras(extras: dict, extra: dict, days: dict, changes: dict) -> dict:
    """Extra workouts entered for a day in the place of those it had (empty list: none left)."""
    extras = dict(extras)
    for day, values in extra.items():
        taken = changes.get(day, days.get(day))  # another workout took the place of the planned one
        values = [_beside(clean_value(v), day) if taken and v["kind"] != "S" else clean_value(v) for v in values
                  if v.get("from") != day or (taken and v["kind"] != "S")]  # otherwise back to its day: nothing to add
        if values:
            extras[day] = values
        else:
            extras.pop(day, None)
    return extras


def _with_removed(gone: dict, removed: dict) -> dict:
    """Types of plan workouts deleted from a day (empty list: restored)."""
    gone = {**gone, **{day: sorted(set(kinds)) for day, kinds in removed.items() if kinds}}
    return {day: kinds for day, kinds in gone.items() if removed.get(day, kinds)}


def _change_day(day: str, value: dict | None, days: dict, extras: dict, gone: dict, *, placed: set[str],
                with_strength: set[str]) -> None:
    """Change of one day written in `days` (None: back to the plan), what becomes of its strength in `extras` and
    `gone`. `placed`: days whose workout moves on in the same entry; `with_strength`: days where the plan has strength."""
    before = days.get(day) or {}
    if value is None:
        days.pop(day, None)
        return
    value = clean_value(value)
    if not value.get("from") and before.get("from") and before["from"] not in placed:
        value["from"] = before["from"]  # a workout moved here, changed: its original day stays free
    if value.get("from") == day and (has_settings(value) or value.get("like")):
        del value["from"]
    days[day] = value
    if value["kind"] not in RUN_KINDS or not (value.get("from") or value.get("like")):
        return
    # run dropped on a day set to strength only: the strength stays, unless the plan has its own there
    if before.get("kind") == "S" and day not in with_strength and len(extras.get(day, [])) < MAX_EXTRA:
        extras[day] = [*extras.get(day, []), {"kind": "S"}]
    # run dropped on a day set to rest: its planned strength does not come back with it
    if before.get("kind") == "rest" and not before.get("moved") and day in with_strength:
        gone[day] = ["S"]


def _rest_once_strength_left(days: dict, extras: dict, changes: dict, removed: dict, held: Counter) -> None:
    """A "strength only" day whose strength leaves (deleted, or moved to another day) is at rest. `held`: strength
    already away before the entry: one that moves on leaves its day as it is now."""
    out = _moved_strength(extras)
    leaving = {d for d, kinds in removed.items() if "S" in kinds} | {d for d in out if out[d] > held[d]}
    for day in leaving - set(changes):
        if (days.get(day) or {}).get("kind") == "S":
            days[day] = {**days[day], "kind": "rest", "moved": True}


def _strength_copied(extras: dict, extra: dict, already: dict, held: Counter) -> None:
    """Strength added on a day whose planned one already left: a copy, not the same one twice."""
    for day in extra:
        for v in [v for v in extras.get(day, []) if v["kind"] == "S" and v.get("from")]:
            if held[v["from"]] and _moved_strength(extras)[v["from"]] > 1 and v not in already.get(day, []):
                extras[day] = [{"kind": "S", "like": v["from"]} if x is v else x for x in extras[day]]


def _without_idle(result: dict, changes: dict, plan: dict, ctx: dict) -> dict:
    """The changes, without the days entered that give back what the plan displays without them."""
    shown = None
    for day in changes:
        if day not in result["days"] or has_settings(result["days"][day]):
            continue
        shown = shown or _shown(plan, result, ctx)
        without = {**result, "days": {d: v for d, v in result["days"].items() if d != day}}
        if _shown(plan, without, ctx) == shown:
            result = without
    return result


def merged(data: dict | None, changes: dict[str, dict | None], plan: dict, ctx: dict,
           extra: dict[str, list[dict]] | None = None, removed: dict[str, list[str]] | None = None,
           restore: list[str] | tuple = ()) -> dict:
    """Changes after entry (`changes`: date -> value, None = back to the plan; `extra`:
    date -> extra workouts, empty list = removed; `removed`: date -> types of plan workouts
    deleted, empty list = restored; `restore`: days given back to the plan with the days that hold
    their workout); a change that gives back what the plan already displays without it is removed.
    A moved workout replaced or deleted does not come back to its original day."""
    data, extra, removed = normalized(data), extra or {}, removed or {}
    days, extras = _restored(data["days"], data["extra"], list(restore))
    kept_free = _origins({d: v for d, v in days.items() if changes.get(d, v) is not None}, extras)
    extras = _with_extras(extras, extra, days, changes)
    gone = _with_removed(data["removed"], removed)
    placed = _origins({d: v for d, v in changes.items() if v}, extra)  # moved on in this very change
    planned = [d for w in plan["weeks"] for d in w["days"]]
    with_strength = {d["date"] for d in planned if any(s["kind"] == "S" for s in d["sessions"])}
    for day, value in changes.items():
        _change_day(day, value, days, extras, gone, placed=placed, with_strength=with_strength)
    # strength asked on a day: a deletion made before no longer applies
    gone = {d: v for d, v in gone.items() if (changes.get(d) or {}).get("kind") != "S"}
    held = _moved_strength(data["extra"])
    _rest_once_strength_left(days, extras, changes, removed, held)
    _strength_copied(extras, extra, data["extra"], held)
    freed = kept_free & {d["date"] for d in planned if main_session(d)}
    for day in sorted(freed - _origins(days, extras) - set(days) - set(changes)):
        days[day] = {"kind": "rest", "moved": True}
    result = _without_idle({"days": days, "pattern": data["pattern"], "extra": extras, "removed": gone}, changes, plan, ctx)
    return with_copies(_lone_extras_promoted(result, plan, ctx, data), plan, ctx)


def with_copies(result: dict, plan: dict, ctx: dict) -> dict:
    """`like` written in the changes that copy a workout of the week: the copy no longer depends on where it is."""
    def bare(v: dict) -> bool:
        return v["kind"] not in ("rest", "S") and not has_settings(v) and not v.get("like")

    if not any(bare(v) for v in [*result["days"].values(), *(v for vs in result["extra"].values() for v in vs)]):
        return result
    edits = _Edits(fast_copy(plan["weeks"]), result, ctx)
    with pace_overrides(plan.get("pace_overrides")):
        edits.lay_out_pattern()
        edits.resolve_days()
        edits.add_extras()
    days = {d: {**v, "like": edits.copies[d]} if bare(v) and d in edits.copies else v for d, v in result["days"].items()}
    extra = {d: [{**v, "like": edits.extra_copies[(d, i)]} if bare(v) and (d, i) in edits.extra_copies else v
                 for i, v in enumerate(vs)] for d, vs in result["extra"].items()}
    return {**result, "days": days, "extra": extra}


def _promotable(result: dict, day: str) -> list[int]:
    """Extra runs of a day that could be its main workout (their index)."""
    change = result["days"].get(day) or {}
    if change.get("kind") == "S" or is_moved_away(change):
        return []
    return [i for i, v in enumerate(result["extra"][day]) if v["kind"] not in ("S", "O") and not v.get("double")]


def _only_extra_runs(day: dict | None) -> bool:
    """The day shows runs, all of them added by hand."""
    runs = [s for s in (day["sessions"] if day else []) if s["kind"] not in ("S", "O")]
    return bool(runs) and all(s.get("extra") is not None for s in runs)


def _lone_extras_promoted(result: dict, plan: dict, ctx: dict, before: dict) -> dict:
    """The extra run of a day left without a main workout becomes its main workout."""
    touched = [d for d in result["extra"] if _promotable(result, d)]
    if not touched or result == before:
        return result
    shown = fast_copy(plan)
    apply(shown, result, ctx, date.min)
    by_date = {d["date"]: d for w in shown["weeks"] for d in w["days"]}
    with_main = {d["date"] for w in plan["weeks"] for d in w["days"] if main_session(d)}
    days, extra = dict(result["days"]), dict(result["extra"])
    for day in touched:
        if not _only_extra_runs(by_date.get(day)):
            continue
        first = _promotable(result, day)[0]
        deleted = (days.get(day) or {}).get("from")  # a workout moved here, then deleted
        days[day] = extra[day][first]
        left = [v for i, v in enumerate(extra[day]) if i != first]
        extra = {**extra, day: left} if left else {d: v for d, v in extra.items() if d != day}
        if deleted in with_main and deleted not in days and deleted not in _origins(days, extra):
            days[deleted] = {"kind": "rest", "moved": True}  # it does not come back to its original day
    return {**result, "days": days, "extra": extra}


def _shown(plan: dict, data: dict, ctx: dict) -> list:
    """Workouts displayed with these changes (all weeks: a workout may come from another one)."""
    p = fast_copy(plan)
    apply(p, data, ctx, date.min)
    return [[(s["kind"], s.get("id"), s.get("total_km")) for s in d["sessions"]] for w in p["weeks"] for d in w["days"]]


def _fr(day: str) -> str:
    d = date.fromisoformat(day)
    return f"{DAY_NAMES[d.weekday()]} {d:%d/%m}"
