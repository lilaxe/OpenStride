"""Level of the runner read on the last runs: nothing to choose, no race needed. It is the level of the whole application
(app.fitness.cache.fitness_reference); the reference race of app.fitness.aerobic_fitness only serves without enough heart
rate data.

1. The last RUNS road runs with a usable heart rate, at most MAX_AGE_WEEKS old. A race is one run among them: a GPS
   error or a wrong detection moves the level very little.
2. In each run, the steady blocks of BLOCK_S (even pace, stable HR, warm-up left out), races and intervals included;
   without a stored stream, the whole run if it is neither intervals nor too short.
3. Each block gives a VO2max: VO2 reserve used ≈ heart rate reserve used (Swain et al. 1998).
   Use the preceding week's resting HR and the same running cost as the 28-day indicator.
   Pace adjusted to flat and to the neutral temperature.
4. Run = average of its blocks, the hard ones weighing more (shorter extrapolation up to the maximum).
   Level = weighted quantile of the runs, the recent and hard ones weighing more (QUANTILES): the good runs, since
   fatigue, wind, heat or stops only lower the reading of a run; cautious: an ordinary run; fast: the best ones.
   [INF] choice of the application.
5. Time since the last run (`detraining`): the cautious bound follows the loss measured on trained runners who stop
   (Coyle et al. 1984: VO2max -7 % after 3 weeks, -16 % after 8), the estimate half of it, the fast bound none. Few runs
   widen the range on both sides.
6. Endurance: HR drift of the last steady long runs (HR / speed, second half against the first, `drift`). Compared with
   DRIFT_REF_PCT, a higher drift lowers the share of MAS held over the half marathon and the marathon by a few points at
   most (`share_shift`); a low drift adds nothing (no race confirms such a gain). [INF]

General rules only, nothing fitted on the races of the runner. Read on the recorded time, distance, HR and elevation: no
value computed by the watch (VO2max, adjusted pace, race predictor). Sensitive to the maximum and resting HR. Accuracy:
scripts/backtest_predictions.py.
"""

import statistics
from dataclasses import dataclass
from datetime import date, timedelta

from sqlalchemy.orm import Session

from app.config import HR_REST
from app.db.models import Activity, ActivityStream
from app.fitness import aerobic_fitness as af
from app.fitness import physio_settings, race_exclusions, stream_rows
from app.fitness.activity_types import WORKOUT_TYPE_INTERVALS
from app.fitness.footing_heat import hr_drift
from app.fitness.vdot import RACE_PCT_MAS, mas_kmh, running_cost, speed_for_cost, vdot_from_mas
from app.wellness.service import resting_hr_at, resting_hr_series

RUNS = 30  # about two months at 4 runs a week
MIN_RUNS = 5  # below, no level
FULL_RUNS = 15  # below, wider range
FEW_RUNS_MARGIN = 0.03  # added on each side with MIN_RUNS or fewer, none from FULL_RUNS
MAX_AGE_WEEKS = 26
AGE_HALF_WEIGHT_DAYS = 56  # a run this old weighs half as much as one of today
# loss of MAS after days without running: nothing for a week, then between these points (days, share)
DETRAINING = ((7, 0.0), (21, 0.07), (56, 0.16))
STALE_DAYS = 14  # beyond, no high confidence; twice that, low
WARM_UP_S = 8 * 60  # HR still rising
BLOCK_S = 5 * 60
MAX_BLOCK_CV = 0.10  # pace per 15 s slices
MAX_HR_SHIFT = 5.0  # bpm between the two halves of a block: beyond, HR has not settled
HRR_RANGE = (0.50, 1.0)  # below, HR says little about the pace
VO2_REST = 3.5
SLICE_S = 15
QUANTILES = (0.50, 0.75, 0.90)  # cautious, estimated, fast
LONG_RUN_S = 75 * 60  # drift: steady runs at least this long...
LONG_RUN_CLIMB_M_PER_KM = 12  # flat enough for the two halves to compare
LONG_RUNS = 6  # ... the latest ones...
MIN_LONG_RUNS = 3  # ... and no correction with fewer
DRIFT_REF_PCT = 5.0  # usual guide: under 5 %, the endurance matches the pace
SHIFT_PER_PCT = {"half": 0.002, "marathon": 0.004}  # share of MAS per point of drift
SHIFT_MAX = {"half": 0.02, "marathon": 0.03}
CHECK_DISTANCES = tuple((km, share) for km, share in RACE_PCT_MAS if 5 <= km < 22)
CHECK_MARGIN = 0.01  # ignore small GPS and rounding differences [INF]


