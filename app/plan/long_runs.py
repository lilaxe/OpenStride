"""Long runs of a preparation: week-by-week distance, content (easy, marathon
pace, progressive) and rendering as a workout.

Distance (see the research notes: marathon sub-3 bibliography) :
- ~30 % of the week's volume, a share that rises up to 40 % at the start of the specific block for the
  marathon, capped at 45 % of volume and according to the goal;
- marathon: the longest (34 km) 4 weeks before the race, ~30 km at D-21 (McMillan);
- safety (Garmin-RUNSAFE): never more than 110 % of the longest run of the previous ~30
  days (4 weeks): actual recent longest run (`longest_recent_run_km`) for the
  first weeks, long runs of the past weeks of a saved plan (planned one if
  run at least 90 %, otherwise the longest actually run), then the plan itself, easy runs
  included (estimated at volume / number of runs: a return without a long run restarts from them);
- few runs per week: the long run takes the share of volume that the other runs
  cannot carry (`min_share`), within the limit of 45 %;
- recovery week: 80 % of the previous one.

Marathon content: from the specific block, one long run in two (counting from
D-21) contains marathon pace (MP), from ~6 km to 19 km within a 30 km run at D-21
(Pfitzinger: 12 then 14 mi at MP; Arphysio: 18 km within 28 km), alternating blocks (3 × 5 km) and
continuous finish; taper: 10 km at MP at D-14, easy long run at D-7. MP km reduced in proportion
to the peak below 85 km/wk (`mp_scale`).

5 km / 10 km / half (limits passed by the generator from app.plan.road_goals): ~30 % of
volume (up to 40 % at 4 runs or fewer, Higdon / FIRST), cap according to level and duration
(10 km 1 h 50, half 2 h 15), duration floor at low volume, W-1 long run at ~70 % of
the longest; same +10 % rule. Half: in the last 8 weeks, one long run in
two contains half-marathon pace, alternating a half-pace finish (from ~3 km for a beginner to
8-10 km for an advanced runner: McMillan "fast finish", Pfitzinger) and a progressive run.

Varied formats (all distances, weeks that remained an easy run): rotating according to the
phase and the goal, one run in two remains entirely easy (assimilation); the others are
progressive (base endurance -> aerobic endurance -> VT1), VT1 blocks, threshold blocks
(occasional, not for beginners), goal-pace blocks (short for 5 / 10 km) or a brisk finish.
The intense part remains a minority (at most ~25 % of the run, less at threshold), grows with each
occurrence and according to level, within the planned distance (the volume of long runs does not
change). Recovery, taper, test race and race weeks: easy run. The generator switches back to a
softer format if the week already carries a demanding quality workout (see soften), and the display
reduces or removes the blocks according to the latest RPE (see app.plan.easy_runs).
"""

import math
from dataclasses import asdict, dataclass, replace  # noqa: F401  asdict re-exported (lr.asdict)

from app.plan import tuning
from app.plan.goal_profile import table_goal
from app.plan.trail_goals import is_trail_goal
from app.plan.periodization import BASE, DEVELOPMENT, MAINTENANCE, SPECIFIC
from app.season.frames import WeekFrame
from app.workouts.library import LIBRARY_BY_ID, b
from app.workouts.render import RacePace, render_workout

LONG_SHARE = 0.30
LONG_SHARE_PEAK = {"marathon": 0.40}
LONG_SHARE_TAPER = 0.33
LONG_MAX_SHARE = 0.45
TWO_RUNS_LONG_SHARE = 0.60  # 2 runs a week: the long run is the other half of the week
LONG_MIN_KM = 10
LONG_SHOWN_MIN_KM = 6  # below this (return), no long run: the week only has easy runs
LONG_MAX_KM = {"5k": 14, "10k": 18, "half": 22, "marathon": 32}
# (km, weeks before the race) of the longest run; the next one (D-21) is 90 % of it
LONG_PEAK = {"marathon": (34, 4)}
LONG_AFTER_PEAK_SHARE = 0.9
LONG_STEP = 1.10  # at most +10 % on the longest of the previous ~30 days
LADDER_WEEKS = 4
RECOVERY_LONG_FACTOR = 0.8
LONG_BASE = {"5k": "long-90", "10k": "long-90", "half": "long-90", "marathon": "long-120"}

# Marathon pace in long runs (marathon)
MP_LONG_FIRST_KM = 6
MP_LONG_PEAK_KM = 19  # at D-21 (Arphysio 3h00: 5 then 10, 15, 18 km at MP; Pfitzinger 12 and 14 mi)
MP_LONG_MAX_SHARE = 0.65
MP_LONG_RECOVERY_FACTOR = 0.6
MP_LONG_MIN_KM = 3
# Marathon pace also in the last MP_LONG_BUILD_WEEKS weeks of the build phase (one run in two, same cadence
# as the specific block; start of the ramp: MP_LONG_FIRST_KM).
MP_LONG_BUILD_WEEKS = 4
# Taper, weeks before the race: (max MP km, share of the long run). D-14 only: the D-7 long run
# stays easy (40 min at MP at D-12; Pfitzinger: easy final long run).
MP_TAPER = {2: (10, 0.4)}
# Half: progressive part (marathon pace then half pace) of a progressive long run
PROGRESSIVE_MP_SHARE, PROGRESSIVE_SEMI_SHARE = 0.15, 0.10


