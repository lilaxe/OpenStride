"""D+ equivalent of strength exercises, and the climbing circuits of the trail weeks that lack D+.

Equivalent by energy: metres of steep walking (45 %, Minetti 2002) that cost the same energy as the reps, times
(1 + added load / body weight). Shown next to the D+ of the week, in its own part: no study found shows that strength
replaces D+.

A circuit is sized by the D+ its week lacks, whatever was done before, up to MAX_SETS sets of each exercise (Uphill
Athlete, muscular endurance without hills: 6 to 9 sets of 10 reps per leg, once a week). What it cannot cover stays
missing. Not a validated D+ replacement.
"""

import re

from app.strength.library import EXERCISES

# === Energy ========================================================================================
KCAL_J = 4184
O2_J = 20.9  # J per ml of oxygen
CLIMB_J_KG_M = 17.33 / (0.45 / (1 + 0.45 ** 2) ** 0.5)  # walking up a 45 % slope, per vertical metre (Minetti 2002)
CLIMB_KCAL_KG_100M = 100 * CLIMB_J_KG_M / KCAL_J
SUBJECTS_KG = 66.1
SQUAT_M = 0.50 * KCAL_J / SUBJECTS_KG / CLIMB_J_KG_M  # slow squat, measured (Nakagata 2022)
CALF_RAISE_M = 0.13 * KCAL_J / SUBJECTS_KG / CLIMB_J_KG_M  # measured, same study
# step-up, stepping equation of the ACSM: 0.2 ml/kg per step + 1.33 × 1.8 ml/kg per metre of box, way down included
STEP_BASE_M = 0.2 * O2_J / CLIMB_J_KG_M
STEP_PER_BOX_M = 1.33 * 1.8 * O2_J / CLIMB_J_KG_M
BOX_M = 0.35  # box of the step-ups, set by the runner in the converter
SQUAT_RISE_M = 0.40


def step_up_m(box_m: float = BOX_M) -> float:
    """Metres of D+ equivalent of one step-up on a box of that height."""
    return STEP_BASE_M + STEP_PER_BOX_M * box_m


def _like_squat(rise_m: float) -> float:
    """Exercise without a measure: energy of the squat, in proportion to the rise of the body [inference]."""
    return SQUAT_M * rise_m / SQUAT_RISE_M


# metres of D+ equivalent of one rep at body weight; an exercise left out counts 0
EQUIV_M = {
    "squat-bw": SQUAT_M, "goblet-squat": SQUAT_M, "back-squat": SQUAT_M, "eccentric-squat": SQUAT_M, "squat-jump": SQUAT_M,
    "split-squat": _like_squat(0.35), "split-jump-squat": _like_squat(0.35), "single-leg-squat": _like_squat(0.35),
    "lunge": _like_squat(0.30), "step-up": step_up_m(), "box-jump": step_up_m(), "step-down": step_up_m(0.20),
    "calf-raise": CALF_RAISE_M, "single-leg-calf-raise": CALF_RAISE_M, "eccentric-calf": CALF_RAISE_M,
}
MEASURED = ("squat-bw", "calf-raise", "step-up")  # the others are estimates


def equivalent_m(reps: list[tuple[str, int]], load: float = 0.0) -> float:
    """D+ equivalent of (exercise id, total reps), in metres."""
    return sum(n * EQUIV_M.get(ex, 0.0) for ex, n in reps) * (1 + load)


# === Circuits ======================================================================================
CIRCUIT_ID = "climbing-circuit"
# version -> exercises: (id, reps of a set, per leg)
CIRCUITS = {
    "climb": (("step-up", 10, True), ("split-squat", 10, True), ("squat-bw", 15, False), ("calf-raise", 20, False)),
    "descent": (("eccentric-squat", 8, False), ("step-down", 8, True), ("lunge", 10, True), ("split-squat", 10, True),
                ("squat-bw", 15, False)),
    "mixed": (("step-up", 10, True), ("eccentric-squat", 8, False), ("lunge", 10, True), ("squat-bw", 15, False),
              ("calf-raise", 20, False)),
}
ROTATION = tuple(CIRCUITS)
SET_REPS = {ex: reps * (2 if legs else 1) for items in CIRCUITS.values() for ex, reps, legs in items}
BRAKING = ("eccentric-squat", "step-down")
BRAKING_SETS = 3  # slow lowering: most of the soreness, never more sets [assumption]
MIN_SETS, MAX_SETS = 1, 8  # sets of the other exercises, body weight only: ballast is never prescribed
SET_MIN = 1.4  # minutes of a set and its rest
WARMUP_MIN = 12  # warm-up, cool-down


# exercises that train the same thing: one replaces another, with the reps of the same D+ equivalent [inference]
FAMILIES = (("step-up", "split-squat", "lunge", "squat-bw", "single-leg-squat"), ("eccentric-squat", "step-down"),
            ("split-jump-squat", "squat-jump", "box-jump"), ("calf-raise", "single-leg-calf-raise"))
