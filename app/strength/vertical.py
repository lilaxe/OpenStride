"""Climbing work of strength exercises, and the climbing circuit for trail weeks that lack D+.

Mechanical conversion only: metres = reps × rise of the centre of mass × (1 + added load / body weight). It sizes a
session; it is never added to the D+ of the week (no endurance, no terrain). Research note:
strength and missing vertical (December 2026).

Circuit and progression: Uphill Athlete, muscular endurance without hills (10 sessions, once a week). Rises per rep are
estimates from the movement [inference].
"""

# rise of the centre of mass per rep, m [inference: 35 cm box, half squats]
RISE_M = {"step-up": 0.35, "split-squat": 0.35, "eccentric-squat": 0.35, "split-jump-squat": 0.35, "squat-jump": 0.40,
          "lunge": 0.30}

CIRCUIT_ID = "climbing-circuit"
CIRCUIT_REPS = 10  # per leg for the one-leg exercises
# exercise -> reps of a set, both legs counted
CIRCUIT_JUMPS = (("split-jump-squat", 2 * CIRCUIT_REPS), ("squat-jump", CIRCUIT_REPS),
                 ("step-up", 2 * CIRCUIT_REPS), ("lunge", 2 * CIRCUIT_REPS))
CIRCUIT_NO_JUMPS = (("split-squat", 2 * CIRCUIT_REPS), ("eccentric-squat", CIRCUIT_REPS),
                    ("step-up", 2 * CIRCUIT_REPS), ("lunge", 2 * CIRCUIT_REPS))
NO_JUMP_SESSIONS = 2  # first circuits: body weight, no jumps
# (sets, added load as a share of body weight) of the 1st, 2nd... circuit; the last one is kept afterwards
PROGRESSION = ((4, 0.0), (4, 0.0), (5, 0.0), (5, 0.10), (6, 0.10), (7, 0.10), (7, 0.15), (7, 0.15), (7, 0.20), (8, 0.20))
SET_MIN = 1.4  # minutes of a set and its rest
WARMUP_MIN = 12  # warm-up, cool-down


def climbing_work(reps: list[tuple[str, int]], load: float = 0.0) -> float:
    """Metres of climbing work of (exercise id, total reps); an exercise without a rise counts 0."""
    return sum(n * RISE_M.get(ex, 0.0) for ex, n in reps) * (1 + load)


STAIR_M = 0.17  # height of a usual step (16-18 cm)
# exercises of the converter (Strength tab): id -> (label, reps of a set, how the set is written)
CONVERTER = (("step-up", "Step-ups, 35 cm box", 20, "10 per leg"), ("lunge", "Lunges", 20, "10 per leg"),
             ("split-squat", "Split squats", 20, "10 per leg"), ("squat-jump", "Squat jumps", 10, "10"))


def converter() -> dict:
    """Values of the D+ converter of the Strength tab."""
    return {"stair_m": STAIR_M, "circuit_m": [circuit(1)["climb_m"], circuit(len(PROGRESSION))["climb_m"]],
            "exercises": [{"label": label, "rise_m": RISE_M[ex], "set_reps": reps, "set_text": text}
                          for ex, label, reps, text in CONVERTER]}


def circuit(number: int) -> dict:
    """The `number`-th climbing circuit of a preparation (1 = first): sets, load, exercises, duration, metres."""
    sets, load = PROGRESSION[min(max(number, 1), len(PROGRESSION)) - 1]
    exercises = CIRCUIT_NO_JUMPS if number <= NO_JUMP_SESSIONS else CIRCUIT_JUMPS
    minutes = WARMUP_MIN + sets * len(exercises) * SET_MIN
    return {"sets": sets, "load": load, "exercises": [ex for ex, _ in exercises],
            "duration_min": int(round(minutes / 5) * 5),
            "climb_m": int(round(climbing_work([(ex, n * sets) for ex, n in exercises], load), -1))}
