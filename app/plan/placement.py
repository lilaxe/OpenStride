"""Additional workouts of the week: strength training and optional bike rides.

- Strength: 2 workouts per week by default (7Running: 2-3 × 15-20 min), 1 to 3 on request, 1 during the taper, none
  in race week. Days chosen by the user come first, whatever the runs around them; the others are placed: never on the day of nor the day before the long run, preferably a day without a hard
  workout (easy run or rest: the Monday after the long run is fine), then a day that does not
  precede a hard workout; at least one day apart between two workouts.
- Bike: completes the target training time on days without running, never the day before
  the long run, first the days that do not precede a hard workout. Strength is placed
  first and counts towards the budget.
- Trail plan: same number of workouts, trail muscular endurance in build and specific, on the day furthest from the
  next hard run (soreness of up to 2 days). A week that places less than 80 % of its D+ gets the climbing circuit
  instead (`add_climbing_circuits`), whose climbing work is shown but never counted in the D+.
"""

from app.plan.bike import endurance_ride
from app.strength import vertical as sv
from app.strength.library import EXERCISES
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

# trail: heavy strength first, then muscular endurance; the leg workout comes first in each list [inference]
TRAIL_ENDURANCE_ID = "trail-muscular-endurance"
TRAIL_PHASE_STRENGTH = {
    **PHASE_STRENGTH,
    "build": [TRAIL_ENDURANCE_ID, "core-mcgill"],
    "specific": [TRAIL_ENDURANCE_ID, "core-mcgill"],
}
STRENGTH_PER_WEEK, STRENGTH_MAX = 2, 3
THIRD_STRENGTH = ("hips-glutes", "feet-calves")  # 3rd workout of a week: short, no heavy legs
CIRCUIT_PHASES = ("build", "specific")
STEP_DOWN_BELOW = 0.5  # week placing less than half of its D+: step-downs at the end of the circuit [assumption]
STEP_DOWN_MIN = 5

_STRENGTH_BY_ID = {s["id"]: s for s in STRENGTH_SESSIONS}
_EXERCISE_NAMES = {e["id"]: e["name"] for e in EXERCISES}


def strength_view(session_id: str) -> dict:
    s = _STRENGTH_BY_ID[session_id]
    return {"kind": "S", "id": s["id"], "name": s["name"], "total_text": f"≈ {s['duration_min']} min",
            "total_s": s["duration_min"] * 60}


def trail_strength_view(session_id: str) -> dict:
    """Strength workout of a trail plan, with its content (shown in the workout window)."""
    s = _STRENGTH_BY_ID[session_id]
    return {**strength_view(session_id), "description": f"{s['description']} {s['format']}",
            "steps": [{"label": _EXERCISE_NAMES[ex], "text": dose, "note": None} for ex, dose in s["items"]]}


def circuit_view(number: int, missing_m: int, step_downs: bool = False) -> dict:
    """The `number`-th climbing circuit of the plan, for a week that lacks `missing_m` of D+; `step_downs`: braking
    work added at the end."""
    c = sv.circuit(number)
    load = f", with about {round(c['load'] * 100)} % of your body weight (vest, backpack)" if c["load"] else ", body weight only"
    two_legs = ("squat-jump", "eccentric-squat")
    minutes = c["duration_min"] + (STEP_DOWN_MIN if step_downs else 0)
    return {"kind": "S", "id": sv.CIRCUIT_ID, "name": _STRENGTH_BY_ID[sv.CIRCUIT_ID]["name"],
            "total_text": f"≈ {minutes} min", "total_s": minutes * 60, "climb_work_m": c["climb_m"],
            "description": f"Your usual days leave about {missing_m} m of D+ missing this week. {c['sets']} sets per exercise{load}: about "
                           f"{c['climb_m']} m of climbing work for the legs. It trains the climbing muscles and does not "
                           "count in the D+ of the week. 60 s between sets, 2 min between exercises; stop on any joint pain.",
            "steps": [{"label": _EXERCISE_NAMES[ex],
                       "text": f"{c['sets']} × {sv.CIRCUIT_REPS}" + ("" if ex in two_legs else " per leg"), "note": None}
                      for ex in c["exercises"]]
            + ([{"label": _EXERCISE_NAMES["step-down"], "text": "3 × 8 per leg, 3-4 s down", "note": "for the descents"}]
               if step_downs else [])}


