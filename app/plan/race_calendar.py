"""Dated workouts and test races of a plan, and the easy days they ask for around them (app.plan.generator)."""

from dataclasses import dataclass
from datetime import date, timedelta

from app.plan import season_races as sr
from app.plan.goal_profile import GoalProfile, goal_profile
from app.plan.road_goals import RoadGoal
from app.season.frames import WeekFrame, governing_race_date

# Hard dated workouts: the day before and the day after, a hard template workout becomes an easy run
# (long run moved one day earlier if possible). The short pace reminders are not included.
DATED_HARD = ("long", "taper_quality")
HARD_SLOTS = ("Q1", "Q2", "Q3", "L", "T")  # Q3: 3rd quality set by the setting (never in a template)


@dataclass(frozen=True)
class RaceCalendar:
    """Calendar of the last days before the governing race of the frames (marathon constants or short road
    race table): dated workouts placed from the race date, whatever the race day of the week."""

    race_date: date | None
    road: RoadGoal | None
    profile: GoalProfile | None  # rules of the governing goal (None without a race)
    first_monday: date
    offset: int
    last: int
    hard_dates: frozenset[date]  # dates of the hard dated workouts
    # dated long runs falling in the calendar week following the one whose content they take
    # (race from Monday to Wednesday): original weeks without a long run
    moved_long: frozenset[int]
    side: tuple = ()  # B / C races of the season (app.plan.season_races.SideRace)
    no_long: bool = False  # plan without long runs: no dated long run either

    @classmethod
    def build(cls, frames: list[WeekFrame], road: RoadGoal | None, first_monday: date, offset: int, side: tuple = (),
              no_long: bool = False):
        race_date, last = governing_race_date(frames), len(frames) - 1
        profile = goal_profile(frames[-1].goal) if race_date else None
        hard_dates: set[date] = set()
        moved_long: set[int] = set()
        if race_date is not None:
            for j, (_, name) in profile.race_days.items():
                if name == "long" and no_long:
                    continue
                day = race_date - timedelta(days=j)
                if name in DATED_HARD:
                    hard_dates.add(day)
                if name == "long" and (day - first_monday).days // 7 + offset != last - j // 7:
                    moved_long.add(last - j // 7)
        return cls(race_date, road, profile, first_monday, offset, last, frozenset(hard_dates), frozenset(moved_long),
                   side, no_long)

    def near_hard(self, day: date) -> bool:
        return day - timedelta(days=1) in self.hard_dates or day + timedelta(days=1) in self.hard_dates

    def spread_hard_days(self, slots: dict[int, str], specials: dict[int, str], monday: date) -> None:
        """Hard template workout the day before or after a hard dated workout (race on a
        weekday): the long run is moved one day earlier if that day is free or an easy run and
        has no neighbouring hard workout, otherwise the workout becomes an easy run (frequency kept)."""
        for d in sorted(slots):
            kind = slots[d]
            if d in specials or kind not in HARD_SLOTS or not self.near_hard(monday + timedelta(days=d)):
                continue
            prev = d - 1
            if (kind in ("L", "T") and prev >= 0 and prev not in specials and slots.get(prev, "E") == "E"
                    and slots.get(prev - 1) not in HARD_SLOTS
                    and not self.near_hard(monday + timedelta(days=prev))):
                if prev in slots:  # swap with the easy run of the day before
                    slots[d] = "E"
                else:
                    slots.pop(d)
                slots[prev] = kind
            else:
                slots[d] = "E"

    def week_slots(self, monday: date, template: dict[int, str], test) -> tuple[dict[int, str], dict[int, str]]:
        """Running days of the week (template) and workouts of the last days, counted in
        days before the race (`race_days`) whatever the race day. Short road race:
        a removed template workout becomes an easy run (frequency kept, Bosquet 2007)."""
        slots = {d: ("T" if k == "L" and test else k) for d, k in template.items()}
        if self.side:  # before the race test: a maintenance (transition) week holds races too
            slots = sr.adjust_slots(slots, monday, list(self.side), self.road is not None)
        if self.race_date is None:
            return slots, {}
        before = dict(slots)
        specials, added = self._dated_workouts(slots, monday)
        self._swap_long_day(slots, specials, before, monday)
        # dated workout on a rest day of the template (race on a Saturday: D-14 / D-7 long
        # run): it replaces the easy run farthest from the hard days, the number of runs is kept
        for _ in range(added):
            easy = [e for e, k in slots.items() if k == "E" and e not in specials]
            if easy and len(slots) > len(template):
                hard = [h for h, k in slots.items() if k not in ("E", "S") or h in specials]
                slots.pop(max(easy, key=lambda e: min((abs(e - h) for h in hard if h != e), default=7)))
        self.spread_hard_days(slots, specials, monday)
        if self.road and "taper_quality" in specials.values():
            # week of the last dated specific workout (half run at the start of the week):
            # no extra 2nd quality, otherwise up to 3 hard workouts in the 1st taper week
            for d, k in slots.items():
                if k == "Q2" and d not in specials:
                    slots[d] = "E"
        return slots, specials

    def _dated_workouts(self, slots: dict[int, str], monday: date) -> tuple[dict[int, str], int]:
        """Hard workouts too close to the race removed, dated workouts of the last days placed (`slots` changed in place).
        Returns the dated workouts by day and how many fall on a rest day of the template."""
        profile, specials, added = self.profile, {}, 0
        for d in range(7):
            j = (self.race_date - (monday + timedelta(days=d))).days
            kind = slots.get(d)
            if j <= 1 or (kind in ("Q1", "Q2") and j <= profile.quality_free_days) or (kind in ("L", "T") and j <= profile.long_free_days):
                if self.road and j > 1 and kind:
                    slots[d] = "E"
                else:
                    slots.pop(d, None)
            if j in profile.race_days and not (self.no_long and profile.race_days[j][1] == "long"):
                added += int(j > 1 and d not in slots)
                slots[d], specials[d] = profile.race_days[j]
        return specials, added

    def _swap_long_day(self, slots: dict[int, str], specials: dict[int, str], before: dict[int, str], monday: date) -> None:
        """Dated long run on the day of an easy run, not on the long-run day of the template (long run on Saturday, race on
        a Sunday): the two swap, the number of runs is kept."""
        freed = [d for d, k in before.items() if k in ("L", "T") and d not in slots
                 and (self.race_date - (monday + timedelta(days=d))).days > 1]
        for _ in [d for d, name in specials.items() if name == "long" and before.get(d) == "E"][:len(freed)]:
            slots[freed.pop()] = "E"