# Long run with MP blocks: 1 km easy between the blocks, 2 km cool-down, at least
# MP_EASY_MIN_KM easy before; continuous finish: at least MP_EASY_MIN_KM before, 1 km after.
MP_EASY_MIN_KM = 3

# Half: half pace in the long runs of the last RP_LONG_WINDOW weeks (one in two, from the build phase),
# at most RP_LONG_MAX_SHARE of the run, at least MP_EASY_MIN_KM easy before and 1 km after.
RP_LONG_WINDOW = 10
RP_LONG_MAX_SHARE = 0.4
RP_LONG_MIN_KM = 2

# Varied formats: one eligible run in two remains easy (over the whole plan); the others take
# the formats of their phase in turn. Beginner: no threshold (VT1 instead).
# Half / marathon: progressive (preferred) and VT1 blocks only; the race
# pace remains that of the existing rules (marathon / half pace one run in two in the specific block).
_LONG_AEROBIC = ("progressive_aerobic", "aerobic_blocks", "progressive_aerobic")
VARIETY_ROTATION = {
    BASE: ("progressive_aerobic", "aerobic_blocks"),
    MAINTENANCE: ("progressive_aerobic", "aerobic_blocks"),
    (BASE, "half"): _LONG_AEROBIC,
    (BASE, "marathon"): _LONG_AEROBIC,
    (DEVELOPMENT, "5k"): ("threshold_blocks", "progressive_aerobic", "fast_finish"),
    (DEVELOPMENT, "10k"): ("threshold_blocks", "progressive_aerobic", "fast_finish"),
    (DEVELOPMENT, "half"): _LONG_AEROBIC,
    (DEVELOPMENT, "marathon"): _LONG_AEROBIC,
    (SPECIFIC, "5k"): ("race_blocks", "fast_finish"),
    (SPECIFIC, "10k"): ("race_blocks", "fast_finish"),
    # half / marathon in the specific block: race pace is already placed one run in two; the
    # others alternate an aerobic format (without extra race pace) and an easy run
    # half: the existing rule already places a progressive run (marathon then half pace): blocks first
    (SPECIFIC, "half"): ("aerobic_blocks", "progressive_aerobic"),
    (SPECIFIC, "marathon"): _LONG_AEROBIC,
}
# Format proportions (half / marathon: reference scheme; 5 / 10 km: shorter progressive
# at base endurance, blocks dosed in km). Progressive: (base endurance, aerobic endurance, VT1).
PROGRESSIVE_SHARES = {"half": (0.65, 0.20, 0.15), "marathon": (0.65, 0.20, 0.15)}
PROGRESSIVE_SHARES_DEFAULT = (0.50, 0.30, 0.20)
# VT1 blocks half / marathon: 35 % aerobic endurance, 15 % VT1, 20 % aerobic endurance, 15 % VT1, 15 % aerobic endurance
AEROBIC_SPLIT = {"half": (0.35, 0.15, 0.20, 0.15, 0.15), "marathon": (0.35, 0.15, 0.20, 0.15, 0.15)}
# Marathon pace blocks: 45 % aerobic endurance, MP block, 20 % aerobic endurance, MP block (the 1st carries 4/7 of the MP)
MP_BLOCKS_GAP_SHARE = 0.20
MP_BLOCKS_FIRST = 4 / 7
# rotations with their own easy / format alternation (runs between two race-pace runs)
OWN_ALTERNATION = {(SPECIFIC, "half"), (SPECIFIC, "marathon")}
VARIETY_MIN_KM = 10  # below this, the run stays easy
LEVEL_FACTOR = {"beginner": 0.7, "intermediate": 0.85, "advanced": 1.0}
VARIETY_STEP = 0.15  # intense part: +15 % at each occurrence of the format, at most VARIETY_MAX_STEPS
VARIETY_MAX_STEPS = 4
# format -> (intensity, base km of the intense part, max share of the run)
VARIETY_WORK = {
    "aerobic_blocks": ("aerobic", 4.0, 0.30),
    "threshold_blocks": ("threshold", 3.0, 0.15),
    "fast_finish": (None, 3.0, 0.2),  # VT1 (marathon pace for the half)
    "race_blocks": (None, 2.5, 0.2),  # goal pace
}
RACE_BLOCK = {"5k": ("5k", 0.5), "10k": ("10k", 1.0), "half": ("half", 2.0), "marathon": ("marathon", 3.0)}
DEMANDING = {"threshold_blocks", "race_blocks", "fast_finish"}  # softened next to a demanding quality workout


