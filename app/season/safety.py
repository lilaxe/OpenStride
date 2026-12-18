"""Safety gates of trail goals (2.0.0, ticket V2-5.4, proposal § 4.8).

Warnings and suggestions only: the athlete keeps the decision and the plan is always built.

- XL-XXL goal: needs a finished L race, or a finished race of 80 km or more, within 24 months; otherwise "not
  recommended" with a stepping-stone suggestion (an M or L race first).
- L goal: needs a finished S or M race within 24 months (larger finished races count as well); otherwise a stepping
  stone.
- XL-XXL A races: more than 2 within 12 months is flagged.
- Race week: generic mandatory-gear checklist (the race rules prevail) and, for XL-XXL, a medical-clearance prompt.

Pure functions on the trail outings of `app.fitness.trail_history` and on season races; no database.
"""

from datetime import date, timedelta

from app.season.model import SeasonRace

EXPERIENCE_MONTHS = 24
LONG_RACE_KM = 80.0  # a finished race of this distance counts as long-distance experience for XL-XXL
XL_CATEGORIES = ("XL", "XXL")
XL_A_RACES_PER_YEAR = 2
_ORDER = ("XXS", "XS", "S", "M", "L", "XL", "XXL")

# [assumption] generic trail list, from the usual race rules (UTMB-type events); the rules of the race prevail
GEAR_CHECKLIST = (
    "Mobile phone (charged, race number saved)",
    "Survival (space) blanket",
    "Whistle",
    "Water reserve (minimum set by the race)",
    "Food reserve",
    "Waterproof jacket with hood",
    "Headlamp and spare batteries (night sections)",
    "Cup (no cups at the aid stations)",
    "Identity document and race number",
)
GEAR_NOTE = "Generic list: the rules of the race prevail (check its mandatory-gear list and weather-dependent items)."
MEDICAL_PROMPT = {
    "text": "Medical check-up before an XL-XXL race: discuss with a physician the risks of long efforts (heat illness, "
            "exercise-associated hyponatremia, acute kidney injury, cardiac history).",
    "risks": ["heat", "hyponatremia", "kidney"],
}


def _rank(category: str | None) -> int:
    return _ORDER.index(category) if category in _ORDER else -1


def _gate(kind: str, message: str, suggestion: str | None = None, **extra) -> dict:
    return {"kind": kind, "level": "warning", "message": message, "suggestion": suggestion, **extra}


def experience_gate(category: str | None, outings: list[dict], today: date) -> dict | None:
    """Warning when the goal's category lacks the experience of § 4.8; None when met or for another category.
    `outings`: trail outings of the history; only races (finished, linked to an activity) count."""
    since = (today - timedelta(days=round(EXPERIENCE_MONTHS * 30.4))).isoformat()
    recent = [o for o in outings if o.get("race") and o["date"] >= since]
    if category in XL_CATEGORIES:
        if any(o.get("category") == "L" or (o.get("km") or 0) >= LONG_RACE_KM for o in recent):
            return None
        return _gate("experience", f"{category} goal not recommended: no finished L race or race of {LONG_RACE_KM:.0f} km "
                     f"or more in the last {EXPERIENCE_MONTHS} months.",
                     "Stepping stone: run an M or L trail race first, then this goal.", category=category)
    if category == "L":
        if any(_rank(o.get("category")) >= _rank("S") for o in recent):
            return None
        return _gate("experience", f"L goal not recommended: no finished S or M trail race in the last {EXPERIENCE_MONTHS} months.",
                     "Stepping stone: run an S or M trail race first, then this goal.", category=category)
    return None


def xl_a_race_gate(races: list[SeasonRace]) -> dict | None:
    """Warning when more than XL_A_RACES_PER_YEAR XL-XXL A races fall within 12 months (first window found)."""
    kept = sorted((r for r in races if r.priority == "A" and r.category in XL_CATEGORIES), key=lambda r: r.date)
    for i, first in enumerate(kept):
        window = [r for r in kept[i:] if r.date < first.date + timedelta(days=365)]
        if len(window) > XL_A_RACES_PER_YEAR:
            return _gate("xl_a_races", f"{len(window)} XL-XXL A races within 12 months (more than {XL_A_RACES_PER_YEAR}).",
                         "Downgrade one of them to a B race, or drop one.",
                         races=[r.name for r in window], race_ids=[r.id for r in window])
    return None


def race_week(category: str | None) -> dict:
    """Checklist of the race week of a trail goal; the medical prompt for XL-XXL."""
    return {"gear": list(GEAR_CHECKLIST), "gear_note": GEAR_NOTE,
            "medical": dict(MEDICAL_PROMPT) if category in XL_CATEGORIES else None}


def safety(category: str | None, outings: list[dict], races: list[SeasonRace], today: date) -> dict:
    """Safety block of a trail plan: gates (possibly empty) and race-week checklist."""
    gates = [g for g in (experience_gate(category, outings, today), xl_a_race_gate(races)) if g]
    return {"category": category, "gates": gates, "race_week": race_week(category)}
