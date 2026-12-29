"""Current level (VDOT) that takes aerobic efficiency into account, not only an old race time.

Problem: the best race time (record) may date from almost a year ago, and the Garmin VO2max
overestimates. A runner returning after a break first loses top speed; their
aerobic efficiency (pace held at a given HR in endurance) may, for its part, be intact.

Method (fitness_reference):
1. "Clean" endurance runs: road, >= 30 min, average HR within an aerobic band,
   little elevation gain, steady pace (no intervals), plausible HR.
2. Speed scaled to a reference HR (80 % max HR) proportionally to the heart rate
   reserve: v_ref = v x (HRref - HRrest) / (HRavg - HRrest). Basis: %HRR ~ %VO2R (Swain
   & Leutholtz 1997, Karvonen formula) and VO2 almost linear with speed in endurance.
   Corrected for heat when the weather is cached.
3. Efficiency ratio = 28-day rolling average of v_ref (exponential weighting,
   9-day half-life: responsive) / median around the reference race time.
   Aerobic VDOT = VDOT of the race time whose MAS is multiplied by this ratio.
4. Retained VDOT = blend of the aerobic VDOT and the race-time VDOT, the race time's weight decreasing with
   its age; a recent race remains the priority.

The retained VDOT is marathon-oriented (aerobic efficiency counts more there than top
speed); `speed_vdot` measures recent speed separately to schedule what is needed to regain it.
"""

import json
import math
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from statistics import median

from sqlalchemy.orm import Session, defer

from app.config import HR_REST
from app.db.models import Activity, ActivityStream
from app.fitness import manual_races, physio_settings, race_exclusions, stream_rows
from app.fitness.activity_types import (
    RUN_TYPES,
    WORKOUT_TYPE_INTERVALS,
    WORKOUT_TYPE_RACE,
    is_trail,
)
from app.fitness.elevation import gain_loss
from app.fitness.training_status import _auto_hr_max
from app.fitness.vdot import compute_vdot, fmt_pace_s, vdot_from_mas, mas_kmh

# --- Selection of endurance runs ------------------------------------------------------------

MIN_DURATION_S = 30 * 60
# Aerobic band in % of max HR: below, HR responds poorly to pace (recovery run,
# walking, accompanied run) and the extrapolation up to HRref becomes rough; above,
# it is no longer endurance (cardiac drift, threshold).
MIN_HR_PCT_MAX = 0.65
MAX_HR_PCT_MAX = 0.82
# Elevation gain: the pace is adjusted to flat by the application (flat_factor); beyond, a hilly run
# distorts the HR / pace ratio too much.
MAX_ELEVATION_M_PER_KM = 25
# Steadiness: coefficient of variation of speed over 60 s slices (cached stream
# only, never an API call). Steady easy run ~0.03-0.10; intervals/tempo > 0.15.
CV_SEGMENT_S = 60
MAX_SPEED_CV = 0.12
MIN_SEGMENT_SPEED_MS = 1.5  # stops / walking excluded from the steadiness computation

# Reference HR: 80 % of max HR (~150 bpm for 187), top of endurance, close to the
# HR actually observed: the extrapolation stays short.
REF_HR_PCT_MAX = 0.80

# Heat: at equal HR, pace slows when it is hot (thermoregulation, cardiac
# drift). Linear correction beyond a neutral temperature, specific to the runner: neutral zone and
# efficiency loss per °C beyond measured on their easy runs (app.fitness.footing_heat, fitness
# removed), passed through `heat` (see personal_heat). Rate capped at HEAT_RATE_MAX (a noisy
# measurement must not distort the level). Without a measurement: default values below, modest
# (0.4 %/°C, order of magnitude of Ely et al. 2007 for the marathon, overcorrected summer). Without cached
# weather: no correction.
TEMP_NEUTRAL_C = 15.0
TEMP_SPEED_PCT_PER_C = 0.002
HEAT_RATE_MAX = 0.01

# --- Windows ------------------------------------------------------------------------------

CURRENT_WINDOW_DAYS = 28  # current efficiency: 4-week rolling average...
CURRENT_HALF_LIFE_DAYS = 9.0  # ... each run weighing half as much every 9 days (responsive)
ANCHOR_HALF_WINDOW_DAYS = 28  # reference efficiency: +/- 4 weeks around the race time
ANCHOR_WIDE_HALF_WINDOW_DAYS = 56  # widened to +/- 8 weeks if too few runs
MIN_RUNS = 4  # below this, an average / median makes no sense
SERIES_WINDOW_DAYS = CURRENT_WINDOW_DAYS  # curve: same rolling average, every week
SERIES_WEEKS = 78

# --- Reference race time and recent speed ---------------------------------------------------

