"""Weekly volumes and long runs of a whole preparation: frozen trajectory, limits set by the runs of the week, ramp,
recovery weeks asked for (app.plan.generator). Volume rules: app.plan.volume; long runs: app.plan.long_runs."""

from dataclasses import replace
from datetime import date, timedelta

from app.fitness import endurance as en
from app.plan import long_runs as lr, maintenance as mt, season_races as sr, tuning
from app.plan.goal_profile import plan_profile
from app.plan.periodization import TAPER_FACTORS, maintenance_frames, race_frames
from app.plan.road_goals import RoadGoal
from app.plan.trail_goals import is_trail_goal, peak_effort_km as trail_peak_km
from app.plan.volume import ambition_peak_km, cap_volumes, limit_volumes, peak_volume, reproject_volumes, week_volumes
from app.plan.week_sessions import QUALITY_MIN_KM
from app.season.frames import WeekFrame
from app.workouts.intensities import estimation_pace_s

TRAJECTORY_VERSION = 2
MIN_EASY_KM = 5.0
# Longest easy run: at most 80 % of the long run and 25 % of the week's volume; the
# target volume is brought down to what the planned runs allow (no 30 km easy run).
EASY_MAX_LONG_RATIO = 0.8
EASY_MAX_SHARE = 0.25
EASY_MAX_KM = 20.0  # beyond, it is a medium-long run, not an easy run
# MP km (workouts and long runs) calibrated for a peak of MP_REF_PEAK_KM, proportional to the peak
# below (at most MP_SCALE_MIN reduction): the MP total of published plans follows the volume.
MP_REF_PEAK_KM, MP_SCALE_MIN = 85.0, 0.5
# Low weekly volume: the shortest easy run is counted in minutes, not as MIN_EASY_KM
LOW_WEEK_KM = 25.0
EASY_LOW_WEEK_MIN = 30
# Volume ramp (Help › Plan, stage 2): inside the week loop, a load week may not exceed the
# volume really achieved by the previous load week by more than RAMP_MAX_FACTOR (or RAMP_MIN_STEP_KM at low
# volume); a recovery week stays below 90 % of it and a taper week below the achieved peak times its factor.
RAMP_MAX_FACTOR = 1.12
RAMP_MIN_STEP_KM = 3.0


def _valid_trajectory(trajectory: dict | None, race: dict, goal: str, total_weeks: int) -> dict | None:
    """Frozen trajectory reusable as is (same race, same goal, same duration),
    copied; None otherwise."""
    if not trajectory or trajectory.get("version") != TRAJECTORY_VERSION:
        return None
    vols = trajectory.get("volumes") or []
    if (trajectory.get("goal") != goal or trajectory.get("race_date") != race["event_date"]
            or trajectory.get("n_weeks") != total_weeks or len(vols) != total_weeks):
        return None
    return {**trajectory, "volumes": list(vols), "long_runs": list(trajectory.get("long_runs") or [None] * total_weeks),
            "adjustments": list(trajectory.get("adjustments") or [])}


def _reprojected_trajectory(trajectory: dict | None, frames: list[WeekFrame], race: dict, goal: str,
                            offset: int, start_km: float, capacity_km: float | None) -> dict | None:
    """Race date changed: the frozen trajectory is realigned on the new duration (same
    peak, past weeks kept, adaptation history kept); None if it is not
    reusable (other goal, old format)."""
    if not trajectory or trajectory.get("version") != TRAJECTORY_VERSION or trajectory.get("goal") != goal:
        return None
    total = len(frames)
    old_long = trajectory.get("long_runs") or []
    capacity = capacity_km or trajectory.get("capacity_km")
    lowered = next((a for a in reversed(trajectory.get("adjustments") or []) if a.get("kind") == "down"), None)
    return {
        **trajectory, "race_date": race["event_date"], "n_weeks": total, "capacity_km": capacity,
        "volumes": reproject_volumes(trajectory.get("volumes") or [], frames, offset, trajectory["peak_km"],
                                     capacity, start_km, lowered),
        "long_runs": [old_long[g] if g < min(offset, len(old_long)) else None for g in range(total)],
        "adjustments": [*(trajectory.get("adjustments") or []),
                        {"kind": "date", "from_week": offset + 1, "previous_race_date": trajectory.get("race_date"),
                         "race_date": race["event_date"]}],
    }


