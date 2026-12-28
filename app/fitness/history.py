"""Full training history, split into periods (build-up, peak, trail, break...).

Used by the plan generator to rely on something other than the last 4 weeks: a runner
who already held 75 km/wk 6 months ago gets back to that volume faster than a beginner
builds it, but this capacity fades with the length and depth of the break.

Entry point: training_history(db, today). The computations are pure functions on
lightweight activities (`_Act`); only `_load_activities` queries the database.
"""

import math
from dataclasses import dataclass, replace
from datetime import date, datetime, timedelta
from statistics import mean

from sqlalchemy.orm import Session

from app.db.models import Activity
from app.fitness.activity_types import HIKE_TYPES, RIDE_TYPES, RUN_TYPES

# --- Recent volume / prior capacity ---------------------------------------------------------

# "Recent" volume for the whole app (plan, prediction, endurance discounts): last 4 full weeks.
RECENT_WEEKS = 4
# Reference block: best 8-week rolling average (a prep block, not an
# isolated one-week peak), searched over the last ~18 months: beyond that, the athlete has changed
# (age, personal life, injuries) and the old volume is no longer proof of current tolerance.
BLOCK_WEEKS = 8
BLOCK_LOOKBACK_WEEKS = 78
# Capacity recoverable since the end of the block (see _capacity_retention): share C of the block
# volume that the athlete can recover quickly, tracked week by week (C = 1 at the end of the
# block). Each week, f = load of the week / average block volume (capped at 1):
# - detraining: if f < C, C moves towards max(f, FLOOR) with a time constant
#   CAPACITY_TAU_WEEKS; a week at half volume loses less than a break;
# - retraining: C regains RETRAIN_RATE x f of the gap to 1: resuming training
#   restores the lost capacity ("memory" of the formerly trained, regaining a level already reached
#   is faster than building it).
# Calibrated on Daniels' return-to-training table (Running Formula): after 6-28 days off, resume
# at 50 % then 75 % of the load; after more than 8 weeks, 33 % then 50 %, 75 %, 100 % in
# 3-week steps. Here: 4 wk off -> C ~0.68; 8 wk -> ~0.52; 12 wk -> ~0.44;
# floor 0.35 (Daniels' third); 8 wk off then the 33/50/75 % return -> ~0.78.
# Cardio detraining: Mujika & Padilla (2000), most of the gains lost in 2-3 months.
# The load counts trail elevation gain in effort-km (1 km + 100 m elevation gain = 2 effort-km, ITRA
# convention): 40 km of trail with 2,000 m elevation gain is not a recovery week.
CAPACITY_FLOOR = 0.35
CAPACITY_TAU_WEEKS = 6.0
RETRAIN_RATE = 0.20
KM_EFFORT_PER_100M = 1.0

# Recent long runs; longest road run over 12 months and over the whole history
# (experience of the distance: a 30 km run 2 years ago counts for the marathon estimate)
LONGEST_RECENT_DAYS = 30
LONGEST_ROAD_DAYS = 365

# --- Splitting into periods ------------------------------------------------------------------

# Break: less than OFF_KM per week for at least OFF_MIN_WEEKS consecutive weeks.
OFF_KM = 10.0
OFF_MIN_WEEKS = 2
# Trail: trail makes up at least this share of the km run (3-week smoothed window).
TRAIL_SHARE_MIN = 0.5
# Smoothing: 3-week centred average (smooths out an isolated recovery or heavy week).
SMOOTH_WEEKS = 3
# Reference level of each week: best 8-week average within the 52
# preceding weeks (capacity at the time), at least REF_MIN_KM so that a beginner
# at 15 km/wk is not permanently "at peak".
REF_LOOKBACK_WEEKS = 52
REF_MIN_KM = 30.0
# Thresholds relative to the reference level:
PEAK_RATIO = 0.85  # smoothed volume >= 85 % of the reference: peak
LOW_RATIO = 0.5  # smoothed volume < 50 % of the reference: recovery (reduced volume)
TREND_WEEKS = 3  # slope = smoothed volume - smoothed volume 3 weeks earlier
TREND_RATIO = 0.15  # slope >= +15 % of the reference: build-up
# A shorter period is merged into its neighbour (except a break, kept from 2 weeks).
MIN_PERIOD_WEEKS = 3

