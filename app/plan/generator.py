"""Preparation plan towards a race, week by week.

Assembles separate building blocks:
- skeleton (phases proportional to the duration, recovery weeks, taper, test races):
  app.plan.periodization ;
- weekly volume (peak according to ambition and history, ramp, adaptation): app.plan.volume;
- long runs (safe distance, marathon pace): app.plan.long_runs;
- quality workouts, pace reminders, test races: app.plan.sessions (library
  app.workouts.library, paces recomputed via app.workouts.render);
- strength and cycling: app.plan.placement; numerical summary: app.plan.meta.

5 km / 10 km / half: their own rules (duration, peak according to level and number of runs,
long runs, progressive race-pace workouts, taper, last days, test
races) come from one table per goal, app.plan.road_goals; the marathon keeps the
constants of this module and of the modules above.

Without a race (`race=None`), fitness maintenance plan: 4-week cycle at stable
volume (3 normal + 1 recovery, aligned on the calendar), the chosen workout types in turn
and a long run when the volume allows it (app.plan.maintenance). `maintenance_focus` (app.plan.maintenance_focus)
steers it towards what is missing: the quality type not trained recently first, a single
quality per week if easy volume is lacking.

Frozen trajectory: a plan towards a race returns its `trajectory` (volumes and long runs
planned for the whole prep). A saved plan (app.plan.saved) keeps it and passes it back at
each recomputation: the planned progression is held, only a downward adaptation is
possible (volume.adapt_volumes, long-run safety rule). An unsaved plan
is recomputed at each opening from recent volume.
"""

from dataclasses import dataclass, field, replace
from datetime import date, timedelta

from app.fitness.vdot import compute_vdot, race_time_s, mas_kmh
from app.goals.modes import phase_label
from app.plan import interruption as ir
from app.plan import season_dose as sd
from app.plan import season_races as sr
from app.plan import terrain as pt
from app.plan import maintenance as mt
from app.plan import urban
from app.plan import dosing
from app.plan.alternatives import Alternatives
from app.fitness import endurance as en
from app.plan import long_runs as lr
from app.plan import needs
from app.plan import pace_ramp
from app.plan import sessions as ss
from app.plan.meta import plan_meta
from app.plan.periodization import (
    BASE,
    DEVELOPMENT,
    MAINTENANCE,
    SPECIFIC,
    TAPER,
    TAPER_FACTORS,
    maintenance_frames,
    quality_table,
    race_frames,
    specific_start,
)
from app.season.frames import WeekFrame, governing_race_date, race_week_stub
from app.season.model import SeasonRace
from app.plan import tuning
from app.plan.placement import add_rides, add_strength, strength_count
from app.plan import load_channels as lc
from app.plan import trail_content as tc
from app.plan import trail_long as tl
from app.plan.trail_goals import TRAIL_GOALS, easy_kmh, is_trail_goal
from app.plan.trail_goals import peak_km as trail_peak_km
from app.plan.goal_profile import RACE_WEEK_REMINDERS, GoalProfile, goal_profile, plan_profile
from app.plan.road_goals import RoadGoal, road_goal
from app.plan.volume import (
    MIN_START_KM,
    ambition_peak_km,
    cap_volumes,
    limit_volumes,
    peak_volume,
    reproject_volumes,
    week_volumes,
)
from app.plan import easy_runs as er
from app.plan.week_layout import adjacent_hard, custom_template
from app.workouts.intensities import estimation_pace_s
from app.workouts.library import SHORT_MAS
from app.workouts.render import RacePace

MARATHON_KM = 42.195
TRAJECTORY_VERSION = 2
MIN_EASY_KM = 5.0
RACE_WEEK_EASY_MAX_KM = 10.0
PRE_RACE_EASY_MAX_KM = 6.0  # easy run of D-2
# Longest easy run: at most 80 % of the long run and 25 % of the week's volume; the
# target volume is brought down to what the planned runs allow (no 30 km easy run).
EASY_MAX_LONG_RATIO = 0.8
EASY_MAX_SHARE = 0.25
EASY_MAX_KM = 20.0  # beyond, it is a medium-long run, not an easy run
QUALITY_MIN_KM = 9.0  # a quality workout is rarely shorter (warm-up included)
Q2_DROP_TOLERANCE = 0.06  # minimum volume of the runs above the target by more than this (+ 1 km): 2nd quality dropped
OVERFILL_TOLERANCE = 0.1  # beyond, the week's optional easy runs are removed
# Below this weekly volume, a single quality workout: the 2nd becomes an easy run again (80/20).
Q2_MIN_WEEKLY_KM = 35
QUALITY_SHARE = 0.2  # target share of volume per quality workout (warm-up included)
# Marathon, specific block: km at marathon pace targeted in the weekday workout (Q1), from the
# 1st to the last load week (8 km to 12 km: 8 km tempo, 4 × 3 km, 6 × 2 km), Hansons
# tempos of 5 to 8 mi. With the MP long runs, the total of the last 10 weeks stays
# within the range of published plans (~1.2 × the peak; Arphysio 3h00 ≈ 1.0, Hansons 1.3-1.4,
# Pfitzinger 0.3-0.5: research notes: marathon pace volume of published plans).
MP_MIDWEEK_KM = (8, 12)
MP_TAPER_MIDWEEK_KM = 12  # 1st taper week (D-20 to D-14)
# MP km (workouts and long runs) calibrated for a peak of MP_REF_PEAK_KM, proportional to the peak
# below (at most MP_SCALE_MIN reduction): the MP total of published plans follows the volume.
MP_REF_PEAK_KM, MP_SCALE_MIN = 85.0, 0.5
# Low volume: the weekday MP workout does not exceed ~30 % of the week, warm-up and
# cool-down (~5 km) included; at least MP_MIDWEEK_MIN_KM at MP (3 × 2 km).
MP_MIDWEEK_SHARE, MP_MIDWEEK_OVERHEAD_KM, MP_MIDWEEK_MIN_KM = 0.3, 5.0, 6.0
# Marathon: a single MP workout per week. The week the long run contains MP
# (one in two in the specific block, McMillan), the weekday workout is a threshold one and the 2nd quality
# becomes an easy run again (Pfitzinger: threshold + MP long run; the other week, MP workout + threshold + easy
# long run). Total MP over the last 10 weeks ~110-130 km (see meta.MP_TARGET_KM).
# Budget of the quality workouts of a load week (warm-up included): the volume minus
# the long run and a minimal easy run per template easy run (requested frequency held), at most
# QUALITY_MAX_SHARE of volume (Pfitzinger, Daniels: ~30-40 % of volume in the key workouts).
QUALITY_MAX_SHARE = 0.4
# Specific block, gap to close (pace_ramp dose): share of volume allowed to the quality workouts
# raised by this value at the maximum dose, so that the 2nd race-pace workout is not cut short.
QUALITY_DOSE_EXTRA_SHARE = 0.1
# Short road races: race-pace workout at most 1 km above the targeted km (low volume)
RP_MAX_OVER_KM = 1.0
TAPER_LAST_MP_SESSION = "mp-40min"  # week D-13 to D-7: last long MP workout (D-12)
STRIDES_SESSION = "easy-strides"
# Hard dated workouts: the day before and the day after, a hard template workout becomes an easy run
# (long run moved one day earlier if possible). The short pace reminders are not included.
DATED_HARD = ("long", "taper_quality")
HARD_SLOTS = ("Q1", "Q2", "Q3", "L", "T")  # Q3: 3rd quality set by the setting (never in a template)
# 3rd quality workout ("3 quality workouts" setting): minimum week volume (as a multiple
# of the 2nd quality threshold) and extra share of quality volume (QUALITY_MAX_SHARE + this one)
Q3_MIN_WEEKLY_FACTOR = 1.15
Q3_EXTRA_SHARE = 0.08  # quality budget widened to keep room for the 3rd

DAY_NAMES = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]

# Running days according to the number of runs per week: Q1 / Q2 = quality, L = long,
# E = easy run (T = test race, instead of the long run). 7 runs: short road races
# only (road_goals.max_runs); the marathon stops at 6.
WEEK_TEMPLATES = {
    2: {2: "Q1", 6: "L"},
    3: {1: "Q1", 3: "E", 6: "L"},
    4: {1: "Q1", 2: "E", 4: "Q2", 6: "L"},
    5: {0: "E", 1: "Q1", 3: "Q2", 4: "E", 6: "L"},
    6: {0: "E", 1: "Q1", 2: "E", 3: "Q2", 5: "E", 6: "L"},
    7: {0: "E", 1: "Q1", 2: "E", 3: "Q2", 4: "E", 5: "E", 6: "L"},
}
# Short road races with 3 runs: quality, 2nd quality, long run (road_goals.two_quality_low_runs)
ROAD_TEMPLATE_3 = {1: "Q1", 3: "Q2", 6: "L"}

# Maintenance (app.plan.maintenance): the chosen workout types in turn (a single quality workout below
# Q2_MIN_WEEKLY_KM, two above).
MAINTENANCE_LABEL = "maintenance (stable volume, quality workouts in turn)"
# Low weekly volume: the shortest easy run is counted in minutes, not as MIN_EASY_KM
LOW_WEEK_KM = 25.0
EASY_LOW_WEEK_MIN = 30
EASY_NO_LONG_MIN = 80  # week without a long run: longest easy run (min), so that it does not become one
MAINTENANCE_WEEKS = 4
STRENGTH_TAPER = 1
# Marathon and half: speed is maintained until the taper. In the specific block, a 2nd quality
# workout in SPECIFIC_SPEED_EVERY is a MAS workout instead of threshold (French plans: "a MAS workout every
# 15 days in the specific phase"; Daniels: I/R every ~2 weeks; Pfitzinger: VO2max
# 5 × 1000-1200 m until the taper; L'Équipe 3h00 plan: MAS until D-10).
SPEED_GOALS = ("marathon", "half")
SPEED_CATEGORIES = ["VO2max / MAS"]
# Week with a single quality workout (setting, recovery week, low volume, 3 runs): 0 = the workout is drawn
# from the Q1 categories of the phase only (the Tuning table is followed as shown); 1 = it alternates with
# the Q2 family (French 3-workout plans: base / build Q1 + Q2 categories, specific block race pace one
# week in two, base fallback of the marathon / half on hill sprints / strides).
SINGLE_QUALITY_ALTERNATE = 0
# Tuning parameters replaced by the road goal table in a week with 3 runs and 2 qualities (road_goals:
# q2_min_weekly_km, quality_share_low_runs, quality_max_share_low_runs): listed in the plan when tuned
LOW_RUNS_ROAD_KEYS = ("q2_min_weekly_km", "quality_share", "quality_max_share")


def _steady(categories: list[str]) -> list[str]:
    """Categories without the speed ones (SPEED_CATEGORIES), all of them if nothing else remains."""
    return [c for c in categories if c not in SPEED_CATEGORIES] or list(categories)
SPECIFIC_SPEED_EVERY = 2
# 10 km: short MAS reps all weeks until this position of build + specific, every other week until the next, then none
SHORT_MAS_FULL_UNTIL, SHORT_MAS_NONE_FROM = 0.35, 0.7
# 10 km: same MAS / threshold alternation in the specific block (road_goals.QUALITY_10K; without it, the
# rotation always takes the least used category: MAS every week, no more threshold)
SPECIFIC_ALTERNATE_GOALS = (*SPEED_GOALS, "10k")
# Preps (not maintenance): the 2nd quality workout may exceed the rest of the week's budget by at most
# Q2_OVER_KM, taken from the easy runs (otherwise it is always the shortest of the pool, e.g. the same
# 4 × 4 min every week; long MAS workouts are ~5 km of effort and 12-13 km in total, the difference
# coming from the warm-up and recoveries).
Q2_OVER_KM = 2.0
# Intensity slider (perceived effort, app.plan.feedback): -2 (fatigue) to +2 (margin). Per level:
# volume factor, shift of the quality workout level (VDOT), 2nd quality replaced by
# an easy run. Upcoming weeks only; never an increase during the taper and race week.
# The long run only decreases with volume (negative levels), never increases (+10 % rule).
ADJUST_EFFECTS = {
    -2: (0.85, -1.0, True),
    -1: (0.92, -0.5, False),
    0: (1.0, 0.0, False),
    1: (1.05, 0.5, False),
    2: (1.08, 1.0, False),
}


# Selection rule shown for the dated workouts of the taper (workout detail, see special_session)
TAPER_RULES = {
    "long": "taper calendar: dated long run before the race, distance reduced from the peak",
    "taper_quality": "taper calendar: dated quality workout, shortened, race pace kept",
    "reminder": "race week: race-pace reminder, a few km at race pace",
    "reminder_short": "race week: short race-pace reminder",
}

# Plan update (build_plan's `previous_quality`): the workout the stored plan had on a day is kept if it
# still fits, unless the quality level of the week (VDOT of its paces) moved by at least this much
# (intensity slider, quality workouts run clearly faster / slower than planned): then the day's
# workout is chosen again for the new level.
QUALITY_REPICK_VDOT = 0.5


def adjust_effect(level: int, frame: WeekFrame) -> tuple[float, float, bool]:
    """(volume factor, VDOT shift of the quality workouts, without 2nd quality) of a level."""
    factor, dv, drop = ADJUST_EFFECTS[max(-2, min(2, int(level or 0)))]
    if frame.taper_step is not None or frame.race_week:
        factor, dv = min(factor, 1.0), min(dv, 0.0)
    return factor, dv, drop


def race_day_of_week(race_date: date | None, monday: date) -> int:
    """Day of the race in the week of Monday `monday` (0-6), -1 outside this week."""
    if not race_date:
        return -1
    d = (race_date - monday).days
    return d if 0 <= d < 7 else -1


