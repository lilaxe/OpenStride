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
from datetime import date, timedelta

from app.fitness.copying import fast_copy
from app.fitness.vdot import race_time_s
from app.plan import long_runs as lr
from app.plan import season_races as sr
from app.plan.alternatives import after_swap
from app.plan import sessions as ss
from app.plan import terrain as pt
from app.plan.trail_goals import is_trail_goal
from app.plan.bike import endurance_ride
from app.plan.generator import MIN_EASY_KM
from app.plan.periodization import PHASE_QUALITY, quality_table
from app.plan import tuning
from app.plan.placement import PHASE_STRENGTH, TRAIL_PHASE_STRENGTH, strength_view, trail_strength_view
from app.plan.road_goals import road_goal
from app.workouts.intensities import pace_overrides
from app.workouts.library import LEVELS
from app.workouts.render import RacePace

LONG_VARIANTS = frozenset(v for goal in ("5k", "10k", "half", "marathon") for v in lr.alternative_variants(goal, LEVELS[-1]))

KINDS = ("E", "Q", "L", "T", "V", "S", "rest")
HARD_KINDS = ("Q", "L", "T")
EXTRA_KINDS = ("E", "Q", "L", "V", "S")
MAX_EXTRA = 3  # extra workouts per day
REMOVABLE_KINDS = ("S",)  # plan workouts that can be deleted from a day
KIND_LABELS = {"E": "easy run", "Q": "quality", "L": "long run", "T": "test race", "V": "bike",
               "S": "strength", "rest": "rest"}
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
    """Past day of the current week whose workout was postponed to an upcoming day: only
    change allowed on a past day (the day is freed, the workout is no longer "missed")."""
    return bool(value) and value.get("kind") == "rest" and bool(value.get("moved"))


def has_settings(value: dict) -> bool:
    """Explicit settings (built workout) rather than the workout planned by the plan."""
    return any(value.get(k) for k in ("workout_id", "km", "long_variant", "minutes"))


def context(payload: dict) -> dict:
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


def edit_problem(day: str, value: dict | None, plan_dates: set[str], race_date: str | None,
                 today: date, moved_in: set[str] | frozenset = frozenset(), races: list[dict] | tuple = ()) -> str | None:
    """Reason to refuse an entered change (None value = back to the plan), or None.
    `moved_in`: original dates of workouts already moved to the current week or later
    (they remain movable, even if their origin is a past week)."""
    try:
        past = date.fromisoformat(day) < today
    except ValueError:
        return "invalid date"
    if past:
        # allowed on a past day: back to the plan (undo), a workout freed by a move, a postponed
        # workout of the current week, and the reorganisation of a week (move within the same week)
        reorganised = bool(value) and bool(value.get("from")) and _safe_same_week(day, value["from"])
        if value is not None and not is_moved_away(value) and not reorganised:
            return "past day: not editable"
    if value is None:
        named = next((r for r in races if r["date"] == day), None)
        return f"race day ({named['name']})" if named else None
    kind = value.get("kind")
    if kind not in KINDS:
        return "unknown workout type"
    if value.get("workout_id") and (kind != "Q" or not ss.known_id(value["workout_id"])):
        return "unknown library workout"
    if value.get("long_variant") and (kind != "L" or value["long_variant"] not in LONG_VARIANTS):
        return "unknown long run format"
    if value.get("km") is not None and (kind not in ("E", "L") or not KM_RANGE[0] <= value["km"] <= KM_RANGE[1]):
        return f"distance between {KM_RANGE[0]:g} and {KM_RANGE[1]:g} km (easy run or long run)"
    if value.get("minutes") is not None and (kind != "V" or not MINUTES_RANGE[0] <= value["minutes"] <= MINUTES_RANGE[1]):
        return f"bike duration between {MINUTES_RANGE[0]} and {MINUTES_RANGE[1]} min"
    if value.get("from"):
        try:
            origin = date.fromisoformat(value["from"])
        except ValueError:
            return "invalid origin date"
        if (origin < today - timedelta(days=today.weekday()) and value["from"] not in moved_in
                and not _same_week(day, value["from"])):
            return "workout of a past week: cannot be moved to another week"
    return structural_problem(day, value, plan_dates, race_date, races)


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
        return "extra workout: easy run, quality, long run, bike or strength"
    for v in values or [None]:
        problem = edit_problem(day, v, plan_dates, race_date, today, moved_in, races)
        if problem:
            return problem
    return None


