"""plan/tracking: planned vs done; quality workouts measured on their km at pace."""

from datetime import date

from app.fitness.laps import compare, planned_efforts
from app.plan.tracking import attach_tracking

MONDAY = date(2026, 12, 7)
TODAY = date(2026, 12, 13)
THRESHOLD_3X8 = [{"label": "Warm-up", "duration_s": 1200, "intensity": "aerobic"},
                 {"label": "Thresh.", "reps": 3, "duration_s": 480, "intensity": "threshold",
                  "pace_fast_s": 224, "pace_slow_s": 229, "recovery_s": 120},
                 {"label": "Cool-down", "duration_s": 600, "intensity": "aerobic"}]


def _lap(duration_s, distance_m, intensity, trigger):
    return {"duration_s": duration_s, "distance_m": distance_m, "speed_ms": distance_m / duration_s,
            "avg_hr": 150, "intensity": intensity, "trigger": trigger}


# 3 x 8 min run: reps of 2.12, 2.11 and 1.69 km (the 3rd stopped early) around 3:46 /km
LAPS = [_lap(784, 2738, "warmup", "manual"),
        _lap(224.4, 1000, "active", "distance"), _lap(226.3, 1000, "active", "distance"),
        _lap(29.3, 124.2, "active", "time"), _lap(180, 590.9, "recovery", "time"),
        _lap(225.7, 1000, "active", "distance"), _lap(229.7, 1000, "active", "distance"),
        _lap(24.6, 110.1, "active", "time"), _lap(180, 579.7, "recovery", "time"),
        _lap(226.6, 1000, "active", "distance"), _lap(156.6, 690.9, "active", "manual"),
        _lap(643, 2188, "cooldown", "manual")]


def _plan(sessions_by_day: dict[int, dict], runs_by_day: dict[int, dict]) -> dict:
    days = []
    for i in range(7):
        day = date.fromordinal(MONDAY.toordinal() + i).isoformat()
        days.append({"date": day, "sessions": [sessions_by_day[i]] if i in sessions_by_day else [],
                     "done": [runs_by_day[i]] if i in runs_by_day else []})
    return {"weeks": [{"monday": MONDAY.isoformat(), "days": days}]}


def _quality(km=13.2):
    return {"kind": "Q", "total_km": km, "total_s": 3480, "fit": THRESHOLD_3X8}


def _easy(km=6.0):
    return {"kind": "E", "total_km": km, "total_s": 1920}


def _run(run_id, km):
    return {"id": run_id, "sport": "run", "distance_km": km, "moving_time_s": int(km * 300)}


def test_quality_counts_km_at_pace_only():
    """A quality workout counts its reps at pace (capped to the planned reps), not its warm-up or cool-down."""
    plan = _plan({3: _quality()}, {3: _run(1, 12.0)})
    attach_tracking(plan, TODAY, lambda run_id: LAPS)
    t = plan["weeks"][0]["days"][3]["sessions"][0]["tracking"]
    assert t["at_pace"] == {"planned_km": 6.4, "done_km": 5.9}  # 3 x 480 s at 3:46.5 /km; R3 short
    assert t["status"] == "done" and t["done_km"] == 12.0
    assert t["pace_delta_s"] == 0  # reps run in the middle of the range
    adh = plan["weeks"][0]["adherence"]
    assert (adh["planned_km"], adh["done_km"]) == (6.4, 5.9)


def test_longer_easy_run_does_not_make_up_for_quality():
    """Extra easy km and longer warm-ups do not count: the week is scored on km at pace + easy km."""
    plan = _plan({1: _easy(), 3: _quality()}, {1: _run(1, 10.5), 3: _run(2, 15.0)})
    attach_tracking(plan, TODAY, lambda run_id: LAPS if run_id == 2 else None)
    adh = plan["weeks"][0]["adherence"]
    assert (adh["planned_km"], adh["done_km"]) == (12.4, 11.9)


def test_quality_without_laps_falls_back_to_total_km():
    """No watch laps (source without original file): the quality workout is measured on its total km."""
    plan = _plan({3: _quality()}, {3: _run(1, 12.0)})
    attach_tracking(plan, TODAY, lambda run_id: None)
    t = plan["weeks"][0]["days"][3]["sessions"][0]["tracking"]
    assert "at_pace" not in t and t["delta_pct"] == -9


def test_quality_run_with_no_rep_at_pace_is_partial():
    """A run of the right length whose reps are all too slow is partial, not missed."""
    slow = [{**lap, "speed_ms": lap["speed_ms"] * 0.9, "duration_s": lap["duration_s"] / 0.9} for lap in LAPS]
    plan = _plan({3: _quality()}, {3: _run(1, 12.0)})
    attach_tracking(plan, TODAY, lambda run_id: slow)
    t = plan["weeks"][0]["days"][3]["sessions"][0]["tracking"]
    assert t["status"] == "partial" and t["at_pace"]["done_km"] == 0


def test_missed_quality_counts_its_km_at_pace():
    """A missed quality workout weighs its km at pace in the adherence, as a done one would."""
    plan = _plan({3: _quality()}, {})
    attach_tracking(plan, TODAY, lambda run_id: LAPS)
    adh = plan["weeks"][0]["adherence"]
    assert adh["missed"] == 1 and (adh["planned_km"], adh["done_km"]) == (6.4, 0)


def test_hill_repeats_have_no_pace_to_compare():
    """Reps run by effort (no planned pace): done, without a gap to an average pace, and no rep counted "on pace"."""
    hills = [{**THRESHOLD_3X8[0]}, {"label": "Hill", "reps": 2, "duration_s": 60, "intensity": "hill", "recovery_s": 90}]
    plan = _plan({3: {"kind": "Q", "total_km": 10.0, "total_s": 2900, "fit": hills}}, {3: _run(1, 9.5)})
    laps = [_lap(1200, 4000, "warmup", "manual"), _lap(60, 185, "active", "time"), _lap(90, 225, "recovery", "time"),
            _lap(60, 185, "active", "time")]
    attach_tracking(plan, TODAY, lambda run_id: laps)
    t = plan["weeks"][0]["days"][3]["sessions"][0]["tracking"]
    assert t["status"] == "done" and "pace_delta_s" not in t and "at_pace" not in t
    _, summary = compare(laps, planned_efforts(hills))
    assert (summary["planned"], summary["paced"], summary["matched"]) == (2, 0, 2)
