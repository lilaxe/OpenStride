"""Goal profiles (2.0.0, ticket V2-2.2): the rules a race goal brings to the build, behind one interface.

The 1.x build asked `road_goal(goal)` and fell back on marathon constants when it got None; a goal outside the
table silently got the marathon rules. A profile now answers every rule for its goal, and an unknown goal
raises: the marathon is a profile like the others, and the trail profiles (M3) plug in the same way.

- RoadProfile: the short road races (5 km, 10 km, half), wrapping their table (app.plan.road_goals);
- MarathonProfile: the marathon rules, whose constants live here (they were spread over generator and
  periodization, both of which re-export them);
- TrailProfile (V2-3.1): a trail race by ITRA category (app.plan.trail_goals); until the M3 tickets replace
  them, its km tables are those of a declared road `reference` goal (table_goal);
- MaintenanceProfile: the few rules of a plan without a race (number of runs, shares of volume).
"""

from dataclasses import dataclass
from typing import Protocol

from app.plan.road_goals import BASE, DEVELOPMENT, SPECIFIC, TAPER, RoadGoal, road_goal
from app.plan.trail_goals import TRAIL_GOALS, TrailGoal, trail_goal

# --- Marathon rules ---------------------------------------------------------------------------------------------

# Specific block: (min, max) weeks when the prep is long enough (short road races: their table)
SPECIFIC_WEEKS = {"5k": (3, 4), "10k": (3, 5), "half": (4, 6), "marathon": (8, 10)}
SPECIFIC_SHARE = 0.55  # share of the weeks outside the taper

# Quality workouts per phase: library categories, filtered by the `phases` field
# of the workouts (e.g. no race pace nor continuous threshold in base). No VO2max during
# the taper (specific intensity kept).
# Marathon, base: short MAS reps (long reps afterwards, see library.SHORT_MAS), the 2nd workout as hill sprints / strides (easy run
# with accelerations, outside the budget of the 1st). French scheme "short then long MAS at the start of the prep"
# (Arphysio 3h00: 8-10 × 400 m then 5-8 × 1000 m; L'Équipe 3h00 plan: hills + MAS), Hansons
# (speed 400 → 1600 m in the 1st half), Daniels (R in phase II, I in phase III).
PHASE_QUALITY = {
    BASE: (["VO2max / MAS"], ["Hills", "Speed"]),
    DEVELOPMENT: (["Threshold"], ["VO2max / MAS"]),
    # Q2 of the specific block: threshold, VO2max / MAS 1 in SPECIFIC_SPEED_EVERY (speed kept until the taper)
    SPECIFIC: (["Race pace"], ["VO2max / MAS", "Threshold"]),
    TAPER: (["Race pace"], ["Threshold"]),
}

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

RACE_WEEK_REMINDERS = ((3, 25), (2, 20))  # (km at race pace, easy-run minutes): D-5, D-3
# Last days, counted in days before the race whatever its weekday: template workouts
# removed (quality at D-13 and after, long run at D-17 and after, nothing at D-1), replaced
# by these dated workouts: long runs at D-14 and D-7 (content of weeks "2" and "1 before
# the race"), last long MP workout at D-12, strides at D-10, pace reminders at D-5
# and D-3 (Positive Nation, Arphysio). Never quality nor a long run at D-1 / D-2.
QUALITY_FREE_DAYS = 13
LONG_FREE_DAYS = 17
RACE_DAYS = {
    14: ("L", "long"),
    12: ("Q1", "taper_quality"),
    10: ("E", "strides"),
    7: ("L", "long"),
    5: ("Q1", "reminder"),
    3: ("Q2", "reminder_short"),
}
MAX_RUNS = 6  # the marathon (and maintenance) stops at 6 runs a week; short road races go to 7


class GoalProfile(Protocol):
    """Rules of a race goal read by the build (skeleton, last days, week template, shares of volume)."""

    key: str
    short_race: bool  # short road race table (race-pace long runs, own long-run limits, rp_km)
    volume_unit: str  # unit of the volume trajectory: "km" (road), "h" / effort-km later (trail)
    specific_weeks: tuple[int, int]
    specific_share: float
    development_max_weeks: int | None  # cap of the build phase (None: half of the weeks before the specific)
    quality: dict  # phase -> (Q1 categories, Q2 categories)
    tests: tuple  # test races (see TEST_RACES)
    quality_free_days: int
    long_free_days: int
    race_days: dict  # days before the race -> (slot, dated workout)
    reminder: tuple[float, int]  # race week pace reminder: (km at race pace, easy-run minutes)
    max_runs: int
    race_intensity: str | None  # intensity of race-pace blocks named after the race (None: marathon pace rules)

    def quality_share(self, runs: int, default: float) -> float: ...
    def quality_max_share(self, runs: int, default: float) -> float: ...
    def easy_max_share(self, runs: int, default: float) -> float: ...


# Every rule a race profile must answer (checked by tests/plan/test_goal_profile.py)
RULES = ("key", "short_race", "volume_unit", "specific_weeks", "specific_share", "development_max_weeks", "quality",
         "tests", "quality_free_days", "long_free_days", "race_days", "reminder", "max_runs", "race_intensity",
         "quality_share", "quality_max_share", "easy_max_share")


@dataclass(frozen=True)
class RoadProfile:
    """A short road race (5 km, 10 km, half): the rules of its table."""

    road: RoadGoal
    short_race: bool = True
    volume_unit: str = "km"

    def __getattr__(self, name):  # table fields (specific_weeks, quality, race_days, reminder, max_runs...)
        return getattr(self.road, name)

    def quality_share(self, runs: int, default: float) -> float:
        return self.road.quality_share(runs, default)

    def quality_max_share(self, runs: int, default: float) -> float:
        return self.road.quality_max_share(runs, default)

    def easy_max_share(self, runs: int, default: float) -> float:
        return self.road.easy_max_share(runs, default)