def _new_trajectory(frames: list[WeekFrame], race: dict, goal: str, start_km: float, offset: int,
                    prior_km: float | None, capacity_km: float | None, longest_recent_run_km: float | None,
                    target_vdot: float | None, ambition_km: float | None = None) -> dict:
    total = len(frames)
    peak = peak_volume(goal, start_km, total, prior_km, target_vdot, ambition_km)
    return {
        "version": TRAJECTORY_VERSION, "goal": goal, "race_date": race["event_date"], "n_weeks": total,
        "start_km": round(start_km, 1), "peak_km": peak, "prior_km": prior_km, "capacity_km": capacity_km,
        "longest_recent_run_km": longest_recent_run_km, "frozen_at_week": offset + 1,
        "volumes": week_volumes(frames, start_km, peak, capacity_km, offset),
        "long_runs": [None] * total, "adjustments": [],
    }


def _structure_cap(f: WeekFrame, volume: float | None, long_km: float | None, template: dict,
                   easy_share: float | None = None, q2_min_km: float | None = None,
                   q_min_km: float = QUALITY_MIN_KM, q_share: float | None = None,
                   easy_max_km: float | None = None) -> float | None:
    """Volume achievable with the week's runs: long run + quality workouts
    (~20 % of volume, QUALITY_MIN_KM at least) + capped easy runs (see easy_cap), the achievable
    volume itself serving as the reference (fixed point). None: no cap."""
    if volume is None or f.test:
        return None
    q2_min_km = tuning.get("q2_min_weekly_km") if q2_min_km is None else q2_min_km
    q_share = tuning.get("quality_share") if q_share is None else q_share
    kinds = list(template.values())
    n_q = kinds.count("Q1") + (kinds.count("Q2") if not f.recovery and volume >= q2_min_km else 0)
    n_e = len(kinds) - n_q - (1 if long_km else 0)
    cap = volume
    for _ in range(12):
        cap = min(volume, (long_km or 0) + n_q * max(q_share * cap, q_min_km)
                  + n_e * easy_cap(cap, long_km, easy_share, easy_max_km))
    return cap


def easy_cap(volume: float, long_km: float | None, share: float | None = None, max_km: float | None = None) -> float:
    """Longest easy run of the week: at most 80 % of the long run, `share` (25 %) of the
    volume and EASY_MAX_KM (tuning: easy_max_long_ratio, easy_max_share, easy_max_km); `max_km`: bound of a week
    without a long run (EASY_NO_LONG_MIN)."""
    share = tuning.get("easy_max_share") if share is None else share
    cap = min(share * volume, tuning.get("easy_max_km"))
    if long_km:
        cap = min(cap, tuning.get("easy_max_long_ratio") * long_km)
    if max_km:
        cap = min(cap, max_km)
    return max(cap, MIN_EASY_KM)


def easy_floor_km(volume: float | None, vdot: float) -> float:
    """Shortest easy run of a week (km): MIN_EASY_KM, or 30 min for a slow runner on a low weekly volume."""
    if volume is None or volume >= LOW_WEEK_KM:
        return MIN_EASY_KM
    return min(MIN_EASY_KM, EASY_LOW_WEEK_MIN * 60 / estimation_pace_s(vdot, "easy"))


def without_long(template: dict[int, str]) -> dict[int, str]:
    """Template whose long run is an easy run (number of runs kept)."""
    return {d: "E" if k == "L" else k for d, k in template.items()}


def easy_share_without_long(template: dict[int, str], easy_share: float, q_share: float) -> float:
    """Share of the volume an easy run may take in a week without a long run: what the other runs leave, plus 25 %."""
    kinds = list(template.values())
    if "L" in kinds or "E" not in kinds:
        return easy_share
    n_q = kinds.count("Q1") + kinds.count("Q2")
    return max(easy_share, 1.25 * (1 - q_share * n_q) / kinds.count("E"))


def _taper_from_capped(frames: list[WeekFrame], volumes: list[float | None]) -> list[float | None]:
    """Taper realigned on the actually achievable peak (capped volumes of the load weeks)."""
    build = [v for f, v in zip(frames, volumes, strict=True) if f.taper_step is None and v is not None]
    n_taper = sum(1 for f in frames if f.taper_step is not None)
    if not build or not n_taper:
        return volumes
    peak = max(build)
    factors = TAPER_FACTORS[n_taper]

    def factor(f: WeekFrame) -> float:
        return f.taper_factor if f.taper_factor is not None else factors[f.taper_step]

    return [round(min(v, peak * factor(f)), 1) if v is not None and f.taper_step is not None else v
            for f, v in zip(frames, volumes, strict=True)]


