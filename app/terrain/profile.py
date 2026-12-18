"""Terrain profile: model, defaults and validation (2.0.0, V2-4.1, proposal § 4.4).

A profile is a plain dict, stored as JSON (app.terrain.store):
- `days`: means available per weekday ("0" = Monday ... "6" = Sunday), a list among MEANS;
- `longest_climb`: longest continuous climb near home {"duration_s", "grade_pct"}, or None;
- `stairs_height_m`: height of one climb of the usual stairs, or None;
- `treadmill`: {"incline_max_pct", "decline_max_pct"}, or None (no treadmill);
- `stair_machine`: bool;
- `weekend_gain_m`: typical D+ of a weekend outing [low, high], or None;
- `road_hills`: hill sessions on road hills accepted (no: they go to stairs / treadmill, V2-4.6);
- `trips`: dated mountain trips [{"start", "days", "place", "gain_m"}].
The default is "nature terrain every day" (the M3 behaviour: every trail structure can be placed any day).
"""

from datetime import date

MEANS = ("flat", "road_hills", "nature", "stairs", "treadmill", "stair_machine")
MEANS_LABELS = {"flat": "Flat (road, track)", "road_hills": "Road hills", "nature": "Nature trails",
                "stairs": "Stairs", "treadmill": "Treadmill", "stair_machine": "Stair machine"}
WEEKDAYS = tuple(str(d) for d in range(7))

# bounds of the entered values
CLIMB_DURATION_S = (20, 4 * 3600)
CLIMB_GRADE_PCT = (2, 60)
STAIRS_HEIGHT_M = (3, 500)
TREADMILL_INCLINE_PCT = (0, 40)
TREADMILL_DECLINE_PCT = (0, 10)
WEEKEND_GAIN_M = (0, 5000)
TRIP_DAYS = (1, 7)
TRIP_GAIN_M = (0, 15000)
TRIP_PLACE_CHARS = 60
MAX_TRIPS = 20


def default_profile() -> dict:
    """Nature terrain every day, road hills accepted, nothing else known."""
    return {"days": {d: ["nature"] for d in WEEKDAYS}, "longest_climb": None, "stairs_height_m": None,
            "treadmill": None, "stair_machine": False, "weekend_gain_m": None, "road_hills": True, "trips": []}


def _number(value, bounds: tuple[float, float], label: str, errors: list[str], integer: bool = False):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or value != value or value in (float("inf"), float("-inf")):
        errors.append(f"{label}: a number is expected")
        return None
    if not bounds[0] <= value <= bounds[1]:
        errors.append(f"{label}: between {bounds[0]:g} and {bounds[1]:g}")
        return None
    return int(round(value)) if integer else float(value)


def _days(raw, errors: list[str]) -> dict:
    out = default_profile()["days"]
    if not isinstance(raw, dict):
        errors.append("days: one list of means per weekday is expected")
        return out
    for day, means in raw.items():
        if str(day) not in WEEKDAYS or not isinstance(means, list) or not all(m in MEANS for m in means):
            errors.append(f"days: weekday {day}: means among {', '.join(MEANS)} are expected")
            continue
        out[str(day)] = [m for m in MEANS if m in means]  # canonical order, no duplicate
    return out


def _trips(raw, errors: list[str]) -> list[dict]:
    if not isinstance(raw, list):
        errors.append("trips: a list is expected")
        return []
    if len(raw) > MAX_TRIPS:
        errors.append(f"trips: at most {MAX_TRIPS}")
        raw = raw[:MAX_TRIPS]
    out = []
    for i, trip in enumerate(raw, 1):
        if not isinstance(trip, dict):
            errors.append(f"trip {i}: an object is expected")
            continue
        try:
            start = date.fromisoformat(str(trip.get("start")))
        except ValueError:
            errors.append(f"trip {i}: start date YYYY-MM-DD expected")
            continue
        days = _number(trip.get("days"), TRIP_DAYS, f"trip {i} days", errors, integer=True)
        gain = _number(trip.get("gain_m", 0), TRIP_GAIN_M, f"trip {i} D+", errors, integer=True)
        place = str(trip.get("place") or "").strip()[:TRIP_PLACE_CHARS]
        if days is not None and gain is not None:
            out.append({"start": start.isoformat(), "days": days, "place": place, "gain_m": gain})
    return sorted(out, key=lambda t: t["start"])


def clean(raw) -> tuple[dict, list[str]]:
    """(validated profile, errors): unknown keys are errors, missing keys keep their default."""
    errors: list[str] = []
    out = default_profile()
    if not isinstance(raw, dict):
        return out, ["a terrain profile object is expected"]
    for key in raw:
        if key not in out:
            errors.append(f"unknown field: {key}")
    if "days" in raw:
        out["days"] = _days(raw["days"], errors)
    climb = raw.get("longest_climb")
    if climb is not None:
        if isinstance(climb, dict):
            d = _number(climb.get("duration_s"), CLIMB_DURATION_S, "longest climb duration", errors, integer=True)
            g = _number(climb.get("grade_pct"), CLIMB_GRADE_PCT, "longest climb grade", errors)
            out["longest_climb"] = {"duration_s": d, "grade_pct": g} if d is not None and g is not None else None
        else:
            errors.append("longest climb: {duration_s, grade_pct} expected")
    if raw.get("stairs_height_m") is not None:
        out["stairs_height_m"] = _number(raw["stairs_height_m"], STAIRS_HEIGHT_M, "stairs height", errors)
    tm = raw.get("treadmill")
    if tm is not None:
        if isinstance(tm, dict):
            inc = _number(tm.get("incline_max_pct", 15), TREADMILL_INCLINE_PCT, "treadmill incline", errors)
            dec = _number(tm.get("decline_max_pct", 0), TREADMILL_DECLINE_PCT, "treadmill decline", errors)
            out["treadmill"] = {"incline_max_pct": inc, "decline_max_pct": dec} if inc is not None and dec is not None else None
        else:
            errors.append("treadmill: {incline_max_pct, decline_max_pct} expected")
    for key in ("stair_machine", "road_hills"):
        if key in raw:
            if isinstance(raw[key], bool):
                out[key] = raw[key]
            else:
                errors.append(f"{key}: true or false expected")
    wg = raw.get("weekend_gain_m")
    if wg is not None:
        if isinstance(wg, list) and len(wg) == 2:
            lo = _number(wg[0], WEEKEND_GAIN_M, "weekend D+ low", errors, integer=True)
            hi = _number(wg[1], WEEKEND_GAIN_M, "weekend D+ high", errors, integer=True)
            if lo is not None and hi is not None:
                out["weekend_gain_m"] = [min(lo, hi), max(lo, hi)]
        else:
            errors.append("weekend D+: [low, high] expected")
    if "trips" in raw:
        out["trips"] = _trips(raw["trips"], errors)
    return out, errors


def is_default(profile: dict) -> bool:
    """Nature terrain every day and no local data; the dated trips are objectives, not terrain."""
    return {**profile, "trips": []} == default_profile()


def means_of(profile: dict, day: date) -> list[str]:
    """Means available on a date (its weekday)."""
    return profile["days"].get(str(day.weekday()), [])