def mas_from_effort(speed_ms: float, hrr: float, *, previous: bool = False) -> float:
    """MAS (km/h) of a runner holding `speed_ms` with the share `hrr` of the heart rate reserve."""
    vo2 = (vdot_from_mas if previous else running_cost)(speed_ms * 3.6)
    maximum = VO2_REST + (vo2 - VO2_REST) / hrr
    return mas_kmh(maximum) if previous else speed_for_cost(maximum)


def _mean(values: list) -> float:
    """Average of a long stream (statistics.mean, exact on fractions, takes most of the time of the level)."""
    return sum(values) / len(values)


def steady_blocks(time_s: list, dist_m: list, hr: list) -> list[tuple[float, float]]:
    """(speed m/s, average HR) of the steady blocks of a stream."""
    blocks, i, n = [], 0, len(time_s)
    while i < n and time_s[i] - time_s[0] < WARM_UP_S:
        i += 1
    while i < n:
        j = i
        while j < n and time_s[j] - time_s[i] < BLOCK_S:
            j += 1
        if j >= n:
            break
        t, d, h = time_s[i:j + 1], dist_m[i:j + 1], [x for x in hr[i:j + 1] if x]
        cv = af.speed_cv(t, d, SLICE_S)
        half = len(h) // 2
        if cv is not None and cv <= MAX_BLOCK_CV and half and len(h) >= 0.9 * len(t) \
                and abs(_mean(h[half:]) - _mean(h[:half])) <= MAX_HR_SHIFT:
            blocks.append(((d[-1] - d[0]) / (t[-1] - t[0]), _mean(h)))
        i = j
    return blocks


def weighted_quantile(pairs: list[tuple[float, float]], q: float) -> float:
    """Quantile `q` of (value, weight) pairs, interpolated between the middles of the weights."""
    pairs = sorted(pairs)
    total, seen, previous = sum(w for _, w in pairs), 0.0, None
    for value, weight in pairs:
        at = (seen + weight / 2) / total
        if at >= q:
            if previous is None:
                return value
            at0, value0 = previous
            return value0 + (value - value0) * (q - at0) / (at - at0)
        seen, previous = seen + weight, (at, value)
    return pairs[-1][0]


def share_shift(key: str, drift_pct: float | None) -> float:
    """Change of the share of MAS held over a distance for a HR drift, 0 or negative; 0 up to 10 km or without a measure."""
    if drift_pct is None or key not in SHIFT_PER_PCT:
        return 0.0
    return round(max(min((DRIFT_REF_PCT - drift_pct) * SHIFT_PER_PCT[key], 0.0), -SHIFT_MAX[key]), 3)


def _is_long(a: Activity) -> bool:
    return a.moving_time_s >= LONG_RUN_S and (a.total_elevation_gain or 0) / (a.distance_m / 1000) <= LONG_RUN_CLIMB_M_PER_KM


def _run_drift(row: ActivityStream | None) -> float | None:
    """HR drift (%) of a long run at a steady pace; None otherwise."""
    streams = af.stream_values(row)
    cv = af.speed_cv(streams[0], streams[1]) if streams else None
    return hr_drift(*streams) if cv is not None and cv <= af.MAX_SPEED_CV else None


def _median_drift(drifts: list[float]) -> float | None:
    return round(statistics.median(drifts), 1) if len(drifts) >= MIN_LONG_RUNS else None


def long_run_drift(runs: list[Activity], rows: dict[int, ActivityStream]) -> tuple[float | None, int]:
    """(median HR drift in %, number of long runs measured) of the latest steady long runs of `runs` (by date)."""
    drifts = []
    for a in reversed(runs):
        if len(drifts) == LONG_RUNS:
            break
        if _is_long(a) and (found := _run_drift(rows.get(a.id))) is not None:
            drifts.append(found)
    return _median_drift(drifts), len(drifts)