def _long_limits(road: RoadGoal, level_vdot: float | None, vdot: float, runs: int) -> lr.LongRunLimits:
    """Bounds of the long runs of a short road race: level and duration caps, duration
    floor, share of volume (higher at 4 runs or fewer), converted to km at the pace of the
    long runs (base endurance of the current level)."""
    pace = estimation_pace_s(vdot, "easy")
    return lr.LongRunLimits(
        cap_km=min(road.long_cap_km(level_vdot), road.long_max_min * 60 / pace),
        floor_km=road.long_min_min * 60 / pace,
        share=road.long_share,
        max_share=(lr.TWO_RUNS_LONG_SHARE if runs == 2 else road.long_max_share_low_runs if runs <= 4
                   else road.long_max_share),
        taper_of_peak=road.taper_long_of_peak,
        low_volume_km=road.low_volume_km,
        low_floor_km=road.low_long_min_min * 60 / pace,
    )


def mp_km_scale(volumes: list[float]) -> float:
    """Factor of MP km (long runs and workouts): 1 from a peak of MP_REF_PEAK_KM,
    proportional to the peak below (the MP total of published plans follows the volume)."""
    peak = max(volumes, default=MP_REF_PEAK_KM)
    return min(max(peak / MP_REF_PEAK_KM, MP_SCALE_MIN), 1.0)


def _long_min_share(template: dict, easy_share: float | None = None, q_share: float | None = None) -> float:
    """Minimum share of the long run: what the other runs cannot carry."""
    q_share = tuning.get("quality_share") if q_share is None else q_share
    easy_share = tuning.get("easy_max_share") if easy_share is None else easy_share
    kinds = list(template.values())
    n_q = kinds.count("Q1") + kinds.count("Q2")
    n_e = kinds.count("E")
    return 1 - q_share * n_q - easy_share * n_e


def ramp_limit(f: WeekFrame, is_load: bool, prev_load_target: float, peak_load_target: float,
                n_taper: int, mini: bool = False) -> float | None:
    """Forward ramp: volume bound of a week from what the previous load week achieved (load week: ramp
    factor or minimal step; recovery week: 90 %; B race week (`mini`): mini-taper factor; taper week: factor of
    the achieved peak)."""
    if mini:
        return sr.MINI_TAPER_FACTOR * prev_load_target
    if is_load:
        return max(prev_load_target * tuning.get("ramp_max_factor"), prev_load_target + tuning.get("ramp_min_step_km"))
    if f.recovery and not f.test and f.taper_step is None and not f.race_week:
        return 0.9 * prev_load_target
    if f.taper_step is not None:
        return peak_load_target * (f.taper_factor if f.taper_factor is not None
                                   else TAPER_FACTORS[n_taper][f.taper_step])
    return None


def volume_trajectory(*, maintenance: bool, goal: str, race: dict | None, road: RoadGoal | None,
                       first_monday: date, offset: int, n_train: int, start_km: float, maintenance_km: float | None,
                       test_races: bool, trajectory: dict | None, level_vdot: float, runs: int,
                       ambition_vdot: float | None, endurance_now: float | None, race_fraction: float | None,
                       max_week_km: float | None, prior_km: float | None, capacity_km: float | None,
                       longest_recent_run_km: float | None, target_vdot: float | None, cycle: dict | None = None):
    """Week frames, volume trajectory and planned volumes of the plan: (frames, trajectory, volumes, store).
    `cycle`: volume of a maintenance cycle (start, target, week it starts from, km its runs need).
    `store`: new or realigned trajectory, its future values are frozen at the end of the build."""
    store = True
    if maintenance:
        frames = maintenance_frames(first_monday - timedelta(weeks=offset), n_train, align_iso=not maintenance_km)
        traj = None
        c = cycle or {"start": start_km, "target": start_km, "week": 0, "floor": 0.0}
        volumes: list[float | None] = mt.volumes(frames, c["start"], c["target"], c["week"], c["floor"],
                                                 tuning.get("recovery_week_factor"))
    else:
        priority = race.get("priority") or "A"
        frames = race_frames(goal, n_train + offset, test_races, first_monday - timedelta(weeks=offset), race["event_date"],
                             priority)
        traj = _valid_trajectory(trajectory, race, goal, len(frames))
        if traj and (traj.get("priority") or "A") != priority:
            traj = None  # the race changed priority: its taper, hence its volumes
        if traj:
            store = False
        else:
            # target peak: ambition of the target time, raised when there is endurance to build
            if is_trail_goal(goal):  # trail: peak of its category, in km-effort like the whole trajectory
                ambition = trail_peak_km(goal, runs, level_vdot)
            else:
                ambition = road.peak_target_km(level_vdot, runs) if road else ambition_peak_km(goal, ambition_vdot)
            if endurance_now is not None and not is_trail_goal(goal):  # road race-pace endurance only
                ambition *= en.volume_boost(endurance_now, en.end_fraction(goal, race_fraction))
            if max_week_km:
                ambition = min(ambition, max_week_km)
            traj = (_reprojected_trajectory(trajectory, frames, race, goal, offset, start_km, capacity_km)
                    or _new_trajectory(frames, race, goal, start_km, offset, prior_km, capacity_km,
                                       longest_recent_run_km, target_vdot, ambition))
        if priority != "A":
            traj["priority"] = priority
        volumes = traj["volumes"]
        if max_week_km:  # upcoming weeks only; reference kept in the frozen trajectory
            volumes = limit_volumes(volumes, frames, offset, max_week_km)
    return frames, traj, volumes, store


