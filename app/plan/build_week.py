"""A week of a plan being built: what it asks for, its slots, the easy runs that complete it, its record in the payload
(app.plan.generator)."""

from dataclasses import dataclass, field
from datetime import date, timedelta

from app.goals.modes import phase_label
from app.plan import easy_runs as er, effort as ef, sessions as ss
from app.plan.race_calendar import HARD_SLOTS
from app.plan.road_goals import RoadGoal
from app.plan.trail_goals import is_trail_goal
from app.plan.trajectory import MIN_EASY_KM, easy_cap
from app.season.frames import WeekFrame
from app.workouts.intensities import estimation_pace_s
from app.workouts.render import RacePace

RACE_WEEK_EASY_MAX_KM = 10.0

PRE_RACE_EASY_MAX_KM = 6.0  # easy run of D-2

DAY_NAMES = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]

# Maintenance (app.plan.maintenance): the chosen workout types in turn (a single quality workout below
# Q2_MIN_WEEKLY_KM, two above).
MAINTENANCE_LABEL = "maintenance (stable volume, quality workouts in turn)"

# Intensity slider (perceived effort, app.plan.feedback): -2 (fatigue) to +2 (margin). Per level:
# volume factor, shift of the quality workout level (VDOT), 2nd quality replaced by
# an easy run. Upcoming weeks only; never an increase during the taper and race week.
# The long run only decreases with volume (negative levels), never increases (+10 % rule).
ADJUST_EFFECTS = {
    -2: (0.85, -1.0, True),
    -1: (0.92, -0.5, False),
    0: (1.0, 0.0, False),
    1: (1.05, 0.5, False),
    2: (1.08, 1.0, False),
}


def adjust_effect(level: int, frame: WeekFrame) -> tuple[float, float, bool]:
    """(volume factor, VDOT shift of the quality workouts, without 2nd quality) of a level."""
    factor, dv, drop = ADJUST_EFFECTS[max(-2, min(2, int(level or 0)))]
    if frame.taper_step is not None or frame.race_week:
        factor, dv = min(factor, 1.0), min(dv, 0.0)
    return factor, dv, drop


def race_day_of_week(race_date: date | None, monday: date) -> int:
    """Day of the race in the week of Monday `monday` (0-6), -1 outside this week."""
    if not race_date:
        return -1
    d = (race_date - monday).days
    return d if 0 <= d < 7 else -1


def _q3_day(slots: dict[int, str], specials: dict[int, str]) -> int | None:
    """Day of a template easy run to turn into a 3rd quality workout. Never the day before nor the
    day after the long run (day after: it is run on the same day every week), nor
    near a dated end-of-plan workout; preferably without another quality next to it (3 qualities
    and a long run in 5 runs sometimes impose two hard days in a row), the furthest
    from hard workouts. None if no day is possible."""
    long_days = {d for d, k in slots.items() if k in ("L", "T")}
    avoid = {(d + 1) % 7 for d in long_days} | {(d - 1) % 7 for d in long_days}
    hard = {d for d, k in slots.items() if k in HARD_SLOTS or d in specials}
    best = None
    for d in sorted(slots):
        if slots[d] != "E" or d in specials or d in avoid or {d - 1, d + 1} & set(specials):
            continue
        neighbours = len({d - 1, d + 1} & hard)
        gap = min((abs(d - h) for h in hard), default=7)
        key = (neighbours, -gap)
        if best is None or key < best[0]:
            best = (key, d)
    return best[1] if best else None


def _worth_running(easy_slots: list[int], slots: dict[int, str], remaining: float, min_easy: float) -> list[int]:
    """Easy runs too short for the remaining volume: one fewer easy run (rest, removed from `slots`), first the day
    before a hard workout or the long run, then the latest in the week."""
    left = list(easy_slots)
    while len(left) > 1 and remaining / len(left) < min_easy * 0.97:
        drop = max(left, key=lambda d: (slots.get(d + 1) in HARD_SLOTS, d))
        left.remove(drop)
        slots.pop(drop)
    return left


