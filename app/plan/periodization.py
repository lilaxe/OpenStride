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
from dataclasses import replace
from datetime import date, timedelta

from app.plan import tuning
from app.plan.trail_goals import TRAIL_GOALS
from app.plan.goal_profile import (  # noqa: F401  marathon tables re-exported (overrides, tests)
    PHASE_QUALITY,
    SPECIFIC_SHARE,
    SPECIFIC_WEEKS,
    TEST_RACES,
    goal_profile,
)
from app.season.frames import (  # noqa: F401  WeekFrame re-exported
    WeekFrame,
    governing_race,
    macrocycles,
    season_races_in_week,
    with_calendar,
)

BASE, DEVELOPMENT, SPECIFIC, TAPER = "base", "build", "specific", "taper"
MAINTENANCE = "maintenance"

TAPER_WEEKS = {"marathon": 3}
TAPER_WEEKS.update({key: g.taper_weeks for key, g in TRAIL_GOALS.items()})  # trail: from the category taper
DEFAULT_TAPER_WEEKS = 2
# Volume of the taper weeks as a fraction of peak volume, the last being race
# week (race not counted). Marathon: -18 %, -39 %, -65 % (proposal of the report, within the
# range of Bosquet and Positive Nation).
TAPER_FACTORS = {3: (0.82, 0.61, 0.35), 2: (0.8, 0.5), 1: (0.5,)}
# race prepared with priority B or C: no full peak, only its week is lightened (share of the peak volume)
# [assumption]: B like a mini-taper (-30 %), C a workout among others (-10 %)
PRIORITY_RACE_FACTORS = {"B": 0.7, "C": 0.9}

SPECIFIC_MAX_SHARE = 0.6  # short prep: at least 40 % remains for base + build

RECOVERY_MIN_LOAD, RECOVERY_MAX_LOAD = 3, 4  # load weeks between two recovery weeks
MAINTENANCE_RECOVERY_EVERY = 4

def taper_weeks(goal: str, n_weeks: int) -> int:
    """Number of taper weeks (race week included)."""
    return max(1, min(int(tuning.get("taper_weeks", goal)), n_weeks))


def phase_layout(goal: str, n_weeks: int, taper: int | None = None) -> list[str]:
    """Phase of each week of a prep of `n_weeks` weeks (race week included); `taper`: imposed taper weeks."""
    taper = taper or taper_weeks(goal, n_weeks)
    build = n_weeks - taper
    if build <= 0:
        return [TAPER] * n_weeks
    lo, hi = int(tuning.get("specific_weeks_min", goal)), int(tuning.get("specific_weeks_max", goal))
    hi = max(lo, hi)
    share = tuning.get("specific_share", goal)
    specific = min(max(round(build * share), lo), hi, math.ceil(build * SPECIFIC_MAX_SHARE))
    rest = build - specific
    # short road race: build capped, the extra weeks go to the base (general block)
    cap = goal_profile(goal).development_max_weeks
    development = rest // 2 if cap is None else min(rest // 2, cap)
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
    placed: dict[int, dict] = {}
    for test in goal_profile(goal).tests:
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


def race_frames(goal: str, n_weeks: int, with_tests: bool = True, first_monday: date | None = None,
                race_date: date | str | None = None, priority: str = "A") -> list[WeekFrame]:
    """Skeleton of a prep towards a race, race week included; dated and governed by `goal` / `race_date` when
    `first_monday` (Monday of week 0) is given."""
    light = PRIORITY_RACE_FACTORS.get(priority)  # B / C race prepared: the race week only
    taper = 1 if light else taper_weeks(goal, n_weeks)
    phases = phase_layout(goal, n_weeks, taper)
    flags = recovery_flags(phases)
    profile = goal_profile(goal)
    factors = ((tuning.get("taper_factor_w1", goal), tuning.get("taper_factor_race", goal))
               if profile.short_race and len(profile.taper_factors) == taper and not light else None)
    frames = [
        WeekFrame(index=i, phase=phases[i], weeks_to_race=n_weeks - 1 - i, recovery=flags[i],
                  taper_step=(i - (n_weeks - taper)) if i >= n_weeks - taper else None,
                  race_week=i == n_weeks - 1,
                  taper_factor=(light or (factors[i - (n_weeks - taper)] if factors else None))
                  if i >= n_weeks - taper else None)
        for i in range(n_weeks)
    ]
    if with_tests:
        tests = _place_tests(goal, frames)
        frames = [WeekFrame(**{**f.__dict__, "test": tests.get(f.index)}) for f in frames]
    return with_calendar(frames, first_monday, goal, race_date) if first_monday else frames


def season_frames(season, first_monday: date, n_weeks: int, with_tests: bool = True) -> list[WeekFrame]:
    """Skeleton of a season (app.season): one race skeleton per macrocycle, placed end to end; each week is
    governed by its race (a B race takes its own race week) and lists the season races falling in it. A season
    of one A race gives race_frames of that race."""
    frames: list[WeekFrame] = []
    for block in macrocycles(season, first_monday, n_weeks):
        start_monday = first_monday + timedelta(weeks=block.start)
        part = race_frames(block.race.goal, block.n_weeks, with_tests, start_monday, block.race.date)
        frames += [replace(f, index=f.index + block.start) for f in part]
    out = []
    for f in frames:
        gov = governing_race(season, f.monday)
        out.append(replace(f, goal=gov.goal, race_date=gov.date, races=season_races_in_week(season, f.monday))
                   if gov is not None else f)
    return out


def maintenance_frames(first_monday: date, n_weeks: int, align_iso: bool = True) -> list[WeekFrame]:
    """Maintenance: stable volume, one recovery week in 4 aligned on the ISO week number (the
    unsaved plan is recomputed at each opening, the recovery week must not recede
    indefinitely). `align_iso` False (saved cycle, fixed start): recovery week every 4
    weeks from the start of the cycle (W4, W8...)."""
    cycle = first_monday.isocalendar().week - 1 if align_iso else 0
    return with_calendar([
        WeekFrame(index=i, phase=MAINTENANCE, weeks_to_race=None,
                  recovery=i + cycle > 0 and (i + cycle + 1) % MAINTENANCE_RECOVERY_EVERY == 0)
        for i in range(n_weeks)
    ], first_monday, None, None)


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
    """Categories (Q1, Q2) of a phase: the table of the goal's profile."""
    q1, q2 = goal_profile(goal).quality[phase]
    return list(q1), list(q2)


def quality_table(goal: str, phase: str) -> tuple[list[str], list[str]]:
    """Categories (Q1, Q2) of a phase for the plan being computed: the Tuning table, else the default."""
    return tuning.matrix_cell(goal, phase) or default_quality(goal, phase)


def _specific_weeks(goal: str | None) -> tuple[int, int]:
    """Tuning default; without a goal (Tuning tab, all goals): the generic (4, 6)."""
    return goal_profile(goal).specific_weeks if goal else (4, 6)


def _specific_share(goal: str | None = None) -> float:
    return goal_profile(goal).specific_share if goal else SPECIFIC_SHARE


tuning.provide({
    "taper_weeks": tuning.by_goal(TAPER_WEEKS, DEFAULT_TAPER_WEEKS),
    "specific_weeks_min": lambda goal=None: _specific_weeks(goal)[0],
    "specific_weeks_max": lambda goal=None: _specific_weeks(goal)[1],
    "specific_share": _specific_share,
})
