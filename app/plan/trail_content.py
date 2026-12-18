"""Trail phase content (2.0.0, V2-3.6, proposal § 4.3).

Which trail structures (`app.workouts.structures`, category "Hills") fill a "Hills" slot of the quality table
(`goal_profile.TRAIL_QUALITY`), by phase and slot, through their domain:
- base: short uphill reps and stair reps (climbing power), next to flat threshold;
- build: uphill reps (short or long), stairs, power hike, next to one flat VO2max session;
- specific: Q1 uphill (long climbs or uphill tempo at race effort); Q2 a descent session when no big descent
  long run falls in the week or the previous one and the last descent session is at least DESCENT_GAP_WEEKS
  old, a power hike otherwise; no descent session inside the descent cut-off
  (`load_channels.descent_cutoff_weeks`). With the big descents of the long runs (every 3 weeks), the legs get a
  descent stimulus every 2-3 weeks;
- taper: short uphill reminders and short power hikes.
When no structure of the wanted domains fits, the slot keeps every "Hills" candidate.

Long-effort instructions by category [assumption, S 45-46, proposal § 4.3]:
- gut training on the long efforts of the specific block (2 h or more): carbohydrate rising from 60 to 90 g/h
  (40-60 g/h for XXS-XS);
- night runs on the longest long efforts: 1 for L, 2 for XL-XXL;
- gear tests (race pack, poles, headlamp, mandatory gear) on the two longest long efforts.
"""

from app.plan import load_channels as lc
from app.plan import tuning
from app.plan.periodization import BASE, DEVELOPMENT, SPECIFIC, TAPER
from app.plan.trail_goals import TRAIL_GOALS

UPHILL, STAIRS, HIKE, DESCENT = "trail_uphill", "trail_stairs", "trail_hike", "trail_descent"
PHASE_DOMAINS = {BASE: (UPHILL, STAIRS), DEVELOPMENT: (UPHILL, STAIRS, HIKE), TAPER: (UPHILL, HIKE)}

GUT_MIN_HOURS = 2.0
GUT_G_PER_H = (60, 90)
GUT_G_PER_H_SHORT = (40, 60)
tuning.provide({"trail_gut_carbs_max": GUT_G_PER_H[1]})
NIGHT_RUNS = {"L": 1, "XL": 2, "XXL": 2}
GEAR_TESTS = 2


DESCENT_GAP_WEEKS = 2


def hills_domains(goal: str, frame, slot: str, big_descent: set[int] | frozenset = frozenset(),
                  last_descent: int | None = None) -> tuple[str, ...] | None:
    """Domains a "Hills" slot ("Q1" / "Q2") draws in the week, or None (no frame). `big_descent`: weeks whose
    long run has a big descent; `last_descent`: index of the last week with a descent session."""
    if frame is None:
        return None
    if frame.phase != SPECIFIC or frame.taper_step is not None:
        return PHASE_DOMAINS.get(frame.phase)
    if slot == "Q1":
        return (UPHILL,)
    near_big = frame.index in big_descent or frame.index - 1 in big_descent
    recent = last_descent is not None and frame.index - last_descent < DESCENT_GAP_WEEKS
    if not near_big and not recent and frame.weeks_to_race >= lc.descent_cutoff_weeks(goal):
        return (DESCENT,)
    return (HIKE,)


def filter_hills(found: list[dict], domains: tuple[str, ...] | None) -> list[dict]:
    """Candidates whose "Hills" part is restricted to the domains (unchanged when none fits)."""
    if not domains:
        return found
    hills = [w for w in found if w.get("category") == "Hills"]
    keep = [w for w in hills if w.get("domain") in domains]
    if not keep:
        return found
    return [w for w in found if w.get("category") != "Hills"] + keep


def long_notes(goal: str, frames, hours: list[float | None]) -> dict[int, list[str]]:
    """Instructions added to the long effort of a week: {week index: [sentence...]}."""
    trail = TRAIL_GOALS[goal]
    specific = [f.index for f in frames if f.phase == SPECIFIC and f.taper_step is None
                and f.index < len(hours) and hours[f.index]]
    notes: dict[int, list[str]] = {}
    gut = [g for g in specific if hours[g] >= GUT_MIN_HOURS]
    lo, hi = GUT_G_PER_H_SHORT if trail.reference == "half" else (GUT_G_PER_H[0], tuning.get("trail_gut_carbs_max"))
    lo = min(lo, hi)
    for i, g in enumerate(gut):
        grams = round((lo + (hi - lo) * i / max(len(gut) - 1, 1)) / 5) * 5
        notes.setdefault(g, []).append(f"Gut training: about {grams} g of carbohydrate per hour, as on race day.")
    longest = sorted(specific, key=lambda g: (-hours[g], g))
    for g in sorted(longest[:NIGHT_RUNS.get(trail.category, 0)]):
        notes.setdefault(g, []).append("Night run: start before dawn or finish after dark (headlamp, night pace).")
    for g in sorted(longest[:GEAR_TESTS]):
        notes.setdefault(g, []).append("Gear test: race pack, poles, headlamp and mandatory gear.")
    return notes
