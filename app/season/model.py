"""Season model (2.0.0, ticket V2-2.3): the races a plan prepares, read from the race table.

A season holds the planned races from today up to the last A race, within 12 months (proposal § 4.1). Each race
knows its plan goal (road key by distance, trail key by ITRA category) and its macrocycle length. Pure: no
database, no plan import (the plan reads seasons, not the reverse).
"""

from dataclasses import dataclass
from datetime import date, timedelta

from app.goals import races

HORIZON_DAYS = 365  # a season covers at most 12 months of races
# Length of one macrocycle (base to taper), in weeks: beyond it, a closer B race governs the block before the
# next A race (proposal § 4.2) [assumption]
MACROCYCLE_WEEKS = 20
MACROCYCLE_WEEKS_LONG_TRAIL = 30  # trail XL-XXL


@dataclass(frozen=True)
class SeasonRace:
    """One race of the season."""

    id: int | None
    name: str
    date: date
    priority: str  # A / B / C
    kind: str  # road / trail / other
    distance_km: float | None = None
    gain_m: float | None = None
    loss_m: float | None = None

    @property
    def goal(self) -> str | None:
        """Plan goal of the race ("10k", "marathon", "trail-l"...); None for other sports."""
        return races.goal_key(self.kind, self.distance_km, self.gain_m)

    @property
    def category(self) -> str | None:
        """ITRA category of a trail race; None on the road."""
        if self.kind != "trail":
            return None
        return races.itra_category(races.km_effort(self.distance_km or 0, self.gain_m))

    @property
    def macrocycle_weeks(self) -> int:
        return MACROCYCLE_WEEKS_LONG_TRAIL if self.category in ("XL", "XXL") else MACROCYCLE_WEEKS

    @classmethod
    def from_event(cls, e: dict) -> "SeasonRace":
        """From a race of the races API (goals.service.event_to_dict); no priority yet (1.x row): A."""
        return cls(id=e.get("id"), name=e["name"], date=date.fromisoformat(e["event_date"]),
                   priority=e.get("priority") or "A", kind=e.get("kind") or "road", distance_km=e.get("distance_km"),
                   gain_m=e.get("elevation_gain_m"), loss_m=e.get("elevation_loss_m"))


@dataclass(frozen=True)
class Season:
    """Planned races of a plan, oldest first."""

    races: tuple[SeasonRace, ...]

    @property
    def a_races(self) -> tuple[SeasonRace, ...]:
        return tuple(r for r in self.races if r.priority == "A")

    @property
    def last_race(self) -> SeasonRace | None:
        return self.races[-1] if self.races else None

    @classmethod
    def from_events(cls, events: list[dict], today: date) -> "Season":
        """Races of the season from the races of the Calendar tab: planned, from today, with a plan goal (not "other"),
        within HORIZON_DAYS, up to the last A race (all of them when there is no A race)."""
        upcoming = sorted(
            (SeasonRace.from_event(e) for e in events
             if (e.get("status") or "planned") == "planned" and e.get("kind") != "other"),
            key=lambda r: r.date)
        upcoming = [r for r in upcoming if today <= r.date <= today + timedelta(days=HORIZON_DAYS)]
        last_a = max((i for i, r in enumerate(upcoming) if r.priority == "A"), default=None)
        return cls(tuple(upcoming if last_a is None else upcoming[:last_a + 1]))

    @classmethod
    def single(cls, race: dict, goal: str | None = None) -> "Season":
        """The season of a 1.x plan: its one race, priority A (goal forced when the plan sets it)."""
        r = SeasonRace.from_event({**race, "priority": "A"})
        if goal and goal != r.goal:
            r = _with_goal(r, goal)
        return cls((r,))


@dataclass(frozen=True)
class _ForcedGoal(SeasonRace):
    forced_goal: str | None = None

    @property
    def goal(self) -> str | None:
        return self.forced_goal


def _with_goal(r: SeasonRace, goal: str) -> SeasonRace:
    """Race whose plan goal is set by the plan (a 1.x plan may prepare a 12 km race as a 10 km)."""
    return _ForcedGoal(**r.__dict__, forced_goal=goal)