def add_climbing_circuits(weeks: list[dict], threshold: float) -> None:
    """Trail plan with a terrain profile: in the build and specific weeks whose D+ is placed below `threshold`, the
    muscular-endurance workout becomes the climbing circuit, harder each time. Not in a recovery, race, test, trip or
    back-to-back week (legs already loaded). Changes the weeks in place."""
    number = 0
    for w in weeks:
        v = w.get("vertical") or {}
        sessions = [s for d in w["days"] for s in d["sessions"]]
        if (w["phase"] not in CIRCUIT_PHASES or v.get("coverage", 1.0) >= threshold or w.get("recovery_week")
                or w.get("race_week") or w.get("test") or any(s.get("trip") or s.get("b2b") or s["kind"] in ("T", "R") for s in sessions)):
            continue
        s = next((s for s in sessions if s["kind"] == "S" and s["id"] == TRAIL_ENDURANCE_ID), None)
        if s:
            number += 1
            s.clear()
            s.update(circuit_view(number, v["gain_m"] - v["placed_m"], step_downs=v["coverage"] < STEP_DOWN_BELOW))


def add_strength(days: dict[int, list[dict]], slots: dict[int, str], phase: str, count: int, trail: bool = False,
                 chosen: list[int] | None = None) -> None:
    """Add up to `count` strength workouts of the phase, on the days `chosen` first (see header)."""
    sessions = (TRAIL_PHASE_STRENGTH if trail else PHASE_STRENGTH).get(phase, [])
    if not sessions:
        return
    sessions = [*sessions, *THIRD_STRENGTH][:count]
    hard = {d for d, k in slots.items() if k in HARD_KINDS}
    long_days = {d for d, k in slots.items() if k in ("L", "T")}
    if trail:  # second long run of a back-to-back, trip days: already placed, not in the slots
        second = {d for d, items in days.items() if any(s["kind"] == "L" for s in items)}
        long_days |= second
        hard |= second
    candidates = [d for d in range(7) if d not in long_days and (d + 1) % 7 not in long_days]
    candidates.sort(key=lambda d: (d in hard, (d + 1) % 7 in hard, d))
    picked: list[int] = list(chosen or [])[:len(sessions)]
    for d in candidates:
        if len(picked) < len(sessions) and d not in picked and all(abs(d - p) > 1 for p in picked):
            picked.append(d)
    picked.sort()
    if (trail or chosen) and hard:  # leg workout on the day furthest from the next hard run
        picked.sort(key=lambda d: -min(k for k in range(1, 8) if (d + k) % 7 in hard))
    for d, sid in zip(picked, sessions, strict=False):  # fewer possible days than workouts
        days[d].append(trail_strength_view(sid) if trail else strength_view(sid))


def strength_count(per_week: int | None, chosen: list[int] | None) -> int:
    """Strength sessions of a full week: the number asked for, at least one per chosen day."""
    return min(max(per_week or STRENGTH_PER_WEEK, len(chosen or [])), STRENGTH_MAX)


def strength_layout(template: dict[str, str], count: int, trail: bool, chosen: list[int] | None = None) -> list[int]:
    """Strength days of the template week (`layout` of the plan), chosen or automatic: shown in the new plan form."""
    days: dict[int, list[dict]] = {d: [] for d in range(7)}
    add_strength(days, {int(d): k for d, k in template.items()}, "base", count, trail=trail, chosen=chosen)
    return [d for d in days if days[d]]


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
