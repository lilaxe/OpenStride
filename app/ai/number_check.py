"""Figures of an AI answer checked against the facts the model was given: a number absent from them, given there in another
unit ("72 bpm" for 72 % of easy running) or over another period ("51 km over the last 4 weeks" for the last 7 days) is a
sign of invention or of a mix-up, and the answer is refused."""

import re

# Integers <= 10 (number of workouts, of weeks...) are tolerated in the generated
# text; above that, every number must come from the facts given to the model.
FREE_NUMBER_MAX = 10

_NUMBER = re.compile(r"\d+(?:[.,]\d+)?")
# unit written after a number, the longest first ("km/h" before "km")
_UNITS = (("%", r"%|per ?cent\b"), ("km/h", r"km ?/ ?h\b|kph\b"), ("min/km", r"min(?:utes)? ?/ ?km\b|min(?:utes)? per km\b"),
          ("s/km", r"s(?:ec)? ?/ ?km\b"), ("bpm", r"bpm\b"), ("km", r"km\b|kilomet"), ("min", r"min(?:utes?)?\b"),
          ("days", r"days?\b"), ("weeks", r"weeks?\b|wk\b"), ("months", r"months?\b"))
_UNIT_AFTER = re.compile(r"[ \u00a0\u202f-]?(?:" + "|".join(f"({p})" for _, p in _UNITS) + ")", re.I)
# unit of a fact, read in its key ("easy_pct", "days_left"); "change_4_weeks" names a period, not the unit of the value
_KEY_UNITS = (("%", r"_pct"), ("km/h", r"km_h"), ("min/km", r"min_km"), ("km", r"(?:^|_)km(?:_|$)"), ("min", r"_min$"),
              ("days", r"(?<!\d_)days"), ("weeks", r"(?<!\d_)weeks"))
_ANY = ""  # number whose unit is not known: accepted with any


def _quantities(text: str) -> list[tuple[str, str]]:
    """(number, unit) pairs of a text, decimal comma normalised to a point; unit _ANY when none is written."""
    out = []
    for m in _NUMBER.finditer(text):
        out.append((m.group().replace(",", "."), _unit_after(text, m.end())))
    return out


def _unit_after(text: str, end: int) -> str:
    """Unit written after a number ending at `end`, _ANY without one."""
    unit = _UNIT_AFTER.match(text, end)
    return _UNITS[unit.lastindex - 1][0] if unit else _ANY


def _fact_units(facts, key: str = "", inherited: str = _ANY) -> dict[str, set[str]]:
    """Units each number of the facts is given in: written after it, otherwise named by its key."""
    out: dict[str, set[str]] = {}

    def add(pairs):
        for n, unit in pairs:
            out.setdefault(n, set()).add(unit)

    own = next((u for u, p in _KEY_UNITS if re.search(p, key)), inherited)
    if isinstance(facts, dict):
        for k, v in facts.items():
            add((n, _ANY) for n, _ in _quantities(str(k)))
            for n, units in _fact_units(v, str(k), own).items():
                out.setdefault(n, set()).update(units)
    elif isinstance(facts, list):
        for v in facts:
            for n, units in _fact_units(v, key, inherited).items():
                out.setdefault(n, set()).update(units)
    elif facts is not None and not isinstance(facts, bool):
        add((n, unit or own) for n, unit in _quantities(str(facts)))
    return out


# --- Periods: how long a figure covers, in days -------------------------------------------------------------------

_SPAN = {"day": 1, "week": 7, "month": 30, "year": 365}
_COUNT = {"two": 2, "three": 3, "four": 4, "six": 6, "eight": 8, "twelve": 12}
_WHEN = re.compile(
    r"\b(?:(?:over|in|during|for|across|within|of)\s+)?(?:the\s+)?(?:(?:last|past|previous)\s+)?(?P<n>\d+|" + "|".join(_COUNT)
    + r")[ -](?P<unit>day|week|month|year)s?\b(?!\s*(?:ago|left|to go|before|away|until|out|of rest))"
    r"|\b(?:per|a|each|every|this|last|past|previous)\s+(?P<one>week|month|year)\b|\b(?P<adverb>week|month)ly\b"
    r"|/\s?(?P<slash>wk|week)\b", re.I)
_KEY_PERIOD = re.compile(r"(?:last|change)_(\d+)_(day|week)s|vs_previous_(week)")
_TIME_UNITS = ("days", "weeks", "months")
_AVERAGE = re.compile(r"\b(?:averag|mean\b|typical)", re.I)
# the same period said in two ways: 4 weeks and a month, 12 weeks and 3 months
_SAME_PERIOD = 0.12


def _span(m: re.Match) -> float | None:
    """Days of a period expression; None for a duration that is not one ("2 days of rest")."""
    one = m["one"] or m["adverb"] or m["slash"]
    if one:
        return _SPAN["week" if one.lower() == "wk" else one.lower()]
    named = re.match(r"(?:over|in|during|for|across|within|the|last|past|previous)\b", m.group(), re.I)
    if not named and "-" not in m.group():
        return None
    n = _COUNT.get(m["n"].lower()) or int(m["n"])
    return n * _SPAN[m["unit"].lower()] or None