@dataclass(frozen=True)
class LongRunLimits:
    """Bounds of a short road race long run (5 km, 10 km, half), see header."""

    cap_km: float  # cap of the level and in duration
    floor_km: float  # duration floor (low volume)
    share: float  # target share of volume
    max_share: float  # maximum share (higher at 4 runs or fewer)
    taper_of_peak: float  # taper long run as a fraction of the longest
    low_volume_km: float = 0.0  # below this weekly volume, the floor is `low_floor_km`
    low_floor_km: float = 0.0


@dataclass
class LongRun:
    """Planned long run: distance, km at marathon pace / race pace and shape."""

    km: float
    mp_km: float = 0.0
    variant: str = "easy"  # easy | mp_finish | mp_blocks | progressive | rp_finish | test
    blocks: int = 0  # mp_blocks : nombre de blocs d'AM
    block_km: float = 0.0
    rp_km: float = 0.0  # rp_finish: km at race pace (half)
    work_km: float = 0.0  # varied formats: km of the intense part (blocks, brisk finish)
    low: bool = False  # sortie facile en endurance fondamentale (fatigue)


def _half_up(km: float) -> float:
    return math.floor(km * 2 + 0.5) / 2


def _half_down(km: float) -> float:
    return math.floor(km * 2 + 1e-9) / 2


def _ladder_cap(kms: list[float | None], g: int, offset: int, longest_recent: float | None,
                frozen: list[float | None] | None, past: list[float | None] | None = None,
                easy_proxy: list[float | None] | None = None) -> float:
    """Longest run allowed in week `g`: +10 % on the longest of the 4 previous
    weeks (see header for what counts in the window)."""
    lo = max(0, g - LADDER_WEEKS)
    window = [kms[j] for j in range(max(offset, lo), g) if kms[j]]
    if easy_proxy and not window:
        # return without a recent long run: restart from the easy runs of the previous weeks
        window += [easy_proxy[j] for j in range(max(offset, lo), g) if easy_proxy[j]]
    if past:
        window += [past[j] for j in range(lo, min(offset, len(past))) if past[j] is not None]
    if g - offset < LADDER_WEEKS:
        if longest_recent is not None:
            window.append(longest_recent)
        elif frozen and not past:
            window += [frozen[j] for j in range(lo, offset) if frozen[j]]
    if not window:
        return math.inf
    return tuning.get("long_step") * max(window)


def _desired_km(goal: str, f: WeekFrame, volume: float, progress: float, previous: float | None,
                min_share: float = 0.0, runs: int = 5) -> float:
    """Target distance before the safety rule (LONG_MIN_KM floor, then caps)."""
    max_share = TWO_RUNS_LONG_SHARE if runs == 2 else tuning.get("long_max_share")
    goal = table_goal(goal)  # trail: km tables of its road reference until V2-3.3 (long effort in time)
    if f.taper_step is not None:
        share = tuning.get("long_share_taper")
    else:
        base = tuning.get("long_share")
        share = base + (tuning.get("long_share_peak", goal) - base) * min(max(progress, 0.0), 1.0)
        share = max(share, min(min_share, max_share))
    km = volume * share
    cap = tuning.get("long_max_km", goal if goal in LONG_MAX_KM else "marathon")
    peak = (tuning.get("long_peak_km", goal), LONG_PEAK[goal][1]) if goal in LONG_PEAK else None
    if peak and not f.recovery and f.taper_step is None:
        if f.weeks_to_race == peak[1]:
            km = cap = peak[0]
        elif f.weeks_to_race == peak[1] - 1:
            km = peak[0] * LONG_AFTER_PEAK_SHARE
    if f.recovery and previous:
        km = min(km, previous * tuning.get("recovery_long_factor"))
    return min(max(km, LONG_MIN_KM), cap, volume * max_share)


def _road_desired_km(f: WeekFrame, volume: float, previous: float | None, min_share: float,
                     limits: LongRunLimits, peak: float | None) -> float:
    """Target distance of a short road race long run before the safety rule."""
    if f.taper_step is not None:
        km = volume * tuning.get("long_share_taper")
        if peak:
            km = min(km, peak * limits.taper_of_peak)
    else:
        km = volume * max(limits.share, min(min_share, limits.max_share))
    if f.recovery and previous:
        km = min(km, previous * tuning.get("recovery_long_factor"))
    floor = limits.low_floor_km if limits.low_volume_km and volume < limits.low_volume_km else limits.floor_km
    return min(max(km, floor), limits.cap_km, volume * limits.max_share)