def removed_problem(day: str, kinds: list[str], plan_dates: set[str], race_date: str | None,
                    today: date, races: list[dict] | tuple = ()) -> str | None:
    """Reason to refuse the removed workouts of a day (empty list = restored), or None."""
    if any(k not in REMOVABLE_KINDS for k in kinds):
        return "only strength can be deleted"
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
    for k in ("from", "workout_id", "km", "long_variant", "minutes", "moved", "double"):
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


def week_race_pace(week: dict, ctx: dict) -> RacePace | None:
    """Race pace of the week (see generator.race_pace_for), otherwise the target pace."""
    pace = week.get("race_pace_s") or ctx.get("target_pace")
    return RacePace(ctx["race_key"], pace) if pace and ctx.get("race_key") else None


def build_session(kind: str, value: dict, week: dict, mains: list[dict], ctx: dict, day: str | None = None,
                  planned: dict | None = None) -> dict:
    """Workout built for a change (explicit settings or template workout of the week); `day`: its date (a
    quality workout drawn for it is one the day's means allow, app.plan.terrain); `planned`: the plan's own workout
    of that day (a quality workout chosen instead keeps its work target)."""
    vdot = ctx["vdot"]
    q_vdot = week.get("quality_vdot") or vdot
    race_pace = week_race_pace(week, ctx)
    phase = week.get("phase")
    road = ctx.get("road")
    intensity = ctx.get("race_intensity")
    if kind == "E":
        km = value.get("km") or _easy_km(week, mains)
        # easy run added by hand: assimilation (base endurance), like the plan's easy runs
        view = ss.session_view("E", ss.role_easy_run("assimilation", km, vdot, min_minutes=20), vdot,
                               race_intensity=intensity)
        view.update(role="assimilation", role_cap_km=round(km, 1))
        return view
    if kind == "L":
        km = value.get("km") or _long_km(week, mains)
        run, w = lr.LongRun(km), None
        if value.get("long_variant"):
            run = lr.variant_run(ctx["goal"], km, value["long_variant"], ctx["level"])
            w = lr.render_variant(ctx["goal"], run, vdot, q_vdot, race_pace)
            if w is None:  # format not possible at this distance: steady long run
                run = lr.LongRun(km)
        w = w or lr.render_long_run(ctx["goal"], run, vdot, q_vdot, race_pace)
        view = ss.session_view("L", w, q_vdot, race_intensity=intensity)
        view["long_spec"] = lr.asdict(run)  # adaptation to perceived effort (app.plan.easy_runs)
        view["selection"] = {"metric": "Distance", "value": km, "target": None,
                             "rules": ["format chosen by you" if value.get("long_variant") else "distance of the week's long run"]}
        if race_pace:
            view["race_pace"] = [race_pace.intensity, race_pace.pace_s]
        return view
    if kind == "Q":
        if value.get("workout_id"):
            w = ss.by_id(value["workout_id"], q_vdot, race_pace)
            rule = "double threshold day (Norwegian method), placed by you" if value.get("double") else "workout chosen by you"
            # target of the week's quality slot (size x share of work of the chosen workout's category),
            # taken from the plan's own quality workout of the week: shown next to the chosen workout
            sized = next((m["selection"] for m in mains if m.get("kind") == "Q"
                          and (m.get("selection") or {}).get("size_km")), None)
            own = (planned or {}).get("selection") or {}
            if planned and planned.get("kind") == "Q" and own.get("size_km") and own.get("share") and own.get("target") and not value.get("double"):
                size, share, category, target = own["size_km"], own["share"], own.get("category"), own["target"]
            elif sized:
                size, share, category = sized["size_km"], ss.work_share(w), w.get("category")
                target = size * share
            else:
                size = share = category = target = None
            w["selection"] = ss.selection(w, "work_km", target, [rule])
            if size:
                w["selection"].update(size_km=size, share=share, category=category)
        else:
            if ctx["goal"] in tuning.GOALS and phase in tuning.PHASES:
                table = quality_table(ctx["goal"], phase)  # categories of the Tuning tab
            elif road:
                table = road.quality.get(phase) or road.quality["base"]
            else:
                table = PHASE_QUALITY.get(phase) or PHASE_QUALITY["base"]
            cands = ss.pool(table[0], ctx["goal"], ctx["level"], phase)
            means = pt.day_means(ctx.get("terrain"), day, road=not is_trail_goal(ctx["goal"])) if day else None
            terrain = ctx.get("terrain")
            cands = (pt.keep_allowed(cands, means, terrain)
                     or pt.keep_allowed(ss.pool(["Threshold"], ctx["goal"], ctx["level"], phase), means, terrain))
            w = ss.Rotation().pick(cands, q_vdot, (week.get("target_km") or 40) * tuning.get("quality_share"),
                                   race_pace=race_pace)
        view = ss.session_view("Q", w, q_vdot, race_intensity=intensity)
        if is_trail_goal(ctx["goal"]):  # means, D+ and D- of the vertical work (app.plan.terrain)
            pt.add_vertical(view, pt.day_means(ctx.get("terrain"), day) if day else None, ctx.get("terrain"))
        return view
    if kind == "T":
        test = road.tests[0] if road and road.tests else DEFAULT_TEST
        return ss.test_session(test, ctx["race_km"] or test["distance_km"], ctx["target_s"], q_vdot, ctx["goal"])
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
    sessions = [(d, base_main[d]["kind"]) for d in dates if base_main.get(d)]
    has_long = any(k == "L" for _, k in sessions)
    if not has_long:  # test race week: the test race takes the place of the long run
        wanted = {d: ("T" if k == "L" else k) for d, k in wanted.items()}
    layout: dict[str, tuple] = {}
    used: set[str] = set()
    for kind in ("T", "L", "Q", "V", "E"):
        slots = [d for d in dates if wanted.get(d) == kind]
        srcs = [d for d, k in sessions if k == kind and d not in used]
        for d in [d for d in slots if d in srcs]:  # already on the right day
            layout[d] = ("base", d)
            used.add(d)
        for d in slots:
            free = [s for s in srcs if s not in used]
            if d not in layout and free:
                layout[d] = ("base", free[0])
                used.add(free[0])
    hard = {d for d, ref in layout.items() if base_main[ref[1]]["kind"] in HARD_KINDS}

    def score(d: str) -> tuple:
        i = dates.index(d)
        near_hard = (i > 0 and dates[i - 1] in hard) or (i < 6 and dates[i + 1] in hard)
        return (wanted.get(d, "rest") == "rest", near_hard, i)

    for src, _ in sessions:  # workouts without a place in the layout: first free day
        if src in used:
            continue
        free = sorted((d for d in dates if d not in layout), key=score)
        target = src if src not in layout else free[0]
        layout[target] = ("base", src)
        used.add(src)
    return {d: layout.get(d, ("none",)) for d in dates}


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
        self.strength_taken: set[str] = set()  # days whose strength is moved elsewhere (extra workout `from`)
        self.notes: list[str] = []

    def lay_out_pattern(self) -> None:
        """1. Default layout: that of the plan, or the template layout."""
        for w in self.weeks:
            if _pattern_applies(w, self.data["pattern"], self.ctx.get("race_date")):
                layout = _pattern_layout(w, self.data["pattern"], self.base_main)
                self.patterned |= {d for d, ref in layout.items()
                                   if ref != ("base", d) and not (ref == ("none",) and not self.base_main[d])}
                self.final.update(layout)

    def _problem(self, day: str, value: dict) -> str | None:
        return structural_problem(day, value, set(self.day_week), self.ctx.get("race_date"), self.ctx.get("races", ()))

    def resolve_days(self) -> None:
        """2. Per-day changes: first the days keeping their own workout, then the moves (original workout known),
        then the types alone."""
        for day, value in sorted(self.data["days"].items()):
            if problem := self._problem(day, value):
                self.notes.append(f"Change of {_fr(day)} dropped: {problem}.")
            else:
                self.explicit[day] = value

        def priority(day: str) -> tuple:
            src = self.explicit[day].get("from")
            return (0 if src == day else 1 if src else 2, day)

        default = dict(self.final)
        self.replaced = {day: default[day][1] if default[day][0] == "base" and self.base_main.get(default[day][1]) else None
                         for day in self.explicit}
        for day in sorted(self.explicit, key=priority):
            self.final[day] = self._resolve(day, self.explicit[day], default[day])

    def _resolve(self, day: str, value: dict, default: tuple) -> tuple:
        """What a changed day holds."""
        kind = value["kind"]
        if kind == "rest":
            return ("rest",)
        if kind == "S":
            return ("strength",)
        if not has_settings(value):
            src = value.get("from")
            here = default[1] if default[0] == "base" else None
            weeks = ([self.day_week[src]] if src in self.day_week else []) + [self.day_week[day]]
            candidates = [src, here] + [d["date"] for w in weeks for d in w["days"]]
            found = next((c for c in candidates if c and self._free(c, kind)), None)
            if found:
                if found in (src, here):  # moved workout or workout of the day: it is taken
                    self.claimed.add(found)
                return ("base", found)  # otherwise a copy: it also stays on its day
        elif value.get("from"):  # moved with its settings: it leaves its original day
            self.claimed.add(value["from"])
        return ("new", self._build(day, value))

    def _free(self, day: str, kind: str) -> bool:
        """The plan has a workout of this type on `day`, not moved elsewhere."""
        main = self.base_main.get(day)
        return bool(main) and day not in self.claimed and main["kind"] == kind

    def _build(self, day: str, value: dict) -> dict:
        src = self._source(day, value)  # moved workout: week and target of its original day
        w = self.day_week[src]
        return build_session(value["kind"], value, w, self.week_mains[w["monday"]], self.ctx, day, self.base_main.get(src))

    def _source(self, day: str, value: dict) -> str:
        """Day whose planned workout a change stands for: the original day of a moved workout, otherwise its own."""
        src = value.get("from")
        return src if src in self.day_week else day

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
                self.added.setdefault(day, []).append({**self._extra(day, value), "extra": i})

    def _extra(self, day: str, value: dict) -> dict:
        """Extra workout of a day: moved workout, built, or copy of the same type from the week."""
        kind, src = value["kind"], value.get("from")
        w = self.day_week[day]
        if kind == "S":
            if src and src in self.base_strength:  # strength moved
                self.strength_taken.add(src)
                return fast_copy(self.base_strength[src])
            return _strength_for(w)
        if has_settings(value):
            if src:
                self.claimed.add(src)
            return self._build(day, value)
        if src and self._free(src, kind):
            self.claimed.add(src)
            return fast_copy(self.base_main[src])
        same = next((m for m in self.week_mains[w["monday"]] if m["kind"] == kind), None)
        return fast_copy(same) if same else self._build(day, value)

    def release_taken_days(self) -> None:
        """A workout taken by another day leaves its day."""
        for day, ref in self.final.items():
            if day not in self.explicit and ref[0] == "base" and ref[1] in self.claimed:
                self.final[day] = ("none",)

    def rebuild(self, week: dict) -> None:
        """3. Sessions of the modified days, then the totals of a week that changed."""
        changed = [self._rebuild_day(week, d) for d in week["days"]]
        changed += [self._add_and_remove(d) for d in week["days"]]
        if any(changed):
            _retotal(week)

    def _rebuild_day(self, week: dict, d: dict) -> bool:
        day, ref, own = d["date"], self.final[d["date"]], self.base_main[d["date"]]
        if day not in self.explicit and (ref == ("base", day) or (ref == ("none",) and not own)):
            d["edit"] = {"kind": own["kind"] if own else "rest", "origin": day if own else None,
                         "override": None, "pattern": False}
            return False
        change = self.explicit.get(day)
        extras = [s for s in d["sessions"] if s is not own]
        main = None
        if ref[0] == "rest":
            extras = [s for s in extras if s["kind"] == "R"]
        elif ref[0] == "strength" and not any(s["kind"] == "S" for s in extras):
            extras.append(_strength_for(week))
        elif ref[0] == "new":
            main = ref[1]
            if change and (change.get("workout_id") or change.get("long_variant")):
                after_swap(self.base_main.get(self._source(day, change)), main)  # swapped for an alternative: the planned workout among them
        elif ref[0] == "base" and self.base_main.get(ref[1]):
            main = fast_copy(self.base_main[ref[1]])
        if main and main["kind"] == "V":
            extras = [s for s in extras if s["kind"] != "V"]
        d["sessions"] = ([main] if main else []) + extras
        d["edit"] = {"kind": "S" if ref[0] == "strength" else main["kind"] if main else "rest",
                     "origin": (ref[1] if ref[0] == "base" else change.get("from") or self.replaced.get(day)
                                if ref[0] == "new" and change else None) if main else None,
                     "override": change, "pattern": day in self.patterned and day not in self.explicit}
        return True

    def _add_and_remove(self, d: dict) -> bool:
        """Plan workouts deleted from the day or moved away, then its extra workouts (before a race)."""
        day, before = d["date"], len(d["sessions"])
        gone = set(self.data["removed"].get(day, []))
        if day in self.strength_taken:
            gone.add("S")
        kept = [s for s in d["sessions"] if s["kind"] not in gone or s.get("extra") is not None]
        added = self.added.get(day, [])
        if added:
            kept = [s for s in kept if s["kind"] != "R"] + added + [s for s in kept if s["kind"] == "R"]
        d["sessions"] = kept
        return bool(added) or len(kept) < before


