"""B and C races inside a preparation (2.0.0, ticket V2-2.5, proposal § 4.2).

The plan prepares its A race; the other races of the season before it are run inside the build:

- **B race**: mini-taper (the race week is built as a recovery week at MINI_TAPER_FACTOR of the load level,
  i.e. about -30 %), no intensity in the 48 h before, the race is the key session of its week (it replaces the
  long run, and the main quality session on the road); then days without intensity and easy-only days from the
  spacing table (app.season.spacing). A test race whose window holds a B race is dropped: the B race serves as
  the test.
- **C race**: nothing before; it replaces the workout of its day, at controlled effort; no quality the day
  before and the 3 days after.

- **Earlier A race (double peak, V2-5.2)**: an A race of the season closer to the plan's A race than one macrocycle
  shares the specific block: a short taper (the race week at DOUBLE_PEAK_FACTOR of the load level, nothing hard in
  the 72 h before), the race, a recovery week and the days without intensity of the spacing table, then the load
  weeks re-sharpen towards the taper of the plan's race. Closer than the spacing minimum it is run like a C race
  (the season check reports the spacing); further than a macrocycle it is not placed (the plan then starts after
  its recovery, app.plan.service).

Races in the taper or the race week of the A race, in past weeks, or after the A race are left out (the season
check reports the spacing). Pure functions read by app.plan.generator.
"""

from dataclasses import dataclass, replace
from datetime import date, timedelta

from app.plan import sessions as ss
from app.season.frames import WeekFrame
from app.season.model import SeasonRace
from app.season.spacing import spacing_of

MINI_TAPER_FACTOR = 0.7  # B race week volume, share of the load level (proposal § 4.2: -30 %) [assumption]
DOUBLE_PEAK_FACTOR = 0.65  # week of the earlier A race of a double peak: a stronger taper than a B race [assumption]
TAPER_FACTORS = {"A": DOUBLE_PEAK_FACTOR, "B": MINI_TAPER_FACTOR}
B_QUIET_BEFORE_DAYS = 2  # no intensity in the last 48 h
C_QUIET_BEFORE_DAYS = 1
C_EASY_AFTER_DAYS = 3  # proposal § 4.2: 2-3 easy days
QUALITY_SLOTS = ("Q1", "Q2", "Q3")
A_QUIET_BEFORE_DAYS = 3  # earlier A race of a double peak: 72 h without intensity [assumption]
QUIET_BEFORE_DAYS = {"A": A_QUIET_BEFORE_DAYS, "B": B_QUIET_BEFORE_DAYS, "C": C_QUIET_BEFORE_DAYS}  # no hard workout in these days before


@dataclass(frozen=True)
class SideRace:
    """A B or C race placed in the build."""

    race: SeasonRace
    week: int  # global week index
    controlled_a: bool = False  # an A race closer than the spacing minimum: handled as a C race, labelled as such
    after: str | None = None  # B race too soon after this A race: handled as a C race, run for the finish

    @property
    def quiet_after_days(self) -> int:
        """Days after the race without quality: B, the longer of the no-intensity and easy-only periods of its
        class; C, C_EASY_AFTER_DAYS."""
        if self.race.priority == "C":
            return C_EASY_AFTER_DAYS
        sp = spacing_of(self.race)
        return max(sp.no_intensity_days[0], round(sp.easy_weeks[0] * 7))

    @property
    def tapered(self) -> bool:
        """Earlier A race (double peak) or B race: its week is a taper week."""
        return self.race.priority in TAPER_FACTORS

    @property
    def quiet_before_days(self) -> int:
        return QUIET_BEFORE_DAYS[self.race.priority]


def _double_peak(r: SeasonRace, race_date: date | None, macrocycle_weeks: int | None) -> SeasonRace | None:
    """Earlier A race as the build places it: itself (shares the block), as a C race when closer than the spacing
    minimum, None when a macrocycle or more before the plan's race (or without a plan race)."""
    if race_date is None or macrocycle_weeks is None:
        return None
    gap = (race_date - r.date).days / 7
    if gap >= macrocycle_weeks:
        return None
    return r if gap >= spacing_of(r).gap_a_weeks[0] else replace(r, priority="C")