def _easy_roles(days: dict[int, list[dict]], easy_slots: list[int], specials: dict[int, str], f: WeekFrame, *, monday: date,
                prev_sunday: list[dict], q_vdot: float, goal: str, race: dict | None, race_date: date | None) -> dict:
    """One function per easy run according to its place in the week (app.plan.easy_runs)."""
    by_day = {d: list(days[d]) for d in range(7)}
    by_day[-1] = prev_sunday
    rd = race_day_of_week(race_date, monday)
    if rd >= 0:
        by_day[rd].append({"kind": "R", "name": race["name"]})
    light = f.recovery or f.taper_step is not None or f.race_week
    dated_strides = any(days[d] and days[d][0]["kind"] == "E" for d in specials)
    return er.assign_roles(easy_slots, by_day, light, not (light or dated_strides), q_vdot, goal)


def _easy_day_cap(cap: float, day: date, race_date: date | None, short: bool, min_easy: float) -> float:
    """Longest easy run of a day: `cap`, less two days before the race and on a `short` day."""
    if race_date and (race_date - day).days == 2:
        cap = min(cap, PRE_RACE_EASY_MAX_KM)
    return min(cap, min_easy * er.EVE_MAX_FACTOR) if short else cap


def _easy_view(easy: dict, role: dict, cap: float, km: float, vdot: float, view_of) -> dict:
    """View of an easy run with its function, kept for the adaptation to perceived effort."""
    view = view_of("E", easy, vdot)
    view.update(role=role["role"], role_cap_km=round(min(cap, km) if role["factor"] else cap, 1),
                role_context=role["context"], **({"after_quality": True} if role.get("after_quality") else {}))
    return view


def fill_easy_runs(days: dict[int, list[dict]], slots: dict[int, str], specials: dict[int, str], f: WeekFrame, *,
                    stub: bool, monday: date, target: float, planned_km: float, easy_share: float,
                    prev_sunday: list[dict], q_vdot: float, goal: str, vdot: float, bike_easy: bool,
                    race: dict | None, race_date: date | None, view_of, load_km,
                    floor_km: float = MIN_EASY_KM, easy_max_km: float | None = None,
                    keep_runs: bool = False, short_days: tuple = ()) -> tuple[float, float]:
    """Easy runs complete the volume left by the quality workouts, the long run and the test race: added to
    `days` (a dropped easy run is removed from `slots`). Returns the volume left unplaced and the
    shortest easy run worth running (km). `keep_runs`: slightly shorter easy runs rather than one fewer. `load_km`:
    km a session weighs in the week (its km-effort in a trail plan). `short_days`: easy runs kept short (eve of a dated
    long run, on the long-run day of the template)."""
    week_long = max((load_km(s) for items in days.values() for s in items if s["kind"] in ("L", "T")), default=None)
    per_run_cap = easy_cap(target, week_long, easy_share, easy_max_km)
    if f.race_week:
        per_run_cap = min(per_run_cap, RACE_WEEK_EASY_MAX_KM)
    easy_slots = [d for d in sorted(slots) if not days[d]]
    remaining = target - planned_km
    # shortest easy run worth running (easy-run pace: base endurance)
    easy_min_minutes = er.EASY_MIN_MINUTES.get(goal, er.EASY_MIN_MINUTES_DEFAULT)
    min_easy = max(floor_km, easy_min_minutes * 60 / estimation_pace_s(vdot, "easy_low"))
    if keep_runs and easy_slots and remaining / len(easy_slots) < min_easy * 0.97:
        min_easy = floor_km = easy_min_minutes * 60 / estimation_pace_s(vdot, "easy_low")
    if not bike_easy and not stub:
        easy_slots = _worth_running(easy_slots, slots, remaining, min_easy)
    if not easy_slots or remaining <= 0:
        return remaining, min_easy
    # the remaining volume spread according to the functions of the easy runs and not in equal shares
    roles = _easy_roles(days, easy_slots, specials, f, monday=monday, prev_sunday=prev_sunday, q_vdot=q_vdot, goal=goal,
                        race=race, race_date=race_date)
    caps = {d: _easy_day_cap(per_run_cap, monday + timedelta(days=d), race_date, d in short_days, min_easy) for d in easy_slots}
    kms = er.allocate(roles, remaining, min_easy, caps)
    for d in easy_slots:
        if kms[d] < floor_km * 0.8 or remaining < floor_km * 0.8:
            continue
        x = roles[d]
        easy = ss.role_easy_run(x["role"], min(kms[d], remaining), vdot, max_km=caps[d],
                                min_minutes=easy_min_minutes, after_quality=bool(x.get("after_quality")),
                                context=x["context"])
        days[d].append(ss.bike_view(easy, vdot) if bike_easy else _easy_view(easy, x, caps[d], kms[d], vdot, view_of))
        remaining -= easy["total_km"]
    return remaining, min_easy


