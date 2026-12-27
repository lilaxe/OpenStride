"""Sensitivity of easy runs to temperature: effect of temperature on easy pace and HR.

Easy runs only (app.fitness.run_type: "easy"), on road, of at least MIN_DURATION_S, not very
hilly, with HR and weather (Open-Meteo, see app.weather), over HISTORY_WEEKS:
- Efficiency of an easy run: speed scaled to a reference HR through the heart rate reserve
  (aerobic_fitness.ref_speed, Swain / Karvonen), grade-adjusted pace if the source provides it.
- Fitness / season effect removed: each easy run is compared with the median of the easy runs within
  ±BASELINE_DAYS (excluding itself); the difference in % is the effect of the day, including weather. Without this
  adjustment, summer fitness masks the heat (pace × temperature line almost flat).
- Curve rather than line: median difference per BIN_C °C bin. Neutral zone = contiguous
  bins within NEUTRAL_TOLERANCE_PCT of the best difference (run-to-run noise);
  penalty per °C beyond (heat) and below (cold), regression on the easy runs outside the zone
  and those of the boundary bin.
- Readings: "pace at equal HR" (s/km) and "HR at equal pace" (bpm), from the same difference,
  scaled to the typical easy run (median pace and HR).
- Cardiac drift (Friel, pace / HR decoupling): HR / speed ratio of the 2nd half of the
  easy run over the 1st, from cached streams only (never an API call).

Thresholds and windows chosen by the application: orders of magnitude, not a validated model.
"""

import json
import statistics
from bisect import bisect_left, bisect_right
from collections.abc import Callable
from datetime import date, datetime, timedelta

from sqlalchemy.orm import Session

from app.config import HR_REST
from app.fitness import physio_settings
from app.db.models import Activity, ActivityStream
from app.fitness.activity_types import RUN_TYPES, is_trail
from app.fitness.aerobic_fitness import _hr_max, flat_factor, ref_speed
from app.fitness.run_type import classify_run

HISTORY_WEEKS = 104
MIN_DURATION_S = 20 * 60
MAX_CLIMB_M_PER_KM = 25  # pace adjusted to flat (aerobic_fitness.flat_factor)
REF_HR_PCT_MAX = 0.75  # reference HR of the efficiency (easy run)
BASELINE_DAYS = 21  # fitness window: ±3 weeks (6 weeks around the easy run)
BASELINE_MIN_RUNS = 4
BIN_C = 5
BIN_MIN_RUNS = 5
MIN_RUNS = 20
NEUTRAL_TOLERANCE_PCT = 1.5  # difference from the best (% points) still "without effect"
DRIFT_SKIP_S = 5 * 60  # warm-up excluded from the drift
DRIFT_MIN_S = 25 * 60


def _footings(db: Session, today: date) -> list[Activity]:
    since = datetime.combine(today - timedelta(weeks=HISTORY_WEEKS), datetime.min.time())
    rows = (
        db.query(Activity)
        .filter(Activity.type.in_(RUN_TYPES), Activity.start_date_local >= since,
                Activity.start_date_local < datetime.combine(today + timedelta(days=1), datetime.min.time()))
        .filter(Activity.distance_m > 0, Activity.moving_time_s >= MIN_DURATION_S)
        .filter(Activity.average_heartrate.isnot(None))
        .order_by(Activity.start_date_local)
        .all()
    )
    return [a for a in rows if not is_trail(a) and classify_run(a) == "easy"]


STREAM_BATCH = 500  # ids per IN (...) query, under the SQLite variable limit


def _drift_streams(db: Session, activity_ids: list[int]) -> dict[int, tuple]:
    """(time, distance, HR) JSON of the stored streams of these runs, in one query per batch."""
    found = {}
    for k in range(0, len(activity_ids), STREAM_BATCH):
        found.update({row[0]: row[1:] for row in db.query(
            ActivityStream.activity_id, ActivityStream.time_json, ActivityStream.distance_json,
            ActivityStream.heartrate_json).filter(ActivityStream.activity_id.in_(activity_ids[k:k + STREAM_BATCH]))})
    return found


_drifts: dict[tuple, float | None] = {}  # by content of the stream: two years of streams are not decoded at each call
MAX_DRIFTS = 5000


def _drift(stream: tuple | None) -> float | None:
    """HR / speed decoupling (%): 2nd half vs 1st, warm-up excluded; None without stream."""
    if stream is None or not all(stream):
        return None
    key = tuple((len(s), hash(s)) for s in stream)
    if key not in _drifts:
        if len(_drifts) >= MAX_DRIFTS:
            _drifts.clear()
        _drifts[key] = hr_drift(*(json.loads(s) for s in stream))
    return _drifts[key]


