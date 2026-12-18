"""Maintenance dose of the races the plan does not prepare (2.0.0, V2-5.1, proposal § 4.10 a-b).

The plan prepares its A race (the governing goal); a B race of the other family keeps a small specific dose:

- **road B race inside a trail plan**: in each of the 2 weeks before the B race week, the flat quality slot (the
  second quality, else the first) becomes one session at the B race pace;
- **trail B race inside a road plan** (before the A race; a race after the plan's race never acts on it): during the
  DOSE_WEEKS weeks before it (load weeks of the road plan, taper and race week excepted), one easy run per week
  becomes a vertical session holding VERTICAL_SHARE of the trail race's peak weekly D+, and every second week the
  long run is hilly.

Pure functions read by app.plan.generator.
"""

from dataclasses import dataclass, field
from datetime import date

from app.plan import load_channels as lc
from app.plan.trail_goals import is_trail_goal
from app.season.frames import WeekFrame
from app.season.model import SeasonRace

RACE_PACE_WEEKS = (2, 1)  # weeks before the B road race week with one race-pace session
DOSE_WEEKS = 16  # the trail dose covers at most the 16 weeks before the B race
VERTICAL_SHARE = 0.4  # weekly vertical session: 30-50 % of the trail race's peak weekly D+ [assumption]
HILLY_EVERY = 2  # one hilly long run every 2 weeks
HILLY_LONG_SHARE = 0.5  # D+ of the hilly long run, share of the weekly vertical target [assumption]
ROAD_KM = {"5k": 5.0, "10k": 10.0, "half": 21.0975, "marathon": 42.195}
ROAD_GOALS = tuple(ROAD_KM)


@dataclass
class Doses:
    """Week index -> the B race dosed and its target."""

    race_pace: dict[int, SeasonRace] = field(default_factory=dict)  # trail plan: race-pace session of a road B race
    vertical: dict[int, tuple[SeasonRace, int]] = field(default_factory=dict)  # road plan: (trail B race, D+ m)
    hilly_long: dict[int, tuple[SeasonRace, int]] = field(default_factory=dict)  # road plan: (trail B race, D+ m)

    def __bool__(self) -> bool:
        return bool(self.race_pace or self.vertical or self.hilly_long)


def _load_week(frames: list[WeekFrame], g: int, offset: int) -> bool:
    if not offset <= g < len(frames):
        return False
    f = frames[g]
    return f.taper_step is None and not f.race_week and not f.recovery and not f.test


def plan_doses(races: list[dict] | None, goal: str, frames: list[WeekFrame], first_monday: date, offset: int,
               race_date: date | None) -> Doses:
    """Doses of the B races of the season for a plan of `goal` (trail or road)."""
    out = Doses()
    if race_date is None:
        return out
    trail_plan = is_trail_goal(goal)
    for e in sorted(races or [], key=lambda e: e["event_date"]):
        r = SeasonRace.from_event(e)
        if r.priority != "B" or r.goal is None or r.date < first_monday:
            continue
        g = (r.date - first_monday).days // 7 + offset
        if trail_plan and r.goal in ROAD_GOALS and r.date < race_date:
            for k in RACE_PACE_WEEKS:
                if _load_week(frames, g - k, offset):
                    out.race_pace.setdefault(g - k, r)
        elif not trail_plan and is_trail_goal(r.goal) and r.date < race_date:
            weekly = int(round(lc.peak_gain(r.goal, r.gain_m or 0) * VERTICAL_SHARE, -1))
            if weekly <= 0:
                continue
            for k in range(max(g - DOSE_WEEKS, offset), min(g, len(frames))):
                if _load_week(frames, k, offset):
                    out.vertical.setdefault(k, (r, weekly))
                    if (g - k) % HILLY_EVERY == 0:
                        out.hilly_long.setdefault(k, (r, int(round(weekly * HILLY_LONG_SHARE, -1))))
    return out