def drop_quality_slots(slots: dict[int, str], specials: dict[int, str], *, drop_q1: bool, drop_q2: bool,
                        quality_days: list[int] | None) -> None:
    """Quality workouts removed from the week (reduced number of qualities, slider -2): they become easy runs."""
    if drop_q2:
        # day chosen for the kept quality (1st of `quality_days`): it stays there (main one)
        keep = quality_days[0] if quality_days else None
        keep = keep if keep is not None and slots.get(keep) in ("Q1", "Q2") and keep not in specials else None
        for d, k in slots.items():
            if d in specials:
                continue
            if keep is not None and k in ("Q1", "Q2"):
                slots[d] = "Q1" if d == keep else "E"
            elif k == "Q2":
                slots[d] = "E"
    if drop_q1:
        for d, k in slots.items():
            if k == "Q1" and d not in specials:
                slots[d] = "E"


def moved_long_km(specials: dict[int, str], race_date: date, monday: date, g: int, last: int,
                   long_plan: list, moved_long: frozenset[int]) -> float:
    """Dated long runs (D-14 / D-7) of a race at the start of the week: they fall in the calendar week
    following the one whose content they take. Their volume is counted where they are run: removed from
    the original week (its easy runs do not absorb it), added to the one receiving them (race week without
    a false alert)."""
    moved = 0.0
    for d, name in specials.items():
        gk = last - (race_date - (monday + timedelta(days=d))).days // 7
        if name == "long" and gk != g and 0 <= gk <= last and long_plan[gk] and long_plan[gk].variant != "test":
            moved += long_plan[gk].km
    if g in moved_long and long_plan[g] and long_plan[g].variant != "test":
        moved -= long_plan[g].km
    return moved


def choose_q3_day(slots: dict[int, str], specials: dict[int, str], choice: int | None) -> tuple[int | None, int | None]:
    """Day of the 3rd quality and the easy run (`donor`) it replaces, if any. Chosen day: an easy run
    there becomes the 3rd quality; a rest day receives it and the easy run best placed for a quality is
    removed (same number of runs); day taken by another workout: the furthest from hard workouts."""
    auto = _q3_day(slots, specials)
    if choice is None or choice in specials or slots.get(choice) not in (None, "E"):
        return auto, None
    if slots.get(choice) == "E":
        return choice, None
    donor = auto if auto is not None else next((d for d, k in slots.items() if k == "E" and d not in specials), None)
    return (choice if donor is not None else None), donor


