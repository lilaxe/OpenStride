"""Week frames: the skeleton a plan is built on (2.0.0, ticket V2-2.1).

A frame says, for one week, what the build must know about the season: phase, governing goal and its race,
distance to that race, recovery and taper, test race, the races falling in the week, and the vertical targets
of a trail goal. The 1.x build received `(goal, race_date, n_weeks)` and derived all this itself; it now reads
the frames, so that a season of several races only changes how frames are made (`app.season`), not the build.

Pure data: no plan import (the plan imports this module).
"""

from dataclasses import dataclass, replace
from datetime import date, timedelta
from app.season.model import Season, SeasonRace


@dataclass(frozen=True)
class WeekFrame:
    """One week of the skeleton."""

    index: int  # global index (0 = first week of the plan)
    phase: str
    weeks_to_race: int | None  # weeks to the governing race (0 = race week); None in maintenance
    recovery: bool = False
    taper_step: int | None = None  # 0 = 1st taper week; None outside the taper
    race_week: bool = False
    test: dict | None = None  # test race of the week (see periodization.TEST_RACES)
    # volume of the taper week as a fraction of the peak, specific to the goal (road_goals);
    # None: TAPER_FACTORS according to the number of taper weeks
    taper_factor: float | None = None
    # --- season (2.0.0) -------------------------------------------------------------------------
    monday: date | None = None  # calendar Monday of the week (global index 0 = first Monday of the plan)
    goal: str | None = None  # key of the goal governing the week (None in maintenance)
    race_date: date | None = None  # date of the governing race
    races: tuple[date, ...] = ()  # races falling in the week (race windows)
    d_plus_m: float | None = None  # weekly D+ target (trail goals; None for road)
    d_minus_m: float | None = None  # weekly D- target (trail goals; None for road)


def with_calendar(frames: list[WeekFrame], first_monday: date, goal: str | None,
                  race_date: date | str | None) -> list[WeekFrame]:
    """Frames dated from `first_monday` (Monday of global week 0) and governed by `goal` / `race_date` (date or
    ISO text); the race falls in the window of the week that holds it."""
    if isinstance(race_date, str):
        race_date = date.fromisoformat(race_date)
    out = []
    for f in frames:
        monday = first_monday + timedelta(weeks=f.index)
        in_week = race_date is not None and monday <= race_date < monday + timedelta(days=7)
        out.append(replace(f, monday=monday, goal=goal, race_date=race_date, races=(race_date,) if in_week else ()))
    return out


def governing_race_date(frames: list[WeekFrame]) -> date | None:
    """Date of the race the frames lead to (the last governing race); None in maintenance."""
    return next((f.race_date for f in reversed(frames) if f.race_date is not None), None)


def race_week_stub(last: WeekFrame, index: int, monday: date) -> WeekFrame:
    """Race week placed after the week standing in for it (race early in the week, see
    generator.training_weeks): phase and taper step of the last frame, its governing race."""
    return WeekFrame(index=index, phase=last.phase, weeks_to_race=0, taper_step=last.taper_step, race_week=True,
                     monday=monday, goal=last.goal, race_date=last.race_date,
                     races=(last.race_date,) if last.race_date else ())


# --- Governing goal and macrocycles (V2-2.3, proposal § 4.2) -----------------------------------------------------

@dataclass(frozen=True)
class Macrocycle:
    """Consecutive weeks prepared for one race: from `start` (global week index) for `n_weeks` weeks, the race
    week included. `after`: race run just before the block (its first weeks are a transition), None at the start
    of the season."""

    race: SeasonRace
    start: int
    n_weeks: int
    after: SeasonRace | None = None


def block_race(season: Season, monday: date) -> SeasonRace | None:
    """Race whose block the week belongs to: the next A race, unless it is more than one macrocycle away and a
    B race comes first (that B race then has its own block); no A race left: the next B race. C races never
    lead a block."""
    ahead = [r for r in season.races if r.date >= monday]
    next_a = next((r for r in ahead if r.priority == "A"), None)
    b_before = next((r for r in ahead if r.priority == "B" and (next_a is None or r.date < next_a.date)), None)
    if next_a is None:
        return b_before
    if b_before is not None and (next_a.date - monday).days / 7 > next_a.macrocycle_weeks:
        return b_before
    return next_a


def governing_race(season: Season, monday: date) -> SeasonRace | None:
    """Race governing the week (phase content, long-effort format, D+ target, quality domains): the race of its
    block, except in the race week of a B race, which takes over inside its own mini-taper window."""
    in_week = next((r for r in season.races if r.priority == "B" and monday <= r.date < monday + timedelta(days=7)),
                   None)
    return in_week or block_race(season, monday)


def macrocycles(season: Season, first_monday: date, n_weeks: int) -> list[Macrocycle]:
    """Blocks of the `n_weeks` weeks from `first_monday`: runs of weeks led by the same race (block_race)."""
    blocks: list[Macrocycle] = []
    for i in range(n_weeks):
        race = block_race(season, first_monday + timedelta(weeks=i))
        if race is None:
            continue
        if blocks and blocks[-1].race == race and blocks[-1].start + blocks[-1].n_weeks == i:
            blocks[-1] = replace(blocks[-1], n_weeks=blocks[-1].n_weeks + 1)
        else:
            blocks.append(Macrocycle(race, i, 1, after=blocks[-1].race if blocks else None))
    return blocks


def season_races_in_week(season: Season, monday: date) -> tuple[date, ...]:
    """Dates of the season races falling in the week (race windows)."""
    return tuple(r.date for r in season.races if monday <= r.date < monday + timedelta(days=7))


def governing_event(events: list[dict], today: date) -> SeasonRace | None:
    """Race governing the current week among the races of the Calendar tab (governing_race of their season)."""
    return governing_race(Season.from_events(events, today), today - timedelta(days=today.weekday()))
