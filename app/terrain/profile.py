"""Terrain profile: the places where the athlete can climb, and on which weekdays (model, defaults, validation).

A profile is a plain dict, stored as JSON (app.terrain.store):
- `scenario`: starting point chosen in the card (SCENARIOS), None until the terrain is described;
- `days`: places of each weekday ("0" = Monday ... "6" = Sunday), a list among MEANS; an empty day is a flat day, without
  any D+:
  - `nature`: hilly routes, trails or roads with climbs along the way: D+ comes while running;
  - `road_hills`: one hill climbed again and again, up and down;
  - `stairs`, `stair_machine`, `treadmill` (inclined);
- `climb_m`: {"nature", "road_hills"}: D+ of the longest climb of the routes, of the hill; None: not told;
- `outing_m`: {"nature", "road_hills", "stairs"}: most D+ of one run there; None: no limit on routes, HILL_REPEATS times the
  hill or the stairs;
- `stairs_height_m`: height of one climb of the stairs, or None;
- `treadmill`: {"incline_max_pct"}, or None (not told);
- `trips`: dated mountain trips [{"start", "days", "place", "gain_m"}], `gain_m` for the whole trip.
Not described: hilly routes every day (every trail workout can be placed any day). Profiles of earlier versions are read
(`_earlier`): one climb and one weekend limit for all places.
"""

from datetime import date

MEANS = ("nature", "road_hills", "stairs", "treadmill", "stair_machine")
MEANS_LABELS = {"nature": "Hilly loop", "road_hills": "One hill, up and down",
                "stairs": "Stairs", "treadmill": "Inclined treadmill", "stair_machine": "Stair machine"}
OUTDOOR = ("nature", "road_hills")
LONG_PLACES = (*OUTDOOR, "stairs")  # a long run can climb there
WEEKDAYS = tuple(str(d) for d in range(7))
# starting points: places of the weekdays, of the weekend
SCENARIOS = {
    "mountain": {"label": "Mountains", "hint": "climbs at the door", "week": ("nature",), "weekend": ("nature",)},
    "hills": {"label": "Hills nearby", "hint": "one hill in the week, hilly loops at the weekend", "week": ("road_hills",), "weekend": ("nature",)},
    "city": {"label": "City or plain", "hint": "stairs in the week, one hill at the weekend", "week": ("stairs",), "weekend": ("road_hills",)},
}
RETIRED_FIELDS = ("stair_machine", "longest_climb", "longest_climb_m", "weekend_gain_m", "road_hills")
RETIRED_MEANS = ("flat",)

# bounds of the entered values
CLIMB_M = (5, 3000)
CLIMB_RATE_M_H = 900  # hard uphill running (app.plan.terrain.SLOPE_RATE_M_H)
HILL_CLIMB_M = 40  # hill of unknown height [assumption]
STAIRS_CLIMB_M = 20  # stairs of unknown height [assumption]
HILL_REPEATS = 10  # ups and downs of a hill or stairs in one run, unless its limit is given [assumption]
OUTING_M = (0, 5000)
STAIRS_HEIGHT_M = (3, 500)
TREADMILL_INCLINE_PCT = (0, 40)
TRIP_DAYS = (1, 7)
TRIP_GAIN_M = (0, 15000)
TRIP_PLACE_CHARS = 60
MAX_TRIPS = 20


def scenario_days(key: str) -> dict:
    """Places of each weekday of a scenario."""
    s = SCENARIOS[key]
    return {d: list(s["weekend"] if int(d) >= 5 else s["week"]) for d in WEEKDAYS}


def default_profile() -> dict:
    """Not described: hilly routes every day, nothing else known."""
    return {"scenario": None, "days": scenario_days("mountain"), "climb_m": dict.fromkeys(OUTDOOR), "outing_m": dict.fromkeys(LONG_PLACES),
            "stairs_height_m": None, "treadmill": None, "trips": []}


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
        if str(day) not in WEEKDAYS or not isinstance(means, list) or not all(m in MEANS + RETIRED_MEANS for m in means):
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


