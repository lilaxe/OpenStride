"""Phases of a done quality workout: planned steps paired with the watch laps (app/fitness/phases.py)."""

from app.fitness.phases import phases, planned_steps

THRESHOLD_3X8 = [
    {"label": "Warm-up", "duration_s": 900, "intensity": "easy", "pace_fast_s": 280, "pace_slow_s": 300},
    {"label": "Threshold", "reps": 3, "duration_s": 480, "intensity": "threshold", "pace_fast_s": 223,
     "pace_slow_s": 228, "recovery_s": 120},
    {"label": "Cool-down", "duration_s": 600, "intensity": "easy", "pace_fast_s": 280, "pace_slow_s": 300},
]


def _lap(kind, seconds, pace):
    return {"intensity": kind, "duration_s": seconds, "distance_m": seconds / pace * 1000, "speed_ms": 1000 / pace}


def test_planned_steps_unroll_the_reps_without_the_last_recovery():
    """3 x 8 min: warm-up, rep, recovery, rep, recovery, rep, cool-down; reps numbered."""
    steps = planned_steps(THRESHOLD_3X8)
    assert [s["type"] for s in steps] == ["warmup", "work", "recovery", "work", "recovery", "work", "cooldown"]
    assert [s.get("rep") for s in steps if s["type"] == "work"] == [1, 2, 3]
    assert steps[1]["planned"]["distance_m"] == round(480 / 225.5 * 1000)


def test_laps_go_to_their_phase_and_a_cut_rep_is_short():
    """Watch laps (structured workout): warm-up, reps and recoveries paired in order; the 3rd rep stopped at 6 min is cut short."""
    laps = [_lap("warmup", 900, 285), _lap("active", 480, 225), _lap("rest", 180, 305), _lap("active", 480, 226),
            _lap("rest", 180, 310), _lap("active", 360, 226), _lap("cooldown", 640, 294)]
    out = phases(laps, THRESHOLD_3X8)
    assert [p["status"] for p in out["phases"]] == ["ok", "ok", "ok", "ok", "ok", "short", "ok"]
    assert out["phases"][2]["done"]["duration_s"] == 180
    assert [s["type"] for s in out["segments"]] == ["warmup", "work", "recovery", "work", "recovery", "work", "cooldown"]


def test_recovery_in_metres_gets_an_estimated_duration():
    """A 150 m recovery is timed at the slow end of the warm-up pace (5:00 /km: 45 s), never "0 min"."""
    blocks = [THRESHOLD_3X8[0], {"label": "150 m", "reps": 2, "distance_m": 150, "intensity": "repetition",
                                 "pace_fast_s": 176, "pace_slow_s": 192, "recovery_m": 150}]
    recovery = next(s for s in planned_steps(blocks) if s["type"] == "recovery")
    assert recovery["planned"] == {"duration_s": 45, "distance_m": 150}