@dataclass(frozen=True)
class _Act:
    """Activity reduced to what the history needs."""

    day: date
    sport: str  # "run" | "ride" | "hike"
    km: float
    moving_s: int
    trail: bool
    climb_m: float = 0.0


# --- Database access -------------------------------------------------------------------------


def _load_activities(db: Session, today: date) -> list[_Act]:
    """Run, ride and hike up to `today` included, sorted by date."""
    end = datetime.combine(today + timedelta(days=1), datetime.min.time())
    rows = (
        db.query(Activity.start_date_local, Activity.type, Activity.sport_type, Activity.distance_m,
                 Activity.moving_time_s, Activity.total_elevation_gain)
        .filter(Activity.type.in_(RUN_TYPES | RIDE_TYPES | HIKE_TYPES))
        .filter(Activity.start_date_local.isnot(None), Activity.start_date_local < end)
        .order_by(Activity.start_date_local)
        .all()
    )
    acts = []
    for start, typ, sport_type, dist, moving, climb in rows:
        sport = "run" if typ in RUN_TYPES else "ride" if typ in RIDE_TYPES else "hike"
        trail = sport == "run" and (sport_type == "TrailRun" or typ == "TrailRun")
        acts.append(_Act(start.date(), sport, (dist or 0) / 1000, moving or 0, trail, climb or 0.0))
    return acts


def longest_run_before(db: Session, day: date) -> dict:
    """Longest run of the LONGEST_RECENT_DAYS days before `day` (excluded), in km and in km-effort ({"km", "effort_km"}):
    the long-run starting point of a plan that starts on `day`, without the runs done within the plan."""
    runs = [a for a in _load_activities(db, day - timedelta(days=1)) if a.sport == "run"]
    since = day - timedelta(days=LONGEST_RECENT_DAYS)
    return {"km": _longest(runs, since), "effort_km": _longest(_in_effort(runs), since)}


def training_history(db: Session, today: date) -> dict:
    """Full history: weeks, periods, recent volume, prior capacity, long runs."""
    return history_from_activities(_load_activities(db, today), today)


# --- Calculs purs -------------------------------------------------------------------------


def _monday(d: date) -> date:
    return d - timedelta(days=d.weekday())


def _in_effort(acts: list[_Act]) -> list[_Act]:
    """The runs counted in km-effort: km + D+ / 100 on every run (ITRA convention), the unit of a trail plan."""
    return [replace(a, km=a.km + a.climb_m / 100 * KM_EFFORT_PER_100M, climb_m=0.0) if a.sport == "run" else a for a in acts]


def _starting_figures(acts: list[_Act], complete: list[dict], today: date) -> dict:
    """What a plan starts from: recent volume, recoverable capacity of the best block, longest run of the last days."""
    recent_km = _recent_km(complete)
    block = best_block(complete)
    capacity = None
    if block:
        after = [w["effort_km"] for w in complete if w["week_start"] > block["end"]]
        retention = _capacity_retention(after, block["mean_km"])
        capacity = round(max(recent_km, block["mean_km"] * retention), 1)
        block = {**block, "retention": round(retention, 2), "weeks_since": len(after)}
    return {
        "recent_km": recent_km,
        "prior_capacity_km": capacity,
        "prior_block": block,
        "longest_run_30d_km": _longest([a for a in acts if a.sport == "run"], today - timedelta(days=LONGEST_RECENT_DAYS)),
    }


