"""Skeleton of a preparation: phases, recovery weeks, taper, test races.

Everything is computed on the whole preparation, in "global" week indices (0 = first
week of the plan, the last = race week): a saved plan recomputed along the
way (week_offset) finds exactly the same skeleton.

Rules (see the research notes: marathon sub-3 bibliography):
- 3-week taper for the marathon (Pfitzinger; Smyth & Lawlor 2021: median gain of 2.6 %
  for a strict 3-week taper), 2 weeks for shorter distances
  (Bosquet 2007: 2 weeks, volume reduction of 41-60 %);
- specific block proportional to the duration: 55 % of the weeks outside the taper, bounded according to
  the goal (marathon: 8 to 10 weeks, McMillan; plateau of 8-9 weeks in Pfitzinger);
  base then build share the rest (base takes the odd week);
- recovery week after 3 or 4 load weeks: the week before the specific block (started fresh),
  the others backwards from it, then every 4 weeks in the specific block; never
  in its first 2 weeks nor the last one before the taper;
- marathon: optional test races (10 km around week 8, half 8-9 weeks before the
  race), placed on a recovery week.

5 km / 10 km / half: durations, share of the specific block, build cap, taper
volumes and test races come from their table (app.plan.road_goals); the recovery week
rules are the same.
"""

import math
from dataclasses import dataclass
from datetime import date

from app.plan import tuning
from app.plan.road_goals import road_goal

BASE, DEVELOPMENT, SPECIFIC, TAPER = "base", "build", "specific", "taper"
MAINTENANCE = "maintenance"

TAPER_WEEKS = {"marathon": 3}
DEFAULT_TAPER_WEEKS = 2
# Volume of the taper weeks as a fraction of peak volume, the last being race
# week (race not counted). Marathon: -18 %, -39 %, -65 % (proposal of the report, within the
# range of Bosquet and Positive Nation).
TAPER_FACTORS = {3: (0.82, 0.61, 0.35), 2: (0.8, 0.5), 1: (0.5,)}

# Specific block: (min, max) weeks when the prep is long enough
SPECIFIC_WEEKS = {"5k": (3, 4), "10k": (3, 5), "half": (4, 6), "marathon": (8, 10)}
SPECIFIC_SHARE = 0.55  # share of the weeks outside the taper
SPECIFIC_MAX_SHARE = 0.6  # short prep: at least 40 % remains for base + build

# Quality workouts per phase: library categories, filtered by the `phases` field
# of the workouts (e.g. no race pace nor continuous threshold in base). No VO2max during
# the taper (specific intensity kept).
# Marathon, base: short MAS reps (long reps afterwards, see library.SHORT_MAS), the 2nd workout as hill sprints / strides (easy run
# with accelerations, outside the budget of the 1st). French scheme "short then long MAS at the start of the prep"
# (Arphysio 3h00: 8-10 × 400 m then 5-8 × 1000 m; L'Équipe 3h00 plan: hills + MAS), Hansons
# (speed 400 → 1600 m in the 1st half), Daniels (R in phase II, I in phase III).
PHASE_QUALITY = {
    "base": (["VO2max / MAS"], ["Hills", "Speed"]),
    "build": (["Threshold"], ["VO2max / MAS"]),
    # Q2 of the specific block: threshold, VO2max / MAS 1 in SPECIFIC_SPEED_EVERY (speed kept until the taper)
    "specific": (["Race pace"], ["VO2max / MAS", "Threshold"]),
    "taper": (["Race pace"], ["Threshold"]),
}

RECOVERY_MIN_LOAD, RECOVERY_MAX_LOAD = 3, 4  # load weeks between two recovery weeks
MAINTENANCE_RECOVERY_EVERY = 4

# Test races (marathon): distance, placement window and ideal week.
# "from_start": in weeks since the start of the plan; "to_race": in weeks before the race.
TEST_RACES = {
    "marathon": (
        {"key": "10k", "distance_km": 10.0, "name": "10 km test race",
         "anchor": "from_start", "window": (5, 9), "ideal": 7, "min_weeks_to_race": 11},
        {"key": "half", "distance_km": 21.0975, "name": "Half marathon test race",
         "anchor": "to_race", "window": (7, 10), "ideal": 9},
    ),
}


