"""Weekly volume of a preparation: target peak, week-by-week trajectory and
adaptation (downwards only) of a frozen trajectory.

Peak (see the research notes: marathon sub-3 bibliography): it depends on the ambition. For the marathon,
interpolated on the target time (guides from published plans: ~55 km for 4 h, ~80 km for 3 h,
80-95 km for < 3 h: Pfitzinger 18/55-18/70, French plans 75-90 km, field reports 2:50-2:59 ~94 km);
for a 5 km / 10 km / half, level guide and cap according to the number of runs from their
table (app.plan.road_goals, passed as `ambition_km`). Without a target time: PEAK_KM. The peak is
then capped by the progression
margin from the current volume (according to the prep duration); a volume block already held
(`prior_km`) can only raise this cap, up to +15 % above it.

Ramp: +12 %/week as long as below the recoverable capacity (`capacity_km`: volume of the
last big block discounted according to the break, see app.fitness.history; return to familiar ground,
faster than the 10 % rule), then at most +5 %/week beyond; without history, at most
+10 %/week. The increase is spread to reach the peak PEAK_LEAD_WEEKS weeks before
the taper (late peak, in the middle of the specific block) then held until the taper. Recovery week
at 80 % of load volume, taper as a fraction of the peak (periodization.TAPER_FACTORS).
"""

import itertools

from app.fitness.vdot import race_time_s
from app.plan import tuning
from app.plan.periodization import TAPER_FACTORS
from app.season.frames import WeekFrame

MARATHON_KM = 42.195
MIN_START_KM = 15.0
WEEKLY_INCREASE = 0.10  # without history
RETURN_INCREASE = 0.12  # below the recoverable capacity
ABOVE_PRIOR_INCREASE = 0.05  # beyond the recoverable capacity
RECOVERY_FACTOR = 0.8
PRIOR_PEAK_MARGIN = 1.15
PEAK_LEAD_WEEKS = 4  # peak reached 4 weeks before the taper, held afterwards

# Without a target time: peak per goal (and cap of the progression margin below)
PEAK_KM = {"5k": 40, "10k": 50, "half": 60, "marathon": 75}
# Marathon peak according to the target time (h, km), linearly interpolated
MARATHON_PEAK_BY_TIME_H = ((4.5, 45), (4.0, 55), (3.5, 65), (3.0, 80), (2 + 50 / 60, 90), (2 + 40 / 60, 100))
# Shorter distances: fraction of the marathon peak at the equivalent level
GOAL_PEAK_RATIO = {"5k": 0.55, "10k": 0.65, "half": 0.75, "marathon": 1.0}
# Without history: margin at the peak relative to the current volume, larger on a long prep
PEAK_MAX_GROWTH = 1.6
LONG_PREP_WEEKS = 16
PEAK_GROWTH_PER_WEEK = 0.05
PEAK_MAX_GROWTH_LONG = 2.0

# Adaptation of a frozen plan: done < 75 % of planned over the last 2 full weeks
ADAPT_THRESHOLD = 0.75
ADAPT_WEEKS = 2


def peak_growth(total_weeks: int) -> float:
    """Maximum increase of peak volume relative to the current volume, according to the prep duration."""
    extra = max(total_weeks - LONG_PREP_WEEKS, 0) * PEAK_GROWTH_PER_WEEK
    base = tuning.get("peak_max_growth")
    return min(base + extra, max(PEAK_MAX_GROWTH_LONG, base))


def _interp(x: float, points: tuple[tuple[float, float], ...]) -> float:
    """Linear interpolation between points (x, y), bounded at the ends."""
    pts = sorted(points)
    if x <= pts[0][0]:
        return pts[0][1]
    for (x1, y1), (x2, y2) in itertools.pairwise(pts):
        if x <= x2:
            return y1 + (y2 - y1) * (x - x1) / (x2 - x1)
    return pts[-1][1]


def ambition_peak_km(goal: str, target_vdot: float | None) -> float:
    """Target peak volume from the goal and the level of the target time."""
    if not target_vdot or goal not in GOAL_PEAK_RATIO:
        return tuning.get("peak_km", goal if goal in PEAK_KM else "marathon")
    marathon_h = race_time_s(target_vdot, MARATHON_KM) / 3600
    return _interp(marathon_h, MARATHON_PEAK_BY_TIME_H) * GOAL_PEAK_RATIO[goal]


def peak_volume(goal: str, start_km: float, total_weeks: int, prior_km: float | None = None,
                target_vdot: float | None = None, ambition_km: float | None = None) -> float:
    """Weekly peak volume: ambition capped by the progression margin (raised by a block
    already held), never below the current volume. `ambition_km`: target peak already computed (short
    road race); otherwise ambition_peak_km."""
    ambition = ambition_km if ambition_km is not None else ambition_peak_km(goal, target_vdot)
    cap = max(start_km * peak_growth(total_weeks), (prior_km or 0) * tuning.get("prior_peak_margin"))
    return round(max(min(ambition, cap), start_km), 1)