def _earlier(raw: dict) -> dict:
    """Fields of an earlier version in the present ones: its longest climb (a duration at first) and the larger of its two
    weekend limits, for each outdoor place it ticks."""
    climb, before = raw.get("longest_climb_m"), raw.get("longest_climb")
    if climb is None and isinstance(before, dict) and isinstance(before.get("duration_s"), (int, float)):
        climb = min(max(round(before["duration_s"] * CLIMB_RATE_M_H / 3600), CLIMB_M[0]), CLIMB_M[1])
    limits = [v for v in raw.get("weekend_gain_m") or [] if isinstance(v, (int, float))]
    ticked = {m for means in (raw.get("days") or {}).values() if isinstance(means, list) for m in means}
    out = {}
    for field, value in (("climb_m", climb), ("outing_m", max(limits, default=None))):
        if value is not None and field not in raw:
            out[field] = {m: value for m in OUTDOOR if m in ticked}
    return out


def _by_place(raw, places: tuple[str, ...], bounds: tuple[float, float], label: str, errors: list[str]) -> dict:
    out = dict.fromkeys(places)
    if not isinstance(raw, dict) or any(k not in places for k in raw):
        errors.append(f"{label}: one value per place is expected")
        return out
    for place, value in raw.items():
        if value is not None:
            out[place] = _number(value, bounds, f"{label}, {MEANS_LABELS[place].lower()}", errors, integer=True)
    return out


def clean(raw) -> tuple[dict, list[str]]:
    """(validated profile, errors): unknown keys are errors, missing keys keep their default."""
    errors: list[str] = []
    out = default_profile()
    if not isinstance(raw, dict):
        return out, ["a terrain profile object is expected"]
    errors += [f"unknown field: {key}" for key in raw if key not in out and key not in RETIRED_FIELDS]
    raw = {**raw, **_earlier(raw)}
    if raw.get("scenario") is not None:
        if raw["scenario"] in SCENARIOS:
            out["scenario"] = raw["scenario"]
        else:
            errors.append(f"scenario: one of {', '.join(SCENARIOS)} is expected")
    if "days" in raw:
        out["days"] = _days(raw["days"], errors)
    if raw.get("road_hills") is False:  # earlier switch: hill workouts refused there
        out["days"] = {d: [m for m in means if m != "road_hills"] for d, means in out["days"].items()}
    if "climb_m" in raw:
        out["climb_m"] = _by_place(raw["climb_m"], OUTDOOR, CLIMB_M, "longest climb", errors)
    if "outing_m" in raw:
        out["outing_m"] = _by_place(raw["outing_m"], LONG_PLACES, OUTING_M, "most D+ in one run", errors)
    if raw.get("stairs_height_m") is not None:
        out["stairs_height_m"] = _number(raw["stairs_height_m"], STAIRS_HEIGHT_M, "stairs height", errors)
    tm = raw.get("treadmill")
    if tm is not None:
        if isinstance(tm, dict):
            inc = _number(tm.get("incline_max_pct", 15), TREADMILL_INCLINE_PCT, "treadmill incline", errors)
            out["treadmill"] = {"incline_max_pct": inc} if inc is not None else None
        else:
            errors.append("treadmill: {incline_max_pct} expected")
    if "trips" in raw:
        out["trips"] = _trips(raw["trips"], errors)
    return out, errors


def is_default(profile: dict) -> bool:
    """Terrain not described; the dated trips are objectives, not terrain."""
    return {**profile, "trips": []} == default_profile()


def place_climb(profile: dict, place: str) -> int | None:
    """D+ of one climb of a place (None: not told, on hilly routes; a hill or stairs then have an assumed height)."""
    if place == "stairs":
        return round(profile.get("stairs_height_m") or STAIRS_CLIMB_M)
    return profile["climb_m"].get(place) or (HILL_CLIMB_M if place == "road_hills" else None)


def place_outing(profile: dict, place: str) -> int | None:
    """Most D+ of one run in a place, None without limit."""
    limit = profile["outing_m"].get(place)
    return HILL_REPEATS * place_climb(profile, place) if limit is None and place != "nature" else limit


def means_of(profile: dict, day: date) -> list[str]:
    """Means available on a date (its weekday)."""
    return profile["days"].get(str(day.weekday()), [])