def _too_soon_after(r: SeasonRace, a_races: list[SeasonRace]) -> SeasonRace | None:
    """The A race `r` follows too closely (under the spacing minimum before a B race), if any."""
    return next((a for a in a_races
                 if a.date < r.date and (r.date - a.date).days / 7 < spacing_of(a).gap_b_weeks[0]), None)


def _as_run(e: dict, a_races: list, race_date: date | None, macrocycle_weeks: int | None) -> tuple:
    """(race as it is run in the preparation, run under control, race it comes too soon after); (None, ...) when it has no
    place in it."""
    r = SeasonRace.from_event(e)
    controlled, after = False, None
    if r.priority == "B" and (prior := _too_soon_after(r, a_races)):
        after, r = prior.name, replace(r, priority="C")  # no mini-taper nor race effort: recovery comes first
    if r.priority == "A" and r.goal is not None and race_date and r.date < race_date:
        placed = _double_peak(r, race_date, macrocycle_weeks)
        controlled = placed is not None and placed.priority != r.priority
        r = placed
    if r is None or r.priority not in ("A", "B", "C") or r.goal is None or (race_date and r.date >= race_date):
        return None, controlled, after
    return r, controlled, after


def side_races(races: list[dict] | None, frames: list[WeekFrame], first_monday: date, offset: int,
               race_date: date | None, macrocycle_weeks: int | None = None) -> list[SideRace]:
    """B / C races (and the earlier A races of a double peak) of the season placed in the build: from the current
    week to before the taper of the plan's A race, one per week at most (the first by date)."""
    out: dict[int, SideRace] = {}
    a_races = [a for a in (SeasonRace.from_event(e) for e in races or []) if a.priority == "A" and a.goal is not None]
    for e in sorted(races or [], key=lambda e: e["event_date"]):
        r, controlled, after = _as_run(e, a_races, race_date, macrocycle_weeks)
        if r is None or r.date < first_monday:
            continue
        g = (r.date - first_monday).days // 7 + offset
        if g in out or not offset <= g < len(frames) or frames[g].taper_step is not None or frames[g].race_week:
            continue
        out[g] = SideRace(r, g, controlled, after)
    return [out[g] for g in sorted(out)]


def apply_to_frames(frames: list[WeekFrame], volumes: list[float | None], side: list[SideRace],
                    recovery_factor: float) -> tuple[list[WeekFrame], list[float | None], dict[int, float]]:
    """B race weeks become mini-taper weeks (recovery flag, MINI_TAPER_FACTOR of the load level), those of an
    earlier A race of a double peak a shorter one (DOUBLE_PEAK_FACTOR) followed by a recovery week; test races
    whose window holds such a race are dropped. Returns frames, volumes and the volume scale per week (the frozen trajectory
    keeps the structural values)."""
    frames, volumes = list(frames), list(volumes)
    scale: dict[int, float] = {}
    b_weeks = [s.week for s in side if s.tapered]
    for s in (s for s in side if s.tapered):
        g = s.week
        f = frames[g]
        level_share = recovery_factor if f.recovery else 1.0
        frames[g] = replace(f, recovery=True, test=None)
        scale[g] = TAPER_FACTORS[s.race.priority] / level_share
        if volumes[g] is not None:
            volumes[g] = round(volumes[g] * scale[g], 1)
        nxt = g + 1
        if s.race.priority == "A" and nxt < len(frames):  # recovery week after the peak
            n = frames[nxt]
            if not (n.recovery or n.taper_step is not None or n.race_week):
                frames[nxt] = replace(n, recovery=True, test=None)
                scale[nxt] = recovery_factor
                if volumes[nxt] is not None:
                    volumes[nxt] = round(volumes[nxt] * recovery_factor, 1)
    for g, f in enumerate(frames):
        if f.test and any(_in_window(f.test, frames, b, len(frames)) for b in b_weeks):
            frames[g] = replace(f, test=None)
    return frames, volumes, scale