# Effort distances (km): those of the records (5 / 10 / half) for the reference race
# time, plus 3 km for recent speed (a long interval rep).
ANCHOR_DISTANCES_KM = (5.0, 10.0, 21.0975)
SPEED_DISTANCES_KM = (3.0, 5.0, 10.0, 21.0975)
ANCHOR_LOOKBACK_WEEKS = 104  # beyond 2 years, a race time no longer says anything about fitness
RECENT_RACE_WEEKS = 8  # a more recent race dominates the estimate
SPEED_WEEKS = 8
# Near-maximal effort ("race") without a tag (Garmin does not mark races): average HR
# over the effort above this % of max HR, depending on the distance. Thresholds slightly below the
# usual race values (5 km ~95 %, 10 km ~92 %, half ~88-90 %) so as not to miss a
# true race, high enough to rule out a threshold block. Used both to spot a recent
# race and to measure recent speed: a tempo at 85 % says nothing about top speed.
EFFORT_MIN_HR_PCT = {3.0: 0.89, 5.0: 0.89, 10.0: 0.87, 21.0975: 0.83}
# Pre-filter (computation cost): a run at an endurance average HR does not contain a record.
EFFORT_SCAN_MIN_HR_PCT = 0.78
# Without a stream, a run counts for a distance only if it is (almost) that long
# (same bounds as app.fitness.records).
MIN_DISTANCE_RATIO = 0.98
MAX_DISTANCE_RATIO_NO_STREAM = 1.15
# Steadiness of an effort (CV of speed over the segment): a race is steady (~0.02-0.05),
# a segment taken from an interval session (pyramid, 30/30) alternates efforts and recoveries. Beyond,
# the effort is not "near-maximal" even at high HR (high max HR, short recoveries): it can
# neither stand as a recent race nor measure top speed.
MAX_EFFORT_CV = 0.08
# Very short intervals (30/30, 45/15): over 60 s slices, effort and recovery
# average out and speed looks steady. Second check over 15 s slices, with a wide
# threshold (GPS noise of a city race goes up to ~0.15; a 30/30 with jogged recovery > 0.24).
SHORT_CV_SEGMENT_S = 15
MAX_EFFORT_SHORT_CV = 0.20
# Intervals with jogged recovery (400 / 800 / 1200, easy-run recovery): the pace gap (~15 %)
# stays below the CV thresholds, but speed alternates in blocks. INTERVAL_SEGMENT_S slices
# classified fast / slow (midpoint of the 20th and 80th percentiles), blocks of at least
# INTERVAL_MIN_BLOCK_SEGMENTS slices (GPS noise causes isolated switches); intervals if at
# least INTERVAL_MIN_FAST_BLOCKS fast blocks alternate with slow ones AND the fast ones are on
# average INTERVAL_MIN_CONTRAST times faster (a negative-split or hilly race also alternates,
# but with a low contrast). A tagged race is not tested.
INTERVAL_SEGMENT_S = 20
INTERVAL_STOP_MS = 1.0
INTERVAL_MIN_BLOCK_SEGMENTS = 2
INTERVAL_MIN_FAST_BLOCKS = 3
INTERVAL_MIN_CONTRAST = 1.12
# Pace adjusted to flat by the application (never the adjusted pace of the source), from the estimated cost of
# relief: each metre of climb costs ~3.3 m of flat, each metre of descent gives back ~1.8 (gentle slopes, order of magnitude of GAP models such as Minetti / Strava). Without
# known descent: loop course (descent = climb). The first ELEVATION_NOISE_M_PER_KM of
# climb and descent are ignored (barometer / GPS noise on a flat course, which would always
# inflate the corrected time). Correction bounded (road relief).
CLIMB_COST_M, DESCENT_GAIN_M = 3.3, 1.8
ELEVATION_NOISE_M_PER_KM = 2.0
FLAT_FACTOR_RANGE = (0.97, 1.06)
# Recent speed well below the retained level: submaximal effort (tempo, group run
# at high HR), not a loss of speed. Beyond this gap (~8 % in pace), it is ignored.
SPEED_MAX_BELOW = 4.0

# --- Blend --------------------------------------------------------------------------------

# Race time weight: full up to RACE_FULL_WEIGHT_WEEKS, then exponential decay
# (constant RACE_DECAY_WEEKS): a 6-month-old race time weighs ~1/3, a 1-year-old ~1/10.
RACE_FULL_WEIGHT_WEEKS = 12
RACE_DECAY_WEEKS = 16.0
RECENT_RACE_WEIGHT = 3.0  # race < RECENT_RACE_WEEKS: it dominates (aerobic weight <= 1)
# Efficiency weight: grows with the number of recent runs (full at 12, ~2/wk).
AEROBIC_FULL_RUNS = 12
# Asymmetry: an efficiency loss counts in full (direct sign of detraining), a
# gain above the reference race time counts only half. A better pace at endurance
# HR does not prove a race speed (the HR-speed relationship bends near the
# max, economy at slow pace is not that of racing): it is the same HR /
# pace method as the estimated VO2max, known to overestimate. Shrinkage towards the proven value.
AEROBIC_GAIN_SHARE = 0.5
# Bounds of the retained VDOT: never more than 1.5 above the reference race time (efficiency
# alone does not prove a speed never run), nor an absurd gap downwards.
MAX_ABOVE_RACE = 1.5
MAX_BELOW_RACE = 10.0
VDOT_MIN, VDOT_MAX = 30.0, 85.0

# Confidence: dispersion (interquartile range / median of v_ref) of a reliable window.
HIGH_CONF_RUNS = 10
HIGH_CONF_SPREAD = 0.05


@dataclass(frozen=True)
class _Sample:
    """Endurance run kept: speed scaled to the reference HR (m/s)."""

    day: date
    v_ref: float


@dataclass(frozen=True)
class _Effort:
    """Best effort of a run over a distance: VDOT and average HR over the effort."""

    activity_id: int
    name: str
    day: date
    distance_km: float
    time_s: float
    hr: float | None
    vdot: float  # VDOT of the race time adjusted to flat (see flat_factor)
    race: bool  # official race (source tag)
    steady: bool = True  # steady pace over the segment (False: segment taken from an interval session)
    flat_factor: float = 1.0  # > 1: race time run with relief (flat time = time / factor)


# --- Calculs purs -------------------------------------------------------------------------