def _retotal(week: dict) -> None:
    sessions = [s for d in week["days"] for s in d["sessions"]]
    week.update(ss.week_totals(d["sessions"] for d in week["days"]))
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


def _warn(weeks: list[dict], today: date, max_week_km: float | None = None, runs: int | None = None) -> None:
    """Light (non-blocking) alerts on upcoming days: consecutive hard workouts,
    too much quality, week volume far from the target volume after a change. Generated weeks
    (not edited): planned volume above the target, or above the user's weekly cap (minimum volume of
    the week's runs: long run + quality workouts)."""
    days = [(w, d) for w in weeks for d in w["days"]]
    for w in weeks:
        w["warnings"] = []
    for (_, prev), (w, d) in itertools.pairwise(days):
        if d["date"] < today.isoformat():
            continue
        a, b = main_kind(prev), main_kind(d)
        if a == b == "L" and _planned_pair(main_session(prev), main_session(d)):
            continue  # trail back-to-back weekend (or shock weekend): two long days in a row by design
        if a in HARD_KINDS and b in HARD_KINDS:
            if a == "L" and b == "Q":
                msg = "long run the day before a quality workout"
            elif a == "Q" and b == "L":
                msg = "quality workout the day before the long run"
            else:
                msg = "2 consecutive hard workouts"
            w["warnings"].append(f"{msg} ({prev['day']}-{d['day']})")
    for w in weeks:
        if all(d["date"] < today.isoformat() for d in w["days"]):
            continue
        n_q = sum(1 for d in w["days"] if main_kind(d) == "Q")
        if n_q > 2:
            w["warnings"].append(f"{n_q} quality workouts in the week")
        target = w.get("target_km") or 0
        # climbing sessions without distance (stairs): their D+ counts in km-effort against the volume
        km = w["planned_km"] + sum(s["gain_m"] / 100 for d in w["days"] for s in d["sessions"] if s.get("climb"))
        if w.get("q2_dropped") and not w.get("edited"):
            w["warnings"].append(f"2nd quality workout replaced by an easy run: {target} km targeted is too low "
                                 f"for {runs or 'the'} runs per week with 2 quality workouts and a long run")
        if w.get("runs_short") and not w.get("edited"):
            n = w["runs_short"]
            w["warnings"].append(f"{n} easy run{'s' if n > 1 else ''} left out: {target} km targeted is too low for "
                                 f"{runs or 'the'} runs per week (easy run of {w.get('min_easy_km', 0):g} km at least); "
                                 f"fewer runs per week, or a higher volume cap, advised")
        if w.get("edited") and target and abs(km - target) > WEEK_KM_TOLERANCE * target:
            w["warnings"].append(f"{w['planned_km']} km planned for {target} km targeted")
        elif (not w.get("edited") and target and w["planned_km"] > target * (1 + UNEDITED_KM_TOLERANCE) + 1
              and w.get("phase") != "taper" and not w.get("race_week") and not w.get("test")):
            over_cap = f" (cap {max_week_km:g} km)" if max_week_km and w["planned_km"] > max_week_km else ""
            w["warnings"].append(f"{w['planned_km']} km planned for {target} km targeted{over_cap}: "
                                 f"minimum volume of {runs or 'the'} runs per week")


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