def long_run_km(goal: str, frames: list[WeekFrame], volumes: list[float | None], offset: int = 0,
                longest_recent: float | None = None, frozen: list[float | None] | None = None,
                spec_start: int = 0, past: list[float | None] | None = None, runs_per_week: int = 5,
                min_share: float = 0.0, limits: LongRunLimits | None = None) -> list[float | None]:
    """Distance (to the nearest 0.5 km, brought under the safety rule) of the long run
    of each global week from `offset` (None: before, race week, return without a
    long run). Test race: its race distance (that is what counts for the
    +10 % rule). `frozen`: distances of a frozen trajectory, taken as is unless the
    safety rule or a volume adapted downwards impose less. `past`: credited long runs
    of past weeks (see header). `limits`: bounds of a short road race (otherwise
    marathon rules). Each week reads its governing goal from its frame (`goal`: default)."""
    kms: list[float | None] = [None] * len(frames)
    easy_proxy = [v / max(runs_per_week, 1) if v else None for v in volumes]
    for g in range(offset, len(frames)):
        f = frames[g]
        if f.race_week or not volumes[g]:
            continue
        if f.test:
            kms[g] = f.test["distance_km"]
            continue
        if frozen and g < len(frozen) and frozen[g] is not None:
            # volume possibly adapted downwards: the long run share stays bounded
            share = limits.max_share if limits else tuning.get("long_max_share")
            desired = min(frozen[g], max(volumes[g] * share, LONG_MIN_KM))
        else:
            previous = next((kms[j] for j in range(g - 1, max(offset, g - 2) - 1, -1) if kms[j]), None)
            if limits:
                # longest long run already planned (excluding test race), past weeks included
                done = [kms[j] for j in range(offset, g) if kms[j] and not frames[j].test]
                done += [k for k in (past or []) if k]
                desired = _road_desired_km(f, volumes[g], previous, min_share, limits, max(done, default=None))
            else:
                desired = _desired_km(f.goal or goal, f, volumes[g], g / max(spec_start, 1), previous, min_share, runs_per_week)
        cap = _ladder_cap(kms, g, offset, longest_recent, frozen, past, easy_proxy)
        km = _half_up(desired)
        if km > cap:
            km = _half_down(cap)
        kms[g] = km if km >= LONG_SHOWN_MIN_KM else None
    return kms


def unsafe_tests(frames: list[WeekFrame], kms: list[float | None], offset: int = 0,
                 longest_recent: float | None = None, frozen: list[float | None] | None = None,
                 past: list[float | None] | None = None) -> set[int]:
    """Weeks whose test race would exceed the +10 % rule (race distance compared
    with the longest run of the 4 previous weeks): the test is then removed."""
    return {
        g for g in range(offset, len(frames))
        if frames[g].test and frames[g].test["distance_km"] > _ladder_cap(kms, g, offset, longest_recent, frozen, past)
    }


def long_run_plan(goal: str, frames: list[WeekFrame], kms: list[float | None],
                  race_pace_km: float = 0.0, mp_scale: float = 1.0, level: str = "intermediate") -> list[LongRun | None]:
    """Content of each long run (marathon pace, progressive, race-pace finish,
    varied formats) according to its distance. `race_pace_km`: half-pace km targeted at the end of the long
    run (half). `mp_scale`: MP km scaled to the plan volume (see trajectory.MP_REF_PEAK_KM).
    `level`: runner's level (block size, no threshold for beginners)."""
    plan: list[LongRun | None] = [
        None if km is None else LongRun(km, variant="test" if frames[g].test else "easy")
        for g, km in enumerate(kms)
    ]
    if goal == "marathon" and tuning.get("mp_long_peak_km") > 0:  # 0: no marathon pace in the long runs
        _assign_marathon_pace(frames, plan, mp_scale)
        for run in plan:
            if run:
                _fit_marathon_pace(run)
    elif race_pace_km:
        _assign_race_pace(frames, plan, race_pace_km)
    _assign_variety(goal, frames, plan, level)
    return plan


def _assign_variety(goal: str, frames: list[WeekFrame], plan: list[LongRun | None], level: str) -> None:
    """Varied formats on runs still easy (see header): rotation specific to each phase,
    size of the intense part according to the level and the number of occurrences of the format."""
    counters: dict = {}
    seen: dict[str, int] = {}
    eligible = 0  # eligible runs encountered: one in two stays easy
    lf = LEVEL_FACTOR.get(level, LEVEL_FACTOR["intermediate"])
    for f in frames:
        run = plan[f.index]
        if (run is None or run.variant != "easy" or f.recovery or f.taper_step is not None or f.race_week
                or f.test or run.km < VARIETY_MIN_KM):
            continue
        week_goal = f.goal or goal  # goal governing the week (season), the plan goal otherwise
        if is_trail_goal(week_goal):
            continue  # trail: easy long runs (no race-pace or road formats) until V2-3.3 / V2-3.6
        key = (f.phase, week_goal) if (f.phase, week_goal) in VARIETY_ROTATION else f.phase
        rotation = VARIETY_ROTATION.get(key)
        if not rotation:
            continue
        if key in OWN_ALTERNATION:
            # between two race-pace runs: aerobic format, then easy, alternating
            j = counters.get((key, "alt"), 0)
            counters[(key, "alt")] = j + 1
            if j % 2:
                continue
            i = j // 2
        else:
            eligible += 1
            if eligible % 2:
                continue  # assimilation run, entirely easy
            i = counters.get(key, 0)
            counters[key] = i + 1
        variant = rotation[i % len(rotation)]
        if variant == "threshold_blocks" and level == "beginner":
            variant = "aerobic_blocks"
        n = seen.get(variant, 0)
        seen[variant] = n + 1
        run.variant = variant
        run.work_km = _work_km(goal, run.km, variant, lf, n)