def week_record(g: int, monday: date, f: WeekFrame, phase: str, days: dict[int, list[dict]], *, target: float,
                 race_day: int, maintenance: bool, road: RoadGoal | None, q_vdot: float, race_pace: RacePace | None,
                 q2_dropped: bool, runs_short: int, min_easy: float, runs: int | None) -> dict:
    """Week of the plan payload: dates, volumes, sessions and the warnings of the week."""
    week_sessions = [s for d in range(7) for s in days[d]]
    return {
        "index": g + 1,
        "monday": monday.isoformat(),
        "phase": phase,
        "phase_label": MAINTENANCE_LABEL if maintenance else phase_label(phase),
        "recovery_week": f.recovery,
        "race_week": f.race_week or (0 <= race_day < 7),
        "weeks_to_race": f.weeks_to_race,
        "target_km": round(target),
        **ss.week_totals(days.values()),
        # trail: the volume (target, planned, done) is in km-effort, next to the km and the estimated time
        **({**ef.week_fields(days.values()),
            "planned_hours": round(sum(s.get("total_s", 0) for s in week_sessions) / 3600, 1)}
           if is_trail_goal(f.goal) else {}),
        "mp_km": round(sum(s.get("mp_km", 0) for s in week_sessions), 1),
        "quality_b": round(sum(s.get("load_b_quality", 0) for s in week_sessions if s["kind"] == "Q"), 1),
        **({"rp_km": round(sum(s.get("rp_km", 0) for s in week_sessions), 1)} if road else {}),
        "long_km": max((s.get("total_km", 0) for s in week_sessions if s["kind"] in ("L", "T")), default=0),
        "test": f.test["name"] if f.test else None,
        **({"season_races": races} if (races := [f'{s["name"]} ({s.get("season_race_short") or s["season_race"]})' for s in week_sessions
                                               if s.get("season_race")]) else {}),
        **({"q2_dropped": True} if q2_dropped else {}),
        **({"runs_short": runs_short, "min_easy_km": round(min_easy, 1)} if runs_short else {}),
        "quality_vdot": q_vdot,
        **({"race_pace_s": race_pace.pace_s} if race_pace else {}),
        **({"runs": runs} if runs is not None else {}),
        "days": [
            {"date": (monday + timedelta(days=d)).isoformat(), "day": DAY_NAMES[d], "sessions": days[d]}
            for d in range(7)
        ],
    }


@dataclass
class WeekCarry:
    """State passed from one built week to the next."""

    prev_sunday: list[dict] = field(default_factory=list)  # workouts of the previous Sunday (Monday easy run)
    prev_load_target: float | None = None  # volume achieved by the previous load week built here
    taper_seconds: float | None = None
    peak_load_target: float = 0.0


@dataclass(kw_only=True)
class WeekWork:
    """A week being filled: what it asks for, then what is placed in it."""

    i: int  # weeks since the first one built
    g: int  # index in the whole preparation
    src: int  # week whose content it takes (`shift_weeks`), itself otherwise
    monday: date
    f: WeekFrame
    stub: bool  # race week placed after the week standing in for it (see training_weeks)
    upcoming: bool
    quality: tuple
    target: float
    q_vdot: float
    slots: dict[int, str]
    specials: dict[int, str]
    vol_factor: float = 1.0
    moved_km: float = 0.0  # dated long runs moved between this week and its neighbour
    budget: float | None = None  # km of the quality workouts
    free: float | None = None  # km left by the long run and minimal easy runs
    days: dict[int, list[dict]] = field(default_factory=lambda: {d: [] for d in range(7)})
    planned_km: float = 0.0  # km-effort in a trail plan
    q1: dict | None = None
    q1_km: float = 0.0
    q2: dict | None = None
    q2_km: float = 0.0
    q2_dropped: bool = False  # 2nd quality become an easy run

    @property
    def ordinary(self) -> bool:
        """Neither recovery, taper, race week nor test race week."""
        return not (self.f.recovery or self.f.taper_step is not None or self.f.race_week or self.f.test)

    @property
    def is_load(self) -> bool:
        return self.ordinary and not self.stub

    @property
    def sessions(self) -> list[dict]:
        return [s for d in range(7) for s in self.days[d]]

    def date_of(self, d: int) -> date:
        return self.monday + timedelta(days=d)