def merged(data: dict | None, changes: dict[str, dict | None], plan: dict, ctx: dict,
           extra: dict[str, list[dict]] | None = None, removed: dict[str, list[str]] | None = None) -> dict:
    """Changes after entry (`changes`: date -> value, None = back to the plan; `extra`:
    date -> extra workouts, empty list = removed; `removed`: date -> types of plan workouts
    deleted, empty list = restored); a change that gives back what the plan already displays
    without it is removed."""
    data = normalized(data)
    days = dict(data["days"])
    extras = dict(data["extra"])
    for day, values in (extra or {}).items():
        values = [clean_value(v) for v in values if v.get("from") != day]  # back to its day: nothing to add
        if values:
            extras[day] = values
        else:
            extras.pop(day, None)
    gone = dict(data["removed"])
    for day, kinds in (removed or {}).items():
        if kinds:
            gone[day] = sorted(set(kinds))
        else:
            gone.pop(day, None)
    for day, value in changes.items():
        if value is None:
            days.pop(day, None)
            continue
        value, before = clean_value(value), days.get(day) or {}
        if has_settings(value):
            if not value.get("from") and before.get("from") and before["kind"] == value["kind"]:
                value["from"] = before["from"]  # settings of a workout moved here: it stays a moved workout
            if value.get("from") == day:
                del value["from"]
        days[day] = value
    result = {"days": days, "pattern": data["pattern"], "extra": extras, "removed": gone}
    for day in list(changes):
        if day not in days or has_settings(days[day]):
            continue
        without = {**result, "days": {k: v for k, v in days.items() if k != day}}
        if _shown(plan, without, ctx, day) == _shown(plan, result, ctx, day):
            days.pop(day)
            result = {**result, "days": days}
    return _lone_extras_promoted(result, plan, ctx, data)


