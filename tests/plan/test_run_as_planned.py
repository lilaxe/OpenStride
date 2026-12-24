"""Every workout format run exactly as planned is recognised: each rep found, on pace, none missed."""

import pytest

from app.fitness.laps import compare, lap_detection, planned_efforts
from app.fitness.phases import phases, planned_steps
from app.plan.long_runs import LongRun, render_long_run
from app.workouts.fit_export import fit_blocks
from app.workouts.library import LIBRARY_BY_ID
from app.workouts.render import render_workout

FORMATS = ("progressive_aerobic", "aerobic_blocks", "threshold_blocks", "race_blocks", "fast_finish",
           "mp_finish", "mp_blocks", "rp_finish", "progressive")
WATCH_STEP = {"warmup": "warmup", "cooldown": "cooldown", "recovery": "recovery"}


def _long(goal, variant):
    return fit_blocks(render_long_run(goal, LongRun(km=22, variant=variant, work_km=7, mp_km=9, rp_km=5, block_km=5), 52, 52))


def _laps(blocks, guided, shift=0.0):
    """Laps of the workout run at the planned paces (+ `shift` s/km), auto lap every km; `guided`: followed on the watch."""
    laps = []
    for step in planned_steps(blocks):
        seconds, metres = step["planned"]["duration_s"], step["planned"]["distance_m"]
        assert seconds, step
        pace = seconds * 1000 / metres if metres and step["type"] != "recovery" else 420
        while seconds > 0.5:
            part = min(pace, seconds)
            seconds -= part
            laps.append({"distance_m": part / pace * 1000, "duration_s": part * (pace + shift) / pace, "avg_hr": 140,
                         "speed_ms": 1000 / (pace + shift), "trigger": "distance" if part == pace else "manual",
                         "intensity": WATCH_STEP.get(step["type"], "active") if guided else "active"})
    return laps


def _check(blocks, guided):
    laps, planned = _laps(blocks, guided), planned_efforts(blocks)
    _, summary = compare(laps, planned, lap_detection(blocks))
    assert (summary["done"], summary["ok"]) == (len(planned), len(planned))
    # two easy parts in a row share their laps: the second one has no status
    assert {p["status"] for p in phases(laps, blocks)["phases"] if p["type"] == "work"} == {"ok"}


@pytest.mark.parametrize("guided", [False, True], ids=["free laps", "guided"])
@pytest.mark.parametrize("variant", FORMATS)
@pytest.mark.parametrize("goal", ["10k", "half", "marathon"])
def test_long_run_formats(goal, variant, guided):
    """Long run with blocks or a fast finish: every block found, whether the laps are free or those of the exported workout."""
    _check(_long(goal, variant), guided)


@pytest.mark.parametrize("guided", [False, True], ids=["free laps", "guided"])
def test_library_workouts(guided):
    """All the library workouts with paced reps, alternations without recovery and strides included."""
    for wid, workout in LIBRARY_BY_ID.items():
        blocks = fit_blocks(render_workout(workout, 52))
        planned = planned_efforts(blocks)
        if planned and all(rep.get("pace_fast_s") for rep in planned) and all(st["planned"]["duration_s"] for st in planned_steps(blocks)):
            try:
                _check(blocks, guided)
            except AssertionError as e:
                raise AssertionError(wid) from e


HILLS = ("hill-sprints", "hills-short", "hills-1min", "hills-long", "hills-4x4", "trail-uphill-short", "trail-stairs",
         "trail-downhill", "trail-stair-ladder", "trail-prefatigue")