def forced_recovery(frames: list[WeekFrame], volumes: list[float | None], recovery_weeks: dict[str, bool] | None,
                     first_monday: date, offset: int, max_week_km: float | None):
    """Recovery weeks imposed or removed by the user (`{ISO Monday: bool}`), upcoming weeks only, never in the
    taper, race week nor test race week. Applied to the skeleton before the long runs and the workouts, so that
    the week is built exactly like a structural load (or recovery) week: frame flag switched, volume of the
    trajectory ÷ (or ×) the recovery factor, i.e. the load level of the cycle (week_volumes: a recovery week
    is the level × the factor). Returns (frames, volumes, {global week: scale}); the frozen trajectory keeps
    the structural values (divide by the scale to store)."""
    scale: dict[int, float] = {}
    if not recovery_weeks:
        return frames, volumes, scale
    frames, volumes = list(frames), list(volumes)
    factor = tuning.get("recovery_week_factor")
    for g in range(offset, len(frames)):
        f = frames[g]
        forced = recovery_weeks.get((first_monday + timedelta(weeks=g - offset)).isoformat())
        if forced is None or forced == f.recovery or f.taper_step is not None or f.race_week or f.test:
            continue
        frames[g] = replace(f, recovery=forced)
        scale[g] = factor if forced else 1 / factor
        if volumes[g] is not None:
            v = volumes[g] * scale[g]
            if max_week_km and not forced:  # a load week never exceeds the user's cap
                v = min(v, max(max_week_km, volumes[g]))
                scale[g] = v / volumes[g] if volumes[g] else scale[g]
            volumes[g] = round(v, 1)
    return frames, volumes, scale


def _frozen_long(traj: dict | None, store: bool, max_week_km: float | None, scale: dict[int, float]) -> list | None:
    """Long runs of a frozen trajectory; None (recomputed) when the cap changes the volumes, and in the weeks whose
    recovery is imposed or removed."""
    if store or not traj or max_week_km:
        return None
    return [None if g in scale else km for g, km in enumerate(traj["long_runs"])] if scale else traj["long_runs"]


def _fitted_long_runs(kms: list[float | None], frames: list[WeekFrame], volumes: list[float | None], profiles: list[dict],
                      offset: int, vdot: float, cycle: bool) -> list[float | None]:
    """Long runs of the weeks whose template has one (test races kept); in maintenance, shortened to leave the other
    runs their km."""
    out = list(kms)
    for g in range(offset, len(out)):
        tpl = profiles[g]["template"]
        if out[g] is None or frames[g].test:
            continue
        if "L" not in tpl.values():
            out[g] = None
        elif cycle:
            rest = mt.km_of(mt.QUALITY_MIN, vdot) + (len(tpl) - 2) * easy_floor_km(volumes[g], vdot)
            out[g] = max(min(out[g], int((volumes[g] - rest) * 2) / 2), lr.LONG_SHOWN_MIN_KM)
    return out


def _capped_by_runs(frames: list[WeekFrame], volumes: list[float | None], kms: list[float | None], profiles: list[dict],
                    offset: int) -> list[float | None]:
    """Volumes of the upcoming weeks within what their runs can carry."""
    caps = [None if g < offset
            else _structure_cap(frames[g], volumes[g], kms[g], p["template"], p["easy_share"], *p["q_thresholds"],
                                easy_max_km=p["easy_max_km"])
            for g, p in enumerate(profiles[:len(frames)])]
    return cap_volumes(volumes, caps)