def _work_km(goal: str, km: float, variant: str, lf: float, n: int = 0) -> float:
    """Km of the intense part of a varied format: level factor `lf`, `n`-th occurrence of the format."""
    if variant == "aerobic_blocks" and goal in AEROBIC_SPLIT:
        # fixed proportions of the scheme (30 % VT1 for an advanced runner), according to the level
        split = AEROBIC_SPLIT[goal]
        return _half_down(km * (split[1] + split[3]) * lf)
    if variant in VARIETY_WORK:
        _, base, share = VARIETY_WORK[variant]
        return _half_down(min(base * lf * (1 + VARIETY_STEP * min(n, VARIETY_MAX_STEPS)), km * share))
    return 0.0


# Formats offered as alternatives to a long run (app.plan.alternatives), in order of preference; the
# marathon / half pace formats are not: their km at race pace come from the plan's progression.
ALTERNATIVE_VARIANTS = {
    "half": ("easy", "progressive_aerobic", "aerobic_blocks", "fast_finish"),
    "marathon": ("easy", "progressive_aerobic", "aerobic_blocks", "fast_finish"),
}
ALTERNATIVE_VARIANTS_DEFAULT = ("easy", "progressive_aerobic", "threshold_blocks", "fast_finish", "aerobic_blocks")


def alternative_variants(goal: str, level: str) -> tuple[str, ...]:
    """Long run formats that can replace the planned one (no threshold blocks for a beginner)."""
    out = ALTERNATIVE_VARIANTS.get(table_goal(goal), ALTERNATIVE_VARIANTS_DEFAULT)
    return tuple(v for v in out if not (v == "threshold_blocks" and level == "beginner"))


def variant_run(goal: str, km: float, variant: str, level: str) -> LongRun:
    """Long run of `km` in a given format (first occurrence of the format at this level)."""
    lf = LEVEL_FACTOR.get(level, LEVEL_FACTOR["intermediate"])
    return LongRun(km, variant=variant, work_km=_work_km(goal, km, variant, lf))


def render_variant(goal: str, run: LongRun, vdot: float, q_vdot: float,
                   race_pace: RacePace | None = None) -> dict | None:
    """Rendered long run of an alternative format; None if the format does not fit the distance."""
    if run.variant == "easy":
        return _easy_long(goal, run.km, vdot)
    if run.variant in VARIETY_TEXT:
        return _render_variety(goal, run, vdot, q_vdot, race_pace)
    return None


def steady(run: LongRun) -> LongRun:
    """Same distance without its fast part."""
    return replace(run, variant="easy", mp_km=0.0, blocks=0, block_km=0.0, rp_km=0.0, work_km=0.0)


def scale_work(run: LongRun, factor: float) -> LongRun:
    """Long run with intense content multiplied by `factor` (perceived effort): varied formats and race
    pace within their maximum share; easy run if the blocks become too short."""
    if run.variant in VARIETY_WORK:
        share = VARIETY_WORK[run.variant][2]
        work = _half_down(min(run.work_km * factor, run.km * share))
        return replace(run, work_km=work) if work >= 1.0 else replace(run, variant="easy", work_km=0.0)
    if run.variant in ("mp_finish", "mp_blocks"):
        new = replace(run, mp_km=round(run.mp_km * min(factor, 1.0)), variant="mp_finish" if factor < 1 else run.variant)
        _fit_marathon_pace(new)
        return new
    if run.variant == "rp_finish":
        rp = _half_down(run.rp_km * min(factor, 1.0))
        return replace(run, rp_km=rp) if rp >= RP_LONG_MIN_KM else replace(run, variant="easy", rp_km=0.0)
    if run.variant == "progressive" and factor < 1:
        return replace(run, variant="progressive_aerobic")
    return run


def soften(run: LongRun) -> LongRun:
    """Softer format when the week already carries a demanding quality workout: threshold or
    goal-pace blocks -> progressive, brisk finish -> easy."""
    if run.variant in ("threshold_blocks", "race_blocks"):
        return replace(run, variant="progressive_aerobic", work_km=0.0)
    if run.variant == "fast_finish":
        return replace(run, variant="easy", work_km=0.0)
    return run


