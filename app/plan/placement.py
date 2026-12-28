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
  instead (`add_climbing_circuits`), sized by the D+ missing; its equivalent is a part of its own (app.plan.dplus).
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
STEP_DOWN_BELOW = 0.5  # week placing less than half of its D- (fallback D+): step-downs at the end of the circuit [assumption]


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


def _dose(x: dict) -> str:
    """"4 × 10 per leg" of an exercise, with its slow lowering."""
    return f"{x['sets']} × {x['reps']}" + (" per leg" if x["per_leg"] else "") + (", 3-4 s down" if x["id"] in sv.BRAKING else "")


def _swaps(*args) -> list[str]:
    """Exercises for the same D+ equivalent, as written in the workout window (app.strength.vertical.swaps)."""
    return [f"{_EXERCISE_NAMES[x['id']]} {_dose(x)}" for x in sv.swaps(*args)]


def circuit_view(number: int, missing_m: int, step_downs: bool = False) -> dict:
    """The `number`-th climbing circuit of the plan, for a week that lacks `missing_m` of D+; `step_downs`: braking
    work added at the end of a version without any."""
    c = sv.circuit(number, missing_m, step_downs)
    minutes = c["duration_min"]
    equiv = c["equiv_m"]
    taken = tuple(x["id"] for x in c["exercises"])
    steps = [{"label": _EXERCISE_NAMES[x["id"]], "text": _dose(x), "note": f"≈ {round(x['equiv_m'])} m",
              "id": x["id"], "sets": x["sets"], "equiv_m": round(x["equiv_m"], 1),
              "swaps": _swaps(x["id"], x["sets"], x["equiv_m"] / x["sets"], taken, c["load"])} for x in c["exercises"]]
    return {"kind": "S", "id": sv.CIRCUIT_ID, "name": f"Climbing circuit: {c['version']}",
            "version": c["version"], "total_text": f"≈ {minutes} min", "total_s": minutes * 60, "equiv_m": equiv,
            "missing_m": missing_m, "step_downs": step_downs, "number": number,
            "description": "Body weight only. Rest 60 s between sets, 2 min between exercises. Less is fine, 4 to 6 sets "
                           "the first times: enter the sets done. Stop on joint pain.",
            "steps": steps}


def _circuit_week(w, sessions):
    return (w.get("phase") in CIRCUIT_PHASES and not w.get("recovery_week") and not w.get("race_week")
            and not w.get("test") and not any(s.get("trip") or s.get("b2b") or s["kind"] in ("T", "R") for s in sessions))


def add_climbing_circuits(weeks: list[dict], threshold: float) -> None:
    """Trail plan whose D+ can be read: in the build and specific weeks placing less than `threshold` of it, the
    muscular-endurance workout becomes the climbing circuit, three versions in turn, sized by the D+ missing. Not in a
    recovery, race, test, trip or back-to-back week (legs already loaded). Changes the weeks in place."""
    number = 0
    for w in weeks:
        v = w.get("vertical") or {}
        sessions = [s for d in w["days"] for s in d["sessions"]]
        if v.get("coverage", 1.0) >= threshold or not _circuit_week(w, sessions):
            continue
        s = next((s for s in sessions if s["kind"] == "S" and s["id"] == TRAIL_ENDURANCE_ID), None)
        if s:
            number += 1
            s.clear()
            s.update(circuit_view(number, v["gain_m"] - v["placed_m"], step_downs=v.get("descent_coverage", v["coverage"]) < STEP_DOWN_BELOW))


def _kept_fields(s: dict) -> dict:
    """Fields a resized circuit keeps. `extra` is an index, 0 for the first one: a planned workout moved by hand keeps its
    content; one added without content of its own (`by_phase`, app.plan.overrides) follows the D+ missing like that of
    the day."""
    added = {k: s[k] for k in ("extra", "by_phase") if s.get(k) is not None}
    if added.get("by_phase") and "number" in s:
        added["number"] = s["number"]
    return added


def _is_circuit(w: dict, d: dict, s: dict, today: str, threshold: float) -> bool:
    """Automatic circuit, or trail strength of an upcoming day that a lack of D+ turns into one."""
    if s.get("edited") or (s.get("extra") is not None and s.get("by_phase") is None):
        return False
    if s.get("id") == TRAIL_ENDURANCE_ID and d["date"] >= today and (w.get("vertical") or {}).get("coverage", 1) < threshold:
        return _circuit_week(w, [x for day in w["days"] for x in day["sessions"]])
    return s.get("id") == sv.CIRCUIT_ID and "missing_m" in s


def _resized(s: dict, v: dict, number: int) -> dict:
    """Circuit `number` for the D+ its week lacks now."""
    gap = v["gain_m"] - v["placed_m"] if "placed_m" in v else s["missing_m"]
    braking = v.get("descent_coverage", v["coverage"]) < STEP_DOWN_BELOW if "coverage" in v else s["step_downs"]
    return circuit_view(number, gap, braking)


def refresh_circuits(weeks: list[dict], today: str, threshold: float, completed: set[str] | None = None,
                     *, keep_numbers: bool = False) -> None:
    """Resize the upcoming automatic circuits by the D+ their week lacks now. `completed` (plan update): days with a
    circuit logged, matched within their week, and the versions follow in turn; a circuit already done is left as it
    is. On display each circuit keeps its number, including when completion dates are known."""
    number = 0
    for w in weeks:
        v = w.get("vertical") or {}
        logged = len({d["date"] for d in w["days"]} & completed) if completed else 0
        for d, s in [(d, s) for d in w["days"] for s in d["sessions"]]:
            if not _is_circuit(w, d, s, today, threshold):
                continue
            done = logged > 0 and s["id"] == sv.CIRCUIT_ID
            logged -= int(done)
            number = s.get("number", number + 1) if completed is None or keep_numbers else number + 1
            if done or d["date"] < today:
                continue
            added = _kept_fields(s)
            if v.get("coverage", 0) >= threshold:
                view = trail_strength_view(TRAIL_ENDURANCE_ID)
                number -= 1
            else:
                view = _resized(s, v, number)
            s.clear()
            s.update(view, **added)


def _strength_picks(count: int, chosen: list[int], hard: set[int], long_days: set[int], machine: set[int]) -> list[int]:
    """Days of the strength workouts: the days `chosen` first, then away from the long run and the hard workouts, never two
    days in a row, days with a stair `machine` first."""
    candidates = [d for d in range(7) if d not in long_days and (d + 1) % 7 not in long_days]
    candidates.sort(key=lambda d: (d in hard, d not in machine, (d + 1) % 7 in hard, d))
    picked = chosen[:count]
    for d in candidates:
        if len(picked) < count and d not in picked and all(abs(d - p) > 1 for p in picked):
            picked.append(d)
    return sorted(picked)


def add_strength(days: dict[int, list[dict]], slots: dict[int, str], phase: str, count: int, trail: bool = False,
                 chosen: list[int] | None = None, machine: set[int] | None = None) -> None:
    """Add up to `count` strength workouts of the phase, on the days `chosen` first (see header). `machine`: weekdays with a
    stair machine, where climbs can take the place of the leg workout of a trail week (app.plan.urban)."""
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
    machine = machine if machine and trail and phase in CIRCUIT_PHASES else set()
    picked = _strength_picks(len(sessions), list(chosen or []), hard, long_days, machine)
    if (trail or chosen) and hard:  # leg workout on the day furthest from the next hard run
        picked.sort(key=lambda d: (d not in machine, -min(k for k in range(1, 8) if (d + k) % 7 in hard)))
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
