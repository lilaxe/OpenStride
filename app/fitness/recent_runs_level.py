"""Level of the runner read on the last runs: nothing to choose, no race needed. It is the level of the whole application
(app.fitness.cache.fitness_reference); the reference race of app.fitness.aerobic_fitness only serves without enough heart
rate data.

1. The last RUNS road runs with a usable heart rate, at most MAX_AGE_WEEKS old. A race is one run among them: a GPS
   error or a wrong detection moves the level very little.
2. In each run, the steady blocks of BLOCK_S (even pace, stable HR, warm-up left out), races and intervals included;
   without a stored stream, the whole run if it is neither intervals nor too short.
3. Each block gives a VO2max: VO2 reserve used = heart rate reserve used (Swain & Leutholtz 1997), VO2 of the pace by
   Daniels' equation, hence a MAS. Pace adjusted to flat and to the neutral temperature.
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
from app.db.models import Activity
from app.fitness import aerobic_fitness as af
from app.fitness import stream_rows
from app.fitness.activity_types import WORKOUT_TYPE_INTERVALS
from app.fitness.footing_heat import hr_drift
from app.fitness.vdot import mas_kmh, vdot_from_mas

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


def mas_from_effort(speed_ms: float, hrr: float) -> float:
    """MAS (km/h) of a runner holding `speed_ms` with the share `hrr` of the heart rate reserve."""
    vo2 = vdot_from_mas(speed_ms * 3.6)
    return mas_kmh(VO2_REST + (vo2 - VO2_REST) / hrr)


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


def long_run_drift(db: Session, runs: list[Activity]) -> tuple[float | None, int]:
    """(median HR drift in %, number of long runs measured) of the latest steady long runs of `runs` (by date)."""
    drifts = []
    for a in reversed(runs):
        if len(drifts) == LONG_RUNS:
            break
        if a.moving_time_s < LONG_RUN_S or (a.total_elevation_gain or 0) / (a.distance_m / 1000) > LONG_RUN_CLIMB_M_PER_KM:
            continue
        streams = af._streams(db, a.id)
        cv = af.speed_cv(streams[0], streams[1]) if streams else None
        if cv is not None and cv <= af.MAX_SPEED_CV and (found := hr_drift(*streams)) is not None:
            drifts.append(found)
    return (round(statistics.median(drifts), 1), len(drifts)) if len(drifts) >= MIN_LONG_RUNS else (None, len(drifts))


def _run_level(a: Activity, db: Session, hr_max: float, heat: dict) -> tuple[float, float] | None:
    """(MAS, average share of the heart rate reserve) of a run; None if nothing usable."""
    if (a.total_elevation_gain or 0) / (a.distance_m / 1000) > af.MAX_ELEVATION_M_PER_KM:
        return None
    streams = af._streams(db, a.id)
    if streams and streams[2] and len(streams[0]) == len(streams[1]) == len(streams[2]):
        blocks = steady_blocks(*streams)
    elif a.average_heartrate and a.moving_time_s >= af.MIN_DURATION_S and a.workout_type != WORKOUT_TYPE_INTERVALS:
        blocks = [(a.distance_m / a.moving_time_s, a.average_heartrate)]
    else:
        return None
    flat, points = af.flat_factor(a, db), []
    for speed, hr in blocks:
        hrr = (hr - HR_REST) / (hr_max - HR_REST)
        if HRR_RANGE[0] <= hrr <= HRR_RANGE[1] and speed >= af.MIN_SEGMENT_SPEED_MS:
            points.append((mas_from_effort(af.heat_corrected(speed * flat, a.weather_temp_c, heat), hrr), hrr))
    if not points:
        return None
    weights = [h * h for _, h in points]
    return (sum(m * w for (m, _), w in zip(points, weights, strict=True)) / sum(weights),
            statistics.mean(h for _, h in points))


def detraining(days: int) -> float:
    """Share of the MAS lost at most after `days` without running."""
    if days <= DETRAINING[0][0]:
        return 0.0
    for (d1, v1), (d2, v2) in zip(DETRAINING, DETRAINING[1:], strict=False):
        if days <= d2:
            return v1 + (v2 - v1) * (days - d1) / (d2 - d1)
    return DETRAINING[-1][1]


@dataclass(frozen=True)
class RunLevel:
    """MAS read on one run, and its weight before recency."""

    day: date
    mas: float
    weight: float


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


def run_levels(db: Session, since: date, until: date, heat_env: dict | None = None) -> list[RunLevel]:
    """MAS read on each usable road run between two dates, by date. `heat_env`: see app.fitness.footing_heat."""
    hr_max = af._hr_max(db)
    if not hr_max or hr_max <= HR_REST:
        return []
    runs = [a for a in af._road_runs(db, since, until) if a.average_heartrate]
    loaded = stream_rows.prefetch(db, runs)  # noqa: F841 (kept alive while the loop reads the streams)
    heat = af.personal_heat(heat_env)
    return [RunLevel(a.start_date_local.date(), found[0], found[1] ** 2)
            for a in runs if (found := _run_level(a, db, hr_max, heat))]


def recent_runs_level(db: Session, today: date, heat_env: dict | None = None) -> dict | None:
    """level_on(today) with the HR drift of the long runs and the heart rates used; None without enough usable runs."""
    since = today - timedelta(weeks=MAX_AGE_WEEKS)
    level = level_on(run_levels(db, since, today, heat_env), today)
    if level is None:
        return None
    drift, long_runs = long_run_drift(db, af._road_runs(db, since, today))
    return {**level, "drift_pct": drift, "long_runs": long_runs, "hr_max": round(af._hr_max(db)), "hr_rest": HR_REST}