@dataclass(frozen=True)
class MarathonProfile:
    """The marathon: its own constants (above), the default shares of volume."""

    key: str = "marathon"
    short_race: bool = False
    volume_unit: str = "km"
    specific_weeks: tuple[int, int] = SPECIFIC_WEEKS["marathon"]
    specific_share: float = SPECIFIC_SHARE
    development_max_weeks: int | None = None
    quality = PHASE_QUALITY
    tests: tuple = TEST_RACES["marathon"]
    quality_free_days: int = QUALITY_FREE_DAYS
    long_free_days: int = LONG_FREE_DAYS
    race_days = RACE_DAYS
    reminder: tuple[float, int] = RACE_WEEK_REMINDERS[0]
    max_runs: int = MAX_RUNS
    race_intensity: str | None = None

    def quality_share(self, runs: int, default: float) -> float:
        return default

    def quality_max_share(self, runs: int, default: float) -> float:
        return default

    def easy_max_share(self, runs: int, default: float) -> float:
        return default


# --- Trail rules (V2-3.1; phase content of trail structures: V2-3.5 / V2-3.6) -----------------------------------

# Quality per phase with the 1.x library: no race-pace category (pace means nothing on a trail course), the
# climbing work in Hills; the trail structures (uphill tempo, power hike, descents) replace them in V2-3.5.
# Trail quality table (V2-3.6, proposal § 4.3): base = flat threshold + climbing power; build = climbs + one flat
# VO2max session; specific = race-effort climbs + descent / power hike (domains: app.plan.trail_content);
# taper = short uphill reminders
TRAIL_QUALITY = {
    BASE: (["Threshold"], ["Hills"]),
    DEVELOPMENT: (["Hills"], ["VO2max / MAS"]),
    SPECIFIC: (["Hills"], ["Hills"]),
    TAPER: (["Hills"], ["Threshold"]),
}
# Last days (days before the race): long runs at D-14 and D-7, a shortened quality at D-12, strides at D-10 and
# D-4; no race-pace reminder. Short categories (XXS-XS): the half-marathon calendar without its reminder.
TRAIL_RACE_DAYS = {14: ("L", "long"), 12: ("Q1", "taper_quality"), 10: ("E", "strides"), 7: ("L", "long"),
                   4: ("E", "strides")}
TRAIL_RACE_DAYS_SHORT = {10: ("Q1", "taper_quality"), 7: ("L", "long"), 4: ("E", "strides")}


@dataclass(frozen=True)
class TrailProfile:
    """A trail race: the rules of its category (app.plan.trail_goals)."""

    trail: TrailGoal
    short_race: bool = False
    volume_unit: str = "h"  # volume target in hours (V2-3.2), km derived at the easy speed
    specific_share: float = 0.5
    development_max_weeks: int | None = None
    quality = TRAIL_QUALITY
    tests: tuple = ()  # a tune-up race replaces the longest effort (V2-3.3), no road test race
    reminder: tuple[float, int] = (0.0, 25)
    max_runs: int = MAX_RUNS
    race_intensity: str | None = None

    @property
    def key(self) -> str:
        return self.trail.key

    @property
    def reference(self) -> str:
        return self.trail.reference

    @property
    def specific_weeks(self) -> tuple[int, int]:
        return self.trail.specific_weeks

    @property
    def short(self) -> bool:
        return self.trail.reference != "marathon"

    @property
    def quality_free_days(self) -> int:
        return 9 if self.short else QUALITY_FREE_DAYS

    @property
    def long_free_days(self) -> int:
        return 13 if self.short else LONG_FREE_DAYS

    @property
    def race_days(self) -> dict:
        return TRAIL_RACE_DAYS_SHORT if self.short else TRAIL_RACE_DAYS

    def quality_share(self, runs: int, default: float) -> float:
        return default

    def quality_max_share(self, runs: int, default: float) -> float:
        return default

    def easy_max_share(self, runs: int, default: float) -> float:
        return default


@dataclass(frozen=True)
class MaintenanceProfile:
    """A plan without a race: number of runs and default shares of volume only."""

    key: str = "maintenance"
    short_race: bool = False
    volume_unit: str = "km"
    max_runs: int = MAX_RUNS

    def quality_share(self, runs: int, default: float) -> float:
        return default

    def quality_max_share(self, runs: int, default: float) -> float:
        return default

    def easy_max_share(self, runs: int, default: float) -> float:
        return default


PROFILES: dict[str, GoalProfile] = {
    **{key: RoadProfile(road_goal(key)) for key in ("5k", "10k", "half")},
    "marathon": MarathonProfile(),
    **{key: TrailProfile(goal) for key, goal in TRAIL_GOALS.items()},
}
MAINTENANCE = MaintenanceProfile()


def goal_profile(goal: str | None) -> GoalProfile:
    """Profile of a race goal; ValueError for a goal without one (no silent marathon rules)."""
    try:
        return PROFILES[goal]
    except KeyError:
        raise ValueError(f"no goal profile for {goal!r}") from None


def table_goal(goal: str | None) -> str | None:
    """Goal whose km tables a build reads (long runs, volume, library templates): the goal itself, or the
    declared road reference of a trail goal until the M3 tickets give it its own."""
    trail = trail_goal(goal)
    return trail.reference if trail else goal


def plan_profile(goal: str | None, maintenance: bool) -> GoalProfile | MaintenanceProfile:
    """Profile of a plan: the maintenance rules without a race, else the goal's."""
    return MAINTENANCE if maintenance else goal_profile(goal)
