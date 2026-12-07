"""Additional workouts of the week: strength training and optional bike rides.

- Strength: 2 workouts per week (7Running: 2-3 × 15-20 min), 1 during the taper, none in race
  week; never on the day of nor the day before the long run, preferably a day without a hard
  workout (easy run or rest: the Monday after the long run is fine), then a day that does not
  precede a hard workout; at least one day apart between two workouts.
- Bike: completes the target training time on days without running, never the day before
  the long run, first the days that do not precede a hard workout. Strength is placed
  first and counts towards the budget.
"""

from app.plan.bike import endurance_ride
from app.strength.library import SESSIONS as STRENGTH_SESSIONS

RIDE_MIN_MIN, RIDE_MAX_WEEKDAY_MIN, RIDE_MAX_WEEKEND_MIN = 45, 90, 150
HARD_KINDS = ("Q1", "Q2", "Q3", "L", "T")

PHASE_STRENGTH = {
    "base": ["leg-strength", "runner-prevention"],
    "build": ["leg-strength", "core-mcgill"],
    "specific": ["runner-prevention", "core-mcgill"],
    "taper": ["runner-prevention"],
    "maintenance": ["leg-strength", "runner-prevention"],
}

_STRENGTH_BY_ID = {s["id"]: s for s in STRENGTH_SESSIONS}


def strength_view(session_id: str) -> dict:
    s = _STRENGTH_BY_ID[session_id]
    return {"kind": "S", "id": s["id"], "name": s["name"], "total_text": f"≈ {s['duration_min']} min",
            "total_s": s["duration_min"] * 60}


def add_strength(days: dict[int, list[dict]], slots: dict[int, str], phase: str, count: int) -> None:
    """Add up to `count` strength workouts of the phase (see header)."""
    sessions = PHASE_STRENGTH.get(phase, [])[:count]
    if not sessions:
        return
    hard = {d for d, k in slots.items() if k in HARD_KINDS}
    long_days = {d for d, k in slots.items() if k in ("L", "T")}
    candidates = [d for d in range(7) if d not in long_days and (d + 1) % 7 not in long_days]
    candidates.sort(key=lambda d: (d in hard, (d + 1) % 7 in hard, d))
    picked: list[int] = []
    for d in candidates:
        if len(picked) < len(sessions) and all(abs(d - p) > 1 for p in picked):
            picked.append(d)
    for d, sid in zip(sorted(picked), sessions, strict=False):  # fewer possible days than workouts
        days[d].append(strength_view(sid))


def add_rides(days: dict[int, list[dict]], slots: dict[int, str], budget_s: float) -> None:
    """Complete the week with endurance bike rides up to the target time (see header)."""
    hard = {d for d, k in slots.items() if k in HARD_KINDS}
    long_days = {d for d, k in slots.items() if k in ("L", "T")}
    remaining = budget_s - sum(s.get("total_s", 0) for items in days.values() for s in items)
    free = [d for d in range(7) if not any(s.get("total_km") for s in days[d]) and (d + 1) % 7 not in long_days
            and not any(s["kind"] == "V" for s in days[d])]
    free.sort(key=lambda d: ((d + 1) % 7 in hard, d < 5))
    for d in free:
        if remaining < RIDE_MIN_MIN * 60:
            break
        cap = RIDE_MAX_WEEKEND_MIN if d >= 5 else RIDE_MAX_WEEKDAY_MIN
        minutes = int(min(remaining / 60, cap) // 15 * 15)
        if minutes < RIDE_MIN_MIN:
            break
        ride = endurance_ride(minutes)
        days[d].append({"kind": "V", "id": f"ride-{d}", "name": ride["name"], "total_text": ride["total_text"],
                        "total_km": 0, "total_s": ride["total_s"], "steps": ride["steps"],
                        "description": "Optional, if time allows: endurance ride to "
                                       "complete the week's training time."})
        remaining -= ride["total_s"]
