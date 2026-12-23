"""Fitness maintenance: weekly volume, make-up of the week and rotation of the quality workouts of a plan without a race.

Volume: the weekly km chosen by the runner, else the recent volume, raised to what the runs asked for need (short runs
counted in minutes, so a slow runner is not given 5 km as a minimum). The weeks climb to it by 10 % at most, then hold.

Week: one quality workout, easy runs, and a long run only if the volume leaves room for it; otherwise it becomes an
easy run and the number of runs is kept.

Quality workouts: the types chosen in the Tuning tab in turn, steady ones (threshold, 10 km pace) alternating with fast ones
(MAS, hills, fartlek, speed), as in a specific block. In each block of 3 load weeks the amount of work rises, then the
recovery week carries a light workout without using up a turn.
"""

from app.plan import sessions as ss
from app.season.frames import WeekFrame
from app.workouts.intensities import estimation_pace_s

STEADY, FAST = "threshold", "interval"  # groups, named as in app.plan.maintenance_focus
# type -> (label, group, library category, domains drawn; None: the whole category, workouts it holds)
TYPES = {
    "threshold": ("Threshold", STEADY, "Threshold", None,
                 "Threshold and sub-threshold reps"),
    "race_pace": ("10 km pace", STEADY, "Race pace", None,
                 "Reps at the current 10 km pace"),
    "mas_short": ("Short MAS", FAST, "VO2max / MAS", ("mas_short",),
                 "30/30, 45/15, 200 to 400 m reps"),
    "mas_long": ("Long MAS", FAST, "VO2max / MAS", ("mas_long", None),
                "600 to 1000 m reps, 2 to 4 min reps, pyramids"),
    "hills": ("Hills", FAST, "Hills", None,
             "Hill repeats and sprints"),
    "fartlek": ("Fartlek", FAST, "Mixed", None,
               "Free changes of pace, several paces in one run"),
    "speed": ("Speed", FAST, "Speed", None,
             "150 to 400 m, faster than MAS"),
}
DEFAULT_TYPES = ("threshold", "mas_short", "mas_long")

EASY_MIN, QUALITY_MIN, LONG_MIN = 30, 45, 45  # shortest useful run of each kind (min at easy pace)
LONG_OVER_EASY = 1.25  # a long run is longer than the easy runs by this factor at least
RAMP, RAMP_KM = 1.10, 1.5  # weekly climb to the chosen volume (the larger of the two)
FIRST_RAISE, FIRST_RAISE_KM = 1.35, 4.0  # first week raised to carry the runs asked for, at most by this
RESTART_SHARE = 0.6  # hardly any running lately: first week, share of the km the runs need
TWO_RUNS_QUALITY = (0.45, 0.55)  # 2 runs a week: usual and largest share of the quality workout
LOW_KM = 30.0  # below, shorter workouts
DOSE = (0.85, 1.0, 1.15)  # amount of quality work over the 3 load weeks of a block


def clean_types(types) -> list[str]:
    """Chosen types in the order of TYPES (list or "a,b"); the default ones if none is valid."""
    asked = types.split(",") if isinstance(types, str) else types or []
    return [t for t in TYPES if t in asked] or list(DEFAULT_TYPES)


def rotation(types: list[str], first: str | None = None) -> list[str]:
    """Order of the types: steady and fast ones alternating; `first`: group the cycle starts with."""
    groups = {g: [t for t in types if TYPES[t][1] == g] for g in (STEADY, FAST)}
    a, b = (FAST, STEADY) if first == FAST else (STEADY, FAST)
    if not groups[a] or not groups[b]:
        return groups[a] or groups[b]
    n = max(len(groups[a]), len(groups[b]))
    return [t for i in range(n) for t in (groups[a][i % len(groups[a])], groups[b][i % len(groups[b])])]


def schedule(frames: list[WeekFrame], order: list[str], per_week: list[int]) -> list[tuple[list[str], list[str]]]:
    """Types of the 1st and 2nd quality workout of each week. A recovery week uses up no turn: it takes a type other
    than those of the weeks around it when there is one."""
    out, at, size = [], 0, len(order)
    for f, n in zip(frames, per_week, strict=True):
        after = order[at % size]
        if f.recovery:
            before = order[(at - 1) % size] if at else None
            light = next((t for t in [*order[at % size:], *order] if t not in (before, after)), after)
            out.append(([light], [after]))
            continue
        out.append(([after], [order[(at + 1) % size]]))
        at += n
    return out


def pool(types: list[str], goal: str, level: str, volume: float) -> list[dict]:
    """Library workouts of the types; below LOW_KM a week, not the sizes reserved to the advanced level."""
    level = "intermediate" if volume < LOW_KM and level == "advanced" else level
    found = []
    for t in types:
        _, _, category, domains, _ = TYPES[t]
        found += [w for w in ss.pool([category], goal, level)
                  if (domains is None or w.get("domain") in domains) and w not in found]
    return found


def dose(frames: list[WeekFrame], g: int) -> float:
    """Factor of the amount of quality work of week `g`: rises over the load weeks since the last recovery week."""
    rank = 0
    for f in reversed(frames[:g]):
        if f.recovery:
            break
        rank += 1
    return DOSE[min(rank, len(DOSE) - 1)]


# --- Volume -----------------------------------------------------------------------------------

def km_of(minutes: float, vdot: float) -> float:
    return minutes * 60 / estimation_pace_s(vdot, "easy")


def needed_km(runs: int, vdot: float) -> float:
    """Weekly km under which `runs` runs (one of them a quality workout) are too short to be useful."""
    return round(km_of(QUALITY_MIN + EASY_MIN * (runs - 1), vdot), 1)


def volume_plan(recent_km: float, chosen_km: float | None, runs: int, vdot: float) -> tuple[float, float]:
    """(first week, volume held) of a new cycle."""
    needed = needed_km(runs, vdot)
    target = chosen_km or max(recent_km, needed)
    reach = max(recent_km * FIRST_RAISE, recent_km + FIRST_RAISE_KM, needed * RESTART_SHARE)
    return round(min(target, max(recent_km, min(needed, reach))), 1), round(target, 1)


def volumes(frames: list[WeekFrame], start_km: float, target_km: float, from_week: int, floor_km: float,
            recovery_factor: float) -> list[float]:
    """Volume of each week: `start_km` in week `from_week` (and before), then up to `target_km`. A recovery week is
    lighter, but keeps the km its runs need."""
    out, level, prev_load = [], min(start_km, target_km), False
    for g, f in enumerate(frames):
        if g > from_week and prev_load:
            level = min(target_km, max(level * RAMP, level + RAMP_KM))
        out.append(round(max(level * recovery_factor, min(level, floor_km)) if f.recovery else level, 1))
        prev_load = not f.recovery and g >= from_week
    return out


def long_fits(volume: float, runs: int, vdot: float) -> bool:
    """The week's volume leaves room for a long run clearly longer than its easy runs."""
    if runs < 3:
        return False
    quality, easy = km_of(QUALITY_MIN, vdot), km_of(EASY_MIN, vdot)
    return volume - quality - (runs - 2) * easy >= max(km_of(LONG_MIN, vdot), LONG_OVER_EASY * easy, 6.0)