def drift_by_day(db: Session, days: list[date]) -> list[float | None]:
    """HR drift of the long runs as `recent_runs_level` reads it on each of `days` (ascending), every run read once."""
    span = timedelta(weeks=MAX_AGE_WEEKS)
    runs = [a for a in af._road_runs(db, days[0] - span, days[-1]) if _is_long(a)]
    rows = {r.activity_id: r for r in stream_rows.prefetch(db, runs)}
    known = [(a.start_date_local.date(), found) for a in runs if (found := _run_drift(rows.get(a.id))) is not None]
    return [_median_drift([v for d, v in known if day - span <= d <= day][-LONG_RUNS:]) for day in days]


def _run_level(a: Activity, row: ActivityStream | None, hr_max: float, heat: dict,
               hr_rest: float, previous: bool) -> tuple[float, float, float] | None:
    """MAS, average share of HR reserve and fastest steady speed in m/s, or None without a usable block."""
    if hr_max <= hr_rest or (a.total_elevation_gain or 0) / (a.distance_m / 1000) > af.MAX_ELEVATION_M_PER_KM:
        return None
    streams = af.stream_values(row)
    if streams and streams[2] and len(streams[0]) == len(streams[1]) == len(streams[2]):
        blocks = steady_blocks(*streams)
    elif a.average_heartrate and a.moving_time_s >= af.MIN_DURATION_S and a.workout_type != WORKOUT_TYPE_INTERVALS:
        blocks = [(a.distance_m / a.moving_time_s, a.average_heartrate)]
    else:
        return None
    flat, points = af.flat_factor_from_stream(a, row), []
    for speed, hr in blocks:
        hrr = (hr - hr_rest) / (hr_max - hr_rest)
        if HRR_RANGE[0] <= hrr <= HRR_RANGE[1] and speed >= af.MIN_SEGMENT_SPEED_MS:
            corrected = af.heat_corrected(speed * flat, a.weather_temp_c, heat)
            points.append((mas_from_effort(corrected, hrr, previous=previous), hrr))
    if not points:
        return None
    weights = [h * h for _, h in points]
    return (sum(m * w for (m, _), w in zip(points, weights, strict=True)) / sum(weights),
            statistics.mean(h for _, h in points), max(speed for speed, _ in blocks))


def detraining(days: int) -> float:
    """Share of the MAS lost at most after `days` without running."""
    if days <= DETRAINING[0][0]:
        return 0.0
    for (d1, v1), (d2, v2) in zip(DETRAINING, DETRAINING[1:], strict=False):
        if days <= d2:
            return v1 + (v2 - v1) * (days - d1) / (d2 - d1)
    return DETRAINING[-1][1]


@dataclass(frozen=True, slots=True)
class RunLevel:
    """MAS read on one run, and its weight before recency."""

    day: date
    mas: float
    weight: float
    hr_rest: float = HR_REST
    rest_source: str = "config"
    activity_id: int | None = None
    peak_ms: float = 0.0


def level_on(levels: list[RunLevel], day: date) -> dict | None:
    """Level of `day` from the runs known then (`levels` by date); None with fewer than MIN_RUNS usable runs."""
    since = day - timedelta(weeks=MAX_AGE_WEEKS)
    used = [x for x in levels if since <= x.day <= day][-RUNS:]
    if len(used) < MIN_RUNS:
        return None
    pairs = [(x.mas, x.weight * 0.5 ** ((day - x.day).days / AGE_HALF_WEIGHT_DAYS)) for x in used]
    low, mid, high = (weighted_quantile(pairs, q) for q in QUANTILES)
    idle = (day - used[-1].day).days
    loss = detraining(idle)
    margin = FEW_RUNS_MARGIN * min(max((FULL_RUNS - len(used)) / (FULL_RUNS - MIN_RUNS), 0.0), 1.0)
    confidence = ("low" if idle > 2 * STALE_DAYS or len(used) < 2 * MIN_RUNS else
                  "high" if idle <= STALE_DAYS and len(used) >= FULL_RUNS else "medium")
    return {"mas": round(mid * (1 - loss / 2), 2), "mas_low": round(low * (1 - loss) * (1 - margin), 2),
            "mas_high": round(high * (1 + margin), 2), "runs_used": len(used), "from": used[0].day.isoformat(),
            "to": used[-1].day.isoformat(), "idle_days": idle, "loss_pct": round(100 * loss / 2, 1),
            "confidence": confidence}