def ref_speed(speed: float, hr: float, hr_rest: float, hr_ref: float) -> float:
    """Speed at `hr_ref`, proportional to the heart rate reserve used (Swain/Karvonen)."""
    return speed * (hr_ref - hr_rest) / (hr - hr_rest)


def personal_heat(env: dict | None) -> dict:
    """Runner's heat correction from app.fitness.footing_heat: {"neutral_c", "rate",
    "source"}. Neutral zone measured without a usable warmer easy run: default rate beyond;
    no measurement: default values."""
    if env and env.get("available"):
        neutral = float(env["neutral"]["to_c"])
        if env.get("heat"):
            rate = min(max(env["heat"]["pct_per_c"] / 100, 0.0), HEAT_RATE_MAX)
            return {"neutral_c": neutral, "rate": rate, "source": "measured on your easy runs"}
        return {"neutral_c": neutral, "rate": TEMP_SPEED_PCT_PER_C, "source": "neutral zone measured, default rate"}
    return {"neutral_c": TEMP_NEUTRAL_C, "rate": TEMP_SPEED_PCT_PER_C, "source": "default"}


def heat_corrected(speed: float, temp_c: float | None, heat: dict | None = None) -> float:
    """Speed adjusted to the neutral temperature (heat slowdown removed), see personal_heat."""
    neutral = heat["neutral_c"] if heat else TEMP_NEUTRAL_C
    rate = heat["rate"] if heat else TEMP_SPEED_PCT_PER_C
    if temp_c is None or temp_c <= neutral:
        return speed
    return speed * (1 + rate * (temp_c - neutral))


def speed_cv(time_s: list, dist_m: list, segment_s: float | None = None) -> float | None:
    """Coefficient of variation of speed over `segment_s` slices (CV_SEGMENT_S by
    default), stops excluded."""
    segment_s = segment_s or CV_SEGMENT_S
    if not time_s or not dist_m or len(time_s) != len(dist_m):
        return None
    speeds, i0 = [], 0
    for i in range(1, len(time_s)):
        dt = time_s[i] - time_s[i0]
        if dt >= segment_s:
            v = (dist_m[i] - dist_m[i0]) / dt
            if v >= MIN_SEGMENT_SPEED_MS:
                speeds.append(v)
            i0 = i
    if len(speeds) < 10:
        return None
    m = sum(speeds) / len(speeds)
    return math.sqrt(sum((v - m) ** 2 for v in speeds) / len(speeds)) / m


