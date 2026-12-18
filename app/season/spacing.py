"""Spacing between the races of a season (2.0.0, ticket V2-2.4, proposal § 4.2).

After a race, the body needs days without intensity, then easy-only days, before the next block can build; the
next A or B race needs a minimum gap. The table below gives these per class of the race just run [assumption,
from the proposal sources S 21, S 23, S 31, S 33, S 55: Pfitzinger, Daniels, trail coaching guides].

The check reports conflicts with three suggestions (downgrade the earlier race, run the later one for the finish,
drop one race). It never changes a race: the athlete decides (proposal decision 3).
"""

from dataclasses import dataclass
from datetime import date, timedelta

from app.season.model import Season, SeasonRace


@dataclass(frozen=True)
class Spacing:
    """Recovery after a race of one class: days without intensity, weeks of easy running only, minimum gap
    (weeks, range lo-hi) before the next B race and before the next A race."""

    label: str
    no_intensity_days: tuple[int, int]
    easy_weeks: tuple[float, float]
    gap_b_weeks: tuple[float, float]
    gap_a_weeks: tuple[float, float]
    per_year_max: int | None = None


SPACING = {
    "short": Spacing("10 km / half", (3, 5), (1, 1), (2, 2), (4, 4)),
    "marathon": Spacing("Marathon / trail XS-S", (10, 14), (2, 2), (4, 4), (6, 8)),
    "M": Spacing("Trail M", (14, 14), (2, 3), (5, 6), (8, 10)),
    "L": Spacing("Trail L", (14, 21), (3, 3), (6, 8), (10, 12)),
    "XL": Spacing("Trail XL-XXL", (21, 28), (3, 4), (8, 10), (12, 16), per_year_max=2),
}
B_RACE_RELIEF_WEEKS = 1  # a B race (mini-taper, no full peak) shortens the gap it needs by one week [assumption]
A_RACES_PER_YEAR_WARN = 2  # more than 2 A races in 12 months: warning (at most 3 advised, proposal § 4.1)
A_RACES_PER_YEAR_MAX = 3


def spacing_class(race: SeasonRace) -> str:
    """Row of the spacing table of a race."""
    if race.kind == "trail":
        cat = race.category or "XXS"
        return {"XXS": "marathon", "XS": "marathon", "S": "marathon", "M": "M", "L": "L"}.get(cat, "XL")
    return "marathon" if (race.distance_km or 0) > 25 else "short"


def spacing_of(race: SeasonRace) -> Spacing:
    return SPACING[spacing_class(race)]


@dataclass(frozen=True)
class Conflict:
    """Two races too close, or a count of races beyond the advised one, with the changes the athlete may make."""

    kind: str  # "gap" / "a_races" / "per_year"
    level: str  # "short": below the table; "tight": inside its range (lower edge)
    races: tuple[SeasonRace, ...]
    gap_weeks: float | None
    needed_weeks: tuple[float, float] | None
    suggestions: tuple[dict, ...]

    def to_dict(self) -> dict:
        return {"kind": self.kind, "level": self.level, "race_ids": [r.id for r in self.races],
                "races": [r.name for r in self.races], "gap_weeks": self.gap_weeks,
                "needed_weeks": list(self.needed_weeks) if self.needed_weeks else None,
                "suggestions": list(self.suggestions)}


_DOWN = {"A": "B", "B": "C"}


def _suggestions(earlier: SeasonRace, later: SeasonRace) -> tuple[dict, ...]:
    """Downgrade the earlier race, run the later one for the finish, drop one of them."""
    out = []
    if earlier.priority in _DOWN:
        out.append({"action": "downgrade", "race_id": earlier.id, "race": earlier.name,
                    "priority": _DOWN[earlier.priority]})
    out.append({"action": "finish", "race_id": later.id, "race": later.name})
    out.append({"action": "drop", "race_ids": [earlier.id, later.id], "races": [earlier.name, later.name]})
    return tuple(out)


def transition_end(race: SeasonRace) -> date:
    """First Monday after the transition that follows a race: the easy-only weeks of its spacing row (lower edge)
    counted from the race date. A plan for a later A race, more than a macrocycle away, starts then."""
    end = race.date + timedelta(weeks=spacing_of(race).easy_weeks[0])
    return end + timedelta(days=-end.weekday() % 7)


def needed_gap(earlier: SeasonRace, later: SeasonRace) -> tuple[float, float] | None:
    """Minimum gap (weeks, lo-hi) between two races; None when the table sets none (earlier or later race C)."""
    if earlier.priority == "C" or later.priority not in ("A", "B"):
        return None
    lo, hi = spacing_of(earlier).gap_a_weeks if later.priority == "A" else spacing_of(earlier).gap_b_weeks
    relief = B_RACE_RELIEF_WEEKS if earlier.priority == "B" else 0
    return lo - relief, hi - relief


def check(season: Season) -> list[Conflict]:
    """Conflicts of a season: each A / B race against the A / B races after it, then the counts of A races and
    of XL-XXL trail races over 12 months."""
    races = list(season.races)
    out: list[Conflict] = []
    for i, earlier in enumerate(races):
        for later in races[i + 1:]:
            needed = needed_gap(earlier, later)
            if needed is None:
                continue
            gap = (later.date - earlier.date).days / 7
            if gap < needed[1]:
                out.append(Conflict("gap", "short" if gap < needed[0] else "tight", (earlier, later), round(gap, 1),
                                    needed, _suggestions(earlier, later)))
    out += _count_conflicts(races, lambda r: r.priority == "A", A_RACES_PER_YEAR_WARN, A_RACES_PER_YEAR_MAX, "a_races")
    per_year = SPACING["XL"].per_year_max
    out += _count_conflicts(races, lambda r: spacing_class(r) == "XL", per_year, per_year, "per_year")
    return out


def _count_conflicts(races, keep, warn: int, cap: int, kind: str) -> list[Conflict]:
    """More than `warn` kept races within 12 months: "tight"; more than `cap`: "short". One report per window
    start."""
    kept = [r for r in races if keep(r)]
    for i, first in enumerate(kept):
        window = tuple(r for r in kept[i:] if r.date < first.date + timedelta(days=365))
        if len(window) > warn:
            level = "short" if len(window) > cap else "tight"
            sugg = tuple({"action": "downgrade", "race_id": r.id, "race": r.name, "priority": "B"} for r in window)
            return [Conflict(kind, level, window, None, None, sugg)]
    return []