# Road goals the plan picker offers (a trail goal comes from its race: app.plan.service.race_goal)
PLAN_GOALS = ("5k", "10k", "half", "marathon")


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
    return {
        **trajectory, "race_date": race["event_date"], "n_weeks": total, "capacity_km": capacity,
        "volumes": reproject_volumes(trajectory.get("volumes") or [], frames, offset, trajectory["peak_km"],
                                     capacity, start_km),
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


def training_weeks(first_monday: date, race_date: date) -> int:
    """Calendar prep weeks: those whose Thursday falls before the race (or on the same
    day). Race at the start of the week (Monday to Wednesday): the week containing it has
    almost no training days left, the previous one plays the role of race
    week (volume, pace reminders); the race week is added afterwards."""
    return max(1, (race_date - (first_monday + timedelta(days=3))).days // 7 + 1)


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


def _without_long(template: dict[int, str]) -> dict[int, str]:
    """Template whose long run is an easy run (number of runs kept)."""
    return {d: "E" if k == "L" else k for d, k in template.items()}


def _easy_share_without_long(template: dict[int, str], easy_share: float, q_share: float) -> float:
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


def race_pacecale(volumes: list[float]) -> float:
    """Factor of MP km (long runs and workouts): 1 from a peak of MP_REF_PEAK_KM,
    proportional to the peak below (the MP total of published plans follows the volume)."""
    peak = max(volumes, default=MP_REF_PEAK_KM)
    return min(max(peak / MP_REF_PEAK_KM, MP_SCALE_MIN), 1.0)


def _volume_bounded_mp(km: float, target: float) -> float:
    return max(min(km, MP_MIDWEEK_SHARE * target - MP_MIDWEEK_OVERHEAD_KM), MP_MIDWEEK_MIN_KM)


def _long_min_share(template: dict, easy_share: float | None = None, q_share: float | None = None) -> float:
    """Minimum share of the long run: what the other runs cannot carry."""
    q_share = tuning.get("quality_share") if q_share is None else q_share
    easy_share = tuning.get("easy_max_share") if easy_share is None else easy_share
    kinds = list(template.values())
    n_q = kinds.count("Q1") + kinds.count("Q2")
    n_e = kinds.count("E")
    return 1 - q_share * n_q - easy_share * n_e


class _WeekSessions:
    """Choice of the quality workouts of a week (rotation shared by the whole plan).

    Short road race (`road`): in the specific block, the weekday workout is a race-pace
    workout whose km at that pace rise from the start to the end of the block (bounds according to the level
    `level_vdot`, at most a share of volume); a week with a single quality (setting, template,
    recovery week, low volume) draws from the Q1 categories only, unless `single_quality_alternate`
    (then base / build alternate between the two workout families of the phase, and the specific
    block has race pace one week in two, the last load week included); test race week: lightest workout, no 2nd quality; week whose
    long run finishes at race pace (`long_race_pace_weeks`, half): it counts as a
    quality workout, no 2nd quality and weekday workout at threshold; half: last dated
    race-pace workout at D-10.

    Marathon: week whose long run contains MP (`long_mp_weeks`): weekday workout
    at threshold, no 2nd quality (a single MP workout per week).
    Load week: quality workouts within the week's budget (`budget`, see
    QUALITY_MAX_SHARE), the 2nd becomes an easy run again if it does not allow it."""

    def __init__(self, goal: str, level: str, frames: list[WeekFrame], race_pace: RacePace | None,
                 road: RoadGoal | None = None, level_vdot: float | None = None, template: dict | None = None,
                 long_race_pace_weeks: set[int] | None = None, long_mp_weeks: set[int] | None = None):
        self.goal, self.level, self.race_pace = goal, level, race_pace
        self.road, self.level_vdot = road, level_vdot
        self.long_rp = long_race_pace_weeks or set()
        self.long_mp = long_mp_weeks or set()
        self.day_means = None  # means of the day being filled (app.plan.terrain); None: no terrain constraint
        self.terrain_profile = None  # terrain profile of the plan (local climbs, app.plan.terrain)
        self.week_km = 0.0  # volume of the week being built
        self.mp_scale = 1.0  # MP km scaled to the plan volume (see MP_REF_PEAK_KM)
        self.rp_dose = 0.0  # race-pace dose according to the gap to close (see app.plan.pace_ramp)
        self.rotation = ss.Rotation()
        self.set_template(template)
        self.spec_q2 = 0  # 2nd workouts of the specific block already chosen (MAS / threshold alternation)
        self.dev_q1 = 0  # 1st build workouts already chosen (race pace one in N)
        self.frames = frames
        self.big_descent = lc.big_descent_weeks(goal, frames) if is_trail_goal(goal) else set()
        self.last_descent: int | None = None  # trail: week of the last descent session (app.plan.trail_content)
        self.spec_start = specific_start(frames)
        self.last_build = max((f.index for f in frames if f.taper_step is None), default=0)

    def set_template(self, template: dict | None) -> None:
        """Settings that depend on the number of runs of the week (template); called each
        week when the number of workouts changes during the plan (`runs_changes`)."""
        road = self.road
        self.has_q2 = "Q2" in (template or {}).values()
        # 2nd quality thresholds: those of the short road race (low volume possible), otherwise the marathon's
        runs = len(template or {})
        low = bool(road and road.low_runs_two_quality(runs))  # short road race with 3 runs
        self.q2_min_km = road.q2_min_weekly_km if low else tuning.get("q2_min_weekly_km")
        self.q_min_km = road.quality_min_km if low else QUALITY_MIN_KM
        self.q_share = road.quality_share(runs, tuning.get("quality_share")) if road else tuning.get("quality_share")
        self.rp_share = road.race_pace_share_for(runs) if road else 0.0
        self.n_extra = 0  # 3rd quality this week: one more place kept in the budget

    def _pool(self, categories: list[str], phase: str | None, frame: WeekFrame | None = None,
              slot: str = "Q1") -> list[dict]:
        if phase == MAINTENANCE and categories and categories[0] in mt.TYPES:  # chosen types (app.plan.maintenance)
            found = mt.pool(categories, self.goal, self.level, self.week_km)
            return (pt.keep_allowed(found, self.day_means, self.terrain_profile)
                    or mt.pool(["threshold"], self.goal, self.level, self.week_km))
        window_of = None
        if frame is not None and phase != MAINTENANCE and not frame.test and frame.taper_step is None:  # test and taper weeks keep their lightest workout
            progress, factor = needs.week_progress(frame, self.frames), needs.dose_factor(frame)

            def window_of(structure):
                return needs.dose_window(structure, self.level, progress, factor)
        found = ss.pool(categories, self.goal, self.level, None if phase == MAINTENANCE else phase,
                        window_of=window_of)
        # workouts the day's means and local climbs allow (V2-4.2, V2-4.7); none: threshold instead
        allowed = pt.keep_allowed(found, self.day_means, self.terrain_profile)
        if found and not allowed and categories != ["Threshold"]:  # threshold of the phase, else of any phase
            return self._pool(["Threshold"], phase, frame, slot) or ss.pool(["Threshold"], self.goal, self.level)
        found = allowed
        if is_trail_goal(self.goal) and phase != MAINTENANCE:  # trail structures of the phase / slot (app.plan.trail_content)
            found = tc.filter_hills(found, tc.hills_domains(self.goal, frame, slot, self.big_descent, self.last_descent))
        if self.goal in SPEED_GOALS and phase in (DEVELOPMENT, SPECIFIC):
            # short MAS in base, long repetitions afterwards (400 m puis 1000 m)
            found = [w for w in found if w["id"] not in SHORT_MAS and w.get("domain") != "mas_short"] or found
        elif (self.goal == "10k" and frame is not None and phase in (DEVELOPMENT, SPECIFIC)
              and not self._short_mas_allowed(frame)):
            found = [w for w in found if w["id"] not in SHORT_MAS and w.get("domain") != "mas_short"] or found
        return found

    def _short_mas_allowed(self, frame: WeekFrame) -> bool:
        """10 km: short MAS reps fade out as the race gets closer (speed is developed early, race
        pace takes over): all weeks in the first part of build + specific, every other week in the
        middle, none at the end (SHORT_MAS_FULL_UNTIL / SHORT_MAS_NONE_FROM)."""
        span = [f.index for f in self.frames if f.phase in (DEVELOPMENT, SPECIFIC) and f.taper_step is None]
        if len(span) < 2 or frame.index not in span:
            return True
        position = (frame.index - span[0]) / (span[-1] - span[0])
        if position < SHORT_MAS_FULL_UNTIL:
            return True
        return position < SHORT_MAS_NONE_FROM and frame.index % 2 == 0

    def _midweek_mp_km(self, g: int, target: float) -> float:
        """MP km targeted in the weekday workout of the specific block (marathon), bounded by the
        week's volume."""
        lo, hi = MP_MIDWEEK_KM
        span = max(self.last_build - self.spec_start, 1)
        km = lo + (hi - lo) * min(max((g - self.spec_start) / span, 0.0), 1.0)
        return _volume_bounded_mp(km * self.mp_scale, target)

    def _race_pace_km(self, g: int, target: float) -> float:
        """Race-pace km targeted in the specific workout of week `g` (short road
        race), bounded by the week's volume."""
        lo, hi = self.road.race_pace_session_km(self.level_vdot)
        lo = pace_ramp.raised_lo(lo, hi, self.rp_dose)  # gap to close: start of block raised
        span = max(self.last_build - self.spec_start, 1)
        km = lo + (hi - lo) * min(max((g - self.spec_start) / span, 0.0), 1.0)
        return max(min(km, self.rp_share * target), self.road.race_pace_min_km)

    def _rp_pick(self, cands: list[dict], q_vdot: float, km: float, cap: float | None = None) -> dict | None:
        """Race-pace workout closest to `km` (without exceeding it by more than
        RP_MAX_OVER_KM if possible: low volume; at most `cap` km in total)."""
        return self.rotation.pick(cands, q_vdot, km, metric="rp_km", race_pace=self.race_pace,
                                  race_intensity=self.road.race_intensity, max_over=RP_MAX_OVER_KM, max_km=cap)

    def single_quality(self, f: WeekFrame, target: float) -> bool:
        """Week without a 2nd quality workout (template, recovery week, low volume)."""
        return not self.has_q2 or f.recovery or target < self.q2_min_km

    def taper_quality(self, q_vdot: float, target: float = 0.0) -> dict | None:
        """Last quality workout (D-12): 40 min at MP for the marathon; half (D-10): half-pace
        workout at the start-of-block volume; otherwise the lightest specific workout."""
        if self.goal == "marathon":
            return ss.by_id(TAPER_LAST_MP_SESSION, q_vdot, self.race_pace)
        if self.road and self.road.taper_race_pace:
            lo, _ = self.road.race_pace_session_km(self.level_vdot)
            km = max(min(lo, self.rp_share * target), self.road.race_pace_min_km)
            return self._rp_pick(self._pool(quality_table(self.goal, TAPER)[0], TAPER), q_vdot, km)
        return self.rotation.pick(self._pool(quality_table(self.goal, TAPER)[0], "taper"), q_vdot, shortest=True,
                                  race_pace=self.race_pace)

    def has_two_quality(self, f: WeekFrame, quality: tuple, target: float, budget: float | None) -> bool:
        """The week will have a 2nd quality workout (template, week, volume and budget)."""
        if not self.has_q2 or f.recovery or f.test or f.index in self.long_rp or not quality[1]:
            return False
        if self.goal == "marathon" and f.index in self.long_mp:
            return False
        return target >= self.q2_min_km and (budget is None or budget >= 2 * self.q_min_km)

    def q1(self, f: WeekFrame, quality: tuple, target: float, q_vdot: float,
           budget: float | None = None, free: float | None = None) -> dict | None:
        """Weekday quality workout; `budget`: quality km of the week (a place kept
        for the 2nd workout if there is one); `free`: km left by the long run and the
        minimal easy runs."""
        cap = budget
        if budget is not None and self.has_two_quality(f, quality, target, budget):
            cap = budget - self.q_min_km * (1 + self.n_extra)
            if f.phase == BASE and self.goal in SPEED_GOALS and free is not None:
                # marathon / half in base: the 2nd workout is an easy run with hill sprints or
                # strides, the kept place is taken from the free km (short MAS in 1st)
                cap = max(cap, min(budget, free - self.q_min_km))
        w = self._q1(f, quality, target, q_vdot, cap)
        if (w and f.phase == BASE and self.goal in SPEED_GOALS
                and (f.recovery or f.test or (cap is not None and w["total_km"] > cap + ss.BUDGET_TOLERANCE_KM))):
            # recovery week or low volume (no MAS workout fits): the shortest workout of the Q1
            # categories; with the alternation setting, hill sprints / strides of the Q2 family
            fallback = quality[1] if self.alternate() and quality[1] else quality[0]
            self.rotation.unuse(w)
            w = self.rotation.pick(self._pool(fallback, f.phase, f), q_vdot, shortest=True,
                                   race_pace=self.race_pace)
        return w

    @staticmethod
    def alternate() -> bool:
        """Single-quality weeks alternate with the Q2 family (setting, see SINGLE_QUALITY_ALTERNATE)."""
        return bool(tuning.get("single_quality_alternate"))

    def _q1(self, f: WeekFrame, quality: tuple, target: float, q_vdot: float, cap: float | None) -> dict | None:
        marathon = self.goal == "marathon"
        categories = quality[0]
        if self.road and f.phase in (BASE, DEVELOPMENT) and self.single_quality(f, target) and self.alternate():
            categories = list(dict.fromkeys([*quality[0], *quality[1]]))
        cands = dosing.within_weekly_cap(self._pool(categories, f.phase, f), target, q_vdot)
        long_pace = (marathon and f.index in self.long_mp) or (
            self.road and f.phase == SPECIFIC and f.index in self.long_rp)
        if long_pace and quality[1]:
            # the long run carries the week's race pace: weekday workout at threshold
            # (Q2 family without its speed part, see SPECIFIC_SPEED_EVERY)
            light = f.recovery or f.taper_step is not None
            return self.rotation.pick(self._pool(_steady(quality[1]), f.phase, f), q_vdot, target * self.q_share,
                                      shortest=light, race_pace=self.race_pace, max_km=cap)
        if f.taper_step is not None:
            if marathon:
                return self.rotation.pick(cands, q_vdot, _volume_bounded_mp(MP_TAPER_MIDWEEK_KM * self.mp_scale, target),
                                          metric="mp_km", race_pace=self.race_pace)
            # shorter distances: lightest specific workout
            return self.rotation.pick(cands, q_vdot, shortest=True, race_pace=self.race_pace)
        if f.recovery or f.test:
            # recovery or test race week: lightest variant of the pool
            return self.rotation.pick(cands, q_vdot, shortest=True, race_pace=self.race_pace)
        if marathon and f.phase == SPECIFIC:
            return self.rotation.pick(cands, q_vdot, self._midweek_mp_km(f.index, target), metric="mp_km",
                                      race_pace=self.race_pace, max_km=cap)
        if self.road and f.phase == SPECIFIC:
            if (self.single_quality(f, target) and self.alternate() and (self.last_build - f.index) % 2 == 1
                    and quality[1]):
                # a single quality: race pace one week in two (the last load week
                # included), the other family of the phase in between (French 3-workout plans)
                return self.rotation.pick(self._pool(quality[1], f.phase, f), q_vdot, target * self.q_share,
                                          race_pace=self.race_pace, max_km=cap)
            return self._rp_pick(cands, q_vdot, self._race_pace_km(f.index, target), cap)
        if (self.road and f.phase == DEVELOPMENT and "Race pace" in quality[0]
                and (w := self._development_race_pace(q_vdot, target, cap))):
            return w
        share = self.q_share * (mt.dose(self.frames, f.index) if f.phase == MAINTENANCE else 1.0)
        return self.rotation.pick(cands, q_vdot, target * share, race_pace=self.race_pace, max_km=cap)

    def _development_race_pace(self, q_vdot: float, target: float, cap: float | None) -> dict | None:
        """Build load week (5 / 10 km; half if the gap to close is large): one
        in `development_race_pace_every` (see pace_ramp.development_every), race-pace
        workout at the start-of-block volume (road_goals, not raised: short blocks); None otherwise."""
        every = pace_ramp.development_every(self.road.development_race_pace_every, self.rp_dose)
        if not every:
            return None
        self.dev_q1 += 1
        if self.dev_q1 % every:
            return None
        lo, _ = self.road.race_pace_session_km(self.level_vdot)
        km = max(min(lo, self.rp_share * target), self.road.race_pace_min_km)
        # race-pace workouts drawn from the specific block pool (the library reserves them for that block)
        return self._rp_pick(self._pool(quality_table(self.goal, SPECIFIC)[0], SPECIFIC), q_vdot, km, cap)

    def q3(self, f: WeekFrame, quality: tuple, target: float, q_vdot: float,
           budget: float | None, free: float | None, used_km: float,
           used: list[dict | None]) -> tuple[str, dict] | None:
        """(type, workout) of the 3rd quality workout (setting), or None if the volume or the budget
        does not allow it (it becomes an easy run again). Drawn from the Q1 and Q2 categories of the
        phase, preferably a category the week does not have yet; `used_km` / `used`: quality km and
        workouts already placed (no two workouts of the same format); `free`: km left for qualities by
        the long run and a minimal easy run per remaining easy run."""
        if f.taper_step is not None or f.race_week or not self.has_two_quality(f, quality, target, budget):
            return None
        if target < Q3_MIN_WEEKLY_FACTOR * self.q2_min_km:
            return None
        both = list(dict.fromkeys([*quality[0], *quality[1]]))
        taken = {w.get("category") for w in used if w}
        cands = self._pool(both, f.phase, f)
        cands = [w for w in cands if w.get("category") not in taken] or cands
        shapes = {shape for w in used if w and (shape := ss.main_rep(w))}
        cands = [w for w in cands if ss.main_rep(w) not in shapes] or cands
        # the shortest of the family (hills, speed, fartlek...): the two other qualities have
        # already taken the budget; the week's volume is kept, the easy runs get shorter
        w = self.rotation.pick(cands, q_vdot, shortest=True, race_pace=self.race_pace)
        if w and free is not None and used_km + w["total_km"] > free:
            self.rotation.unuse(w)  # no room for it this week: an easy run
            return None
        return ("Q", w) if w else None

    def q2(self, f: WeekFrame, quality: tuple, target: float, q_vdot: float,
           budget: float | None = None, q1_km: float = 0.0, free: float | None = None,
           q1: dict | None = None) -> tuple[str, dict] | None:
        """(type, workout) of the 2nd quality workout, or None (also in a test race week,
        or if the quality budget does not allow it: it becomes an easy run again). `q1`: 1st workout
        of the week; a workout with the same rep format is discarded if others remain."""
        if f.recovery or f.test or f.index in self.long_rp or not quality[1] or target < self.q2_min_km:
            return None
        if not self.has_q2 or (self.goal == "marathon" and f.index in self.long_mp):
            return None
        if budget is not None and not self.has_two_quality(f, quality, target, budget):
            return None
        categories = quality[1]
        speed = [c for c in quality[1] if c in SPEED_CATEGORIES]
        if (f.phase == SPECIFIC and f.taper_step is None and self.goal in SPECIFIC_ALTERNATE_GOALS
                and speed and len(speed) < len(quality[1])):
            # speed and steady categories in Q2 (Tuning table): speed 1 in N, steady in between;
            # a Q2 cell without speed (or speed only) is followed as it is
            if self.spec_q2 % int(tuning.get("specific_speed_every")) == 0:
                categories = speed
            else:
                categories = _steady(quality[1])
            self.spec_q2 += 1
        cands = dosing.within_weekly_cap(self._pool(categories, f.phase, f, slot="Q2"), target, q_vdot)
        if q1 and (shape := ss.main_rep(q1)):
            # no two workouts of the same format in the week (5 × 1000 m at 5 km pace then at I pace)
            cands = [w for w in cands if ss.main_rep(w) != shape] or cands
        if f.taper_step is not None:
            w = self.rotation.pick(cands, q_vdot, shortest=True, race_pace=self.race_pace)
        else:
            cap = None if budget is None else max(budget - q1_km - self.q_min_km * self.n_extra, self.q_min_km)
            if cap is not None and free is not None and f.phase != MAINTENANCE:
                cap = max(cap, min(cap + Q2_OVER_KM, free - q1_km))
            w = self.rotation.pick(cands, q_vdot, target * self.q_share, race_pace=self.race_pace, max_km=cap)
        if w and w.get("domain") == tc.DESCENT:
            self.last_descent = f.index
        return ("Q", w) if w else None


def _q3_day(slots: dict[int, str], specials: dict[int, str]) -> int | None:
    """Day of a template easy run to turn into a 3rd quality workout. Never the day before nor the
    day after the long run (day after: it is run on the same day every week), nor
    near a dated end-of-plan workout; preferably without another quality next to it (3 qualities
    and a long run in 5 runs sometimes impose two hard days in a row), the furthest
    from hard workouts. None if no day is possible."""
    long_days = {d for d, k in slots.items() if k in ("L", "T")}
    avoid = {(d + 1) % 7 for d in long_days} | {(d - 1) % 7 for d in long_days}
    hard = {d for d, k in slots.items() if k in HARD_SLOTS or d in specials}
    best = None
    for d in sorted(slots):
        if slots[d] != "E" or d in specials or d in avoid or {d - 1, d + 1} & set(specials):
            continue
        neighbours = len({d - 1, d + 1} & hard)
        gap = min((abs(d - h) for h in hard), default=7)
        key = (neighbours, -gap)
        if best is None or key < best[0]:
            best = (key, d)
    return best[1] if best else None


@dataclass(frozen=True)
class _RaceCalendar:
    """Calendar of the last days before the governing race of the frames (marathon constants or short road
    race table): dated workouts placed from the race date, whatever the race day of the week."""

    race_date: date | None
    road: RoadGoal | None
    profile: GoalProfile | None  # rules of the governing goal (None without a race)
    first_monday: date
    offset: int
    last: int
    hard_dates: frozenset[date]  # dates of the hard dated workouts
    # dated long runs falling in the calendar week following the one whose content they take
    # (race from Monday to Wednesday): original weeks without a long run
    moved_long: frozenset[int]
    side: tuple = ()  # B / C races of the season (app.plan.season_races.SideRace)
    no_long: bool = False  # plan without long runs: no dated long run either

    @classmethod
    def build(cls, frames: list[WeekFrame], road: RoadGoal | None, first_monday: date, offset: int, side: tuple = (),
              no_long: bool = False):
        race_date, last = governing_race_date(frames), len(frames) - 1
        profile = goal_profile(frames[-1].goal) if race_date else None
        hard_dates: set[date] = set()
        moved_long: set[int] = set()
        if race_date is not None:
            for j, (_, name) in profile.race_days.items():
                if name == "long" and no_long:
                    continue
                day = race_date - timedelta(days=j)
                if name in DATED_HARD:
                    hard_dates.add(day)
                if name == "long" and (day - first_monday).days // 7 + offset != last - j // 7:
                    moved_long.add(last - j // 7)
        return cls(race_date, road, profile, first_monday, offset, last, frozenset(hard_dates), frozenset(moved_long),
                   side, no_long)

    def near_hard(self, day: date) -> bool:
        return day - timedelta(days=1) in self.hard_dates or day + timedelta(days=1) in self.hard_dates

    def spread_hard_days(self, slots: dict[int, str], specials: dict[int, str], monday: date) -> None:
        """Hard template workout the day before or after a hard dated workout (race on a
        weekday): the long run is moved one day earlier if that day is free or an easy run and
        has no neighbouring hard workout, otherwise the workout becomes an easy run (frequency kept)."""
        for d in sorted(slots):
            kind = slots[d]
            if d in specials or kind not in HARD_SLOTS or not self.near_hard(monday + timedelta(days=d)):
                continue
            prev = d - 1
            if (kind in ("L", "T") and prev >= 0 and prev not in specials and slots.get(prev, "E") == "E"
                    and slots.get(prev - 1) not in HARD_SLOTS
                    and not self.near_hard(monday + timedelta(days=prev))):
                if prev in slots:  # swap with the easy run of the day before
                    slots[d] = "E"
                else:
                    slots.pop(d)
                slots[prev] = kind
            else:
                slots[d] = "E"

    def week_slots(self, monday: date, template: dict[int, str], test) -> tuple[dict[int, str], dict[int, str]]:
        """Running days of the week (template) and workouts of the last days, counted in
        days before the race (`race_days`) whatever the race day. Short road race:
        a removed template workout becomes an easy run (frequency kept, Bosquet 2007)."""
        road, race_date, profile = self.road, self.race_date, self.profile
        slots = {d: ("T" if k == "L" and test else k) for d, k in template.items()}
        specials: dict[int, str] = {}
        if self.side:  # before the race test: a maintenance (transition) week holds races too
            slots = sr.adjust_slots(slots, monday, list(self.side), road is not None)
        if race_date is None:
            return slots, specials
        quality_free, long_free, race_days = profile.quality_free_days, profile.long_free_days, profile.race_days
        added: list[int] = []
        for d in range(7):
            j = (race_date - (monday + timedelta(days=d))).days
            kind = slots.get(d)
            if j <= 1 or (kind in ("Q1", "Q2") and j <= quality_free) or (kind in ("L", "T") and j <= long_free):
                if road and j > 1 and kind:
                    slots[d] = "E"
                else:
                    slots.pop(d, None)
            if j in race_days and not (self.no_long and race_days[j][1] == "long"):
                if j > 1 and d not in slots:
                    added.append(d)
                slots[d], specials[d] = race_days[j]
        # dated workout on a rest day of the template (race on a Saturday: D-14 / D-7 long
        # run): it replaces the easy run farthest from the hard days, the number of runs is kept
        for _ in added:
            easy = [e for e, k in slots.items() if k == "E" and e not in specials]
            if easy and len(slots) > len(template):
                hard = [h for h, k in slots.items() if k not in ("E", "S") or h in specials]
                slots.pop(max(easy, key=lambda e: min((abs(e - h) for h in hard if h != e), default=7)))
        self.spread_hard_days(slots, specials, monday)
        if road:
            # week of the last dated specific workout (half run at the start of the week):
            # no extra 2nd quality, otherwise up to 3 hard workouts in the 1st taper week
            drop = {"Q2"} if "taper_quality" in specials.values() else set()
            for d, k in slots.items():
                if k in drop and d not in specials:
                    slots[d] = "E"
        return slots, specials


def _realigned_sources(shift_weeks: list[str] | None, first_monday: date, offset: int,
                       frames: list[WeekFrame]) -> dict[int, int]:
    """Realignment: week -> week whose content it takes over (cumulative if several)."""
    src_of: dict[int, int] = {}
    for m in shift_weeks or []:
        g0 = (date.fromisoformat(m) - first_monday).days // 7 + offset
        k = max(g0, 1)
        while 0 < k < len(frames) and not (frames[k].recovery or frames[k].taper_step is not None
                                            or frames[k].test or frames[k].race_week):
            src_of[k] = max(src_of.get(k, k) - 1, 0)
            k += 1
    return src_of


def _echo_settings(plan: dict, *, adjust: int, week_adjust: dict | None, recovery_weeks: dict | None,
                   quality_delta: int, shift_weeks: list[str] | None, runs_changes: list[dict]) -> None:
    """Settings of the plan echoed in its payload when set (absent: default value)."""
    if adjust:
        plan["adjust"] = int(adjust)  # intensity slider (absent: 0)
    if week_adjust:
        plan["week_adjust"] = dict(week_adjust)  # slider per week (absent: that of the plan)
    if recovery_weeks:
        plan["recovery_weeks"] = dict(recovery_weeks)  # moved recovery weeks (absent: structure)
    if quality_delta:
        plan["quality_delta"] = int(quality_delta)  # fewer qualities (absent: 0)
    if shift_weeks:
        plan["shift_weeks"] = list(shift_weeks)  # realignments after missed workouts
    if runs_changes:
        plan["runs_changes"] = runs_changes  # number of workouts changed during the plan (absent: none)


def _fill_easy_runs(days: dict[int, list[dict]], slots: dict[int, str], specials: dict[int, str], f: WeekFrame, *,
                    stub: bool, monday: date, target: float, planned_km: float, easy_share: float,
                    prev_sunday: list[dict], q_vdot: float, goal: str, vdot: float, bike_easy: bool,
                    race: dict | None, race_date: date | None, road: RoadGoal | None, view_of,
                    floor_km: float = MIN_EASY_KM, easy_max_km: float | None = None,
                    keep_runs: bool = False) -> tuple[float, float]:
    """Easy runs complete the volume left by the quality workouts, the long run and the test race: added to
    `days` (a dropped easy run is removed from `slots`). Returns the volume left unplaced and the
    shortest easy run worth running (km). `keep_runs`: slightly shorter easy runs rather than one fewer."""
    week_long = max((s["total_km"] for items in days.values() for s in items if s["kind"] in ("L", "T")),
                    default=None)
    per_run_cap = easy_cap(target, week_long, easy_share, easy_max_km)
    if f.race_week:
        per_run_cap = min(per_run_cap, RACE_WEEK_EASY_MAX_KM)
    easy_slots = [d for d in sorted(slots) if not days[d]]
    remaining = target - planned_km
    # shortest easy run worth running (easy-run pace: base endurance)
    easy_min_minutes = er.EASY_MIN_MINUTES.get(goal, er.EASY_MIN_MINUTES_DEFAULT)
    min_easy = max(floor_km, easy_min_minutes * 60 / estimation_pace_s(vdot, "easy_low"))
    if keep_runs and easy_slots and remaining / len(easy_slots) < min_easy * 0.97:
        min_easy = floor_km = easy_min_minutes * 60 / estimation_pace_s(vdot, "easy_low")
    if not bike_easy and not stub:
        # easy runs too short for the remaining volume: one fewer easy run (rest), first the
        # day before a hard workout or the long run, then the latest in the week
        while len(easy_slots) > 1 and remaining / len(easy_slots) < min_easy * 0.97:
            drop = max(easy_slots, key=lambda d: (slots.get(d + 1) in HARD_SLOTS, d))
            easy_slots.remove(drop)
            slots.pop(drop)
    if easy_slots and remaining > 0:
        # one function per easy run according to its place in the week (app.plan.easy_runs), the
        # remaining volume spread according to these functions and not in equal shares
        by_day = {d: list(days[d]) for d in range(7)}
        by_day[-1] = prev_sunday
        rd = race_day_of_week(race_date, monday)
        if rd >= 0:
            by_day[rd].append({"kind": "R", "name": race["name"]})
        light = f.recovery or f.taper_step is not None or f.race_week
        dated_strides = any(days[d] and days[d][0]["kind"] == "E" for d in specials)
        roles = er.assign_roles(easy_slots, by_day, light, not (light or dated_strides), q_vdot, goal)
        caps = {}
        for d in easy_slots:
            caps[d] = per_run_cap
            if race_date and (race_date - (monday + timedelta(days=d))).days == 2:
                caps[d] = min(caps[d], PRE_RACE_EASY_MAX_KM)
        kms = er.allocate(roles, remaining, min_easy, caps)
        for d in easy_slots:
            if kms[d] < floor_km * 0.8 or remaining < floor_km * 0.8:
                continue
            x = roles[d]
            easy = ss.role_easy_run(x["role"], min(kms[d], remaining), vdot, max_km=caps[d],
                                    min_minutes=easy_min_minutes, after_quality=bool(x.get("after_quality")),
                                    context=x["context"])
            if bike_easy:
                days[d].append(ss.bike_view(easy, vdot))
            else:
                view = view_of("E", easy, vdot)
                view.update(role=x["role"], role_cap_km=round(min(caps[d], kms[d]) if x["factor"] else caps[d], 1),
                            role_context=x["context"], **({"after_quality": True} if x.get("after_quality") else {}))
                days[d].append(view)
            remaining -= easy["total_km"]
    return remaining, min_easy


def _drop_quality_slots(slots: dict[int, str], specials: dict[int, str], *, drop_q1: bool, drop_q2: bool,
                        quality_days: list[int] | None) -> None:
    """Quality workouts removed from the week (reduced number of qualities, slider -2): they become easy runs."""
    if drop_q2:
        # day chosen for the kept quality (1st of `quality_days`): it stays there (main one)
        keep = quality_days[0] if quality_days else None
        keep = keep if keep is not None and slots.get(keep) in ("Q1", "Q2") and keep not in specials else None
        for d, k in slots.items():
            if d in specials:
                continue
            if keep is not None and k in ("Q1", "Q2"):
                slots[d] = "Q1" if d == keep else "E"
            elif k == "Q2":
                slots[d] = "E"
    if drop_q1:
        for d, k in slots.items():
            if k == "Q1" and d not in specials:
                slots[d] = "E"


def _moved_long_km(specials: dict[int, str], race_date: date, monday: date, g: int, last: int,
                   long_plan: list, moved_long: frozenset[int]) -> float:
    """Dated long runs (D-14 / D-7) of a race at the start of the week: they fall in the calendar week
    following the one whose content they take. Their volume is counted where they are run: removed from
    the original week (its easy runs do not absorb it), added to the one receiving them (race week without
    a false alert)."""
    moved = 0.0
    for d, name in specials.items():
        gk = last - (race_date - (monday + timedelta(days=d))).days // 7
        if name == "long" and gk != g and 0 <= gk <= last and long_plan[gk] and long_plan[gk].variant != "test":
            moved += long_plan[gk].km
    if g in moved_long and long_plan[g] and long_plan[g].variant != "test":
        moved -= long_plan[g].km
    return moved


def _ramp_limit(f: WeekFrame, is_load: bool, prev_load_target: float, peak_load_target: float,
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


def _choose_q3_day(slots: dict[int, str], specials: dict[int, str], choice: int | None) -> tuple[int | None, int | None]:
    """Day of the 3rd quality and the easy run (`donor`) it replaces, if any. Chosen day: an easy run
    there becomes the 3rd quality; a rest day receives it and the easy run best placed for a quality is
    removed (same number of runs); day taken by another workout: the furthest from hard workouts."""
    auto = _q3_day(slots, specials)
    if choice is None or choice in specials or slots.get(choice) not in (None, "E"):
        return auto, None
    if slots.get(choice) == "E":
        return choice, None
    donor = auto if auto is not None else next((d for d, k in slots.items() if k == "E" and d not in specials), None)
    return (choice if donor is not None else None), donor


def _week_record(g: int, monday: date, f: WeekFrame, phase: str, days: dict[int, list[dict]], *, target: float,
                 race_day: int, maintenance: bool, road: RoadGoal | None, q_vdot: float, race_pace: RacePace | None,
                 q2_dropped: bool, runs_short: int, min_easy: float, runs: int | None) -> dict:
    """Week of the plan payload: dates, volumes, sessions and the warnings of the week."""
    week_sessions = [s for d in range(7) for s in days[d]]
    return {
        "index": g + 1,
        "monday": monday.isoformat(),
        "phase": phase,
        "phase_label": MAINTENANCE_LABEL if maintenance else phase_label(phase),
        "recovery_week": f.recovery,
        "race_week": f.race_week or (0 <= race_day < 7),
        "weeks_to_race": f.weeks_to_race,
        "target_km": round(target),
        **ss.week_totals(days.values()),
        # trail: the volume is set in hours (V2-3.2), the km follow
        **({"planned_hours": round(sum(s.get("total_s", 0) for s in week_sessions) / 3600, 1)}
           if is_trail_goal(f.goal) else {}),
        "mp_km": round(sum(s.get("mp_km", 0) for s in week_sessions), 1),
        "quality_b": round(sum(s.get("load_b_quality", 0) for s in week_sessions if s["kind"] == "Q"), 1),
        **({"rp_km": round(sum(s.get("rp_km", 0) for s in week_sessions), 1)} if road else {}),
        "long_km": max((s.get("total_km", 0) for s in week_sessions if s["kind"] in ("L", "T")), default=0),
        "test": f.test["name"] if f.test else None,
        **({"season_races": races} if (races := [f'{s["name"]} ({s.get("season_race_short") or s["season_race"]})' for s in week_sessions
                                               if s.get("season_race")]) else {}),
        **({"q2_dropped": True} if q2_dropped else {}),
        **({"runs_short": runs_short, "min_easy_km": round(min_easy, 1)} if runs_short else {}),
        "quality_vdot": q_vdot,
        **({"race_pace_s": race_pace.pace_s} if race_pace else {}),
        **({"runs": runs} if runs is not None else {}),
        "days": [
            {"date": (monday + timedelta(days=d)).isoformat(), "day": DAY_NAMES[d], "sessions": days[d]}
            for d in range(7)
        ],
    }


def _volume_trajectory(*, maintenance: bool, goal: str, race: dict | None, road: RoadGoal | None,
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
            if is_trail_goal(goal):  # trail: peak in hours of its category, km at the easy speed (V2-3.2)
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


def _forced_recovery(frames: list[WeekFrame], volumes: list[float | None], recovery_weeks: dict[str, bool] | None,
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


def _long_runs_and_volumes(frames: list[WeekFrame], volumes: list[float | None], traj: dict | None, store: bool,
                           profiles: list[dict], *, maintenance: bool, goal: str, level: str, road: RoadGoal | None,
                           level_vdot: float, vdot: float, runs: int, template: dict[int, str], q_share: float,
                           offset: int, spec_start: int, longest_recent_run_km: float | None,
                           max_week_km: float | None, scale: dict[int, float] | None = None, cycle: bool = False):
    """Long runs (safety rule), then volumes capped by what the runs allow; a new trajectory stores them.
    Returns (frames, volumes, long run distances, long run plan, marathon-pace scale). The frames lose the
    test races that are too long compared with the recent runs."""
    # long runs (safety rule), then volume capped by what the runs allow
    # frozen long runs are recomputed when the cap changes the volumes
    frozen_long = None if store or not traj or max_week_km else traj["long_runs"]
    scale = scale or {}
    if frozen_long and scale:  # recovery imposed / removed: the long run of the week is recomputed
        frozen_long = [None if g in scale else km for g, km in enumerate(frozen_long)]
    past_long = (traj or {}).get("past_long_runs")
    # longest easy run: 25 % of volume, more at 3 runs for a short road race
    easy_share = plan_profile(goal, maintenance).easy_max_share(runs, tuning.get("easy_max_share"))
    min_share = _long_min_share(template, easy_share, q_share)
    limits = _long_limits(road, level_vdot, vdot, runs) if road else None

    def long_kms(fr: list[WeekFrame]) -> list[float | None]:
        """Long runs of the weeks whose template has one (test races kept); in maintenance, shortened to leave the other
        runs their km."""
        out = _long_kms(fr)
        for g in range(len(out)):
            tpl = profiles[g]["template"]
            if out[g] is None or g < offset or fr[g].test:
                continue
            if "L" not in tpl.values():
                out[g] = None
            elif cycle:
                rest = mt.km_of(mt.QUALITY_MIN, vdot) + (len(tpl) - 2) * easy_floor_km(volumes[g], vdot)
                out[g] = max(min(out[g], int((volumes[g] - rest) * 2) / 2), lr.LONG_SHOWN_MIN_KM)
        return out

    def _long_kms(fr: list[WeekFrame]) -> list[float | None]:
        if is_trail_goal(goal):  # trail: long effort in hours (app.plan.trail_long), weighed at the easy speed
            if frozen_long:
                return [frozen_long[g] if g < offset else km for g, km in enumerate(trail_kms(fr))]
            return trail_kms(fr)
        return lr.long_run_km(goal, fr, volumes, offset, longest_recent_run_km, frozen_long, spec_start,
                              past_long, runs, min_share, limits)

    def trail_kms(fr: list[WeekFrame]) -> list[float | None]:
        hours = tl.long_hours(goal, fr, volumes, vdot, longest_recent_run_km)
        return [round(h * easy_kmh(vdot), 1) if h else None for h in hours]

    kms = long_kms(frames)
    unsafe = lr.unsafe_tests(frames, kms, offset, longest_recent_run_km, frozen_long, past_long)
    if unsafe:  # test race too long compared with recent runs: normal recovery week
        frames = [replace(f, test=None) if f.index in unsafe else f for f in frames]
        kms = long_kms(frames)
    # Short road race, frozen trajectory reused: its volumes were already capped at creation;
    # re-capping them with the (shorter) long runs resulting from this cap would lower them
    # at each recomputation. The marathon keeps its original computation.
    recap = not (road and not store)
    caps = [None if g < offset or not recap
            else _structure_cap(frames[g], volumes[g], kms[g], profiles[g]["template"], profiles[g]["easy_share"],
                                *profiles[g]["q_thresholds"], easy_max_km=profiles[g]["easy_max_km"])
            for g in range(len(frames))]
    volumes = cap_volumes(volumes, caps)
    if not maintenance:
        volumes = _taper_from_capped(frames, volumes)
    if frozen_long is None:  # long runs realigned on the final volumes
        kms = long_kms(frames)
    if traj:
        if store:  # structural values (recovery imposed / removed: scale undone)
            traj["volumes"] = [round(v / scale[g], 1) if g in scale and v is not None else v
                               for g, v in enumerate(volumes)]
            traj["long_runs"] = [traj["long_runs"][g] if g < offset else kms[g] for g in range(len(frames))]
        # past weeks: frozen distances (for the content of the runs placed at D-14 / D-7)
        kms = [traj["long_runs"][g] if g < offset else kms[g] for g in range(len(frames))]
    mp_scale = race_pacecale([v for v in volumes if v is not None])
    long_plan = lr.long_run_plan(goal, frames, kms, road.long_race_pace(level_vdot) if road else 0.0, mp_scale, level)

    return frames, volumes, kms, long_plan, mp_scale


@dataclass
class _WeekCarry:
    """State passed from one built week to the next."""

    prev_sunday: list[dict] = field(default_factory=list)  # workouts of the previous Sunday (Monday easy run)
    prev_load_target: float | None = None  # volume achieved by the previous load week built here
    peak_load_target: float = 0.0


@dataclass(kw_only=True)
class _PlanBuild:
    """Build of a plan: the inputs of `build_plan` (documented there) as fields, the stages of the build as methods."""

    today: date
    race: dict | None
    goal: str
    level: str
    runs_per_week: int
    start_km: float
    vdot: float
    strength: bool = True
    strength_per_week: int | None = None  # 1 to 3; None: placement.STRENGTH_PER_WEEK
    strength_days: list[int] | None = None  # days chosen (0 = Monday)
    target_vdot: float | None = None
    bike_easy: bool = False
    quality_start_vdot: float | None = None
    hours_per_week: float | None = None
    week_offset: int = 0
    prior_km: float | None = None
    longest_recent_run_km: float | None = None
    trajectory: dict | None = None
    test_races: bool = True
    target_s: float | None = None
    capacity_km: float | None = None
    start_km_min: float | None = None
    maintenance_focus: dict | None = None
    adjust: int = 0
    runs_changes: list[dict] | None = None
    week_adjust: dict[str, int] | None = None
    recovery_weeks: dict[str, bool] | None = None
    quality_delta: int = 0
    shift_weeks: list[str] | None = None
    maintenance_weeks: int | None = None
    maintenance_km: float | None = None
    maintenance_from: dict | None = None  # {"week": index, "km": volume}: week the climb to the volume starts from
    transition: bool = False  # recovery week between two races of a season (app.plan.chain): volume and runs as given
    long_run: bool | None = None  # False: no long run (an easy run instead); None: maintenance, only if it fits the volume
    long_day: int | None = None
    quality_days: list[int] | None = None
    easy_days: list[int] | None = None
    endurance_now: float | None = None
    race_fraction: float | None = None
    q3_day: int | None = None
    max_week_km: float | None = None
    quality_shift: float = 0.0
    previous_quality: dict[str, dict] | None = None
    season_races: list[dict] | None = None
    terrain_profile: dict | None = None
    recent_gain_per_km: float | None = None  # trail, terrain not filled in: D+ per km of the recent runs (app.plan.urban)
    interruption: dict | None = None  # declared break (app.plan.interruption)
    prior_training: dict | None = None  # training done before the break (interruption.prior_training)

    def __post_init__(self) -> None:
        """Frames, volumes, long runs and workout picker of the whole preparation (before the weeks)."""
        self.maintenance = self.race is None
        self.road = None if self.maintenance else road_goal(self.goal)  # 5 km / 10 km / half: own rules
        self.profile = plan_profile(self.goal, self.maintenance)  # rules of the goal (app.plan.goal_profile)
        self.race_date = None if self.maintenance else date.fromisoformat(self.race["event_date"])
        self.race_km = (self.race or {}).get("distance_km") or (MARATHON_KM if self.goal == "marathon" else None)
        # ambition level (volume and workout guides, published plan tables): target time
        # read as a classic race equivalence (vdot.RACE_PCT_MAS), otherwise current race level
        self.ambition_vdot = compute_vdot(self.race_km, self.target_s) if self.target_vdot and self.target_s and self.race_km else self.target_vdot
        self.level_vdot = self.ambition_vdot or self.quality_start_vdot or self.vdot
        self.first_monday = self.today - timedelta(days=self.today.weekday())
        self.offset = self.week_offset
        if self.maintenance:
            # cycle of `maintenance_weeks` weeks; saved plan: `week_offset` weeks already
            # elapsed, the rest only (recovery weeks aligned on the start of the cycle)
            self.n_train = max(int(self.maintenance_weeks or MAINTENANCE_WEEKS), 1)
            self.n_cal = max(self.n_train - self.offset, 0)
            if self.maintenance_km:
                self.start_km = self.maintenance_km  # cycle volume frozen at save time
        else:
            self.n_cal = (self.race_date - self.first_monday).days // 7 + 1
            self.n_train = min(training_weeks(self.first_monday, self.race_date), self.n_cal)
        self.no_long = self.long_run is False and not is_trail_goal(self.goal)  # a trail is prepared by its long efforts
        if self.no_long:
            self.test_races = False  # a test race takes the place of a long run
        self.cycle = self._maintenance_cycle() if self.maintenance and not self.transition else None
        self.start_km = (self.cycle["start"] if self.cycle
                         else max(self.start_km, self.start_km_min or 0, MIN_START_KM))
        self.template = self.template_for_runs(self.runs_per_week)
        self.q3_day_choice = self.q3_day  # `q3_day` then serves as the day kept each week
        self.runs = len(self.template)
        self.q_share = self.profile.quality_share(self.runs, tuning.get("quality_share"))
        # number of workouts per week: that of the plan, changed from a Monday (`runs_changes`)
        self.changes = sorted((c for c in self.runs_changes or [] if not self.transition), key=lambda c: c["from"])
        self.frames, self.traj, self.volumes, self.store = _volume_trajectory(
            maintenance=self.maintenance, goal=self.goal, race=self.race, road=self.road, first_monday=self.first_monday, offset=self.offset,
            n_train=self.n_train, start_km=self.start_km, maintenance_km=self.maintenance_km, test_races=self.test_races,
            trajectory=self.trajectory, level_vdot=self.level_vdot, runs=self.runs, ambition_vdot=self.ambition_vdot,
            endurance_now=self.endurance_now, race_fraction=self.race_fraction, max_week_km=self.max_week_km, prior_km=self.prior_km,
            capacity_km=self.capacity_km, longest_recent_run_km=self.longest_recent_run_km, target_vdot=self.target_vdot, cycle=self.cycle)
        self.frames, self.volumes, self.recovery_scale = _forced_recovery(
            self.frames, self.volumes, self.recovery_weeks, self.first_monday, self.offset, self.max_week_km)
        self._setup_season()
        self._apply_return_ramp()
        self.spec_start = specific_start(self.frames)
        if not self.target_s and self.target_vdot and self.race_km:
            self.target_s = race_time_s(self.target_vdot, self.race_km)
        self.tests = {f.test["key"]: ss.test_session(f.test, self.race_km, self.target_s, self.quality_start_vdot or self.vdot, self.goal)
                 for f in self.frames if f.test and self.race_km}
        self.race_intensity = self.road.race_intensity if self.road else None
        self.side_views = {s.race.date: sr.race_session(s, self.race_km, self.target_s, self.quality_start_vdot or self.vdot,
                                                        self.goal) for s in self.side}
        self.alternatives = Alternatives(self.goal, self.level)
        self.profiles = [self.week_profile(g) for g in range(len(self.frames))]
        self.frames, self.volumes, self.kms, self.long_plan, self.mp_scale = _long_runs_and_volumes(
            self.frames, self.volumes, self.traj, self.store, self.profiles, maintenance=self.maintenance, goal=self.goal, level=self.level, road=self.road,
            level_vdot=self.level_vdot, vdot=self.vdot, runs=self.runs, template=self.template, q_share=self.q_share, offset=self.offset,
            spec_start=self.spec_start, longest_recent_run_km=self.longest_recent_run_km, max_week_km=self.max_week_km,
            scale=self.recovery_scale, cycle=bool(self.cycle))
        self._setup_trail()
        self.picker = _WeekSessions(self.goal, self.level, self.frames, None, self.road, self.level_vdot, self.template,
                               {g for g, run in enumerate(self.long_plan) if run and run.rp_km},
                               {g for g, run in enumerate(self.long_plan) if run and run.mp_km})
        self.picker.mp_scale = self.mp_scale
        self.picker.terrain_profile = self.alternatives.terrain_profile = self.terrain_profile
        # gap between the target VDOT and the plausible VDOT on race day (upcoming load
        # weeks): bounded quality pace ramp, race-pace dose (app.plan.pace_ramp)
        self.ramp_start = self.quality_start_vdot or self.vdot
        self.ramp = None
        if self.target_vdot and not self.maintenance:
            self.ramp = {"start_vdot": round(self.ramp_start, 1), "target_vdot": round(self.target_vdot, 1),
                    **pace_ramp.race_pace_dose(self.ramp_start, self.target_vdot, max(self.picker.last_build - self.offset + 1, 0))}
            if self.road:
                self.picker.rp_dose = self.ramp["dose"]
        self.focus = self.maintenance_focus if self.maintenance else None
        if self.focus and self.focus.get("single_quality"):
            self.picker.has_q2 = False  # insufficient easy volume: the 2nd quality becomes an easy run again
        # Race pace (blocks at the goal's race intensity): pace of the target time (rounded
        # down to the second) from the specific block; before, the week's quality MAS × share of MAS
        # sustainable, rising from today's (`endurance_now`) to the end one (app.fitness.endurance),
        # never faster than the target pace.
        self.race_key = None if self.maintenance else ss.RACE_INTENSITY.get(self.goal)
        self.target_pace = int(self.target_s / self.race_km) if self.target_vdot and self.target_s and self.race_km else None
        self.types = mt.clean_types(tuning.maintenance_types())
        self.single_focus = bool(self.focus and self.focus.get("single_quality"))  # maintenance: 2nd quality cut (insufficient easy volume)
        if self.maintenance:  # types of each week in turn; the cycle starts with the one missing lately
            two = [2 if self._two_types(g) else 1 for g in range(len(self.frames))]
            self.type_weeks = mt.schedule(self.frames, mt.rotation(self.types, self.cycle["first"] if self.cycle else None), two)
        self.wk = {"profile": self.profiles[0] if self.profiles else self.week_profile(0)}  # settings of the current week
        self.week_extra_easy = [0]  # easy runs added to the template this week (2nd quality removed by the slider)
        self._replay_past_weeks()
        self.calendar = _RaceCalendar.build(self.frames, self.road, self.first_monday, self.offset, tuple(self.side), self.no_long)
        self.last = len(self.frames) - 1
        self.src_of = _realigned_sources(self.shift_weeks, self.first_monday, self.offset, self.frames)
        self.g_now = [0]  # week being built (for sizing the strides)
        self.q_load_history: list[float] = []  # load of the quality workouts of past weeks (softened long run)
        self.n_taper = sum(1 for fr in self.frames if fr.taper_step is not None)

    def _setup_season(self) -> None:
        """Season side races and doses (`side`, `doses`, `mini_weeks`), applied to the frames and volumes."""
        macrocycle = (SeasonRace.from_event({"name": "", **self.race, "priority": "A",
                                             "kind": "trail" if is_trail_goal(self.goal) else "road"}).macrocycle_weeks
                      if self.race else None)
        self.side = sr.side_races(self.season_races, self.frames, self.first_monday, self.offset, self.race_date,
                                  macrocycle)
        # maintenance dose of the B races of the other family (app.plan.season_dose)
        self.doses = sd.plan_doses(self.season_races, self.goal, self.frames, self.first_monday, self.offset,
                                   self.race_date)
        self.mini_weeks = {s.week for s in self.side if s.tapered}
        if self.side:  # B / C races of the season (app.plan.season_races)
            self.frames, self.volumes, mini = sr.apply_to_frames(self.frames, self.volumes, self.side,
                                                                 tuning.get("recovery_week_factor"))
            self.recovery_scale = {g: self.recovery_scale.get(g, 1.0) * mini.get(g, 1.0)
                                   for g in {*self.recovery_scale, *mini}}

    def _apply_return_ramp(self) -> None:
        """Declared interruption: volumes and recovery scale after the break (app.plan.interruption)."""
        if self.interruption and not self.maintenance:  # return ramp after the break (app.plan.interruption)
            self.volumes = list(self.volumes)
            self.volumes, self.recovery_scale = ir.apply_ramp(self.interruption, self.today, self.first_monday, self.offset,
                                                              self.frames, self.volumes, self.recovery_scale)

    def _setup_trail(self) -> None:
        """Trail: mountain trips and terrain factor of the terrain profile, weekly D+ / D- targets, back-to-back
        weekends and long-run notes (without a trail goal: no trips, factor 1, no targets)."""
        self.trail = is_trail_goal(self.goal)
        # mountain trips of the terrain profile: shock weekends or easy outings (app.plan.terrain)
        self.trips = pt.classify_trips(self.terrain_profile, self.race_date, self.first_monday) if self.trail else []
        self.terrain = tl.terrain_factor(self.race_km, (self.race or {}).get("elevation_gain_m")) if self.trail else 1.0
        self.vertical = (lc.week_targets(self.goal, self.frames, (self.race or {}).get("elevation_gain_m"),
                                         (self.race or {}).get("elevation_loss_m"))
                         if self.trail else [None] * len(self.frames))
        self.b2b = (tl.back_to_back_weeks(self.goal, self.frames, [km / easy_kmh(self.vdot) if km else None
                                                                 for km in self.kms]) if self.trail else {})
        self.trail_best = 0.0  # trail: longest single effort placed so far in a load week (hours)
        self.long_notes = (tc.long_notes(self.goal, self.frames, [km / easy_kmh(self.vdot) if km else None
                                                                  for km in self.kms]) if self.trail else {})

    def _replay_past_weeks(self) -> None:
        """Continuation of a saved plan: the rotation of the picker over the past weeks."""
        # Continuation of a frozen plan: the workout rotation is replayed over the past weeks, to
        # find the same choices as at creation.
        if self.traj and all(v is not None for v in self.volumes[:self.offset]):
            for g in range(self.offset):
                self.use_week(g)
                self.picker.race_pace = self.race_pace_for(g)
                kinds = set(self.wk["profile"]["template"].values())
                budget = self.quality_budget(self.frames[g], self.volumes[g])
                free = self.quality_free_km(self.frames[g], self.volumes[g])
                q1_km, w = 0.0, None
                if "Q1" in kinds and not (self.road and g in self.picker.long_rp and self.picker.single_quality(self.frames[g], self.volumes[g])):
                    w = self.picker.q1(self.frames[g], self.quality_for(g), self.volumes[g], self.quality_vdot(g), budget, free)
                    q1_km = w["total_km"] if w else 0.0
                if "Q2" in kinds:
                    self.picker.q2(self.frames[g], self.quality_for(g), self.volumes[g], self.quality_vdot(g), budget, q1_km, free, w)

    def template_for_runs(self, n: int) -> dict:
        tpl = WEEK_TEMPLATES[max(3 if self.transition else 2, min(self.profile.max_runs, n))]
        tpl = ROAD_TEMPLATE_3 if self.road and self.road.two_quality_low_runs and len(tpl) == 3 else tpl
        tpl = custom_template(tpl, self.long_day, self.quality_days, self.easy_days)
        if is_trail_goal(self.goal):  # long run and vertical workouts on the days whose means fit (app.plan.terrain)
            tpl = pt.terrain_template(tpl, self.terrain_profile, self.long_day is not None, bool(self.quality_days))
        return _without_long(tpl) if self.no_long else tpl

    def _two_types(self, g: int) -> bool:
        """Maintenance: week `g` has room for two quality workouts (same conditions as _WeekSessions.has_two_quality)."""
        v, profile, run = self.volumes[g] or 0.0, self.profiles[g], self.long_plan[g]
        free = v - (run.km if run else 0.0) - profile["n_easy"] * self.easy_floor(v)
        return ("Q2" in profile["template"].values() and not self.single_focus and self.quality_delta >= 0
                and v >= tuning.get("q2_min_weekly_km")
                and min(free, profile["quality_max_share"] * v) >= 2 * QUALITY_MIN_KM)

    def _maintenance_cycle(self) -> dict:
        """Volume of the maintenance cycle (app.plan.maintenance): a new one from the recent volume, a saved one from
        its frozen start; `max_week_km` is the weekly volume chosen."""
        floor = mt.needed_km(self.runs_per_week, self.vdot)
        begin = self.maintenance_from or {}
        # group of types the cycle starts with: frozen in a saved plan, so that an update keeps the order
        first = begin.get("first") or (self.maintenance_focus or {}).get("first") or mt.STEADY
        if not self.maintenance_km:
            start, target = mt.volume_plan(self.start_km, self.max_week_km, self.runs_per_week, self.vdot)
            return {"start": start, "target": target, "week": 0, "floor": floor, "first": first}
        target = self.max_week_km or self.maintenance_km
        return {"start": begin.get("km", target), "target": target, "week": begin.get("week", 0), "floor": floor,
                "first": first}

    def week_profile(self, g: int) -> dict:
        """Template of week `g` and the settings that depend on it."""
        monday = (self.first_monday + timedelta(weeks=g - self.offset)).isoformat()
        n = next((c["runs"] for c in reversed(self.changes) if c["from"] <= monday), self.runs_per_week)
        tpl = self.template if n == self.runs_per_week else self.template_for_runs(n)
        r = len(tpl)
        if self.cycle and self.long_run is None and not mt.long_fits(self.volumes[g] or 0, r, self.vdot):
            tpl = _without_long(tpl)  # no room for a long run this week
        q_share = self.profile.quality_share(r, tuning.get("quality_share"))
        max_share = self.profile.quality_max_share(r, tuning.get("quality_max_share"))
        if self.cycle and r == 2:  # two runs: the quality workout can be half of the week, else the same short one returns
            q_share, max_share = max(q_share, mt.TWO_RUNS_QUALITY[0]), max(max_share, mt.TWO_RUNS_QUALITY[1])
        easy_share = _easy_share_without_long(tpl, self.profile.easy_max_share(r, tuning.get("easy_max_share")), q_share)
        return {"template": tpl, "runs": r,
                "quality_max_share": max_share,
                "q_share": q_share,
                "easy_share": easy_share,
                "easy_max_km": (EASY_NO_LONG_MIN * 60 / estimation_pace_s(self.vdot, "easy")
                                if "L" not in tpl.values() and not self.transition else None),
                "q_thresholds": ((self.road.q2_min_weekly_km, self.road.quality_min_km, self.road.quality_share(r, tuning.get("quality_share")))
                                 if self.road and self.road.low_runs_two_quality(r) else ()),
                "n_easy": list(tpl.values()).count("E")}

    def view_of(self, kind: str, workout: dict, v: float) -> dict:
        """View of a workout; short road races: race-pace km in addition (`rp_km`); trail long efforts: their hours
        and their weight in the week volume (`trail_hours`, `volume_km`)."""
        view = ss.session_view(kind, workout, v, race_intensity=self.race_intensity)
        for key in ("volume_km", "trail_hours"):
            if key in workout:
                view[key] = workout[key]
        if self.trail and str(workout.get("domain") or "").startswith("trail_") and view.get("total_s"):
            # trail structure (climb, hike, descent): weighs its time in the week volume, not its few horizontal km
            view["volume_km"] = round(view["total_s"] / 3600 * easy_kmh(self.vdot), 1)
        return view

    def with_alternatives(self, view: dict, f: WeekFrame, v: float) -> None:
        """Quality workout or long run of a prep (base, build, specific block) or of a maintenance cycle: workouts it
        can be swapped for (app.plan.alternatives); neither in a recovery week, nor during the taper or the race week."""
        if (f.phase not in (BASE, DEVELOPMENT, SPECIFIC, MAINTENANCE) or f.recovery
                or f.taper_step is not None or f.race_week):
            return
        if view["kind"] == "L":
            alts = self.alternatives.long_run(view, self.vdot, v, self.picker.race_pace)
        else:
            alts = self.alternatives.quality(view, f.phase, v, self.picker.race_pace)
        if alts:
            view["alternatives"] = alts

    def quality_for(self, g: int) -> tuple:
        if self.maintenance:
            return self.type_weeks[g]
        phase = self.frames[g].phase
        return quality_table(self.goal, phase)

    def quality_vdot(self, g: int) -> float:
        """Paces of the quality workouts: from the current level towards the target time (start of the specific
        block), at most the plausible progression from today (pace_ramp.ramp_vdot;
        load weeks only, the taper adds none)."""
        if not self.target_vdot:
            return self.vdot
        start = self.quality_start_vdot or self.vdot
        linear = self.target_vdot if g >= self.spec_start else start + (self.target_vdot - start) * g / max(self.spec_start, 1)
        weeks = min(g, self.picker.last_build) - self.offset
        return round(pace_ramp.ramp_vdot(start, self.target_vdot, linear, weeks), 1)

    def race_pace_for(self, g: int) -> RacePace | None:
        if not self.target_pace or not self.race_key:
            return None
        pace = self.target_pace
        if self.endurance_now is not None and g < self.spec_start:
            speed = mas_kmh(self.quality_vdot(g)) * en.week_fraction(self.endurance_now, en.end_fraction(self.goal, self.race_fraction), g, self.spec_start)
            pace = max(3600 / speed, self.target_pace)
        return RacePace(self.race_key, round(pace, 1))

    def use_week(self, g: int) -> bool:
        """Switch to the settings of week `g`; return its possible 2nd quality (template, maintenance)."""
        self.wk["profile"] = self.profiles[min(g, len(self.profiles) - 1)]
        self.picker.set_template(self.wk["profile"]["template"])
        # low volume (short road races): quality workouts with a short warm-up / cool-down
        v = self.volumes[g] if g < len(self.volumes) else None
        self.picker.week_km = v or 0.0
        low = self.road.low_volume_km if self.road else LOW_WEEK_KM if self.cycle else None
        if self.cycle and self.wk["profile"]["runs"] == 2:
            low = None  # two runs carry the week: full warm-up
        self.picker.rotation.light = bool(low and v is not None and v < low)
        has_q2 = self.picker.has_q2 and not self.single_focus
        self.picker.has_q2 = has_q2
        return has_q2

    def quality_budget(self, f: WeekFrame, target: float) -> float | None:
        """Km of the quality workouts of a load week (see QUALITY_MAX_SHARE); no bound
        during the taper (dated workouts) nor in a test race week."""
        if f.taper_step is not None or f.race_week or f.test:
            return None
        free = self.quality_free_km(f, target)
        if self.cycle:
            free -= ss.BUDGET_TOLERANCE_KM  # the easy runs keep their km: no run left out
        share = self.wk["profile"]["quality_max_share"]
        if self.road and f.phase == SPECIFIC:
            share += QUALITY_DOSE_EXTRA_SHARE * self.picker.rp_dose
        return max(min(free, share * target), 0.0)

    def easy_floor(self, volume: float) -> float:
        """Shortest easy run of a week of `volume` km (maintenance, and 5 km to half marathon
        plans with 2 runs or no long run; 5 km in the others)."""
        if self.goal == "marathon" or is_trail_goal(self.goal) or self.transition:
            return MIN_EASY_KM
        if not (self.cycle or self.no_long or self.wk["profile"]["runs"] == 2):
            return MIN_EASY_KM
        return easy_floor_km(volume, self.vdot)

    def quality_free_km(self, f: WeekFrame, target: float) -> float:
        """Km left for the quality workouts by the long run and a minimal easy run per template
        easy run."""
        run = self.long_plan[f.index]
        return target - (run.km if run else 0.0) - (self.wk["profile"]["n_easy"] + self.week_extra_easy[0]) * self.easy_floor(target)

    def _render_long(self, run: lr.LongRun, q_vdot: float) -> dict:
        """Rendered long run: by time for a trail goal (app.plan.trail_long), the road formats otherwise."""
        if self.trail:
            hours = run.km / easy_kmh(self.vdot)
            if self.trail_best:  # Koop step on the efforts actually placed (shortened ones lower the reference)
                hours = min(hours, self.trail_best * tuning.get("trail_max_step"))
            return tl.render(hours, self.vdot, self.terrain)
        return lr.render_long_run(self.goal, run, self.vdot, q_vdot, self.picker.race_pace)

    def _back_to_back(self, days: dict, slots: dict, specials: dict, hours: float) -> float:
        """Second day of a back-to-back weekend, the day after the long run (long run on the last day: moved one day
        earlier when that day is free, so the long day comes first), in place of an easy run or rest, on a day with
        trails or road hills when the terrain profile says so; returns the volume added (km at the easy speed)."""
        long_day = next((d for d in range(7) if any(s["kind"] == "L" for s in days[d])), None)
        if long_day is None:
            return 0.0

        def free(d):
            return (0 <= d < 7 and d not in specials and slots.get(d) in ("E", None, "rest") and not days[d]
                    and self._long_means_ok(d))
        if long_day == 6 and free(5) and 6 not in specials:  # long run first, then the second day
            days[5], days[6] = days[6], []
            slots[5], long_day = "L", 5
            slots.pop(6, None)
        for d in (long_day + 1, long_day - 1):
            if free(d):
                view = self.view_of("L", tl.render(hours, self.vdot, self.terrain, second_day=True), self.vdot)
                view["b2b"] = True
                days[d].append(view)
                slots[d] = "B2B"
                return view["volume_km"]
        return 0.0

    def _long_means_ok(self, d: int) -> bool:
        """Day `d` has trails or road hills (always true without a terrain profile)."""
        p = self.terrain_profile
        return not p or pt.is_default(p) or any(m in p["days"].get(str(d), []) for m in pt.LONG_MEANS)

    def _apply_trips(self, days: dict, slots: dict, monday: date) -> list[dict]:
        """Mountain trips falling in the week. Shock weekend: its days carry long efforts at low intensity (hours by
        category, D+ of the trip shared out), which replace the week's long run and back-to-back; the day before
        carries no quality workout and the day after is a rest day (no quality the next day either). A trip that
        cannot be a shock weekend gives easy outings. Returns the trips shown on the week."""
        shown = []
        week = [monday + timedelta(days=d) for d in range(7)]
        for item in self.trips:
            trip, dates = item["trip"], pt.trip_dates(item["trip"])
            place = trip.get("place") or "Mountain trip"
            inside = [d for d in range(7) if week[d] in dates]
            if inside:
                shown.append({"place": place, "start": trip["start"], "days": trip["days"], "shock": item["shock"],
                              **({"reason": item["reason"]} if item["reason"] else {})})
            hours = self._trip_hours(item, dates, days)
            if inside and item["shock"]:  # the trip replaces the week's long run and back-to-back
                for d in range(7):
                    days[d] = [s for s in days[d] if s["kind"] != "L"]
            added = sum(1 for d in inside if not any(x["kind"] in ("Q", "E", "L") for x in days[d])) if item["shock"] else 0
            for d in inside:
                self._place_trip_day(days, slots, d, i=dates.index(week[d]), item=item, dates=dates, hours=hours,
                                     place=place)
            # a trip day on a rest day: an easy run of the week before it is dropped (same number of runs)
            for d in sorted((d for d in range(7) if d < min(inside, default=0)), reverse=True):
                if added <= 0:
                    break
                if days[d] and all(x["kind"] == "E" for x in days[d]):
                    days[d], added = [], added - 1
                    slots.pop(d, None)
            if not item["shock"]:
                continue
            for d in range(7):  # load reduced the day before, recovery after
                if week[d] == dates[0] - timedelta(days=1) or week[d] == dates[-1] + timedelta(days=2):
                    days[d] = [self._easy_instead(s) if s["kind"] == "Q" else s for s in days[d]]
                elif week[d] == dates[-1] + timedelta(days=1):
                    days[d] = [s for s in days[d] if s["kind"] not in ("Q", "E", "L")]
                    slots.pop(d, None)
        return shown

    def _trip_hours(self, item: dict, dates: list, days: dict) -> list[float]:
        """Hours of each day of a trip: shock weekend by category, otherwise easy outings."""
        hours = pt.shock_day_hours(self.goal, len(dates)) if item["shock"] else [pt.TRIP_EASY_HOURS] * len(dates)
        if item["shock"]:  # no jump beyond the long effort step from the longest effort so far (before any: the
            # week's own long run, which the trip replaces), nor beyond the category's longest effort
            week_long = max((x.get("trail_hours") or 0 for k in range(7) for x in days[k]
                             if x["kind"] == "L" and not x.get("b2b") and not x.get("trip")), default=0)
            base = self.trail_best * tuning.get("trail_max_step") if self.trail_best else max(week_long, 1.0)
            cap = min(base, TRAIL_GOALS[self.goal].longest_hours[1])
            hours = [min(h, cap) for h in hours]
        return hours

    def _place_trip_day(self, days: dict, slots: dict, d: int, *, i: int, item: dict, dates: list, hours: list[float],
                        place: str) -> None:
        """Day `d` (day `i` of the trip) of a trip inside the week: its long effort or easy outing."""
        trip = item["trip"]
        h = hours[i]
        keep_long = None
        if not item["shock"]:  # easy outing: only instead of a planned run, never longer than it
            planned = max((x.get("total_s", 0) / 3600 for x in days[d] if x["kind"] in ("E", "L", "Q")), default=0)
            if not planned:
                return
            h = min(h, planned)
            # the week's long run (outside the last 21 days) keeps its duration and its D+
            keep_long = next((x for x in days[d] if x["kind"] == "L" and not x.get("b2b")), None)
            if keep_long is not None and not item["reason"].startswith("too close"):
                h = planned
            else:
                keep_long = None
        w = tl.render(h, self.vdot, self.terrain, second_day=i > 0)
        view = self.view_of("L", w, self.vdot)
        gain = (trip.get("gain_m") or 0) * h / max(sum(hours), 0.1)
        if keep_long is not None:
            gain = 0  # set with the week's long-run D+ below (normal long-run rule)
        elif not item["shock"]:  # easy outing: no more climbing than an easy walk-run carries
            gain = min(gain, h * pt.EASY_OUTING_M_H)
        gain = int(round(gain, -1))
        view.update(trip=place, means="nature", gain_m=gain, descent_m=gain)
        kind_text = (f"shock weekend, day {i + 1} of {len(dates)}: long, low intensity (HR zone 1-2, hike the "
                     "steep parts)") if item["shock"] else f"easy outing ({item['reason'].split(':')[0]})"
        view["description"] = f"{place}: {kind_text}" + ("." if keep_long is not None else f"; about {gain} m D+.")
        if keep_long is not None:
            view["_long"] = True  # the long-run D+ rule applies (consumed in the week record)
        days[d] = [view]
        slots[d] = "L" if i == 0 else "B2B"

    def _apply_interruption(self, days: dict, i: int, monday: date) -> int:
        """Days of the week inside the declared interruption: runs become cross-training of the allowed modes (app.plan.
        interruption); the first return week of a long break carries no quality workout. Returns the days replaced."""
        it = self.interruption
        start, end = ir.span(it, self.today)
        count = 0
        for d in range(7):
            day = monday + timedelta(days=d)
            if start <= day <= end:
                days[d] = ir.replace_day(days[d], it, self.trail, i * 7 + d, d)
                count += 1
        if ir.return_week(it, self.today, monday) and ir.break_days(it, self.today) > ir.NO_QUALITY_BREAK_DAYS:
            for d in range(7):
                if monday + timedelta(days=d) > end:
                    days[d] = [self._easy_instead(s) if s["kind"] == "Q" else s for s in days[d]]
        return count

    def _apply_doses(self, days: dict, g: int, monday: date, q_vdot: float) -> list[str]:
        """Maintenance dose of a B race of the other family in week `g` (app.plan.season_dose): race-pace session
        (trail plan), vertical session and hilly long run (road plan). Returns the lines shown on the week."""
        shown = []
        if g in self.doses.race_pace:
            r = self.doses.race_pace[g]
            qs = [(d, i, x) for d in range(7) for i, x in enumerate(days[d]) if x["kind"] == "Q"]
            flat = [q for q in qs if q[2].get("category") != "Hills"] or qs[1:] or qs
            view = self._race_pace_dose(r, q_vdot, monday + timedelta(days=flat[0][0])) if flat else None
            if view:
                d, i, _ = flat[0]
                days[d][i] = view
                shown.append(f"{r.name}: one session at its race pace (B race on {r.date.isoformat()})")
        if g in self.doses.vertical:
            r, gain = self.doses.vertical[g]
            easy = [d for d in range(7) if days[d] and all(x["kind"] == "E" for x in days[d])]
            easy.sort(key=lambda d: -sum(x.get("total_s", 0) for x in days[d]))
            for d in easy:
                view = self._vertical_dose(r, gain, monday + timedelta(days=d))
                if view:
                    days[d] = [view]
                    shown.append(f"{r.name}: a vertical session of about {view['gain_m']} m D+ (trail B race on "
                                 f"{r.date.isoformat()})")
                    break
        if g in self.doses.hilly_long:
            r, gain = self.doses.hilly_long[g]
            for d in range(7):
                for x in days[d]:
                    if x["kind"] == "L" and not x.get("b2b") and not x.get("gain_m"):
                        x["gain_m"] = gain
                        x["description"] = (x.get("description", "") + f" Hilly long run for {r.name}: a route with "
                                            f"about {gain} m D+, easy effort on the climbs.").strip()
                        shown.append(f"{r.name}: hilly long run, about {gain} m D+")
        return shown

    def _race_pace_dose(self, r, q_vdot: float, day: date) -> dict | None:
        """Session at the race pace of a road B race (shortest of its race-pace workouts)."""
        key = ss.RACE_INTENSITY.get(r.goal)
        km = r.distance_km or sd.ROAD_KM.get(r.goal)
        if not key or not km:
            return None
        means = pt.day_means(self.terrain_profile, day, road=not self.trail)
        cands = pt.keep_allowed(ss.pool(["Race pace"], r.goal, self.level, "specific"), means, self.terrain_profile)
        rp = RacePace(key, race_time_s(self.level_vdot, km) / km)
        w = ss.Rotation().pick(cands, q_vdot, shortest=True, race_pace=rp)
        if not w:
            return None
        view = ss.session_view("Q", w, q_vdot, race_intensity=key)
        view["selection"] = ss.selection(w, "work_km", None, [f"maintenance dose of the B race {r.name}"])
        view["description"] = (view.get("description", "") + f" Maintenance dose for {r.name}: its race pace, "
                               "without a full taper.").strip()
        view["season_dose"] = r.name
        return view

    def _vertical_dose(self, r, gain: int, day: date) -> dict | None:
        """Low-intensity vertical session (power hike, else stairs) closest to `gain` m D+ on that day's means."""
        means = pt.day_means(self.terrain_profile, day, road=False)
        pool = pt.keep_allowed(ss.pool(["Hills"], r.goal, self.level, "build"), means, self.terrain_profile)
        best = None
        for domain in ("trail_hike", "trail_stairs"):
            for w in (w for w in pool if w.get("domain") == domain):
                view = ss.session_view("Q", ss.by_id(w["id"], self.vdot), self.vdot)
                pt.add_vertical(view, means, self.terrain_profile)
                if view.get("gain_m") and (best is None or abs(view["gain_m"] - gain) < abs(best["gain_m"] - gain)):
                    best = view
            if best:
                break
        if best:
            best["description"] = (best.get("description", "") + f" Maintenance dose for {r.name} (trail B race).").strip()
            best["season_dose"] = r.name
        return best

    def _easy_instead(self, session: dict) -> dict:
        """Easy run of about the same time instead of a quality workout (around a shock weekend)."""
        km = max(MIN_EASY_KM, round(session.get("total_km", 8) * 0.7, 1))
        view = ss.session_view("E", ss.role_easy_run("assimilation", km, self.vdot, min_minutes=20), self.vdot)
        view.update(role="assimilation", role_cap_km=km)
        view["description"] = (view.get("description", "") + " Easy instead of a quality workout: shock weekend "
                               "next to it.").strip()
        return view

    def special_session(self, name: str, j: int, q_vdot: float, vol_factor: float = 1.0) -> tuple[str, dict] | None:
        """Dated workout of the last days before the race (taper calendar); its `selection` says so.
        `vol_factor`: reduction of the week, the dated long run follows it as any other long run."""
        picked = self._special_session(name, j, q_vdot, vol_factor)
        if picked and picked[0] in ("Q", "L"):
            kind, w = picked
            w = {**w, "selection": ss.selection(w, "work_km" if kind == "Q" else "total_km", None, [TAPER_RULES.get(name, TAPER_RULES["long"])])}
            return kind, w
        return picked

    def _special_session(self, name: str, j: int, q_vdot: float, vol_factor: float) -> tuple[str, dict] | None:
        if name == "long":
            gk = len(self.frames) - 1 - j // 7
            run = self.long_plan[gk] if 0 <= gk < len(self.frames) else None
            if not run or run.variant == "test":
                return None
            if vol_factor < 1 and not self.trail:
                run = lr.shorten(run, vol_factor)
            return "L", self._render_long(run, q_vdot)
        if name == "taper_quality":
            return "Q", self.picker.taper_quality(q_vdot, self.volumes[min(self.g_now[0], self.last)] or 0)
        if name == "reminder":
            km, minutes = self.profile.reminder
            return "Q", ss.race_reminder(self.goal, km, minutes, q_vdot, self.picker.race_pace)
        if name == "reminder_short" and self.goal == "marathon":
            km, minutes = RACE_WEEK_REMINDERS[1]
            return "Q", ss.race_reminder(self.goal, km, minutes, q_vdot, self.picker.race_pace)
        cap = easy_cap(self.volumes[min(self.g_now[0], self.last)] or 0, None, self.wk["profile"]["easy_share"])
        if j == 2:  # strides of D-2 (short races): day-before easy run shortened
            cap = min(cap, PRE_RACE_EASY_MAX_KM)
        return "E", ss.strides_run(cap, self.vdot)

    def long_view(self, run: lr.LongRun, q_vdot: float, d: int, days: dict[int, list[dict]]) -> dict:
        """Rendered long run; demanding format softened if the week carries a demanding quality (the
        day before, a 3rd quality, or a quality load above the strongest of the 4 previous weeks).
        The content is kept in the workout for the adaptation to perceived effort (app.plan.easy_runs)."""
        planned_variant = run.variant
        if run.variant in lr.DEMANDING:
            qs = [s for k in range(7) for s in days[k] if s["kind"] == "Q"]
            load = sum(er.quality_loads(qs, q_vdot, self.goal))
            recent = self.q_load_history[-4:]
            heavy = (any(s["kind"] == "Q" for s in days.get(d - 1, [])) or len(qs) >= 3
                     or (recent and load > er.HEAVY_WEEK_FACTOR * max(recent)))
            if heavy:
                run = lr.soften(run)
        view = self.view_of("L", self._render_long(run, q_vdot), q_vdot)
        view["long_spec"] = lr.asdict(run)
        rules = ["distance: share of the week's volume, at most +10 % on the longest run of the last 4 weeks",
                 f"format: {lr.FORMAT_NAMES.get(run.variant, run.variant)} (formats of the phase in turn, "
                 "one run in two entirely easy)"]
        if run.variant != planned_variant:
            rules.append("softened: demanding quality workout in the same week")
        view["selection"] = {"metric": "Distance", "value": run.km, "target": None, "rules": rules}
        if self.picker.race_pace:
            view["race_pace"] = [self.picker.race_pace.intensity, self.picker.race_pace.pace_s]
        return view

    def run(self) -> dict:
        """Weeks of the plan one after the other, then the payload."""
        carry = _WeekCarry()
        weeks = [self._build_week(i, carry) for i in range(self.n_cal)]
        return self._payload(weeks)

    def _build_week(self, i, carry):
        """Week `i` of the plan: its sessions and totals (`carry`: state passed from week to week)."""
        g = i + self.offset
        self.g_now[0] = g
        stub = g > self.last  # race week placed after the week standing in for it (see training_weeks)
        monday = self.first_monday + timedelta(weeks=i)
        f = race_week_stub(self.frames[self.last], g, monday) if stub else self.frames[g]
        src = self.src_of.get(g, g) if not stub else g  # realigned week: content of an earlier week
        if src != g:
            f = self.frames[src]
        phase = f.phase
        quality = self.quality_for(min(src, self.last))
        target = 0.0 if stub else self.volumes[src]
        q_vdot = self.quality_vdot(min(src, self.last))
        self.picker.race_pace = self.race_pace_for(min(src, self.last))
        base_has_q2 = self.use_week(g)  # week template (and maintenance); slider -2 cuts it
        # intensity slider: upcoming weeks (past ones of a saved plan are frozen);
        # that of the week if it is set, otherwise that of the plan
        upcoming = g >= self.offset and not stub
        level_g = (self.week_adjust or {}).get(monday.isoformat(), self.adjust) if upcoming else 0
        # recovery week imposed / removed (user setting): already in the frame and the volume (_forced_recovery);
        # a realigned week (shift_weeks) takes the content of `src`, the setting of its own Monday applies
        if src != g and g in self.recovery_scale:
            f = replace(f, recovery=self.frames[g].recovery)
        vol_factor, dv, drop_q2 = adjust_effect(level_g, f) if level_g else (1.0, 0.0, False)
        is_load = not (f.recovery or f.taper_step is not None or f.race_week or f.test or stub)
        slots, specials = self.calendar.week_slots(monday, self.wk["profile"]["template"], f.test)
        # reduced number of quality workouts (plan setting): -1 without 2nd quality, -2 without quality
        drop_q1 = upcoming and self.quality_delta <= -2 and f.taper_step is None and not f.race_week
        drop_q2 = drop_q2 or (upcoming and self.quality_delta <= -1)
        q_vdot = self._adjusted_q_vdot(q_vdot, dv, f, upcoming)
        self._apply_quality_settings(slots, specials, f, stub=stub, base_has_q2=base_has_q2, drop_q1=drop_q1,
                                     drop_q2=drop_q2)

        # Dated long runs (D-14 / D-7) of a race at the start of the week: they fall in
        # the calendar week following the one whose content they take. Their volume is
        # counted where they are run: removed from the original week (its easy runs do not
        # absorb it), added to the one receiving them (race week without a false alert).
        target, vol_factor, moved_adj = self._week_target(
            specials, f, target=target, vol_factor=vol_factor, monday=monday, g=g, stub=stub, upcoming=upcoming,
            is_load=is_load, carry=carry)

        # 3rd quality (+1 setting): a template easy run of the upcoming load weeks, subject
        # to volume and budget (see _WeekSessions.q3); a day without a neighbouring hard workout
        q3_day = self._add_third_quality(slots, specials, f, quality=quality, target=target, upcoming=upcoming, stub=stub,
                                         monday=monday)

        days, planned_km, q2_dropped = self._place_sessions(
            slots, specials, f, quality=quality, target=target, q_vdot=q_vdot, stub=stub, monday=monday,
            src=src, vol_factor=vol_factor, q3_day=q3_day)
        if not stub and src in self.b2b:  # trail back-to-back weekend: second long day next to the long run
            planned_km += self._back_to_back(days, slots, specials, self.b2b[src])
        remaining, min_easy = _fill_easy_runs(
            days, slots, specials, f, stub=stub, monday=monday, target=target, planned_km=planned_km,
            easy_share=self.wk["profile"]["easy_share"], prev_sunday=carry.prev_sunday, q_vdot=q_vdot, goal=self.goal, vdot=self.vdot,
            bike_easy=self.bike_easy, race=self.race, race_date=f.race_date, road=self.road, view_of=self.view_of,
            floor_km=self.easy_floor(target), easy_max_km=self.wk["profile"]["easy_max_km"],
            keep_runs=bool(self.cycle))
        target = self._achievable_target(
            days, f, target=target, remaining=remaining, q_vdot=q_vdot, stub=stub, src=src, g=g,
            vol_factor=vol_factor, moved_adj=moved_adj)

        if is_load:
            carry.prev_load_target = target
            carry.peak_load_target = max(carry.peak_load_target, target)

        trips, doses, interrupted = self._overlay_week(days, slots, f, phase, target=target, q_vdot=q_vdot, g=g, i=i,
                                                       monday=monday, stub=stub)

        race_day = (f.race_date - monday).days if f.race_date else -1
        carry.prev_sunday = list(days[6])
        self.q_load_history.append(sum(er.quality_loads([s for k in range(7) for s in days[k] if s["kind"] == "Q"], q_vdot, self.goal)))
        runs_short = self._runs_short(days, trips, is_load=is_load, upcoming=upcoming, interrupted=interrupted)
        record = _week_record(
            g, monday, f, phase, days, target=target, race_day=race_day, maintenance=self.maintenance, road=self.road,
            q_vdot=q_vdot, race_pace=self.picker.race_pace, q2_dropped=q2_dropped, runs_short=runs_short,
            min_easy=min_easy, runs=self.wk["profile"]["runs"] if self.changes else None)
        self._annotate_record(record, days, trips, doses, stub=stub, monday=monday)
        self._add_vertical(record, days, f, g)
        for d in range(7):
            for s in days[d]:
                s.pop("_long", None)
        return record

    def _adjusted_q_vdot(self, q_vdot: float, dv: float, f: WeekFrame, upcoming: bool) -> float:
        """Quality VDOT of the week after the intensity slider (`dv`) and the quality shift of a plan update."""
        if dv:
            q_vdot = round(q_vdot + dv, 1)
        shift = self.quality_shift if upcoming else 0.0
        if f.taper_step is not None or f.race_week:
            shift = min(shift, 0.0)  # never harder during the taper and race week
        if shift:
            q_vdot = round(q_vdot + shift, 1)
        return q_vdot

    def _apply_quality_settings(self, slots, specials, f, *, stub, base_has_q2, drop_q1, drop_q2) -> None:
        """Number of quality workouts of the week (plan settings, slider): single quality, dropped quality slots,
        long run finishing at race pace taking the place of the weekday quality."""
        # slider -2 or 1 quality chosen: a single quality this week (full budget)
        self.picker.has_q2 = base_has_q2 and not drop_q2
        self.week_extra_easy[0] = 1 if drop_q2 and base_has_q2 else 0
        self.picker.n_extra = 0
        _drop_quality_slots(slots, specials, drop_q1=drop_q1, drop_q2=drop_q2, quality_days=self.quality_days)
        if self.road and not stub and f.index in self.picker.long_rp and self.picker.single_quality(f, self.volumes[f.index] or 0):
            # week with a single quality (after the settings above) whose long run finishes at race
            # pace: the long run is the quality workout, the weekday workout becomes an easy run
            for d, k in slots.items():
                if k in ("Q1", "Q2") and d not in specials:
                    slots[d] = "E"

    def _overlay_week(self, days, slots, f, phase, *, target, q_vdot, g, i, monday, stub):
        """Trips, season doses, extras and interruption laid over the placed sessions, in this order. Returns the
        trips shown on the week, the dose lines and the number of days replaced by the interruption."""
        trips = self._apply_trips(days, slots, monday) if self.trips and not stub else []
        doses = self._apply_doses(days, g, monday, q_vdot) if self.doses and not stub else []
        self._add_extras(days, slots, f, phase, target=target, g=g, monday=monday)
        interrupted = self._apply_interruption(days, i, monday) if self.interruption and not stub else 0
        return trips, doses, interrupted

    def _runs_short(self, days, trips, *, is_load, upcoming, interrupted) -> int:
        """Runs missing from a load week carrying fewer runs than asked."""
        # load week carrying fewer runs than asked: the volume left after the quality workouts and the long
        # run is too low for easy runs of at least `min_easy` km (signalled: fewer runs per week advised)
        run_days = sum(1 for d in range(7) if any(s["kind"] in ("Q", "E", "L", "T") for s in days[d]))
        # trail: a back-to-back weekend or a shock weekend takes the volume (its long efforts are set in hours and weigh
        # their hours at the easy speed), so the easy runs it leaves out are by design, not a volume that is too low
        long_days = any(s.get("b2b") for k in range(7) for s in days[k]) or any(t["shock"] for t in trips)
        return (max(self.wk["profile"]["runs"] - run_days, 0)
                if is_load and upcoming and not self.bike_easy and not interrupted and not long_days else 0)

    def _annotate_record(self, record, days, trips, doses, *, stub, monday) -> None:
        """Trips, return ramp, cross-training and season doses of the week, added to its record."""
        if trips:
            record["trips"] = trips
        if self.interruption and not stub and (factor := ir.ramp_factor(self.interruption, self.today, monday)) < 1.0:
            record["return_ramp"] = factor  # volume share of the return weeks (app.plan.interruption)
        cross = ir.channels([s for k in range(7) for s in days[k]])
        if cross["sessions"]:
            record["cross_training"] = cross  # metabolic minutes and D+ of the climbing modes
        if doses:
            record["season_doses"] = doses

    def _add_vertical(self, record, days, f, g) -> None:
        """Trail: D+ / D- targets of the week in its record, D+ of its long run and of its back-to-back day."""
        if self.trail and g < len(self.vertical) and self.vertical[g]:  # trail: D+ / D- targets of the week, D+ of its long run (app.plan.load_channels)
            v = self.vertical[g]
            record["vertical"] = {"gain_m": v.gain_m, "descent_m": v.descent_m, "big_descent": v.big_descent}
            for d in range(7):
                for s in days[d]:
                    if s.get("b2b") and not s.get("trip") and self.terrain_profile and not pt.is_default(self.terrain_profile):
                        s["gain_m"] = pt.capped_long_gain(s, int(round(v.long_gain_m * pt.B2B_GAIN_SHARE, -1)),
                                                          self.terrain_profile, d)
                    if s["kind"] == "L" and not s.get("b2b") and (not s.get("trip") or s.pop("_long", None)):  # other trip days carry their own D+
                        if not (f.recovery or f.phase == TAPER or f.race_week) and s.get("trail_hours"):
                            self.trail_best = max(self.trail_best, s["trail_hours"])
                        s["gain_m"] = pt.capped_long_gain(s, v.long_gain_m, self.terrain_profile, d)
                        if s["gain_m"] < v.long_gain_m:
                            s["description"] = (s.get("description", "") + f" Your terrain gives about {s['gain_m']} m D+ "
                                                f"on this run (target {v.long_gain_m} m).").strip()
                        if g in self.long_notes:  # gut training, night run, gear test (app.plan.trail_content)
                            s["description"] = " ".join([s.get("description", ""), *self.long_notes[g]]).strip()
                        # a trail outing comes back down what it climbs: D- = D+ (a loop or an out-and-back)
                        s["descent_m"] = s["gain_m"]
                        if v.big_descent and s["gain_m"]:
                            s["description"] = (s.get("description", "") + " Big descent this week: choose a route "
                                                f"whose {s['gain_m']} m D- come in long continuous descents, run relaxed "
                                                "with short steps." + (
                                                    f" The stimulus asks for about {v.descent_m} m D-: more than your "
                                                    "terrain gives on this run, a mountain trip that week reaches it."
                                                    if s["gain_m"] < v.descent_m else ""))

    def _week_target(self, specials, f, *, target, vol_factor, monday, g, stub, upcoming, is_load, carry):
        """Volume of the week after the dated long runs moved between weeks, the user's cap and the forward ramp:
        returns (target, vol_factor, moved long run km)."""
        moved_adj = 0.0
        if not stub:
            moved_adj = _moved_long_km(specials, f.race_date, monday, g, self.last, self.long_plan, self.calendar.moved_long)
            target = max(target + moved_adj, 0.0) * vol_factor
            if self.max_week_km and upcoming and vol_factor > 1:  # slider / forced load week never exceed the user's cap
                target = min(target, self.max_week_km)
            if upcoming and carry.prev_load_target is not None:  # forward ramp bounded by the achieved volume
                limit = _ramp_limit(f, is_load, carry.prev_load_target, carry.peak_load_target, self.n_taper,
                                    g in self.mini_weeks)
                if limit is not None and target > limit > 0:
                    vol_factor *= limit / target
                    target = limit
        return target, vol_factor, moved_adj

    def _add_third_quality(self, slots, specials, f, *, quality, target, upcoming, stub, monday):
        """3rd quality (+1 setting): a template easy run of the upcoming load weeks, subject to volume and budget
        (see _WeekSessions.q3); a day without a neighbouring hard workout. Returns its day, if placed."""
        q3_day = None
        q3_choice = self.q3_day_choice
        if (upcoming and self.quality_delta >= 1 and self.picker.has_q2 and not (f.recovery or f.test or f.race_week)
                and f.taper_step is None and not stub):
            # chosen day: an easy run there becomes the 3rd quality; a rest day receives it and the easy run
            # best placed for a quality is removed (same number of runs); day taken by another
            # workout: the furthest from hard workouts
            q3_day, donor = _choose_q3_day(slots, specials, q3_choice)
            if q3_day is not None and (not self.picker.has_two_quality(f, quality, target, self.quality_budget(f, target))
                                       or sr.quiet_day(self.side, monday + timedelta(days=q3_day))):
                q3_day = None
            if q3_day is not None:
                if donor is not None:
                    del slots[donor]
                slots[q3_day] = "Q3"
                self.picker.n_extra = 1
                self.week_extra_easy[0] -= 1
        return q3_day

    def _add_extras(self, days, slots, f, phase, *, target, g, monday):
        """Strength, endurance rides and the race itself added to the week."""
        if self.strength and not f.race_week:
            add_strength(days, slots, phase, STRENGTH_TAPER if f.taper_step is not None else strength_count(self.strength_per_week, self.strength_days),
                         trail=self.trail, chosen=self.strength_days)
        if self.hours_per_week and not f.race_week:
            reached = max(v for v in self.volumes[: g + 1] if v is not None)
            add_rides(days, slots, self.hours_per_week * 3600 * min(target / max(reached, 1), 1.0))

        race_day = (f.race_date - monday).days if f.race_date else -1
        if 0 <= race_day < 7:
            days[race_day].append({
                "kind": "R", "id": "race", "name": self.race["name"],
                "total_text": f"{self.race['distance_km']:g} km" if self.race.get("distance_km") else "",
                "race_km": self.race.get("distance_km"),  # shown beside the week total (not in planned_km)
            })

    def _prefer_stored(self, day: date, q_vdot: float, stub: bool) -> None:
        """Workouts of the stored plan on `day` kept by the rotation if they still fit (plan update,
        see `previous_quality`); none if the week's quality level moved by QUALITY_REPICK_VDOT or more."""
        stored = None if stub else (self.previous_quality or {}).get(day.isoformat())
        keep = stored and abs(stored["q_vdot"] - q_vdot) < QUALITY_REPICK_VDOT - 1e-6
        self.picker.rotation.prefer = set(stored["ids"]) if keep else set()

    def _place_sessions(self, slots, specials, f, *, quality, target, q_vdot, stub, monday, src, vol_factor,
                        q3_day):
        """Quality workouts, long run and test race of the week first (the easy runs complete the volume);
        returns the sessions by day, their total km and whether the 2nd quality became an easy run."""
        # quality, long run and test race first, the easy runs complete the volume
        days: dict[int, list[dict]] = {d: [] for d in range(7)}
        planned_km = 0.0
        budget = None if stub else self.quality_budget(f, target)
        free = None if stub else self.quality_free_km(f, target)
        if q3_day is not None and budget is not None:
            budget = min(free, budget + Q3_EXTRA_SHARE * target)
        q1_km, q1_w, q2_w = 0.0, None, None
        q2_dropped = False
        for d, kind in sorted(slots.items()):
            view = None
            self._prefer_stored(monday + timedelta(days=d), q_vdot, stub)
            # workouts drawn for this day: those its means allow (terrain profile, V2-4.2)
            self.picker.day_means = self.alternatives.day_means = pt.day_means(self.terrain_profile, monday + timedelta(days=d), road=not self.trail)
            if d in specials:
                j = (f.race_date - (monday + timedelta(days=d))).days
                picked = self.special_session(specials[d], j, q_vdot, vol_factor)
                view = self.view_of(picked[0], picked[1], q_vdot) if picked else None
            elif kind == "Q1":
                q1_w = self.picker.q1(f, quality, target, q_vdot, budget, free)
                view = self.view_of("Q", q1_w, q_vdot) if q1_w else None
                q1_km = q1_w["total_km"] if q1_w else 0.0
                if view:
                    self.with_alternatives(view, f, q_vdot)
            elif kind == "Q2":
                picked = self.picker.q2(f, quality, target, q_vdot, budget, q1_km, free, q1_w)
                q2_w = picked[1] if picked else None
                view = self.view_of(picked[0], picked[1], q_vdot) if picked else None
                if view and not (f.recovery or f.test or f.race_week or f.taper_step is not None):
                    # minimum volume of the week's runs far above the target (low cap for the number
                    # of runs): the 2nd quality workout becomes an easy run, with a week warning
                    minimum = (q1_km + view["total_km"] + (self.long_plan[src].km if self.long_plan[src] else 0.0)
                               + sum(1 for k in slots.values() if k == "E") * self.easy_floor(target))
                    if minimum > target * (1 + Q2_DROP_TOLERANCE) + 1:
                        view, q2_w = None, None
                        slots[d] = "E"
                        q2_dropped = True
                if view:
                    self.with_alternatives(view, f, q_vdot)
            elif kind == "Q3":
                continue  # placed after the other quality workouts (km already taken)
            elif kind == "L" and not stub and self.long_plan[src]:
                run = self.long_plan[src]
                if self.trail:  # long effort in time on its ladder: only kept within its share of the reduced week
                    share = tuning.get("trail_long_week_share")
                    run = lr.shorten(run, min(1.0, share * target / run.km)) if run.km else run
                elif vol_factor < 1:
                    run = lr.shorten(run, vol_factor)
                view = self.long_view(run, q_vdot, d, days)
                self.with_alternatives(view, f, q_vdot)
            elif kind == "T" and f.test and f.test["key"] in self.tests:
                view = dict(self.tests[f.test["key"]])
            elif kind == "RC":  # B / C race of the season
                view = dict(self.side_views[monday + timedelta(days=d)])
            if view is None:
                continue
            if self.trail and view["kind"] == "Q":  # means, D+ and D- of the vertical work (app.plan.terrain)
                pt.add_vertical(view, self.picker.day_means, self.terrain_profile)
            days[d].append(view)
            planned_km += view.get("volume_km", view["total_km"])  # trail long run: its hours at the easy speed
        if q3_day is not None:
            self._prefer_stored(monday + timedelta(days=q3_day), q_vdot, stub)
            picked = self.picker.q3(f, quality, target, q_vdot, budget, free,
                               q1_km + (q2_w["total_km"] if q2_w else 0.0), [q1_w, q2_w])
            view = self.view_of(picked[0], picked[1], q_vdot) if picked else None
            if view:
                self.with_alternatives(view, f, q_vdot)
                if self.trail:
                    pt.add_vertical(view, pt.day_means(self.terrain_profile, monday + timedelta(days=q3_day), road=not self.trail),
                                    self.terrain_profile)
                days[q3_day].append(view)
                planned_km += view["total_km"]
            else:
                slots[q3_day] = "E"  # no room: becomes an easy run again
        self.picker.rotation.prefer = set()
        # low volume: the dated easy runs (strides) are skipped if the week already overflows
        for d in sorted((d for d in specials if days[d] and days[d][0]["kind"] == "E"), reverse=True):
            if planned_km <= target * (1 + OVERFILL_TOLERANCE):
                break
            planned_km -= days[d][0]["total_km"]
            days[d] = []
            slots.pop(d)

        self.picker.day_means = self.alternatives.day_means = None
        return days, planned_km, q2_dropped

    def _achievable_target(self, days, f, *, target, remaining, q_vdot, stub, src, g, vol_factor, moved_adj):
        """Target brought down to the volume the planned runs can carry (long run keeps its share)."""
        if not (remaining > self.easy_floor(target) / 2 and not self.bike_easy):
            return target
        # the planned runs cannot carry this volume: the target becomes the achievable one
        target = target - remaining
        # the long run was sized on the volume before this reduction: it keeps its share of the achieved week
        long_item = next(((d, s) for d, items in days.items() for s in items if s["kind"] == "L"), None)
        if long_item and self.long_plan[src] and not (self.road or f.test or f.race_week or stub):
            d, shown = long_item
            share = lr.TWO_RUNS_LONG_SHARE if self.wk["profile"]["runs"] == 2 else tuning.get("long_max_share")
            allowed = share * (target - shown["total_km"]) / (1 - share)
            if shown["total_km"] > allowed >= lr.LONG_MIN_KM:
                run = lr.shorten(self.long_plan[src], allowed / self.long_plan[src].km)
                shorter = self.long_view(run, q_vdot, d, days)
                days[d] = [shorter if s is shown else s for s in days[d]]
                target += shorter["total_km"] - shown["total_km"]
        # short road race: the trajectory keeps the volume before workout placement, so that
        # the recomputation of a frozen plan finds exactly the same workouts (a volume brought down to
        # the achievable then rounded would shorten easy runs and long runs at each recomputation)
        if self.store and self.traj and not stub and not self.road:
            self.traj["volumes"][g] = round((target / vol_factor - moved_adj) / self.recovery_scale.get(g, 1.0), 1)

        return target

    def _payload(self, weeks: list[dict]) -> dict:
        """Plan payload around the weeks: summary, echoed settings, layout and meta."""
        known = [v for v in self.volumes if v is not None]  # past weeks of a frozen trajectory included
        plan = {
            "maintenance": self.maintenance,
            **({"maintenance_focus": self.focus} if self.focus else {}),
            **({"maintenance_volume": {k: self.cycle[k] for k in ("start", "target", "first")}, "maintenance_types": self.types}
               if self.cycle else {}),
            **({"long_run": False} if self.no_long else {}),
            "goal": self.goal,
            "level": self.level,
            "runs_per_week": self.runs,
            "start_km": round(self.traj["start_km"] if self.traj else self.start_km),
            "peak_km": round(max(known) if known else self.start_km),
            **({"max_week_km": self.max_week_km} if self.max_week_km else {}),
            "prior_km": self.prior_km,
            "capacity_km": self.capacity_km,
            "longest_recent_run_km": self.longest_recent_run_km,
            "vdot": self.vdot,
            "mas": round(mas_kmh(self.vdot), 1),
            "target_vdot": self.target_vdot,
            "target_mas": round(mas_kmh(self.target_vdot), 1) if self.target_vdot else None,
            **({"target_pace_s": self.target_pace} if self.target_pace else {}),
            **({"endurance_now": self.endurance_now, "endurance_end": en.end_fraction(self.goal, self.race_fraction)}
               if self.endurance_now is not None and not self.maintenance else {}),
            **({"pace_ramp": self.ramp} if self.ramp else {}),
            "bike_easy": self.bike_easy,
            "hours_per_week": self.hours_per_week,
            "weeks": weeks,
            "trajectory": self.traj,
        }
        _echo_settings(plan, adjust=self.adjust, week_adjust=self.week_adjust, recovery_weeks=self.recovery_weeks,
                       quality_delta=self.quality_delta, shift_weeks=self.shift_weeks, runs_changes=self.changes)
        # tuned values the plan cannot use: short road race with 3 runs (2 qualities), sized by its own table
        if self.road and any(p["q_thresholds"] for p in self.profiles):
            ignored = [k for k in LOW_RUNS_ROAD_KEYS if tuning.overridden(k)]
            if ignored:
                plan["tuning_ignored"] = ignored
        # template week (after the chosen layout): preview in the new plan form
        shown = self.template
        if self.cycle and not any("L" in p["template"].values() for p in self.profiles):
            shown = _without_long(shown)  # volume too low for a long run in every week
        plan["layout"] = {"template": {str(d): k for d, k in shown.items()},
                          "adjacent_hard": adjacent_hard(shown),
                          "custom": self.long_day is not None or bool(self.quality_days) or bool(self.easy_days)}
        if self.road:
            plan["level_vdot"] = round(self.level_vdot, 1)  # level guides (race-pace target)
        # weeks lacking D+: climbing circuits and climbing sessions added, coverage per week and block (app.plan.urban)
        added = (urban.compose(weeks, self.terrain_profile, self.race_date, self.vdot, self.today, self.recent_gain_per_km)
                 if self.trail else None)
        if added:
            plan["vertical_coverage"], plan["urban"] = added
        plan["meta"] = plan_meta(plan)
        if added and self.recent_gain_per_km is not None:
            plan["meta"]["recent_gain_per_km"] = self.recent_gain_per_km
        if self.trail and (free := pt.suggest_shock_weekends(self.goal, weeks, self.terrain_profile, self.race_date,
                                                             self.today, TRAIL_GOALS[self.goal].shock_weekends[0])):
            plan["shock_suggestions"] = free  # free weekends proposed, added to Calendar only if the athlete accepts
        if self.interruption and not self.maintenance:
            plan["interruption"] = ir.describe(self.interruption, self.today, self.race_date, self.goal,
                                               prior=self.prior_training)
        if self.terrain_profile and not pt.is_default(self.terrain_profile):
            plan["meta"]["terrain"] = self.terrain_profile  # terrain profile the workouts were drawn with (V2-4.2)
        return plan



def build_plan(**kwargs) -> dict:
    """`max_week_km`: user cap of the weekly volume (biggest week): lowers the target peak and
    clips the upcoming weeks of a frozen trajectory too; the long run, the easy runs and the
    success estimate follow from the capped volumes (None: no cap).
    `race_fraction`: share of MAS targeted on race day, set by the user (None:
    endurance.END_PCT_MAS of the distance).
    `long_day`, `quality_days`: chosen week layout (0 = Monday), see
    app.plan.week_layout; None: template days.
    `endurance_now`: share of MAS sustainable today over the distance (app.fitness.endurance);
    with a target time, race pace starts from current MAS × this share and rises towards
    the target pace at the start of the specific block; the larger the gap to the end share, the more the
    target peak volume is raised (new trajectory only).
    `adjust`: intensity slider -2..+2 (see ADJUST_EFFECTS), upcoming weeks only.
    `week_adjust`: slider specific to some weeks `{ISO Monday: -2..+2}`, instead of `adjust`.
    `recovery_weeks`: recovery week imposed `{ISO Monday: True}` or removed `{ISO Monday: False}`,
    even against the structure (scheduling constraints): the week is then built exactly like a structural
    recovery (or load) week: volume ×/÷ the recovery factor, long run and workouts (_forced_recovery).
    Never during the taper, race week nor test race week.
    `maintenance_weeks`: duration of the maintenance cycle (MAINTENANCE_WEEKS by default);
    `maintenance_km`: its weekly volume, frozen at save time (otherwise `max_week_km`, else the recent volume), reached
    from `maintenance_from`. Its quality workout types come from the tuning. See app.plan.maintenance.
    `long_run` False: no long run, an easy run in its place (road and maintenance).
    `shift_weeks`: realignment after missed workouts (ISO Mondays): from this
    week, each week takes over the content of the previous one (volume, quality, long run)
    until the next recovery, taper or test race week, which stays in place; the
    content of the week before that recovery week is dropped (race date unchanged).
    `quality_delta`: quality workouts of the upcoming weeks (-2 none, -1 one, 0 two: normal,
    +1 three: a 3rd quality placed on a template easy run, see _q3_day; `q3_day`: its chosen
    day, if it carries an easy run that week). A single quality (-1): that of the 1st chosen
    day (`quality_days[0]`) is kept, the other becomes an easy run.
    `runs_changes`: number of workouts changed during the plan, `[{"from": ISO Monday, "runs": n}]`:
    from the week of that Monday, template with `n` runs (volume trajectory and long
    runs unchanged, a week's volume is brought down to what its runs can carry).
    `vdot`: current level (easy runs, long runs). `target_vdot`: level of the target MAS
    (target time run at endurance.END_PCT_MAS of MAS); the paces of the quality workouts rise
    towards it progressively and reach it at the start of the specific block, starting from
    `quality_start_vdot` (current race level).
    `start_km`: recent volume (average of the last weeks), raised to `start_km_min` if it is
    given. `prior_km`: average volume of a block already held (raises the peak cap, +15 % at
    most). `capacity_km`: recoverable capacity (fast ramp up to it).
    `longest_recent_run_km`: longest run of the last ~30 days (+10 % rule of
    long runs). `trajectory`: frozen trajectory of a saved plan (see header).
    `test_races`: test races (marathon, 10 km, half; `target_s`: exact target time, for
    their guides; deduced from `target_vdot` otherwise). `bike_easy`: easy runs done by bike.
    `hours_per_week`: target running + cycling training time; free days are
    completed by endurance rides. `week_offset`: weeks already elapsed when
    recomputing the rest of a saved plan. `race=None`: maintenance plan (see header).
    `interruption`: declared break (app.plan.interruption): its days carry cross-training instead of runs, the return
    weeks a volume ramp, the payload the goal decision. None: plan built as before.
    `quality_shift`: VDOT added to the quality paces of the upcoming weeks (quality workouts run
    clearly faster / slower than planned, see app.plan.quality_shift); never positive in the taper and
    race week. `previous_quality`: quality workouts of the stored plan, `{ISO date: {"ids": [...],
    "q_vdot": x}}` (plan update): kept on their day while they still fit the week (see QUALITY_REPICK_VDOT)."""
    return _PlanBuild(**kwargs).run()


# Volume ramp (Help › Plan, stage 2): inside the week loop, a load week may not exceed the
# volume really achieved by the previous load week by more than RAMP_MAX_FACTOR (or RAMP_MIN_STEP_KM at low
# volume); a recovery week stays below 90 % of it and a taper week below the achieved peak times its factor.
RAMP_MAX_FACTOR = 1.12
RAMP_MIN_STEP_KM = 3.0


tuning.provide({
    "ramp_max_factor": RAMP_MAX_FACTOR,
    "ramp_min_step_km": RAMP_MIN_STEP_KM,
    "quality_share": QUALITY_SHARE,
    "quality_max_share": QUALITY_MAX_SHARE,
    "q2_min_weekly_km": Q2_MIN_WEEKLY_KM,
    "specific_speed_every": SPECIFIC_SPEED_EVERY,
    "single_quality_alternate": SINGLE_QUALITY_ALTERNATE,
    "easy_max_share": EASY_MAX_SHARE,
    "easy_max_km": EASY_MAX_KM,
    "easy_max_long_ratio": EASY_MAX_LONG_RATIO,
})