def week_volumes(frames: list[WeekFrame], start_km: float, peak_km: float, capacity_km: float | None = None,
                 offset: int = 0) -> list[float | None]:
    """Target volume of each global week from `offset` (None before). `start_km`:
    recent volume, the 1st week already rises one notch. `capacity_km`: threshold of the fast ramp."""
    n = len(frames)
    vols: list[float | None] = [None] * n
    build = [f.index for f in frames if f.taper_step is None]
    peak_idx = max((build[-1] - int(tuning.get("peak_lead_weeks"))) if build else 0, offset)
    level, reached = start_km, start_km
    for g in range(offset, n):
        f = frames[g]
        if f.taper_step is not None:
            factors = TAPER_FACTORS[sum(1 for x in frames if x.taper_step is not None)]
            vols[g] = reached * (f.taper_factor if f.taper_factor is not None else factors[f.taper_step])
            continue
        if f.recovery:
            vols[g] = level * tuning.get("recovery_week_factor")
            continue
        if level < peak_km:
            if capacity_km and level < capacity_km:
                # fast return up to the recoverable capacity
                level = min(level * (1 + tuning.get("return_increase")), capacity_km, peak_km)
            else:
                # beyond: increase spread up to the late peak, at most `cap` per week
                cap = tuning.get("above_prior_increase") if capacity_km else tuning.get("weekly_increase")
                remaining = sum(1 for x in frames[g:peak_idx + 1] if not x.recovery and x.taper_step is None)
                needed = (peak_km / level) ** (1 / max(remaining, 1)) - 1
                level = min(level * (1 + min(cap, needed)), peak_km)
        vols[g] = level
        reached = max(reached, level)
    return [round(v, 1) if v is not None else None for v in vols]


def reproject_volumes(old: list[float | None], frames: list[WeekFrame], offset: int, peak_km: float,
                      capacity_km: float | None, start_km: float, lowered: dict | None = None) -> list[float | None]:
    """Frozen trajectory realigned on a new duration (race date changed): past weeks
    kept, rest recomputed towards the same peak starting from the load level reached
    (the highest of the last 3 planned weeks before `offset`). `lowered`: last downward adaptation
    (adapt_volumes): the weeks planned before it were not run, the volume done then counts instead."""
    past = [old[g] if g < len(old) else None for g in range(offset)]
    first = max(offset - 3, 0)
    recent = [v for v in past[first:] if v is not None]
    if lowered and lowered["from_week"] - 1 >= first:
        recent = [v for v in past[lowered["from_week"] - 1:] if v is not None]
        recent.append(max(lowered["done_km_per_week"], MIN_START_KM))
    level = max(recent) if recent else start_km
    new = week_volumes(frames, level, max(peak_km, level), capacity_km, offset)
    return past + new[offset:]


def cap_volumes(volumes: list[float | None], caps: list[float | None]) -> list[float | None]:
    """Volumes capped week by week (volume achievable with the planned runs)."""
    return [v if v is None or c is None else round(min(v, c), 1) for v, c in zip(volumes, caps, strict=True)]


def limit_volumes(volumes: list[float | None], frames: list[WeekFrame], offset: int,
                  max_km: float) -> list[float | None]:
    """Frozen trajectory limited by the user's cap on the biggest week, from `offset` on:
    load weeks clipped at `max_km`, recovery weeks at RECOVERY_FACTOR of it, taper weeks scaled by
    the same ratio as the peak (cap / highest planned week). Weeks below the cap are untouched."""
    peak = max((v for v in volumes if v is not None), default=0.0)
    ratio = min(1.0, max_km / peak) if peak else 1.0
    out = list(volumes)
    for g in range(offset, len(frames)):
        v = volumes[g]
        if v is None:
            continue
        if frames[g].taper_step is not None:
            out[g] = round(v * ratio, 1)
        else:
            out[g] = round(min(v, max_km * (tuning.get("recovery_week_factor") if frames[g].recovery else 1.0)), 1)
    return out


def adapt_volumes(volumes: list[float | None], frames: list[WeekFrame], offset: int,
                  recent: list[tuple[float, float]]) -> tuple[list[float | None], dict | None]:
    """Frozen trajectory adapted downwards if the actuals of the last ADAPT_WEEKS full
    weeks (`recent`: planned / done pairs in km) are below ADAPT_THRESHOLD of planned: it
    restarts from the volume actually run, rises at +10 %/week without ever exceeding the
    frozen trajectory; recovery weeks and taper follow the same proportion. Never an
    automatic increase. Return (volumes, adaptation info or None)."""
    recent = recent[-ADAPT_WEEKS:]
    planned = sum(p for p, _ in recent)
    done = sum(d for _, d in recent)
    if len(recent) < ADAPT_WEEKS or planned <= 0 or done >= ADAPT_THRESHOLD * planned:
        return volumes, None
    level = max(done / len(recent), MIN_START_KM)
    frozen_level = None
    new = list(volumes)
    for g in range(offset, len(frames)):
        f, v = frames[g], volumes[g]
        if v is None:
            continue
        if f.taper_step is not None:
            ratio = min(1.0, level / frozen_level) if frozen_level else 1.0
            new[g] = round(v * ratio, 1)
        elif f.recovery:
            new[g] = round(min(v, level * tuning.get("recovery_week_factor")), 1)
        else:
            level = min(level * (1 + tuning.get("weekly_increase")), v)
            frozen_level = v
            new[g] = round(level, 1)
    info = {"from_week": offset + 1, "done_ratio": round(done / planned, 2),
            "done_km_per_week": round(done / len(recent), 1)}
    return new, info


tuning.provide({
    "peak_km": tuning.by_goal(PEAK_KM),
    "peak_max_growth": PEAK_MAX_GROWTH,
    "prior_peak_margin": PRIOR_PEAK_MARGIN,
    "peak_lead_weeks": PEAK_LEAD_WEEKS,
    "weekly_increase": WEEKLY_INCREASE,
    "return_increase": RETURN_INCREASE,
    "above_prior_increase": ABOVE_PRIOR_INCREASE,
    "recovery_week_factor": RECOVERY_FACTOR,
})