def _in_window(test: dict, frames: list[WeekFrame], g: int, n: int) -> bool:
    """Whether week `g` lies in the placement window of a test race."""
    lo, hi = test["window"]
    pos = frames[g].index if test["anchor"] == "from_start" else n - 1 - g
    return lo <= pos <= hi


def quiet_day(side: list[SideRace], day: date) -> bool:
    """Whether `day` is a race day or a day without quality around a B / C race (an added quality stays off it)."""
    return any(-s.quiet_after_days <= (s.race.date - day).days <= s.quiet_before_days for s in side)


def adjust_slots(slots: dict[int, str], monday: date, side: list[SideRace], road: bool) -> dict[int, str]:
    """Week slots around the B / C races: the race on its day ("RC" slot), no intensity before it and in the quiet
    days after it; a B race week loses its long run and, on the road, its main quality session."""
    slots = dict(slots)
    for s in side:
        r = s.race
        rd = (r.date - monday).days
        if 0 <= rd < 7 and rd not in slots:  # race on a rest day: it takes the place of the nearest easy run
            for kinds in (("E",), ("Q2", "Q3"), ("Q1",), ("L",)):  # failing that, of a quality, then the long run
                near = sorted((d for d, k in slots.items() if k in kinds), key=lambda d: (abs(d - rd), d > rd))
                if near:
                    slots.pop(near[0])
                    break
        for d in list(slots) + [rd]:
            if not 0 <= d < 7:
                continue
            day = monday + timedelta(days=d)
            j = (r.date - day).days
            kind = slots.get(d)
            if j == 0:
                slots[d] = "RC"
            elif kind is None:
                continue
            elif 0 < j <= s.quiet_before_days and kind in (*QUALITY_SLOTS, "L"):
                slots[d] = "E"
            elif -s.quiet_after_days <= j < 0 and kind in QUALITY_SLOTS:
                slots[d] = "E"
            elif r.priority in TAPER_FACTORS and 0 <= (r.date - monday).days < 7 and (kind == "L" or (road and kind == "Q1")):
                slots[d] = "E"
    return slots


def race_session(s: SideRace, race_km: float, target_s: float | None, vdot: float, goal: str) -> dict:
    """Session of a B / C race: warm-up, the race, cool-down. B: raced, its time read against the goal; C: at
    controlled effort."""
    r = s.race
    test = {"key": f"race-{r.id}", "name": r.name, "distance_km": r.distance_km or 10.0}
    view = ss.test_session(test, race_km, target_s, vdot, goal)
    view.update(id=f"race-{r.id}", name=r.name, category=f"{r.priority} race", season_race=r.priority)
    if s.controlled_a:  # same handling as a C race, said as it is
        view.update(category="A race, controlled effort", season_race_label="A race · controlled effort",
                    season_race_short="A, controlled")
    if s.after:
        view.update(category="B race, for the finish", season_race_label="B race · for the finish (recovery)",
                    season_race_short="B, for the finish")
    if r.priority == "C":
        view["steps"] = [dict(st, text=f"{r.distance_km or 10:g} km at controlled effort (threshold to marathon "
                                       f"effort), not all out") if st["label"] is None else st for st in view["steps"]]
        view["description"] = (f"Too soon after {s.after} to be raced: the recovery comes first. Run it easy, for "
                               "the finish, or drop it." if s.after else (("A race closer than the spacing minimum to the next one: run it at controlled effort, "
                                "as a hard workout, not all out" if s.controlled_a else
                                "C race: run it as a hard workout, not all out")
                               + "; the following days stay easy so that the preparation goes on."))
    elif r.priority == "A":
        view["description"] = ("A race of a double peak, after a short taper (week at about -35 %, no intensity in the "
                               "last 72 h); recovery follows, then the preparation resumes for the next A race: "
                               + view["description"])
    else:
        view["description"] = ("B race, after a mini-taper (week at about -30 %, no intensity in the last 48 h): "
                               + view["description"])
    return view