def history_from_activities(acts: list[_Act], today: date) -> dict:
    """Same result as training_history, from already loaded activities (testable). `effort`: the starting figures in
    km-effort, read by the trail plans; road plans keep their km."""
    weekly = weekly_table(acts, today)
    complete = [w for w in weekly if w["complete"]]
    in_effort = _in_effort(acts)
    runs = [a for a in acts if a.sport == "run"]
    return {
        **_starting_figures(acts, complete, today),
        "effort": _starting_figures(in_effort, [w for w in weekly_table(in_effort, today) if w["complete"]], today),
        "longest_road_run_12m_km": _longest([a for a in runs if not a.trail],
                                            today - timedelta(days=LONGEST_ROAD_DAYS)),
        "longest_road_run_km": _longest([a for a in runs if not a.trail], date.min),
        "periods": segment_periods(complete),
        "weekly": weekly,
    }


def weekly_table(acts: list[_Act], today: date) -> list[dict]:
    """One row per calendar week (Monday) from the first activity to that of
    `today`; `complete` = finished week (the current week is partial); `effort_km` =
    km run + trail elevation gain in effort-km (actual load of a trail week)."""
    if not acts:
        return []
    first, current = _monday(acts[0].day), _monday(today)
    weeks: dict[date, dict] = {}
    monday = first
    while monday <= current:
        weeks[monday] = {"week_start": monday.isoformat(), "run_km": 0.0, "runs": 0, "longest_run_km": 0.0,
                         "trail_km": 0.0, "ride_h": 0.0, "hike_h": 0.0, "effort_km": 0.0,
                         "complete": monday < current}
        monday += timedelta(weeks=1)
    for a in acts:
        w = weeks.get(_monday(a.day))
        if w is None:
            continue
        if a.sport == "run":
            w["run_km"] += a.km
            w["runs"] += 1
            w["longest_run_km"] = max(w["longest_run_km"], a.km)
            w["effort_km"] += a.km
            if a.trail:
                w["trail_km"] += a.km
                w["effort_km"] += a.climb_m / 100 * KM_EFFORT_PER_100M
        elif a.sport == "ride":
            w["ride_h"] += a.moving_s / 3600
        else:
            w["hike_h"] += a.moving_s / 3600
    for w in weeks.values():
        for key in ("run_km", "longest_run_km", "trail_km", "effort_km"):
            w[key] = round(w[key], 1)
        for key in ("ride_h", "hike_h"):
            w[key] = round(w[key], 2)
    return list(weeks.values())


def _recent_km(complete: list[dict]) -> float:
    """Running km per week over the last RECENT_WEEKS full weeks."""
    last = complete[-RECENT_WEEKS:]
    return round(sum(w["run_km"] for w in last) / RECENT_WEEKS, 1) if last else 0.0


def best_block(complete: list[dict]) -> dict | None:
    """Block of BLOCK_WEEKS weeks with the best km average, within the last BLOCK_LOOKBACK_WEEKS
    full weeks. None without running history."""
    window = complete[-BLOCK_LOOKBACK_WEEKS:]
    window_size = min(BLOCK_WEEKS, len(window))  # short history: everything there is
    if not window_size:
        return None
    best_i, best_mean = None, 0.0
    for i in range(len(window) - window_size + 1):
        m = mean(w["run_km"] for w in window[i:i + window_size])
        if m > best_mean:  # strict: on a tie, the oldest block (reached first)
            best_i, best_mean = i, m
    if best_i is None:
        return None
    block = window[best_i:best_i + window_size]
    end = date.fromisoformat(block[-1]["week_start"]) + timedelta(days=6)
    return {"start": block[0]["week_start"], "end": end.isoformat(), "mean_km": round(best_mean, 1),
            "peak_km": round(max(w["run_km"] for w in block), 1)}


def _capacity_retention(weeks_after_km: list[float], block_mean: float) -> float:
    """Share of the block volume recoverable quickly (see CAPACITY_* constants and RETRAIN_RATE).
    `weeks_after_km`: load (effort-km) of the full weeks after the block, in order."""
    if block_mean <= 0:
        return CAPACITY_FLOOR
    decay = 1 - math.exp(-1 / CAPACITY_TAU_WEEKS)
    capacity = 1.0
    for km in weeks_after_km:
        f = min(1.0, km / block_mean)
        if f < capacity:
            capacity -= (capacity - max(f, CAPACITY_FLOOR)) * decay
        capacity += (1 - capacity) * RETRAIN_RATE * f
    return capacity