def _lone_extras_promoted(result: dict, plan: dict, ctx: dict, before: dict) -> dict:
    """The extra run of a day left without a main workout becomes its main workout."""
    def candidates(day: str) -> list[int]:
        change = result["days"].get(day) or {}
        if change.get("kind") == "S" or is_moved_away(change):
            return []
        return [i for i, v in enumerate(result["extra"][day]) if v["kind"] != "S" and not v.get("double")]

    touched = [d for d in result["extra"] if candidates(d)]
    if not touched or result == before:
        return result
    shown = fast_copy(plan)
    apply(shown, result, ctx, date.min)
    by_date = {d["date"]: d for w in shown["weeks"] for d in w["days"]}
    days, extra = dict(result["days"]), dict(result["extra"])
    for day in touched:
        sessions = by_date[day]["sessions"] if day in by_date else []
        runs = [s for s in sessions if s["kind"] != "S"]
        first = candidates(day)[0]
        if not runs or any(s.get("extra") is None for s in runs):
            continue
        days[day] = extra[day][first]
        left = [v for i, v in enumerate(extra[day]) if i != first]
        extra = {**extra, day: left} if left else {d: v for d, v in extra.items() if d != day}
    return {**result, "days": days, "extra": extra}


def _shown(plan: dict, data: dict, ctx: dict, day: str) -> list | None:
    """Workouts displayed on a given day and in its whole week, with these changes."""
    p = fast_copy(plan)
    apply(p, data, ctx, date.min)
    week = next((w for w in p["weeks"] if any(d["date"] == day for d in w["days"])), None)
    if not week:
        return None
    return [[(s["kind"], s.get("id"), s.get("total_km")) for s in d["sessions"]] for d in week["days"]]


def _fr(day: str) -> str:
    d = date.fromisoformat(day)
    return f"{DAY_NAMES[d.weekday()]} {d:%d %b}"