@dataclass(frozen=True)
class WeekFrame:
    """One week of the skeleton."""

    index: int  # global index (0 = first week of the plan)
    phase: str
    weeks_to_race: int | None  # 0 = race week; None in maintenance
    recovery: bool = False
    taper_step: int | None = None  # 0 = 1st taper week; None outside the taper
    race_week: bool = False
    test: dict | None = None  # test race of the week (see TEST_RACES)
    # volume of the taper week as a fraction of the peak, specific to the goal (road_goals);
    # None: TAPER_FACTORS according to the number of taper weeks
    taper_factor: float | None = None


def taper_weeks(goal: str, n_weeks: int) -> int:
    """Number of taper weeks (race week included)."""
    return max(1, min(int(tuning.get("taper_weeks", goal)), n_weeks))


def phase_layout(goal: str, n_weeks: int) -> list[str]:
    """Phase of each week of a prep of `n_weeks` weeks (race week included)."""
    taper = taper_weeks(goal, n_weeks)
    build = n_weeks - taper
    if build <= 0:
        return [TAPER] * n_weeks
    road = road_goal(goal)
    lo, hi = int(tuning.get("specific_weeks_min", goal)), int(tuning.get("specific_weeks_max", goal))
    hi = max(lo, hi)
    share = tuning.get("specific_share", goal)
    specific = min(max(round(build * share), lo), hi, math.ceil(build * SPECIFIC_MAX_SHARE))
    rest = build - specific
    # short road race: build capped, the extra weeks go to the base (general block)
    development = min(rest // 2, road.development_max_weeks) if road else rest // 2
    base = rest - development
    return [BASE] * base + [DEVELOPMENT] * development + [SPECIFIC] * specific + [TAPER] * taper


def _pre_specific_recoveries(last: int) -> list[int]:
    """Recovery weeks before the specific block, placed backwards from `last` (the week before the block): the
    1st after 3 or 4 load weeks, then gaps of 4 or 5 weeks (3 or 4 load weeks
    in between), 3 only if no other distribution fits exactly."""
    if last < RECOVERY_MIN_LOAD - 1:
        return []
    if last < RECOVERY_MIN_LOAD:
        return [last]  # short prep: 2 load weeks are enough before the specific block
    best = None
    for first in (RECOVERY_MIN_LOAD, RECOVERY_MAX_LOAD):
        span = last - first
        for k in range(span // RECOVERY_MIN_LOAD + 1):
            if span < 0 or (k == 0 and span) or (k and not RECOVERY_MIN_LOAD <= span / k <= RECOVERY_MAX_LOAD + 1):
                continue
            gaps = [span // k + (1 if j < span % k else 0) for j in range(k)] if k else []
            score = (sum(g == RECOVERY_MIN_LOAD for g in gaps), first != RECOVERY_MIN_LOAD)
            if best is None or score < best[0]:
                positions = [first]
                for g in gaps:
                    positions.append(positions[-1] + g)
                best = (score, positions)
    return best[1] if best else [last]


def recovery_flags(phases: list[str]) -> list[bool]:
    """Recovery weeks: the week before the specific block (started fresh), the others before
    it every 4-5 weeks backwards; in the specific block, after 3 load
    weeks. Never in the first 2 weeks of the specific block, the last one before
    the taper, nor during the taper."""
    n = len(phases)
    build = sum(1 for p in phases if p != TAPER)
    flags = [False] * n
    spec = next((i for i in range(build) if phases[i] == SPECIFIC), build)
    for p in _pre_specific_recoveries(spec - 1):
        flags[p] = True
    p = spec + RECOVERY_MIN_LOAD
    while p < build - 1:
        flags[p] = True
        p += RECOVERY_MIN_LOAD + 1
    return flags


def _place_tests(goal: str, frames: list[WeekFrame]) -> dict[int, dict]:
    """Week of each test race: the recovery week of the window closest to the
    ideal week; failing that, a load week if the test allows it (`load_weeks`, short
    road race: test race mid specific block), otherwise no test."""
    road = road_goal(goal)
    placed: dict[int, dict] = {}
    for test in road.tests if road else TEST_RACES.get(goal, ()):
        def position(f: WeekFrame, test: dict = test) -> int:
            return f.index if test["anchor"] == "from_start" else f.weeks_to_race

        lo, hi = test["window"]
        allowed = [
            f for f in frames
            if lo <= position(f) <= hi and f.index not in placed and f.taper_step is None
            and f.weeks_to_race >= test.get("min_weeks_to_race", 0) and f.index >= test.get("min_index", 0)
        ] if test.get("load_weeks") else []
        candidates = [
            f for f in frames
            if f.recovery and lo <= position(f) <= hi and f.index not in placed
            and f.weeks_to_race >= test.get("min_weeks_to_race", 0) and f.index >= test.get("min_index", 0)
        ] or allowed
        if candidates:
            best = min(candidates, key=lambda f: (abs(position(f) - test["ideal"]), f.index))
            placed[best.index] = test
    return placed


def race_frames(goal: str, n_weeks: int, with_tests: bool = True) -> list[WeekFrame]:
    """Skeleton of a prep towards a race, race week included."""
    phases = phase_layout(goal, n_weeks)
    flags = recovery_flags(phases)
    taper = taper_weeks(goal, n_weeks)
    road = road_goal(goal)
    factors = ((tuning.get("taper_factor_w1", goal), tuning.get("taper_factor_race", goal))
               if road and len(road.taper_factors) == taper else None)
    frames = [
        WeekFrame(index=i, phase=phases[i], weeks_to_race=n_weeks - 1 - i, recovery=flags[i],
                  taper_step=(i - (n_weeks - taper)) if i >= n_weeks - taper else None,
                  race_week=i == n_weeks - 1,
                  taper_factor=factors[i - (n_weeks - taper)] if factors and i >= n_weeks - taper else None)
        for i in range(n_weeks)
    ]
    if with_tests:
        tests = _place_tests(goal, frames)
        frames = [WeekFrame(**{**f.__dict__, "test": tests.get(f.index)}) for f in frames]
    return frames


def maintenance_frames(first_monday: date, n_weeks: int, align_iso: bool = True) -> list[WeekFrame]:
    """Maintenance: stable volume, one recovery week in 4 aligned on the ISO week number (the
    unsaved plan is recomputed at each opening, the recovery week must not recede
    indefinitely). `align_iso` False (saved cycle, fixed start): recovery week every 4
    weeks from the start of the cycle (W4, W8...)."""
    cycle = first_monday.isocalendar().week - 1 if align_iso else 0
    return [
        WeekFrame(index=i, phase=MAINTENANCE, weeks_to_race=None,
                  recovery=i + cycle > 0 and (i + cycle + 1) % MAINTENANCE_RECOVERY_EVERY == 0)
        for i in range(n_weeks)
    ]


def specific_start(frames: list[WeekFrame]) -> int:
    """Global index of the 1st week of the specific block (or of the taper)."""
    return next((f.index for f in frames if f.phase in (SPECIFIC, TAPER)), max(len(frames) - 1, 0))


def phase_ranges(frames: list[WeekFrame]) -> list[dict]:
    """Phases and their weeks (numbered from 1), for the plan summary."""
    ranges: list[dict] = []
    for f in frames:
        if ranges and ranges[-1]["phase"] == f.phase:
            ranges[-1]["to_week"] = f.index + 1
        else:
            ranges.append({"phase": f.phase, "from_week": f.index + 1, "to_week": f.index + 1})
    for r in ranges:
        r["weeks"] = r["to_week"] - r["from_week"] + 1
    return ranges


def default_quality(goal: str, phase: str) -> tuple[list[str], list[str]]:
    """Categories (Q1, Q2) of a phase: the table of the short road race, else PHASE_QUALITY."""
    road = road_goal(goal)
    q1, q2 = (road.quality if road else PHASE_QUALITY)[phase]
    return list(q1), list(q2)


def quality_table(goal: str, phase: str) -> tuple[list[str], list[str]]:
    """Categories (Q1, Q2) of a phase for the plan being computed: the Tuning table, else the default."""
    return tuning.matrix_cell(goal, phase) or default_quality(goal, phase)


def _specific_weeks(goal: str | None) -> tuple[int, int]:
    road = road_goal(goal)
    return road.specific_weeks if road else SPECIFIC_WEEKS.get(goal, (4, 6))


def _specific_share(goal: str | None = None) -> float:
    road = road_goal(goal)
    return road.specific_share if road else SPECIFIC_SHARE


tuning.provide({
    "taper_weeks": tuning.by_goal(TAPER_WEEKS, DEFAULT_TAPER_WEEKS),
    "specific_weeks_min": lambda goal=None: _specific_weeks(goal)[0],
    "specific_weeks_max": lambda goal=None: _specific_weeks(goal)[1],
    "specific_share": _specific_share,
})