def _levels(db: Session, runs: list[Activity], hr_max: float, heat_env: dict | None,
            *, latest: bool = False) -> tuple[list[RunLevel], dict[int, ActivityStream], bool]:
    """Newest first while scanning, so today's level stops after RUNS usable runs, even with gaps."""
    heat = af.personal_heat(heat_env)
    previous = physio_settings.previous_run_model(db)
    fixed = physio_settings.get(db)["hr_rest"]
    resting = [] if fixed or previous else resting_hr_series(db)
    rows = {r.activity_id: r for r in stream_rows.prefetch(db, runs)}
    levels = []
    for a in reversed(runs):
        day = a.start_date_local.date()
        measured = resting_hr_at(resting, day)
        rest = fixed or measured or HR_REST
        if a.average_heartrate and (found := _run_level(a, rows.get(a.id), hr_max, heat, rest, previous)):
            source = "profile" if fixed else "measured" if measured else "config"
            levels.append(RunLevel(day, found[0], found[1] ** 2, rest, source, a.id, found[2]))
            if latest and len(levels) == RUNS:
                break
    return levels[::-1], rows, previous


def run_levels(db: Session, since: date, until: date, heat_env: dict | None = None,
               *, reference_day: date | None = None) -> list[RunLevel]:
    """MAS read on each usable road run between two dates, by date. The curve uses one HR and heat reference."""
    hr_max = af._hr_max(db, reference_day or until)
    if not hr_max:
        return []
    runs = [a for a in af._road_runs(db, since, until) if a.average_heartrate]
    return _levels(db, runs, hr_max, heat_env)[0]


def _faster_effort(levels: list[RunLevel], runs: list[Activity], rows: dict[int, ActivityStream],
                   fast: float, excluded: set[int]) -> dict | None:
    """Flag a sustained performance faster than even the uncalibrated fast estimate at a standard race share.

    Check only the runs that set this estimate. A fast block is a cheap filter before reading a stream again.
    Never award faster training paces from one split. Pauses, GPS and individual endurance can all affect it.
    """
    activities = {a.id: a for a in runs}
    best, ratio = None, 1 + CHECK_MARGIN
    for level in levels:
        if level.activity_id in excluded:
            continue
        a = activities[level.activity_id]
        targets = [(km, share) for km, share in CHECK_DISTANCES
                   if a.distance_m >= km * 1000 and level.peak_ms * 3.6 >= fast * share]
        if not targets or (a.elapsed_time_s or 0) > a.moving_time_s * (1 + CHECK_MARGIN):
            continue
        row = rows.get(a.id)
        if af.flat_factor_from_stream(a, row) < 1:
            continue
        stream = af.stream_values(row)
        for km, share in targets:
            if stream:
                segment = af.best_window(*stream, km * 1000)
                if not segment:
                    continue
                seconds, _, cv, short, intervals = segment
                if intervals or cv is None or cv > af.MAX_EFFORT_CV or short is None or short > af.MAX_EFFORT_SHORT_CV:
                    continue
            elif a.elapsed_time_s and a.distance_m <= km * 1000 * (1 + CHECK_MARGIN):
                seconds = a.elapsed_time_s  # whole elapsed time, including any stops
            else:
                continue
            predicted = km * 3600 / (fast * share)
            if seconds > 0 and predicted / seconds > ratio:
                ratio = predicted / seconds
                best = {"date": level.day.isoformat(), "km": km, "seconds": round(seconds), "fast_s": round(predicted)}
    return best


def recent_runs_level(db: Session, today: date, heat_env: dict | None = None) -> dict | None:
    """level_on(today) with the HR drift of the long runs and the heart rates used; None without enough usable runs."""
    since = today - timedelta(weeks=MAX_AGE_WEEKS)
    hr_max = af._hr_max(db, today)
    if not hr_max:
        return None
    runs = af._road_runs(db, since, today)
    levels, rows, previous = _levels(db, runs, hr_max, heat_env, latest=True)
    level = level_on(levels, today)
    if level is None:
        return None
    drift, long_runs = long_run_drift(runs, rows)
    measured = sum(x.rest_source == "measured" for x in levels)
    fixed = levels[-1].hr_rest if levels[-1].rest_source == "profile" else None
    week = None if fixed or previous else resting_hr_at(resting_hr_series(db), today)
    return {**level, "drift_pct": drift, "long_runs": long_runs, "hr_max": round(hr_max),
            **physio_settings.resting_summary([x.hr_rest for x in levels], measured, fixed, week), "previous_model": previous,
            "faster_effort": _faster_effort(levels, runs, rows, level["mas_high"], race_exclusions.get(db))}