def _dated(text: str) -> list[tuple[str, str, float | None]]:
    """(number, unit, period in days or None) of a text. In a sentence, a period belongs to the figure just before it
    ("51 km in the last 7 days"), otherwise to the one just after ("Over the last 4 weeks, 46 km")."""
    out = []
    for sentence in re.split(r"(?<=[.!?;])\s+", text):
        periods = [(m.start(), m.end(), days) for m in _WHEN.finditer(sentence) if (days := _span(m))]
        figures = [(m.start(), m.group().replace(",", "."), unit) for m in _NUMBER.finditer(sentence)
                   if not any(a <= m.start() < b for a, b, _ in periods)
                   for unit in [_unit_after(sentence, m.end())]]
        marks = sorted([(a, None, days) for a, _, days in periods] + [(at, (n, unit), None) for at, n, unit in figures], key=lambda x: x[0])
        free = [True] * len(marks)
        found: dict[int, float | None] = {}
        for i, (_, figure, _) in enumerate(marks):
            if figure and i + 1 < len(marks) and marks[i + 1][1] is None:
                found[i], free[i + 1] = marks[i + 1][2], False
        for i, (_, figure, _) in enumerate(marks):
            if figure and i not in found and i and marks[i - 1][1] is None and free[i - 1]:
                found[i] = marks[i - 1][2]
        loose = bool(_AVERAGE.search(sentence))  # "46 km on average over 4 weeks": a weekly figure
        out += [(*figure, None if loose else found.get(i)) for i, (_, figure, _) in enumerate(marks) if figure]
    return out


def _fact_periods(facts, key: str = "", inherited: float | None = None) -> dict[tuple[str, str], set[float | None]]:
    """Periods the figures of the facts cover, by number and unit; None for a figure without one. A figure repeated in
    `strengths` / `weaknesses` without its period counts for nothing here."""
    out: dict[tuple[str, str], set[float | None]] = {}
    named = _KEY_PERIOD.search(key)
    period = _SPAN[named[2] or named[3]] * int(named[1] or 1) if named else inherited
    if isinstance(facts, dict):
        parts = [_fact_periods(v, str(k), _own_period(facts, str(k)) or period) for k, v in facts.items()]
    elif isinstance(facts, list):
        parts = [_fact_periods(v, key, period) for v in facts]
    elif facts is None or isinstance(facts, bool):
        parts = []
    else:
        unit = next((u for u, p in _KEY_UNITS if re.search(p, key)), _ANY)
        parts = [{(n, u or unit): {days or period}} for n, u, days in _dated(str(facts))
                 if days or period or key not in ("strengths", "weaknesses")]
    for part in parts:
        for figure, days in part.items():
            out.setdefault(figure, set()).update(days)
    return out


def _own_period(facts: dict, key: str) -> float | None:
    """The intensity distribution covers the period of the analysis."""
    return facts["period_weeks"] * 7 if key == "intensity_distribution_pct" and facts.get("period_weeks") else None


def _other_period(figure: tuple[str, str], days: float, known: dict) -> bool:
    """The facts give this figure, always over another period than `days`."""
    n, unit = figure
    given = {d for (m, u), periods in known.items() if m == n and (u == unit or _ANY in (u, unit)) for d in periods}
    return bool(given) and None not in given and not any(abs(days - d) <= _SAME_PERIOD * max(days, d) for d in given)


def _period_text(days: float) -> str:
    return f"{days / 7:.0f} week{'s' if days >= 14 else ''}" if days % 7 == 0 else f"{days:.0f} days"


# --- Check --------------------------------------------------------------------------------------------------------

def unsupported_numbers(output: dict, facts: dict, principles: str = "") -> list[str]:
    """Figures of the generated text the facts do not support (see header), small integers apart. `principles`: text whose
    reference numbers are allowed too (80 %, 10 %...)."""
    known = _fact_units(facts)
    for n, unit in _quantities(principles):
        known.setdefault(n, set()).add(unit)
    free = {n for n, _ in _quantities(principles)}
    periods = _fact_periods(facts)
    text = " ".join(s if s.rstrip().endswith((".", "!", "?")) else f"{s}."
                    for s in [output["analysis"], output["weekly_advice"], *output["priorities"]] if s.strip())
    bad = set()
    for n, unit, days in _dated(text):
        if "." not in n and int(n) <= FREE_NUMBER_MAX:
            continue
        units = known.get(n)
        if units is None:
            bad.add(n)
        elif unit != _ANY and _ANY not in units and unit not in units:
            bad.add(f"{n} {unit}")
        elif days and n not in free and unit not in _TIME_UNITS and _other_period((n, unit), days, periods):
            bad.add(f"{n}{f' {unit}' if unit else ''} over {_period_text(days)}")
    return sorted(bad)