def _after_break(frames: list[WeekFrame], kms: list[float | None], caps: dict[int, float]) -> list[WeekFrame]:
    """Long runs (`kms`, changed in place) within the caps of the return weeks; returns the frames."""
    for k, (g, cap) in enumerate(caps.items()):
        if k == 0 or kms[g] > cap:  # a test there becomes a long run
            frames = [replace(f, test=None) if f.index == g and f.test else f for f in frames]
        kms[g] = min(kms[g], cap)
    return frames


def long_runs_and_volumes(frames: list[WeekFrame], volumes: list[float | None], traj: dict | None, store: bool,
                           profiles: list[dict], *, maintenance: bool, goal: str, level: str, road: RoadGoal | None,
                           level_vdot: float, vdot: float, runs: int, template: dict[int, str], q_share: float,
                           offset: int, spec_start: int, longest_recent_run_km: float | None,
                           max_week_km: float | None, scale: dict[int, float] | None = None, cycle: bool = False,
                           trail_runs=None, return_caps=None):
    """Long runs (safety rule), then volumes capped by what the runs allow; a new trajectory stores them.
    Returns (frames, volumes, long run distances, long run plan, marathon-pace scale). The frames lose the
    test races that are too long compared with the recent runs. `trail_runs`: long runs of a trail plan, in km-effort
    (frames, volumes -> list, app.plan.trail_long). `return_caps`: long runs -> longest one allowed in the weeks after an
    interruption (app.plan.interruption), not stored in the trajectory."""
    scale = scale or {}
    frozen_long = _frozen_long(traj, store, max_week_km, scale)
    past_long = (traj or {}).get("past_long_runs")
    # longest easy run: 25 % of volume, more at 3 runs for a short road race
    easy_share = plan_profile(goal, maintenance).easy_max_share(runs, tuning.get("easy_max_share"))
    min_share = _long_min_share(template, easy_share, q_share)
    limits = _long_limits(road, level_vdot, vdot, runs) if road else None

    def long_kms(fr: list[WeekFrame]) -> list[float | None]:
        if trail_runs:  # trail: km-effort of the long run (app.plan.trail_long)
            found = trail_runs(fr, volumes)
            found = [*frozen_long[:offset], *found[offset:]] if frozen_long else found
        else:
            found = lr.long_run_km(goal, fr, volumes, offset, longest_recent_run_km, frozen_long, spec_start,
                                   past_long, runs, min_share, limits)
        return _fitted_long_runs(found, fr, volumes, profiles, offset, vdot, cycle)

    # long runs (safety rule), then volume capped by what the runs allow
    kms = long_kms(frames)
    unsafe = lr.unsafe_tests(frames, kms, offset, longest_recent_run_km, frozen_long, past_long)
    if unsafe:  # test race too long compared with recent runs: normal recovery week
        frames = [replace(f, test=None) if f.index in unsafe else f for f in frames]
        kms = long_kms(frames)
    # Short road race, frozen trajectory reused: its volumes were already capped at creation;
    # re-capping them with the (shorter) long runs resulting from this cap would lower them
    # at each recomputation. The marathon keeps its original computation.
    if store or not road:
        volumes = _capped_by_runs(frames, volumes, kms, profiles, offset)
    if not maintenance:
        volumes = _taper_from_capped(frames, volumes)
    if frozen_long is None:  # long runs realigned on the final volumes
        kms = long_kms(frames)
    if traj:
        if store:  # structural values (recovery imposed / removed: scale undone)
            traj["volumes"] = [round(v / scale[g], 1) if g in scale and v is not None else v
                               for g, v in enumerate(volumes)]
            traj["long_runs"] = [*traj["long_runs"][:offset], *kms[offset:]]
        # past weeks: frozen distances (for the content of the runs placed at D-14 / D-7)
        kms = [*traj["long_runs"][:offset], *kms[offset:]]
    if return_caps:
        frames = _after_break(frames, kms, return_caps(kms))
    mp_scale = mp_km_scale([v for v in volumes if v is not None])
    long_plan = lr.long_run_plan(goal, frames, kms, road.long_race_pace(level_vdot) if road else 0.0, mp_scale, level)

    return frames, volumes, kms, long_plan, mp_scale


tuning.provide({
    "ramp_max_factor": RAMP_MAX_FACTOR,
    "ramp_min_step_km": RAMP_MIN_STEP_KM,
    "easy_max_share": EASY_MAX_SHARE,
    "easy_max_km": EASY_MAX_KM,
    "easy_max_long_ratio": EASY_MAX_LONG_RATIO,
})