PER_LEG = {"step-up", "split-squat", "lunge", "single-leg-squat", "step-down", "split-jump-squat", "single-leg-calf-raise"}
SWAP_REPS = (5, 25)  # reps of a set, per leg: outside, the exercise is not proposed


def swaps(exercise: str, sets: int, set_equiv_m: float, taken: tuple[str, ...] = (), load: float = 0.0) -> list[dict]:
    """Exercises that replace `exercise` for the same D+ equivalent: [{id, sets, reps, per_leg}], those already in the
    circuit (`taken`) left out."""
    out = []
    for other in next((f for f in FAMILIES if exercise in f), ()):
        legs = other in PER_LEG
        reps = round(set_equiv_m / (EQUIV_M[other] * (1 + load) * (2 if legs else 1)))
        if other != exercise and other not in taken and SWAP_REPS[0] <= reps <= SWAP_REPS[1]:
            out.append({"id": other, "sets": sets, "reps": reps, "per_leg": legs})
    return out


def sets_equiv_m(done_sets: dict[str, int]) -> float:
    """Unrounded equivalent of completed bodyweight circuit sets, counting both legs."""
    return equivalent_m([(ex, n * SET_REPS[ex]) for ex, n in done_sets.items() if ex in SET_REPS])


def _dosed(version: str, sets: int, step_downs: bool) -> dict:
    items = []
    exercises = CIRCUITS[version]
    if step_downs and version != "descent":
        exercises += (("step-down", 8, True),)
    for ex, reps, legs in exercises:
        n = min(sets, BRAKING_SETS) if ex in BRAKING else sets
        items.append({"id": ex, "sets": n, "reps": reps, "per_leg": legs,
                      "equiv_m": equivalent_m([(ex, n * reps * (2 if legs else 1))])})
    minutes = WARMUP_MIN + sum(i["sets"] for i in items) * SET_MIN
    return {"version": version, "sets": sets, "load": 0.0, "exercises": items,
            "duration_min": int(round(minutes / 5) * 5), "equiv_m": int(round(sum(i["equiv_m"] for i in items), -1))}


def circuit(number: int, missing_m: float | None = None, step_downs: bool = False) -> dict:
    """Circuit of a week that lacks `missing_m` of D+: the most sets that do not exceed it, braking included, one at
    least. `number`: its rank in the plan, for the version (three in turn), never for the dose."""
    version = ROTATION[(max(number, 1) - 1) % len(ROTATION)]
    for sets in range(MAX_SETS, MIN_SETS, -1):
        c = _dosed(version, sets, step_downs)
        if missing_m is None or sum(x["equiv_m"] for x in c["exercises"]) <= missing_m:
            return c
    return _dosed(version, MIN_SETS, step_downs)


# === Strength tab ==================================================================================
STAIR_M = 0.17  # height of a usual step (public buildings in France: 16 cm at most since 2017, 17 cm before)
# exercises of the converter: id -> (reps of a set, how the set is written)
CONVERTER = (("step-up", 20, "10 per leg"), ("squat-bw", 15, "15"), ("split-squat", 20, "10 per leg"),
             ("lunge", 20, "10 per leg"), ("squat-jump", 10, "10"), ("calf-raise", 20, "20"))

_DOSE = re.compile(r"(?:(\d+) × )?(\d+)(?:-(\d+))?(?! ?(?:s|m|steps)\b)( per leg)?")


def dose_reps(dose: str) -> int:
    """Reps of a written dose, both legs counted: "3 × 8-10 per leg" -> 54 (middle of the range); 0 when it is timed."""
    text = dose.split("(")[0]
    if re.search(r"\d ?(?:s|m|min)\b", text):
        return 0
    total = 0.0
    for sets, low, high, legs in _DOSE.findall(text):
        total += int(sets or 1) * (int(low) + int(high or low)) / 2 * (2 if legs else 1)
    return round(total)


def dose_equiv_m(exercise: str, dose: str) -> int:
    """D+ equivalent of an exercise at its written dose, body weight only, in whole metres."""
    return round(equivalent_m([(exercise, dose_reps(dose))]))


def converter() -> dict:
    """Values of the D+ converter of the Strength tab."""
    names = {e["id"]: e["name"] for e in EXERCISES}
    return {"kcal_kg_100m": CLIMB_KCAL_KG_100M, "stair_m": STAIR_M, "step_base_m": round(STEP_BASE_M, 4), "step_per_box_m": round(STEP_PER_BOX_M, 4),
            "exercises": [{"id": ex, "label": names[ex], "equiv_m": round(EQUIV_M[ex], 5), "box": ex == "step-up",
                           "measured": ex in MEASURED, "set_reps": reps, "set_text": text} for ex, reps, text in CONVERTER]}