def hr_drift(t: list, d: list, hr: list | None) -> float | None:
    """HR / speed decoupling (%) of a stream (seconds, metres, bpm): 2nd half vs 1st, warm-up excluded."""
    if not hr or len(t) != len(d) or len(t) != len(hr) or not t or t[-1] < DRIFT_MIN_S:
        return None
    start = next((i for i, x in enumerate(t) if x >= DRIFT_SKIP_S), None)
    if start is None:
        return None
    mid_t = (t[start] + t[-1]) / 2
    mid = next(i for i in range(start, len(t)) if t[i] >= mid_t)

    def ratio(i: int, j: int) -> float | None:
        dt, dd = t[j] - t[i], d[j] - d[i]
        beats = [h for h in hr[i:j] if h]
        if dt <= 0 or dd <= 0 or not beats:
            return None
        return sum(beats) / len(beats) / (dd / dt)

    first, second = ratio(start, mid), ratio(mid, len(t) - 1)
    if not first or not second:
        return None
    return round((second / first - 1) * 100, 1)


def _regression(points: list[tuple[float, float]]) -> float | None:
    """Slope (y per °C) of a simple linear regression; None if too few points."""
    if len(points) < BIN_MIN_RUNS:
        return None
    xs, ys = [p[0] for p in points], [p[1] for p in points]
    mx, my = statistics.mean(xs), statistics.mean(ys)
    den = sum((x - mx) ** 2 for x in xs)
    return sum((x - mx) * (y - my) for x, y in zip(xs, ys, strict=True)) / den if den else None


def _hilly(a: Activity) -> bool:
    return (a.total_elevation_gain or 0) / (a.distance_m / 1000) > MAX_CLIMB_M_PER_KM


def without_weather(db: Session, today: date) -> list[Activity]:
    """Easy runs whose weather was never fetched, the most recent first (see app.fitness.heat_weather)."""
    return [a for a in reversed(_footings(db, today)) if a.weather_fetched_at is None and a.weather_temp_c is None
            and a.start_lat is not None and a.start_lng is not None and not _hilly(a)]


def _samples(db: Session, today: date, hr_max: float, hr_rest: float) -> tuple[list[dict], int]:
    """Easy runs with their temperature and efficiency gap to the runs of the same weeks ("residual"), and the
    number of runs left out as too hilly."""
    samples, skipped = [], 0
    for a in _footings(db, today):
        if _hilly(a):
            skipped += 1
            continue
        if a.weather_temp_c is None or a.average_heartrate <= hr_rest + 10:
            continue
        speed = a.distance_m / a.moving_time_s * flat_factor(a)
        samples.append({
            "activity_id": a.id,
            "date": a.start_date_local.date(),
            "name": a.name,
            "distance_km": round(a.distance_m / 1000, 1),
            "temp_c": round(a.weather_temp_c, 1),
            "pace_s_km": 1000 / speed,
            "hr": a.average_heartrate,
            "eff": ref_speed(speed, a.average_heartrate, hr_rest, REF_HR_PCT_MAX * hr_max),
        })
    days = [s["date"].toordinal() for s in samples]  # ascending (_footings): the runs of the same weeks are a slice
    for i, s in enumerate(samples):
        lo, hi = bisect_left(days, days[i] - BASELINE_DAYS), bisect_right(days, days[i] + BASELINE_DAYS)
        near = [o["eff"] for o in samples[lo:hi] if o is not s]
        s["residual"] = s["eff"] / statistics.median(near) - 1 if len(near) >= BASELINE_MIN_RUNS else None
    return [s for s in samples if s["residual"] is not None], skipped


