"""Trail goals (2.0.0, ticket V2-3.1): the rules of a trail race by ITRA category, like app.plan.road_goals for
the road.

A trail race is placed in a category by its km-effort (distance + D+ / 100, app.goals.races.itra_category):
XXS < 25, XS 25-44, S 45-74, M 75-114, L 115-154, XL 155-209, XXL >= 210. The planned range stops at 170 km
and 10,000 m D+ (app.goals.races.within_limits). Each category carries the values of the design proposal (§ 4.3); they are expert rules more than measured results,
tagged [assumption] or [inference] (sources S 13, S 16, S 18-22, S 26-29: Koop, Uphill Athlete, Roche,
published 50 km-100 mile plans):

| Category | Plan length | Peak h/week | Peak weekly D+ (% race D+) | Longest effort | Back-to-back | Shock weekends | Taper |
|---|---|---|---|---|---|---|---|
| XXS-XS | 10-14 wk | 5-7 | 100-150 % | 2-3 h | - | >= 1 | 10 d, -40 % |
| S | 12-16 wk | 6-8 | 100-150 % | 3-4 h | optional | 1-2 | 10-14 d, -40-50 % |
| M | 16-20 wk | 8-10 | 80-100 % | 5-6 h | 2-3 | 2-3 | 14 d, -50 % |
| L | 20-24 wk | 9-12 | 60-80 % | 6-8 h | 3-4 | 2-3 | 14-21 d |
| XL-XXL | 24-30 wk | 10-14 | 40-60 % | 8-10 h | 3-5 | >= 3 | 21 d |

The volume of a trail plan is in km-effort (app.plan.effort): the hours of the table are turned into km-effort at the
runner's easy speed, which does not depend on the terrain. Long effort and back-to-back weekends: app.plan.trail_long;
D+ / D- channels: app.plan.load_channels; trail structures and phase content: app.plan.trail_content. What none of
them sets is read from the km tables of a road `reference` goal (the half marathon for XXS-XS, the marathon beyond):
declared here, never a silent fallback.
"""

from dataclasses import dataclass

from app.fitness.vdot import mas_kmh
from app.goals.races import ITRA_CATEGORIES, MAX_DISTANCE_KM, MAX_GAIN_M, itra_category, km_effort, within_limits

PREFIX = "trail-"
CATEGORIES = tuple(c for c, _ in reversed(ITRA_CATEGORIES))  # XXS ... XXL
# Peak week: the hours of the category, read in its range from the runs per week (3 runs: low end, 6 and more: high
# end) [assumption], counted in km-effort at the easy speed of the athlete.
EASY_SHARE_OF_MAS = 0.65  # easy running speed, share of MAS (app.fitness.vdot "easy" zone 65-70 %)
LIMIT_TEXT = f"Plans cover trail races up to {MAX_DISTANCE_KM:.0f} km and {MAX_GAIN_M:,.0f} m D+"


@dataclass(frozen=True)
class TrailGoal:
    """Rules of a trail category (ranges: low, high)."""

    category: str
    plan_weeks: tuple[int, int]  # advised length of the preparation [assumption]
    peak_hours: tuple[float, float]  # weekly hours at the peak [assumption]
    peak_gain_share: tuple[float, float]  # weekly D+ at the peak, share of the race D+ [inference]
    longest_hours: tuple[float, float]  # longest single effort [assumption]
    back_to_back: tuple[int, int]  # back-to-back weekends (long + medium) [assumption]
    shock_weekends: tuple[int, int]  # 2-3 day blocks of volume [assumption]
    taper_days: int  # taper length, race day included [assumption]
    taper_cut: float  # volume cut of the taper [assumption]
    specific_weeks: tuple[int, int]  # specific block (race-effort climbs, descents, back-to-back) [inference]
    reference: str  # road goal whose km tables the build reads for what the trail rules do not set

    @property
    def key(self) -> str:
        return PREFIX + self.category.lower()

    @property
    def taper_weeks(self) -> int:
        """Taper in whole weeks, race week included (10 d: 2, 14-17 d: 2-3, 21 d: 3)."""
        return max(2, round(self.taper_days / 7 + 0.4))


_SHORT = dict(plan_weeks=(10, 14), peak_hours=(5, 7), peak_gain_share=(1.0, 1.5), longest_hours=(2, 3),
              back_to_back=(0, 0), shock_weekends=(1, 1), taper_days=10, taper_cut=0.40, specific_weeks=(4, 5),
              reference="half")
_LONG = dict(plan_weeks=(24, 30), peak_hours=(10, 14), peak_gain_share=(0.4, 0.6), longest_hours=(8, 10),
             back_to_back=(3, 5), shock_weekends=(3, 4), taper_days=21, taper_cut=0.50, specific_weeks=(8, 10),
             reference="marathon")

TRAIL_GOALS: dict[str, TrailGoal] = {g.key: g for g in (
    TrailGoal("XXS", **_SHORT),
    TrailGoal("XS", **_SHORT),
    TrailGoal("S", plan_weeks=(12, 16), peak_hours=(6, 8), peak_gain_share=(1.0, 1.5), longest_hours=(3, 4),
              back_to_back=(0, 1), shock_weekends=(1, 2), taper_days=12, taper_cut=0.45, specific_weeks=(5, 6),
              reference="marathon"),
    TrailGoal("M", plan_weeks=(16, 20), peak_hours=(8, 10), peak_gain_share=(0.8, 1.0), longest_hours=(5, 6),
              back_to_back=(2, 3), shock_weekends=(2, 3), taper_days=14, taper_cut=0.50, specific_weeks=(6, 8),
              reference="marathon"),
    TrailGoal("L", plan_weeks=(20, 24), peak_hours=(9, 12), peak_gain_share=(0.6, 0.8), longest_hours=(6, 8),
              back_to_back=(3, 4), shock_weekends=(2, 3), taper_days=17, taper_cut=0.50, specific_weeks=(6, 8),
              reference="marathon"),
    TrailGoal("XL", **_LONG),
    TrailGoal("XXL", **_LONG),
)}


def easy_kmh(vdot: float) -> float:
    """Easy speed (km-effort per hour): turns the hours of the categories into km-effort, and km-effort into time."""
    return mas_kmh(vdot) * EASY_SHARE_OF_MAS


def peak_hours(goal: str, runs: int) -> float:
    """Weekly hours at the peak of a trail goal, in its category range by the runs per week."""
    lo, hi = TRAIL_GOALS[goal].peak_hours
    return lo + (hi - lo) * min(max((runs - 3) / 3, 0.0), 1.0)


def peak_effort_km(goal: str, runs: int, vdot: float) -> float:
    """Peak weekly km-effort of a trail goal: its peak hours at the easy speed."""
    return peak_hours(goal, runs) * easy_kmh(vdot)


def is_trail_goal(goal: str | None) -> bool:
    return bool(goal) and goal.startswith(PREFIX)


def trail_goal(goal: str | None) -> TrailGoal | None:
    """Rules of a trail goal key ("trail-l"); None for a road goal."""
    return TRAIL_GOALS.get(goal) if goal else None


def category_of(distance_km: float | None, gain_m: float | None) -> str:
    """ITRA category of a race (XXS without distance)."""
    return itra_category(km_effort(distance_km or 0, gain_m)) or "XXS"


def limit_problem(distance_km: float | None, gain_m: float | None) -> str | None:
    """Message when a race is beyond the planned range, None inside it."""
    if within_limits(distance_km, gain_m):
        return None
    return f"{LIMIT_TEXT}: this race is {distance_km or 0:.0f} km / {gain_m or 0:,.0f} m."