def _longest(runs: list[_Act], since: date) -> float:
    return round(max((a.km for a in runs if a.day >= since), default=0.0), 1)


# --- Splitting into periods ----------------------------------------------------------------


def _smoothed(values: list[float], size: int = SMOOTH_WEEKS) -> list[float]:
    """Centred moving average (window truncated at the edges)."""
    half = size // 2
    return [mean(values[max(0, i - half):i + half + 1]) for i in range(len(values))]


def _reference_levels(km: list[float]) -> list[float]:
    """Reference level of each week: best average over BLOCK_WEEKS within the
    REF_LOOKBACK_WEEKS weeks up to and including it (at least REF_MIN_KM)."""
    rolling = [mean(km[max(0, i - BLOCK_WEEKS + 1):i + 1]) for i in range(len(km))]
    return [max(REF_MIN_KM, max(rolling[max(0, i - REF_LOOKBACK_WEEKS + 1):i + 1])) for i in range(len(km))]


def _week_kinds(weeks: list[dict]) -> list[str]:
    """Type of each week, by priority: break > trail > peak > build-up > recovery > maintenance.

    - break: < OFF_KM for at least OFF_MIN_WEEKS consecutive weeks (raw km);
    - trail: trail makes up >= TRAIL_SHARE_MIN of the km over the smoothed window;
    - peak: smoothed volume >= PEAK_RATIO x reference;
    - build-up: smoothed volume increasing by at least TREND_RATIO x reference over
      TREND_WEEKS semaines ;
    - recovery: smoothed volume < LOW_RATIO x reference (reduced volume, return);
    - maintenance: the rest (intermediate volume, stable or slightly decreasing).
    """
    km = [w["run_km"] for w in weeks]
    smooth = _smoothed(km)
    trail_share = [t / k if k else 0.0 for t, k in zip(_smoothed([w["trail_km"] for w in weeks]), smooth, strict=True)]
    ref = _reference_levels(km)

    low = [k < OFF_KM for k in km]
    off = [False] * len(km)
    i = 0
    while i < len(km):  # runs of low weeks long enough
        j = i
        while j < len(km) and low[j]:
            j += 1
        if j - i >= OFF_MIN_WEEKS:
            off[i:j] = [True] * (j - i)
        i = max(j, i + 1)

    kinds = []
    for i in range(len(km)):
        trend = smooth[i] - smooth[max(0, i - TREND_WEEKS)]
        if off[i]:
            kinds.append("off")
        elif trail_share[i] >= TRAIL_SHARE_MIN:
            kinds.append("trail")
        elif smooth[i] >= PEAK_RATIO * ref[i]:
            kinds.append("peak")
        elif trend >= TREND_RATIO * ref[i]:
            kinds.append("build")
        elif smooth[i] < LOW_RATIO * ref[i]:
            kinds.append("recovery")
        else:
            kinds.append("maintenance")
    return kinds


def _runs_of(kinds: list[str]) -> list[list]:
    """[type, start, end excluded] of the sequences of weeks of the same type."""
    runs: list[list] = []
    for i, k in enumerate(kinds):
        if runs and runs[-1][0] == k:
            runs[-1][2] = i + 1
        else:
            runs.append([k, i, i + 1])
    return runs