def _hill_laps(blocks, altitude, late=0.0):
    """Hill workout with laps closed by hand: walked or jogged recoveries faster than the climbs; reps `late` longer."""
    laps = _laps(blocks, False)
    steps = {round(st["planned"]["duration_s"]): st["type"] for st in planned_steps(blocks) if st["type"] == "recovery"}
    slope = -1 if "Descent" in str(blocks) else 1
    reps = {rep["duration_s"] for rep in planned_efforts(blocks)}
    for i, lap in enumerate(laps):
        rep = not lap["distance_m"] >= 999 and lap["duration_s"] in reps and not (i and laps[i - 1].get("rep"))
        rest = not rep and round(lap["duration_s"]) in steps
        lap["rep"] = rep
        if rep:
            lap.update(speed_ms=2.0, distance_m=2.0 * lap["duration_s"], duration_s=lap["duration_s"] * (1 + late))
        elif rest:
            lap.update(speed_ms=2.6, distance_m=2.6 * lap["duration_s"])
        if altitude:
            climb = 0.1 * lap["distance_m"] * slope if rep else -0.1 * lap["distance_m"] * slope if rest else 0
            lap.update(ascent_m=max(0, climb), descent_m=max(0, -climb))
    return laps


@pytest.mark.parametrize("late", [0.0, 0.2], ids=["on time", "20 % longer"])
@pytest.mark.parametrize("altitude", [True, False], ids=["with altitude", "durations only"])
@pytest.mark.parametrize("wid", HILLS)
def test_hill_reps_with_free_laps(wid, altitude, late):
    """Hill reps closed by hand, the way down faster than the climb: as many reps found as planned, the climbs."""
    blocks = fit_blocks(render_workout(LIBRARY_BY_ID[wid], 52))
    laps, planned = _hill_laps(blocks, altitude, late), planned_efforts(blocks)
    shown, summary = compare(laps, planned, lap_detection(blocks))
    assert summary["done"] == len(planned)
    assert [lap["effort"] for lap in shown] == [lap["rep"] for lap in laps]


def test_hill_workout_with_automatic_laps_only():
    """Hills run with one lap per km: no rep is made up."""
    blocks = fit_blocks(render_workout(LIBRARY_BY_ID["hills-1min"], 52))
    laps = [{"distance_m": 1000, "duration_s": pace, "speed_ms": 1000 / pace, "trigger": "distance", "intensity": "active"}
            for pace in (345, 340, 350, 420, 400, 430, 344, 342)]
    assert compare(laps, planned_efforts(blocks), lap_detection(blocks))[1]["done"] == 0


def test_vt1_blocks_run_faster_than_planned():
    """VT1 blocks run 20 s/km too fast: two reps, both "too fast", not a long run without reps."""
    blocks = _long("half", "aerobic_blocks")
    _, summary = compare(_laps(blocks, False, -20), planned_efforts(blocks), lap_detection(blocks))
    assert (summary["planned"], summary["done"], summary["fast"]) == (2, 2, 2)


def test_one_rep_more_than_planned():
    """4 x 2 km planned, 5 run: five reps found, the four planned ones on pace."""
    planned = fit_blocks(render_workout(LIBRARY_BY_ID["threshold-3x3200"], 52))
    run = [{**blk, "reps": 5} if blk.get("reps") else blk for blk in planned]
    _, summary = compare(_laps(run, False), planned_efforts(planned), lap_detection(planned))
    assert (summary["done"], summary["ok"]) == (5, 4)


def test_workout_cut_short():
    """8 x 1000 m planned, stopped after 4: four reps found, on pace, the warm-up is not one."""
    planned = fit_blocks(render_workout(LIBRARY_BY_ID["threshold-8x1000"], 52))
    run = [{**blk, "reps": 4} if blk.get("reps") else blk for blk in planned]
    _, summary = compare(_laps(run, False), planned_efforts(planned), lap_detection(planned))
    assert (summary["done"], summary["ok"]) == (4, 4)


def test_steady_run_has_no_rep():
    """VT1 blocks planned, long run at one pace with one faster km: no rep made up."""
    blocks = _long("half", "aerobic_blocks")
    laps = [{"distance_m": 1000, "duration_s": pace, "speed_ms": 1000 / pace, "trigger": "distance", "intensity": "active"}
            for pace in [290, 286, 292, 288, 291] * 2 + [262] + [289, 293, 287, 290, 288] * 2]
    _, summary = compare(laps, planned_efforts(blocks), lap_detection(blocks))
    assert summary["done"] == 0
    assert phases(laps, blocks) is None