def interval_stats(time_s: list, dist_m: list) -> tuple[int, float]:
    """(fast blocks separated by slow blocks, average fast / slow speed contrast) of the
    segment, INTERVAL_SEGMENT_S slices; stops (traffic lights, < INTERVAL_STOP_MS) ignored."""
    speeds, i0 = [], 0
    for i in range(1, len(time_s)):
        dt = time_s[i] - time_s[i0]
        if dt >= INTERVAL_SEGMENT_S:
            v = (dist_m[i] - dist_m[i0]) / dt
            if v >= INTERVAL_STOP_MS:
                speeds.append(v)
            i0 = i
    if len(speeds) < 10:
        return 0, 1.0
    ranked = sorted(speeds)
    cut = (ranked[len(ranked) // 5] + ranked[(4 * len(ranked)) // 5]) / 2
    blocks: list[tuple[bool, list[float]]] = []  # (rapide ?, vitesses des tranches)
    for v in speeds:
        if blocks and (v > cut) == blocks[-1][0]:
            blocks[-1][1].append(v)
        else:
            blocks.append((v > cut, [v]))
    solid: list[tuple[bool, list[float]]] = []  # blocks of at least INTERVAL_MIN_BLOCK_SEGMENTS, contiguous ones merged
    for fast, values in blocks:
        if len(values) < INTERVAL_MIN_BLOCK_SEGMENTS:
            continue
        if solid and solid[-1][0] == fast:
            solid[-1][1].extend(values)
        else:
            solid.append((fast, list(values)))
    fast_v = [v for f, vs in solid if f for v in vs]
    slow_v = [v for f, vs in solid if not f for v in vs]
    if not fast_v or not slow_v:
        return 0, 1.0
    return sum(f for f, _ in solid), (sum(fast_v) / len(fast_v)) / (sum(slow_v) / len(slow_v))


def interval_like(time_s: list, dist_m: list) -> bool:
    """Segment taken from an interval session: at least INTERVAL_MIN_FAST_BLOCKS fast blocks
    interspersed with slow blocks, clearly faster than them (INTERVAL_MIN_CONTRAST)."""
    n_fast, contrast = interval_stats(time_s, dist_m)
    return n_fast >= INTERVAL_MIN_FAST_BLOCKS and contrast >= INTERVAL_MIN_CONTRAST


def best_window(time_s: list, dist_m: list, hr: list | None,
                target_m: float) -> tuple[float, float | None, float | None, float | None, bool] | None:
    """(time, average HR, speed CV per 60 s, CV per 15 s, intervals?) of the fastest
    segment over `target_m` in the stream (two pointers, O(n)); None if the run is shorter."""
    n = len(dist_m)
    if n < 2 or len(time_s) != n or dist_m[-1] - dist_m[0] < target_m:
        return None
    best, best_ij, i = None, None, 0
    for j in range(1, n):
        while i + 1 < j and dist_m[j] - dist_m[i + 1] >= target_m:
            i += 1
        covered = dist_m[j] - dist_m[i]
        if covered < target_m or covered <= 0:
            continue
        elapsed = (time_s[j] - time_s[i]) * target_m / covered  # scaled to the exact distance
        if elapsed > 0 and (best is None or elapsed < best):
            best, best_ij = elapsed, (i, j)
    if best is None:
        return None
    i, j = best_ij
    mean_hr = None
    if hr and len(hr) == n:
        values = [h for h in hr[i:j + 1] if h]
        mean_hr = sum(values) / len(values) if values else None
    t, d = time_s[i:j + 1], dist_m[i:j + 1]
    return best, mean_hr, speed_cv(t, d), speed_cv(t, d, SHORT_CV_SEGMENT_S), interval_like(t, d)


def median_between(samples: list[_Sample], start: date, end: date) -> tuple[float | None, int, float | None]:
    """(median of v_ref, number of runs, IQR/median dispersion) over [start, end]."""
    values = sorted(s.v_ref for s in samples if start <= s.day <= end)
    if len(values) < MIN_RUNS:
        return None, len(values), None
    med = median(values)
    q1, q3 = values[len(values) // 4], values[(3 * len(values)) // 4]
    return med, len(values), (q3 - q1) / med


def weighted_mean_until(samples: list[_Sample], end: date) -> tuple[float | None, int, float | None]:
    """(average of v_ref weighted by 0.5^(age / CURRENT_HALF_LIFE_DAYS), number of runs,
    IQR/median dispersion) over the CURRENT_WINDOW_DAYS days ending at `end`. A 9-day-old
    run weighs half as much as today's, a 27-day-old ~1/8: the level follows fitness quickly."""
    window = [s for s in samples if end - timedelta(days=CURRENT_WINDOW_DAYS - 1) <= s.day <= end]
    if len(window) < MIN_RUNS:
        return None, len(window), None
    weights = [0.5 ** ((end - s.day).days / CURRENT_HALF_LIFE_DAYS) for s in window]
    mean = sum(w * s.v_ref for w, s in zip(weights, window, strict=True)) / sum(weights)
    values = sorted(s.v_ref for s in window)
    q1, q3 = values[len(values) // 4], values[(3 * len(values)) // 4]
    return mean, len(window), (q3 - q1) / median(values)


def aerobic_vdot_from_ratio(race_vdot: float, ratio: float) -> float:
    """VDOT whose MAS equals that of the race time x ratio. Assumption: at equal %HRR (hence ~equal
    %VO2max), speed is a fixed fraction of MAS; a pace gain of x % at a given HR
    thus reflects a MAS gain of x % (running economy assumed constant). A gain
    (ratio > 1) is counted only at AEROBIC_GAIN_SHARE and capped at MAX_ABOVE_RACE."""
    effective = ratio if ratio <= 1 else 1 + AEROBIC_GAIN_SHARE * (ratio - 1)
    return min(vdot_from_mas(mas_kmh(race_vdot) * effective), race_vdot + MAX_ABOVE_RACE)


def race_weight(age_weeks: float) -> float:
    """Race time weight according to its age (see RACE_* above)."""
    if age_weeks <= RECENT_RACE_WEEKS:
        return RECENT_RACE_WEIGHT
    if age_weeks <= RACE_FULL_WEIGHT_WEEKS:
        return 1.0
    return math.exp(-(age_weeks - RACE_FULL_WEIGHT_WEEKS) / RACE_DECAY_WEEKS)


def race_share(age_weeks: float, aerobic_vdot: float | None, n_runs: int) -> float:
    """Share of the race time in the retained VDOT (the rest: efficiency of recent runs)."""
    w_race = race_weight(age_weeks)
    w_aero = min(1.0, n_runs / AEROBIC_FULL_RUNS) if aerobic_vdot is not None else 0.0
    return w_race / (w_race + w_aero)


def blend_vdot(race_vdot: float, age_weeks: float, aerobic_vdot: float | None, n_runs: int) -> float:
    """Retained VDOT: weighted average race time / efficiency, bounded around the race time."""
    w_race = race_weight(age_weeks)
    w_aero = min(1.0, n_runs / AEROBIC_FULL_RUNS) if aerobic_vdot is not None else 0.0
    value = (w_race * race_vdot + w_aero * (aerobic_vdot or 0)) / (w_race + w_aero)
    value = min(value, race_vdot + MAX_ABOVE_RACE)
    value = max(value, race_vdot - MAX_BELOW_RACE)
    return max(VDOT_MIN, min(VDOT_MAX, value))


def weekly_series(samples: list[_Sample], first_monday: date, last_monday: date) -> list[dict]:
    """Pace at the reference HR, weighted rolling average (see weighted_mean_until), every week."""
    series, monday = [], first_monday
    while monday <= last_monday:
        end = monday + timedelta(days=6)
        med, n, _ = weighted_mean_until(samples, end)
        series.append({"week_start": monday.isoformat(),
                       "pace_at_ref_hr_s": round(1000 / med, 1) if med else None, "n_runs": n})
        monday += timedelta(weeks=1)
    return series


# --- Database access ----------------------------------------------------------------------


def _streams(db: Session, activity_id: int) -> tuple[list, list, list | None] | None:
    """Time, distance and HR from local storage only."""
    return stream_values(db.get(ActivityStream, activity_id))


def stream_values(row: ActivityStream | None) -> tuple[list, list, list | None] | None:
    if row is None or not row.time_json or not row.distance_json:
        return None
    hr = json.loads(row.heartrate_json) if row.heartrate_json else None
    return json.loads(row.time_json), json.loads(row.distance_json), hr


def _road_runs(db: Session, since: date, until: date) -> list[Activity]:
    """Road runs (trail excluded) between two dates included, sorted by date."""
    rows = (
        db.query(Activity)
        .options(defer(Activity.raw_json), defer(Activity.summary_polyline))
        .filter(Activity.type.in_(RUN_TYPES))
        .filter(Activity.start_date_local >= datetime.combine(since, datetime.min.time()))
        .filter(Activity.start_date_local < datetime.combine(until + timedelta(days=1), datetime.min.time()))
        .filter(Activity.distance_m > 0, Activity.moving_time_s > 0)
        .order_by(Activity.start_date_local)
        .all()
    )
    return [a for a in rows if not is_trail(a)]


def _endurance_sample(a: Activity, db: Session, hr_max: float, hr_rest: float,
                      heat: dict | None = None) -> _Sample | None:
    """Run kept for efficiency (see criteria at the top of the module), None otherwise."""
    hr = a.average_heartrate
    if not hr or a.moving_time_s < MIN_DURATION_S or a.workout_type in (WORKOUT_TYPE_INTERVALS, WORKOUT_TYPE_RACE):
        return None
    if hr_rest >= min(hr, REF_HR_PCT_MAX * hr_max) or not MIN_HR_PCT_MAX * hr_max <= hr <= MAX_HR_PCT_MAX * hr_max:
        return None
    if (a.total_elevation_gain or 0) / (a.distance_m / 1000) > MAX_ELEVATION_M_PER_KM:
        return None
    streams = _streams(db, a.id)
    if streams:
        cv = speed_cv(streams[0], streams[1])
        if cv is not None and cv > MAX_SPEED_CV:
            return None
    speed = a.distance_m / a.moving_time_s * flat_factor(a, db)
    v = heat_corrected(ref_speed(speed, hr, hr_rest, REF_HR_PCT_MAX * hr_max), a.weather_temp_c, heat)
    return _Sample(a.start_date_local.date(), v)


def flat_factor(a: Activity, db: Session | None = None) -> float:
    """Ratio of run time / flat-equivalent time of the run (see CLIMB_COST_M), computed by the application only: climb and
    descent chosen by the athlete (app.tracks.activity_climb), else from the stored altitude stream (with `db`),
    otherwise the measured D+ and a loop course (descent = climb).
    The adjusted pace of the source (Garmin) is never used."""
    return flat_factor_from_stream(a, db.get(ActivityStream, a.id) if db else None)


def flat_factor_from_stream(a: Activity, row: ActivityStream | None) -> float:
    if a.elevation_choice:
        measured = a.total_elevation_gain, a.elevation_loss_m
    else:
        measured = gain_loss(json.loads(row.altitude_json)) if row and row.altitude_json else None
    up, down = measured or (a.total_elevation_gain or 0.0,) * 2
    noise = ELEVATION_NOISE_M_PER_KM * a.distance_m / 1000
    up, down = max(up - noise, 0.0), max(down - noise, 0.0)
    lo, hi = FLAT_FACTOR_RANGE
    return min(max(1 + (CLIMB_COST_M * up - DESCENT_GAIN_M * down) / a.distance_m, lo), hi)


def _efforts(a: Activity, db: Session, distances: tuple[float, ...]) -> list[_Effort]:
    """Best segments of the run over each distance (cached stream), otherwise the whole
    run if it is (almost) the distance."""
    km = a.distance_m / 1000
    if (a.total_elevation_gain or 0) / km > MAX_ELEVATION_M_PER_KM:
        return []
    streams = _streams(db, a.id)
    flat = flat_factor(a, db)
    out = []
    for target in distances:
        if km < target * MIN_DISTANCE_RATIO:
            continue
        found = best_window(streams[0], streams[1], streams[2], target * 1000) if streams else None
        cv = cv_short = None
        intervals = False
        if found:
            time_s, hr, cv, cv_short, intervals = found
        elif km <= target * MAX_DISTANCE_RATIO_NO_STREAM:
            time_s, hr = a.moving_time_s / km * target, a.average_heartrate
        else:
            continue
        out.append(_Effort(a.id, a.name, a.start_date_local.date(), target, time_s, hr,
                           compute_vdot(target, time_s / flat), a.workout_type == WORKOUT_TYPE_RACE,
                           (cv is None or cv <= MAX_EFFORT_CV)
                           and (cv_short is None or cv_short <= MAX_EFFORT_SHORT_CV) and not intervals, flat))
    return out


def _hr_max(db: Session, today: date | None = None) -> float | None:
    hr_max = physio_settings.hr_max_override(db)  # Analysis tab, otherwise HR_MAX (.env)
    if hr_max:
        return float(hr_max)
    return _auto_hr_max(db, datetime.combine(today or date.today(), datetime.max.time()))


# --- Entry point --------------------------------------------------------------------------


def _race_like(effort: _Effort, hr_max: float) -> bool:
    """Near-maximal effort: tagged race, or steady segment with an average HR above the
    threshold of its distance."""
    return effort.race or (effort.steady and bool(effort.hr and effort.hr >= EFFORT_MIN_HR_PCT[effort.distance_km] * hr_max))


def _pick_anchor(efforts: list[_Effort], today: date, hr_max: float) -> _Effort | None:
    """Reference race time: the best RACE (tagged by the source) of the last RECENT_RACE_WEEKS
    weeks (direct reflection of fitness, even if slower than a record; it weighs triple),
    otherwise the best effort of the ANCHOR_LOOKBACK_WEEKS (records rule: highest VDOT)
    among near-maximal efforts (races, steady segments at high HR: the list of races
    detected in the Analysis tab, where some can be removed). A segment of a
    workout, even at high HR, is never a "recent race": an interval session with jogged
    recovery (average slowed by the recoveries) would otherwise drop the level by several points."""
    recent_cut = today - timedelta(weeks=RECENT_RACE_WEEKS)
    best_recent = max((e for e in efforts if e.day >= recent_cut and e.race), key=lambda e: e.vdot, default=None)
    if best_recent:
        return best_recent
    return max((e for e in efforts if _race_like(e, hr_max)), key=lambda e: e.vdot, default=None)


_EMPTY = {"vdot": None, "race_vdot": None, "race_date": None, "race_label": None, "race_age_weeks": None,
          "aerobic_vdot": None, "aerobic_ratio": None, "speed_vdot": None, "confidence": "low",
          "method": "no reference", "series": [], "detected": [],
          "explain": "Not enough data (max HR or race times) to estimate the level."}


def _detected(efforts: list[_Effort], excluded: set[int], hr_max: float,
              anchor: _Effort | None, speed: _Effort | None) -> list[dict]:
    """Detected races (near-maximal efforts), one row per run (its best segment),
    from most recent to oldest, with their role and possible manual removal."""
    best: dict[int, _Effort] = {}
    for e in efforts:
        if _race_like(e, hr_max) and (e.activity_id not in best or e.vdot > best[e.activity_id].vdot):
            best[e.activity_id] = e
    rows = []
    for e in sorted(best.values(), key=lambda e: e.day, reverse=True):
        role = ("reference" if anchor and e.activity_id == anchor.activity_id else
                "recent_speed" if speed and e.activity_id == speed.activity_id else None)
        manual = e.activity_id < 0  # manually entered race (negative id, see _manual_efforts)
        rows.append({"activity_id": e.activity_id, "date": e.day.isoformat(), "name": e.name,
                     "distance_km": e.distance_km, "time_s": round(e.time_s), "vdot": round(e.vdot, 1),
                     "hr": round(e.hr) if e.hr else None, "race": e.race, "manual": manual,
                     **({"manual_id": -e.activity_id} if manual else {}),
                     "excluded": e.activity_id in excluded, "role": role})
    return rows


def _manual_efforts(db: Session, since: date, until: date) -> list[_Effort]:
    """Manual races in the requested interval, inclusive. Negative ids distinguish them from recorded runs."""
    out = []
    for r in manual_races.get(db):
        day = date.fromisoformat(r["date"])
        if since <= day <= until:
            out.append(_Effort(-r["id"], r["name"], day, r["distance_km"], r["time_s"], None,
                               compute_vdot(r["distance_km"], r["time_s"]), True))
    return out


def _brisk(a: Activity, hr_max: float) -> bool:
    """A run older than SPEED_WEEKS is scanned for race times only if it may contain one: tagged race or
    intervals, no HR, or an average HR above EFFORT_SCAN_MIN_HR_PCT (computation cost)."""
    return (a.workout_type in (WORKOUT_TYPE_RACE, WORKOUT_TYPE_INTERVALS) or not a.average_heartrate
            or a.average_heartrate >= EFFORT_SCAN_MIN_HR_PCT * hr_max)


def _level_at(samples: list[_Sample], anchor: _Effort, today: date) -> dict:
    """VDOT of `today` from the reference race time and the efficiency of the recent runs (`samples`):
    the core of fitness_reference, shared with level_series."""
    current, n_current, spread = weighted_mean_until(samples, today)
    anchor_ref, n_anchor = None, 0
    for half in (ANCHOR_HALF_WINDOW_DAYS, ANCHOR_WIDE_HALF_WINDOW_DAYS):
        # A series also contains samples recorded after the day being estimated.
        span = timedelta(days=half)
        anchor_ref, n_anchor, _ = median_between(samples, anchor.day - span, min(today, anchor.day + span))
        if anchor_ref:
            break
    age_weeks = (today - anchor.day).days / 7
    ratio = current / anchor_ref if current and anchor_ref else None
    aerobic = aerobic_vdot_from_ratio(anchor.vdot, ratio) if ratio else None
    return {"vdot": blend_vdot(anchor.vdot, age_weeks, aerobic, n_current), "current": current,
            "n_current": n_current, "spread": spread, "anchor_ref": anchor_ref, "n_anchor": n_anchor,
            "age_weeks": age_weeks, "ratio": ratio, "aerobic": aerobic}


def _anchor_and_speed(db: Session, today: date, hr_max: float) -> tuple[_Effort | None, _Effort | None, list[dict]]:
    """(reference race time, best near-maximal effort of the last SPEED_WEEKS weeks,
    detected races). All recent runs are scanned; older ones only if
    brisk enough. Runs removed manually (race_exclusions) remain listed, without being used."""
    speed_cut = today - timedelta(weeks=SPEED_WEEKS)
    anchor_efforts, speed_efforts = [], []
    since = today - timedelta(weeks=ANCHOR_LOOKBACK_WEEKS)
    runs = _road_runs(db, since, today)
    loaded = stream_rows.prefetch(db, runs)  # noqa: F841 (kept alive while the loop reads the streams)
    for a in runs:
        if a.start_date_local.date() >= speed_cut:
            speed_efforts += _efforts(a, db, SPEED_DISTANCES_KM)
        elif _brisk(a, hr_max):
            anchor_efforts += _efforts(a, db, ANCHOR_DISTANCES_KM)
    anchor_efforts += [e for e in speed_efforts if e.distance_km in ANCHOR_DISTANCES_KM]
    anchor_efforts += _manual_efforts(db, since, today)
    excluded = race_exclusions.get(db)
    kept_speed = [e for e in speed_efforts if e.activity_id not in excluded]
    speed = max((e for e in kept_speed if _race_like(e, hr_max)), key=lambda e: e.vdot, default=None)
    anchor = _pick_anchor([e for e in anchor_efforts if e.activity_id not in excluded], today, hr_max)
    return anchor, speed, _detected(anchor_efforts + speed_efforts, excluded, hr_max, anchor, speed)


def fitness_reference(db: Session, today: date, heat_env: dict | None = None) -> dict:
    """Recommended current level (marathon-oriented VDOT) and its components, see the module docstring.
    `heat_env`: sensitivity of easy runs to temperature (app.fitness.footing_heat), for the
    heat correction of efficiency; None: default values."""
    hr_max = _hr_max(db, today)
    hr_rest = float(physio_settings.get(db)["hr_rest"] or HR_REST)
    if not hr_max or hr_max <= hr_rest:
        return {**_EMPTY, "series": []}
    anchor, speed, detected = _anchor_and_speed(db, today, hr_max)

    # Aerobic efficiency: endurance runs of the curve and of the comparison windows
    sample_start = today - timedelta(weeks=SERIES_WEEKS, days=SERIES_WINDOW_DAYS)
    if anchor:
        sample_start = min(sample_start, anchor.day - timedelta(days=ANCHOR_WIDE_HALF_WINDOW_DAYS))
    heat = personal_heat(heat_env)
    runs = _road_runs(db, sample_start, today)
    loaded = stream_rows.prefetch(db, runs)  # noqa: F841 (kept alive while the samples read the streams)
    samples = [s for a in runs if (s := _endurance_sample(a, db, hr_max, hr_rest, heat))]
    current, n_current, spread = weighted_mean_until(samples, today)
    this_monday = today - timedelta(days=today.weekday())
    series = weekly_series(samples, this_monday - timedelta(weeks=SERIES_WEEKS - 1), this_monday)

    if anchor is None:
        return {**_EMPTY, "series": series, "detected": detected,
                "explain": "No reference race time (5 km, 10 km or half marathon on road) in the last 2 years."}

    race_vdot = anchor.vdot
    lv = _level_at(samples, anchor, today)
    vdot, age_weeks, ratio, aerobic = lv["vdot"], lv["age_weeks"], lv["ratio"], lv["aerobic"]
    anchor_ref, n_anchor = lv["anchor_ref"], lv["n_anchor"]
    if speed and speed.vdot < vdot - SPEED_MAX_BELOW:
        speed = None
        for row in detected:
            if row["role"] == "recent_speed":
                row["role"] = None
    confidence = _confidence(age_weeks, n_current, n_anchor, spread, aerobic)
    method = ("recent race" if age_weeks <= RECENT_RACE_WEEKS and not aerobic else
              "recent race + aerobic efficiency" if age_weeks <= RECENT_RACE_WEEKS else
              "aerobic efficiency + discounted race time" if aerobic else "race time only")

    return {
        "vdot": round(vdot, 1),
        "race_vdot": round(race_vdot, 1),
        "race_date": anchor.day.isoformat(),
        "race_label": _effort_label(anchor),
        "race_age_weeks": round(age_weeks, 1),
        "aerobic_vdot": round(aerobic, 1) if aerobic else None,
        "aerobic_ratio": round(ratio, 3) if ratio else None,
        "speed_vdot": round(speed.vdot, 1) if speed else None,
        "confidence": confidence,
        "method": method,
        # confidence: share of the race time (race / major workout) and of recent runs in the VDOT
        "race_share_pct": round(100 * race_share(age_weeks, aerobic, n_current)),
        "explain": _explain(anchor, age_weeks, current, anchor_ref, ratio, n_current, vdot, speed, hr_max,
                            race_share(age_weeks, aerobic, n_current)),
        "series": series,
        "detected": detected,
        # details for the UI / debugging
        "ref_hr": round(REF_HR_PCT_MAX * hr_max),
        "heat_correction": {"neutral_c": heat["neutral_c"], "pct_per_c": round(heat["rate"] * 100, 2),
                            "source": heat["source"]},
        "n_runs_current": n_current,
        "n_runs_anchor": n_anchor,
        "spread_current": round(spread, 3) if spread is not None else None,
        "pace_at_ref_hr_now_s": round(1000 / current, 1) if current else None,
        "pace_at_ref_hr_anchor_s": round(1000 / anchor_ref, 1) if anchor_ref else None,
        "speed_effort": {"date": speed.day.isoformat(), "distance_km": speed.distance_km,
                         "time_s": round(speed.time_s), "name": speed.name} if speed else None,
    }


def level_series(db: Session, ends: list[date], heat_env: dict | None = None,
                 *, reference_day: date | None = None) -> list[float | None]:
    """VDOT (before calibration) at each date of `ends` (ascending): the value fitness_reference(db, day)
    gives for that day, computed in one pass (runs, race times and samples read once, then each day
    replayed with what was known then). None on a day without a reference race time."""
    hr_max = _hr_max(db, reference_day or ends[-1]) if ends else None
    hr_rest = float(physio_settings.get(db)["hr_rest"] or HR_REST)
    if not ends or not hr_max or hr_max <= hr_rest:
        return [None] * len(ends)
    since = ends[0] - timedelta(weeks=ANCHOR_LOOKBACK_WEEKS)
    runs = _road_runs(db, since - timedelta(days=ANCHOR_WIDE_HALF_WINDOW_DAYS), ends[-1])
    loaded = stream_rows.prefetch(db, runs)  # noqa: F841 (kept alive while the loop reads the streams)
    heat = personal_heat(heat_env)
    samples = [s for a in runs if (s := _endurance_sample(a, db, hr_max, hr_rest, heat))]
    # race times of each run, with whether an older run would be scanned (_anchor_and_speed: every run
    # of the last SPEED_WEEKS, older ones only if brisk); runs too old to be recent for any day and not
    # brisk are skipped (as in _anchor_and_speed)
    recent_from = ends[0] - timedelta(weeks=SPEED_WEEKS)
    efforts: list[tuple[_Effort, bool]] = []
    for a in runs:
        day = a.start_date_local.date()
        brisk = _brisk(a, hr_max)
        if day >= since and (day >= recent_from or brisk):
            efforts += [(e, brisk) for e in _efforts(a, db, ANCHOR_DISTANCES_KM)]
    manual = _manual_efforts(db, since, ends[-1])
    excluded = race_exclusions.get(db)
    out = []
    for day in ends:
        lookback, cut = day - timedelta(weeks=ANCHOR_LOOKBACK_WEEKS), day - timedelta(weeks=SPEED_WEEKS)
        candidates = [e for e, brisk in efforts if lookback <= e.day <= day and (e.day >= cut or brisk)]
        candidates += [e for e in manual if lookback <= e.day <= day]
        anchor = _pick_anchor([e for e in candidates if e.activity_id not in excluded], day, hr_max)
        out.append(round(_level_at(samples, anchor, day)["vdot"], 1) if anchor else None)
    return out


def _confidence(age_weeks: float, n_current: int, n_anchor: int, spread: float | None, aerobic: float | None) -> str:
    """high: recent race, or race time less than 6 months old and efficiency measured on enough
    steady runs on both sides; low: race time more than 6 months old without measurable
    efficiency; medium otherwise (including old race time + efficiency: the estimate then rests on
    the efficiency -> MAS assumption, not on a performance)."""
    if age_weeks <= RECENT_RACE_WEEKS:
        return "high"
    old = age_weeks > 2 * RACE_FULL_WEIGHT_WEEKS
    if aerobic is None:
        return "low" if old else "medium"
    if not old and n_current >= HIGH_CONF_RUNS and n_anchor >= HIGH_CONF_RUNS // 2 and spread is not None \
            and spread <= HIGH_CONF_SPREAD:
        return "high"
    return "medium"


def _effort_label(effort: _Effort) -> str:
    """"10 km in 49'08 (name)", with the flat time if the relief matters (≥ 0.5 %)."""
    flat = (f", ≈ {_fmt_time(effort.time_s / effort.flat_factor)} on the flat"
            if abs(effort.flat_factor - 1) >= 0.005 else "")
    return f"{_distance_label(effort.distance_km)} in {_fmt_time(effort.time_s)} ({effort.name}{flat})"


def _flat_note(effort: _Effort) -> str:
    """"On the flat" note of a VDOT when the relief has been corrected."""
    return ", time adjusted to flat" if abs(effort.flat_factor - 1) >= 0.005 else ""


def _distance_label(km: float) -> str:
    return "Half marathon" if km > 21 else f"{km:g} km"


def _fmt_time(seconds: float) -> str:
    h, rest = divmod(round(seconds), 3600)
    m, s = divmod(rest, 60)
    return f"{h}h{m:02d}'{s:02d}" if h else f"{m}'{s:02d}"


def _explain(anchor: _Effort, age_weeks: float, current: float | None, anchor_ref: float | None,
             ratio: float | None, n_current: int, vdot: float, speed: _Effort | None, hr_max: float,
             share: float = 1.0) -> str:
    """Explanation sentences for the interface."""
    ref_hr = round(REF_HR_PCT_MAX * hr_max)
    parts = [(f"Reference race time: {_effort_label(anchor)[0].lower()}{_effort_label(anchor)[1:]} "
             f"on {anchor.day:%d/%m/%Y} (VDOT {anchor.vdot:.1f}{_flat_note(anchor)}), {round(age_weeks)} weeks ago.")]
    if ratio:
        trend = "better than " if ratio > 1.01 else "worse than " if ratio < 0.99 else "the same as "
        parts.append(f"In endurance, at {ref_hr} bpm you run at {fmt_pace_s(1000 / current)}/km versus "
                     f"{fmt_pace_s(1000 / anchor_ref)}/km at the time ({ratio * 100:.0f} %, over {n_current} recent "
                     f"runs): your aerobic efficiency is {trend}at the time of the race.")
    else:
        parts.append("Not enough steady endurance runs with HR to measure aerobic efficiency: "
                     "the race time alone serves as the reference.")
    pct = round(100 * share)
    parts.append(f"Confidence: estimate based {pct} % on this race time as is and {100 - pct} % on this "
                 f"race time corrected by the change in your recent runs (pace at equal HR). A race time (race or major workout, steady near-maximal effort) counts "
                 f"in full for {RACE_FULL_WEIGHT_WEEKS} weeks, then less and less (~1/3 at 6 months, "
                 f"~1/10 at 1 year); a race (tagged as such in Garmin / Strava) less than {RECENT_RACE_WEEKS} weeks old dominates; a segment taken from an interval session never counts.")
    parts.append(f"Retained VDOT: {vdot:.1f} (marathon-oriented estimate: endurance and specific paces).")
    if speed:
        parts.append(f"Recent speed: {_effort_label(speed)[0].lower()}{_effort_label(speed)[1:]} "
                     f"on {speed.day:%d/%m} (VDOT {speed.vdot:.1f}{_flat_note(speed)}).")
    else:
        parts.append("No fast effort in the last 8 weeks: top speed is not measured, "
                     "MAS and threshold workouts will help regain and verify it.")
    return " ".join(parts)