def _merge_short(runs: list[list], km: list[float]) -> list[list]:
    """Merge periods that are too short into the neighbour with the closest average volume (a
    break is kept from OFF_MIN_WEEKS), until stable; rejoin neighbours of the same type."""
    def too_short(r: list) -> bool:
        return r[2] - r[1] < (OFF_MIN_WEEKS if r[0] == "off" else MIN_PERIOD_WEEKS)

    def level(r: list) -> float:
        return mean(km[r[1]:r[2]])

    runs = [r[:] for r in runs]
    while len(runs) > 1:
        shorts = [i for i, r in enumerate(runs) if too_short(r)]
        if not shorts:
            break
        i = min(shorts, key=lambda k: runs[k][2] - runs[k][1])  # the shortest first
        neighbours = [j for j in (i - 1, i + 1) if 0 <= j < len(runs)]
        j = min(neighbours, key=lambda n: abs(level(runs[n]) - level(runs[i])))
        lo, hi = min(i, j), max(i, j)
        runs[lo:hi + 1] = [[runs[j][0], runs[lo][1], runs[hi][2]]]
        # two neighbours now contiguous and of the same type: a single period
        merged: list[list] = []
        for r in runs:
            if merged and merged[-1][0] == r[0]:
                merged[-1][2] = r[2]
            else:
                merged.append(r)
        runs = merged
    return runs


def _period_summary(kind: str, weeks: list[dict]) -> dict:
    n = len(weeks)
    run_km = sum(w["run_km"] for w in weeks)
    end = date.fromisoformat(weeks[-1]["week_start"]) + timedelta(days=6)
    return {
        "start": weeks[0]["week_start"],
        "end": end.isoformat(),
        "kind": kind,
        "weeks": n,
        "mean_km": round(run_km / n, 1),
        "peak_km": round(max(w["run_km"] for w in weeks), 1),
        "longest_run_km": round(max(w["longest_run_km"] for w in weeks), 1),
        "runs_per_week": round(sum(w["runs"] for w in weeks) / n, 1),
        "trail_share": round(sum(w["trail_km"] for w in weeks) / run_km, 2) if run_km else 0.0,
        "ride_hours_per_week": round(sum(w["ride_h"] for w in weeks) / n, 1),
        "hike_hours_per_week": round(sum(w["hike_h"] for w in weeks) / n, 1),
    }


def segment_periods(complete: list[dict]) -> list[dict]:
    """Chronological split of the full weeks into typed periods (see _week_kinds)."""
    if not complete:
        return []
    km = [w["run_km"] for w in complete]
    runs = _merge_short(_runs_of(_week_kinds(complete)), km)
    return [_period_summary(kind, complete[lo:hi]) for kind, lo, hi in runs]


def endurance_by_day(db: Session, days: list[date]) -> list[tuple[float, float]]:
    """(km per week of the last RECENT_WEEKS full weeks, longest run of the last LONGEST_RECENT_DAYS days) known on each of
    `days` (ascending): the values of recent_running and training_history, the activities read once."""
    runs = [a for a in _load_activities(db, days[-1]) if a.sport == "run"]
    found = []
    for day in days:
        monday, known = _monday(day), [a for a in runs if a.day <= day]
        start = monday - timedelta(weeks=RECENT_WEEKS)
        found.append((round(sum(a.km for a in known if start <= a.day < monday) / RECENT_WEEKS, 1),
                      _longest(known, day - timedelta(days=LONGEST_RECENT_DAYS))))
    return found


def recent_running(db: Session, today: date) -> dict:
    """Km (and km-effort) and runs per week, longest run (km) over the last RECENT_WEEKS full
    weeks: single definition of recent volume (plan, prediction, endurance discounts)."""
    monday = today - timedelta(days=today.weekday())
    start = datetime.combine(monday - timedelta(weeks=RECENT_WEEKS), datetime.min.time())
    end = datetime.combine(monday, datetime.min.time())
    runs = (
        db.query(Activity.distance_m, Activity.total_elevation_gain)
        .filter(Activity.type.in_(RUN_TYPES), Activity.start_date_local >= start, Activity.start_date_local < end)
        .all()
    )
    km = [(a.distance_m or 0) / 1000 for a in runs]
    climb = sum(a.total_elevation_gain or 0 for a in runs)
    return {"weekly_km": round(sum(km) / RECENT_WEEKS, 1), "runs_per_week": round(len(runs) / RECENT_WEEKS),
            "longest_km": round(max(km, default=0.0), 1),
            "weekly_effort_km": round((sum(km) + climb / 100 * KM_EFFORT_PER_100M) / RECENT_WEEKS, 1)}