def _bins(samples: list[dict], deltas: Callable[[float], dict]) -> list[dict]:
    """Median effect per temperature bin (bins of BIN_MIN_RUNS runs at least)."""
    lo = int(min(s["temp_c"] for s in samples) // BIN_C * BIN_C)
    bins = []
    for start in range(lo, int(max(s["temp_c"] for s in samples)) + 1, BIN_C):
        group = [s for s in samples if start <= s["temp_c"] < start + BIN_C]
        if len(group) < BIN_MIN_RUNS:
            continue
        r = statistics.median(s["residual"] for s in group)
        drifts = [s["drift_pct"] for s in group if s["drift_pct"] is not None]
        bins.append({
            "from_c": start, "to_c": start + BIN_C, "n": len(group), "residual_pct": round(r * 100, 1), **deltas(r),
            "drift_pct": round(statistics.median(drifts), 1) if len(drifts) >= BIN_MIN_RUNS else None,
            "drift_n": len(drifts),
        })
    return bins


def _neutral_zone(bins: list[dict]) -> tuple[int, int]:
    """First and last bin of the neutral zone: contiguous bins around the best one, within NEUTRAL_TOLERANCE_PCT."""
    first = last = max(range(len(bins)), key=lambda i: bins[i]["residual_pct"])
    floor = bins[first]["residual_pct"] - NEUTRAL_TOLERANCE_PCT
    while first > 0 and bins[first - 1]["residual_pct"] >= floor and bins[first - 1]["to_c"] == bins[first]["from_c"]:
        first -= 1
    while last < len(bins) - 1 and bins[last + 1]["residual_pct"] >= floor and bins[last + 1]["from_c"] == bins[last]["to_c"]:
        last += 1
    return first, last


def _slopes(samples: list[dict], bins: list[dict], first: int, last: int) -> tuple[float | None, float | None]:
    """Efficiency change per °C above and below the neutral zone; None on a side without data."""
    low, high = bins[first]["from_c"], bins[last]["to_c"]
    warm = cold = None
    if last < len(bins) - 1 and any(s["temp_c"] >= high for s in samples):
        warm = _regression([(s["temp_c"], s["residual"]) for s in samples if s["temp_c"] >= high - BIN_C])
    if first > 0 and any(s["temp_c"] < low for s in samples):
        cold = _regression([(s["temp_c"], s["residual"]) for s in samples if s["temp_c"] < low + BIN_C])
    return warm, cold


def footing_heat(db: Session, today: date | None = None) -> dict:
    """Effect of temperature on easy runs, see the module docstring. Stored weather only: never a network call."""
    today = today or date.today()
    hr_max = _hr_max(db, today)
    if not hr_max:
        return {"available": False, "reason": "Max HR unknown (can be set in the Analysis tab)."}
    hr_rest = physio_settings.get(db)["hr_rest"] or HR_REST
    if hr_rest >= REF_HR_PCT_MAX * hr_max:
        return {"available": False, "reason": "Check resting and maximum HR in Profile."}
    samples, skipped = _samples(db, today, hr_max, hr_rest)
    if len(samples) < MIN_RUNS:
        return {"available": False, "n": len(samples),
                "reason": f"{len(samples)} usable easy runs (HR, weather, comparable fitness): {MIN_RUNS} at least."}

    pace_ref = statistics.median(s["pace_s_km"] for s in samples)
    hr_typ = statistics.median(s["hr"] for s in samples)

    def deltas(r: float) -> dict:
        """Efficiency gap as s/km at equal HR (positive: slower) and bpm at equal pace (positive: higher HR)."""
        loss = 1 / (1 + r) - 1
        return {"pace_delta_s": round(pace_ref * loss, 1), "hr_delta_bpm": round((hr_typ - hr_rest) * loss, 1)}

    streams = _drift_streams(db, [s["activity_id"] for s in samples])
    for s in samples:
        s["drift_pct"] = _drift(streams.get(s["activity_id"]))
    bins = _bins(samples, deltas)
    if not bins:
        return {"available": False, "n": len(samples), "reason": "Not enough easy runs per temperature bin."}

    first, last = _neutral_zone(bins)
    for i, b in enumerate(bins):
        b["neutral"] = first <= i <= last
    warm, cold = _slopes(samples, bins, first, last)
    neutral_drift = [b["drift_pct"] for b in bins if b["neutral"] and b["drift_pct"] is not None]

    def effect(slope: float | None, sign: int) -> dict | None:
        """Slope scaled to "per °C away from the optimum" (positive = penalty)."""
        if slope is None:
            return None
        r = -sign * slope  # efficiency loss per °C away (fraction)
        return {"pct_per_c": round(r * 100, 2), "pace_s_per_c": round(pace_ref * r, 1),
                "hr_bpm_per_c": round((hr_typ - hr_rest) * r, 2)}

    return {
        "available": True,
        "n": len(samples),
        "excluded_hilly": skipped,
        "weeks": HISTORY_WEEKS,
        "pace_ref_s_km": round(pace_ref),
        "hr_typical": round(hr_typ),
        "neutral": {"from_c": bins[first]["from_c"], "to_c": bins[last]["to_c"]},
        "neutral_drift_pct": round(statistics.median(neutral_drift), 1) if neutral_drift else None,
        "heat": effect(warm, +1),
        "cold": effect(cold, -1),
        "bins": bins,
        "runs": [{
            "date": s["date"].isoformat(), "name": s["name"], "distance_km": s["distance_km"],
            "temp_c": s["temp_c"], "residual_pct": round(s["residual"] * 100, 1), **deltas(s["residual"]),
            "drift_pct": s["drift_pct"],
        } for s in samples],
    }