def _assign_race_pace(frames: list[WeekFrame], plan: list[LongRun | None], race_pace_km: float) -> None:
    """Half: one long run in two of the last RP_LONG_WINDOW load weeks (counting
    from W-2), half-pace finish (W-2, W-6) and progressive run (W-4, W-8)."""
    for f in frames:
        run = plan[f.index]
        if (run is None or run.variant != "easy" or f.recovery or f.taper_step is not None
                or f.phase not in (DEVELOPMENT, SPECIFIC) or not 2 <= f.weeks_to_race <= RP_LONG_WINDOW
                or f.weeks_to_race % 2):
            continue
        rp = _half_down(min(race_pace_km, run.km * RP_LONG_MAX_SHARE, run.km - MP_EASY_MIN_KM - 1))
        if (f.weeks_to_race // 2) % 2 == 1 and rp >= RP_LONG_MIN_KM:
            run.variant, run.rp_km = "rp_finish", rp
        else:
            run.variant = "progressive"


def _assign_marathon_pace(frames: list[WeekFrame], plan: list[LongRun | None], scale: float = 1.0) -> None:
    """Marathon pace in long runs: one in two in the specific block counting
    from D-21, from MP_LONG_FIRST_KM to MP_LONG_PEAK_KM; then the taper (MP_TAPER). MP km
    multiplied by `scale` (low-volume plan)."""
    specific_weeks = [f.weeks_to_race for f in frames if f.phase == SPECIFIC]
    build_from = max(specific_weeks, default=0)  # weeks to the race at the start of the specific block
    mp_weeks = [
        f for f in frames
        if (f.phase == SPECIFIC or (f.phase == DEVELOPMENT and f.weeks_to_race <= build_from + MP_LONG_BUILD_WEEKS))
        and f.weeks_to_race >= 3 and (f.weeks_to_race - 3) % 2 == 0 and not f.test
    ]
    if mp_weeks:
        k_first = max(f.weeks_to_race for f in mp_weeks)
        for f in mp_weeks:
            run = plan[f.index]
            if run is None:
                continue
            k = f.weeks_to_race
            peak = tuning.get("mp_long_peak_km")
            first = min(MP_LONG_FIRST_KM, peak)  # a low peak never gives a decreasing progression
            mp = first + (peak - first) * (k_first - k) / max(k_first - 3, 1)
            mp *= scale
            if f.recovery:
                mp *= MP_LONG_RECOVERY_FACTOR
            mp = round(min(mp, run.km * MP_LONG_MAX_SHARE))
            if mp < MP_LONG_MIN_KM:
                continue
            j = (k - 3) // 2  # 0 = D-21 (continuous finish), then blocks and finish alternating
            run.variant = "mp_blocks" if j % 2 == 0 and j > 0 else "mp_finish"
            run.mp_km = mp
    for f in frames:
        run = plan[f.index]
        if run and f.weeks_to_race in MP_TAPER and not f.test:
            cap, share = MP_TAPER[f.weeks_to_race]
            mp = round(min(cap * scale, run.km * share))
            if mp >= MP_LONG_MIN_KM:
                run.variant, run.mp_km = "mp_finish", mp


def _fit_marathon_pace(run: LongRun) -> None:
    """MP content brought within the announced distance: shorter or fewer blocks, then
    continuous finish, then easy run if the distance does not allow it."""
    if run.variant == "mp_blocks":
        # two blocks (4/7 then 3/7 of the MP) separated by 20 % of the run at base endurance, at least 3 km easy before
        mp = _half_down(run.mp_km)
        gap = _half_up(run.km * MP_BLOCKS_GAP_SHARE)
        first = _half_up(mp * MP_BLOCKS_FIRST)
        if mp - first >= MP_LONG_MIN_KM / 2 and run.km - mp - gap >= MP_EASY_MIN_KM:
            run.blocks, run.block_km, run.mp_km = 2, first, mp
            return
        run.variant = "mp_finish"
    if run.variant == "mp_finish":
        mp = _half_down(min(run.mp_km, run.km - MP_EASY_MIN_KM - 1))
        if mp < MP_LONG_MIN_KM:
            run.variant, run.mp_km = "easy", 0.0
        else:
            run.mp_km = mp


def shorten(run: LongRun, factor: float) -> LongRun:
    """Long run shortened by `factor` (< 1; limited week, negative slider): distance and content pro rata, but
    a race-pace block is kept as long as the shorter run can contain it (MP_LONG_MIN_KM / RP_LONG_MIN_KM,
    easy km before and 1 km after); otherwise the variant falls back as in the initial fitting."""
    def half(km: float) -> float:
        return round(km * factor * 2) / 2
    new = replace(run, km=half(run.km), mp_km=half(run.mp_km), rp_km=half(run.rp_km),
                  block_km=half(run.block_km), work_km=half(run.work_km))
    if run.mp_km > 0 and run.variant in ("mp_finish", "mp_blocks"):
        new.mp_km = max(new.mp_km, min(run.mp_km, MP_LONG_MIN_KM))
        _fit_marathon_pace(new)
    elif run.rp_km > 0 and run.variant == "rp_finish":
        rp = _half_down(min(max(new.rp_km, min(run.rp_km, RP_LONG_MIN_KM)), new.km - MP_EASY_MIN_KM - 1))
        new = replace(new, rp_km=rp) if rp >= RP_LONG_MIN_KM else replace(new, variant="easy", rp_km=0.0)
    return new


def _km(km: float) -> str:
    return f"{km:g}"


def _from_template(template_id: str, name: str, blocks: list[dict]) -> dict:
    return {**LIBRARY_BY_ID[template_id], "name": name, "blocks": blocks}


def _easy_long(goal: str, km: float, vdot: float, low: bool = False) -> dict:
    """Easy long run at the planned distance (block of the goal's template workout); `low`: at
    base endurance (fatigue), otherwise at aerobic endurance."""
    src = LIBRARY_BY_ID[LONG_BASE[table_goal(goal)]]
    block = {k: v for k, v in src["blocks"][0].items() if k != "duration_s"}
    block = {**block, "distance_m": km * 1000, **({"intensity": "easy_low", "label": "Base endur."} if low else {})}
    w = {**src, "name": f"Long run {_km(km)} km" + (" at base endurance" if low else ""), "blocks": [block]}
    if low:
        w["description"] = ("Entirely at base endurance: assimilation, without extra intensity "
                            "as long as the latest RPE signal fatigue.")
    return render_workout(w, vdot)


VARIETY_TEXT = {
    "progressive_aerobic": ("Progressive long run {km} km",
                            "Progressive: base endurance, then aerobic endurance, and a finish at VT1. "
                            "Gets you used to speeding up on fatigue without leaving the aerobic zone."),
    "aerobic_blocks": ("Long run {km} km: {reps} × {rep} km VT1",
                       "VT1 blocks (70-75 % MAS) in the middle of an easy run: aerobic resistance, "
                       "most of the run stays at base endurance."),
    "threshold_blocks": ("Long run {km} km: {reps} × {rep} km at threshold",
                         "A few threshold blocks within an easy run, occasionally: holding a brisk "
                         "pace on already loaded legs. Jogging recovery between the blocks."),
    "race_blocks": ("Long run {km} km: {reps} × {rep} km at {race} pace",
                    "Goal-pace blocks in the second half: race pace on fatigue, "
                    "without turning it into a quality workout."),
    "fast_finish": ("Long run {km} km, brisk finish {work} km",
                    "Brisk finish: resistance to fatigue, speeding up when the legs are heavy."),
}
FORMAT_NAMES = {"easy": "steady", "progressive_aerobic": "progressive", "aerobic_blocks": "VT1 blocks",
                "threshold_blocks": "threshold blocks", "race_blocks": "goal-pace blocks", "fast_finish": "brisk finish",
                "mp_finish": "marathon pace finish", "mp_blocks": "marathon pace blocks",
                "rp_finish": "half marathon pace finish", "progressive": "progressive to race pace", "test": "test"}
RACE_NAMES = {"5k": "5 km", "10k": "10 km", "half": "half marathon", "marathon": "marathon"}


def _blocks(work: float, rep: float) -> tuple[int, float]:
    """(number of blocks, km per block) of an intense part of `work` km in blocks of ~`rep` km."""
    n = max(2, round(work / rep))
    return n, max(0.5, _half_up(work / n) if work / n >= 1 else round(work / n * 10) / 10)


def _render_variety(goal: str, run: LongRun, vdot: float, q_vdot: float, race_pace: RacePace | None) -> dict | None:
    """Workout of a varied format within the planned distance; None if it does not fit (easy run)."""
    km, work = run.km, run.work_km
    name, desc = VARIETY_TEXT[run.variant]
    if run.variant == "progressive_aerobic":
        s_low, s_high, _ = PROGRESSIVE_SHARES.get(goal, PROGRESSIVE_SHARES_DEFAULT)
        low, high = _half_up(km * s_low), _half_up(km * s_high)
        blocks = [b("easy_low", m=low * 1000, label="Base endur."), b("easy", m=high * 1000, label="Aerobic endur."),
                  b("aerobic", m=(km - low - high) * 1000, label="VT1")]
        fmt = {"km": _km(km)}
    elif run.variant == "fast_finish":
        intensity = "marathon" if goal == "half" else "aerobic"
        easy = km - work - 1
        if easy < MP_EASY_MIN_KM:
            return None
        blocks = [b("easy", m=easy * 1000, label="Easy"),
                  b(intensity, m=work * 1000, label="Brisk finish"), b("easy", m=1000, label="Cool-down")]
        fmt = {"km": _km(km), "work": _km(work)}
    elif run.variant == "aerobic_blocks" and goal in AEROBIC_SPLIT:
        e1, _a1, e2, _a2, e3 = AEROBIC_SPLIT[goal]
        block = _half_up(work / 2)
        easy = km - 2 * block
        if easy < MP_EASY_MIN_KM + 2:
            return None
        ef = e1 + e2 + e3
        k1, k2 = _half_up(easy * e1 / ef), _half_up(easy * e2 / ef)
        blocks = [b("easy", m=k1 * 1000, label="Aerobic endur."), b("aerobic", m=block * 1000, label="VT1"),
                  b("easy", m=k2 * 1000, label="Aerobic endur."), b("aerobic", m=block * 1000, label="VT1"),
                  b("easy", m=(easy - k1 - k2) * 1000, label="Base endur., cool-down")]
        fmt = {"km": _km(km), "reps": 2, "rep": _km(block), "race": RACE_NAMES.get(goal, "")}
    else:
        if run.variant == "race_blocks":
            intensity, rep = RACE_BLOCK.get(goal, RACE_BLOCK["10k"])
        else:
            intensity, rep = VARIETY_WORK[run.variant][0], 2.0 if run.variant == "threshold_blocks" else 2.5
        n, rep_km = _blocks(work, rep)
        rec_km = 0.5 if run.variant != "aerobic_blocks" else 1.0
        easy = km - n * rep_km - (n - 1) * rec_km - 1
        if easy < MP_EASY_MIN_KM + 1:
            return None
        # blocks in the middle (VT1, threshold) or in the second half (goal pace)
        before = _half_down(easy * (0.6 if run.variant == "race_blocks" else 0.5))
        blocks = [b("easy", m=before * 1000, label="Easy"),
                  b(intensity, reps=n, m=rep_km * 1000, rec_m=rec_km * 1000,
                    label={"aerobic": "VT1", "threshold": "Threshold"}.get(intensity, f"{RACE_NAMES.get(goal, '').capitalize()} pace")),
                  b("easy", m=(easy - before + 1) * 1000, label="Easy, cool-down")]
        fmt = {"km": _km(km), "reps": n, "rep": _km(rep_km), "race": RACE_NAMES.get(goal, "")}
    w = {**LIBRARY_BY_ID[LONG_BASE[table_goal(goal)]], "id": f"long-{run.variant.replace('_', '-')}",
         "name": name.format(**fmt), "description": desc, "blocks": blocks}
    return render_workout(w, q_vdot, race_pace)


def render_long_run(goal: str, run: LongRun, vdot: float, q_vdot: float,
                    race_pace: RacePace | None = None) -> dict:
    """Rendered workout of a long run (excluding test race)."""
    if run.variant in VARIETY_TEXT:
        w = _render_variety(goal, run, vdot, q_vdot, race_pace)
        return w if w else _easy_long(goal, run.km, vdot)
    if run.variant == "easy":
        return _easy_long(goal, run.km, vdot, run.low)
    km, mp = run.km, run.mp_km
    if run.variant == "mp_blocks":
        first, second = run.block_km, mp - run.block_km
        gap = _half_up(km * MP_BLOCKS_GAP_SHARE)
        w = _from_template("long-mp-blocks", f"Long run {_km(km)} km: {_km(first)} + {_km(second)} km at marathon pace", [
            b("easy", m=(km - mp - gap) * 1000, label="Aerobic endur."),
            b("marathon", m=first * 1000, label="Marathon pace", note="refuel as in the race"),
            b("easy", m=gap * 1000, label="Aerobic endur."),
            b("marathon", m=second * 1000, label="Marathon pace", note="finish at pace, on fatigue"),
        ])
        return render_workout(w, q_vdot, race_pace)
    if run.variant == "mp_finish":
        easy = km - mp - 1
        w = _from_template("long-mp", f"Long run {_km(km)} km including {_km(mp)} km at marathon pace", [
            b("easy", m=easy * 1000, label="Easy"),
            b("marathon", m=mp * 1000, label="Marathon pace", note="refuel as in the race"),
            b("easy", m=1000, label="Cool-down"),
        ])
        return render_workout(w, q_vdot, race_pace)
    if run.variant == "rp_finish":
        rp = run.rp_km
        w = _from_template("long-half-finish", f"Long run {_km(km)} km including {_km(rp)} km at half marathon pace", [
            b("easy", m=(km - rp - 1) * 1000, label="Easy"),
            b("half", m=rp * 1000, label="Half marathon pace", note="end of the run at target pace"),
            b("easy", m=1000, label="Cool-down"),
        ])
        return render_workout(w, q_vdot, race_pace)
    if run.variant == "progressive":
        mp_part = max(round(km * PROGRESSIVE_MP_SHARE), 1)
        half_share = max(round(km * PROGRESSIVE_SEMI_SHARE), 1)
        easy = max(km - mp_part - half_share - 1, 1)
        w = _from_template("long-progressive", f"Progressive long run {_km(km)} km", [
            b("easy", m=easy * 1000, label="Easy"),
            b("marathon", m=mp_part * 1000, label="Marathon pace"),
            b("half", m=half_share * 1000, label="Half marathon pace"),
            b("easy", m=1000, label="Cool-down"),
        ])
        return render_workout(w, q_vdot, race_pace)
    return _easy_long(goal, km, vdot)


tuning.provide({
    "long_share": LONG_SHARE,
    "long_share_peak": tuning.by_goal(LONG_SHARE_PEAK, LONG_SHARE),
    "long_share_taper": LONG_SHARE_TAPER,
    "long_max_share": LONG_MAX_SHARE,
    "long_max_km": tuning.by_goal(LONG_MAX_KM),
    "long_peak_km": lambda goal=None: LONG_PEAK[goal][0],
    "long_step": LONG_STEP,
    "recovery_long_factor": RECOVERY_LONG_FACTOR,
    "mp_long_peak_km": MP_LONG_PEAK_KM,
})
