"""Race attributes of a season (2.0.0, ticket V2-1.2): kind, priority, elevation, target, status.

Pure module: rules and limits shared by the Races service, the API validation and (later) the season and trail
plan modules.
"""

KINDS = ("road", "trail", "other")  # other: triathlon, swim, ride... (no plan)
PRIORITIES = ("A", "B", "C")
STATUSES = ("planned", "done", "dns", "dnf")
TARGET_KINDS = ("time", "finish")

# [assumption] a race climbing 15 m per km or more is a trail (a hilly road race stays under ~10 m/km)
TRAIL_GAIN_PER_KM = 15.0
OTHER_WORDS = ("triathlon", "duathlon", "swimrun", "aquathlon")
# Limits of a planned race (decision 4 of the proposal): beyond, no plan is offered
MAX_DISTANCE_KM = 170.0
MAX_GAIN_M = 10_000.0


def km_effort(distance_km: float | None, gain_m: float | None) -> float | None:
    """ITRA km-effort: km + D+ / 100 (D- ignored); None without a distance."""
    if distance_km is None:
        return None
    return round(distance_km + (gain_m or 0) / 100, 1)


# ITRA categories by km-effort (lower bound included): XXS 0-24, XS 25-44, S 45-74, M 75-114, L 115-154,
# XL 155-209, XXL >= 210
ITRA_CATEGORIES = (("XXL", 210), ("XL", 155), ("L", 115), ("M", 75), ("S", 45), ("XS", 25), ("XXS", 0))


def itra_category(effort: float | None) -> str | None:
    """ITRA category of a km-effort ("L" for 117); None without a value."""
    if effort is None:
        return None
    return next(name for name, low in ITRA_CATEGORIES if effort >= low)


def infer_kind(name: str | None, distance_km: float | None, gain_m: float | None) -> str:
    """Trail when the name says so or the race climbs >= TRAIL_GAIN_PER_KM; other for multisport names;
    road otherwise."""
    lowered = (name or "").lower()
    if any(word in lowered for word in OTHER_WORDS):
        return "other"
    if "trail" in lowered:
        return "trail"
    if distance_km and gain_m is not None and gain_m / distance_km >= TRAIL_GAIN_PER_KM:
        return "trail"
    return "road"


def within_limits(distance_km: float | None, gain_m: float | None) -> bool:
    """Race inside the planned range (170 km, 10,000 m D+)."""
    return (distance_km or 0) <= MAX_DISTANCE_KM and (gain_m or 0) <= MAX_GAIN_M


def road_goal_key(distance_km: float | None) -> str:
    """Road prep goal deduced from the distance: up to 6 km "5k", 12 km "10k", 25 km "half", beyond "marathon"
    (no distance: "10k")."""
    d = distance_km or 10
    if d <= 6:
        return "5k"
    if d <= 12:
        return "10k"
    if d <= 25:
        return "half"
    return "marathon"


def trail_goal_key(distance_km: float | None, gain_m: float | None) -> str:
    """Trail goal of a race: "trail-" + its ITRA category in lower case ("trail-l" for 70 km / 4,700 m)."""
    return f"trail-{(itra_category(km_effort(distance_km or 0, gain_m)) or 'XXS').lower()}"


def goal_key(kind: str | None, distance_km: float | None, gain_m: float | None) -> str | None:
    """Plan goal of a race: road key by distance, trail key by category; None for other sports."""
    if kind == "other":
        return None
    return trail_goal_key(distance_km, gain_m) if kind == "trail" else road_goal_key(distance_km)
