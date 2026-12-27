"""Running level and training paces: everything derives from MAS.

The level circulates in the application as a "VDOT" index: the VO2 of the MAS according to
Daniels' equation. It allows comparing an estimated VO2max, an entered MAS and a race time;
paces and race times, for their part, are fractions of MAS (tables below).
These fractions are a calibration of the application, not a validated result: Daniels'
predictions had proved optimistic for the marathon (~85 % of MAS).
"""

import math

_VO2_A = 0.000104
_VO2_B = 0.182258
_VO2_C = -4.60

# Pace range per intensity (fraction of MAS, low -> high). Endurance split into
# recovery, base endurance (easy runs), aerobic endurance ("easy":
# warm-ups, long runs, end of development easy runs) and VT1.
PACE_PCT_MAS = {
    "recovery": (0.55, 0.60),
    "easy_low": (0.60, 0.65),
    "easy": (0.65, 0.70),
    "aerobic": (0.70, 0.75),
    "marathon": (0.75, 0.80),
    "subthreshold": (0.80, 0.84),
    "half": (0.84, 0.86),
    "threshold": (0.86, 0.88),
    "10k": (0.88, 0.92),
    "5k": (0.93, 0.97),
    "interval": (0.95, 1.00),
    "1500": (1.00, 1.04),
    "repetition": (1.05, 1.15),
}

# Fraction of MAS held in a race according to the distance (km), interpolated between these points.
# Used both ways: from race time to MAS, from MAS to predicted time.
RACE_PCT_MAS = ((1.5, 1.02), (5.0, 0.95), (10.0, 0.90), (21.0975, 0.85), (42.195, 0.775))

ZONE_LABELS = {
    "recovery": "Recovery",
    "easy": "Aerobic endurance (E)",
    "marathon": "Marathon pace (M)",
    "threshold": "Threshold (T)",
    "interval": "Interval / VO2max (I)",
    "repetition": "Speed (R)",
}


def _race_pct_mas(distance_km: float) -> float:
    """Fraction of MAS held over a distance (interpolation on the log of the distance)."""
    points = RACE_PCT_MAS
    if distance_km <= points[0][0]:
        return points[0][1]
    for (d1, p1), (d2, p2) in zip(points, points[1:], strict=False):
        if distance_km <= d2:
            return p1 + (p2 - p1) * math.log(distance_km / d1) / math.log(d2 / d1)
    return points[-1][1]


def mas_kmh(vdot: float) -> float:
    """MAS (km/h) of a level: inverts the VO2(v) equation."""
    a, b, c = _VO2_A, _VO2_B, _VO2_C - vdot
    velocity_m_min = (-b + math.sqrt(b**2 - 4 * a * c)) / (2 * a)
    return velocity_m_min * 60 / 1000


# Léger's rule (Léger & Mercier 1984): VO2max ≈ 3.5 × MAS (km/h), O2 cost of an "average"
# runner (~0.21 ml/kg/m). Daniels assumes the economy of a trained runner: the same MAS is
# worth less there (MAS 14: Léger 49, Daniels 43.6). The gap reflects running economy.
LEGER_FACTOR = 3.5


def vo2max_leger(mas: float) -> float:
    """VO2max (ml/kg/min) of a MAS according to Léger's rule (average running economy)."""
    return LEGER_FACTOR * mas


def vdot_from_mas(mas: float) -> float:
    """Level of a MAS (km/h): VO2(v) equation applied to this speed."""
    v = mas * 1000 / 60
    return _VO2_C + _VO2_B * v + _VO2_A * v**2


# Submaximal running only. Keep the oxygen cost per km at its 5:00/km value for slower
# paces. The VDOT scale used for plans and races stays the same at every speed.
COST_FLOOR_KMH = 12.0
COST_AT_FLOOR = vdot_from_mas(COST_FLOOR_KMH)


def running_cost(kmh: float) -> float:
    """Oxygen cost of steady running in ml/kg/min."""
    return vdot_from_mas(kmh) if kmh >= COST_FLOOR_KMH else COST_AT_FLOOR * kmh / COST_FLOOR_KMH


def speed_for_cost(cost: float) -> float:
    """Inverse of running_cost, including when the estimated maximum itself is below 12 km/h."""
    return mas_kmh(cost) if cost >= COST_AT_FLOOR else COST_FLOOR_KMH * cost / COST_AT_FLOOR


def compute_vdot(distance_km: float, time_s: float) -> float:
    """Level from a performance (distance + time), via the MAS it implies."""
    speed_kmh = distance_km / (time_s / 3600)
    return vdot_from_mas(speed_kmh / _race_pct_mas(distance_km))


def race_time_s(vdot: float, distance_km: float) -> float:
    """Predicted race time (s) over a distance for a level: inverts compute_vdot."""
    return distance_km / (mas_kmh(vdot) * _race_pct_mas(distance_km)) * 3600


def pace_s_at_pct_mas(vdot: float, pct: float) -> float:
    """Pace (s/km) at a fraction of MAS."""
    return 3600 / (mas_kmh(vdot) * pct)


def fmt_pace(pace_min_km: float) -> str:
    """Pace in decimal min/km -> "m:ss" (4.5 -> "4:30")."""
    # rounding on the total seconds: 4.999 gives "5:00", not "4:60"
    m, s = divmod(round(pace_min_km * 60), 60)
    return f"{m}:{s:02d}"


def fmt_pace_s(pace_s_km: float) -> str:
    return fmt_pace(pace_s_km / 60)


def fmt_pace_range(paces: dict) -> str:
    """Range of a training_paces() zone: "4:29-4:49" (fast-slow)."""
    return f"{fmt_pace(paces['pace_fast_min_km'])}-{fmt_pace(paces['pace_slow_min_km'])}"


def training_paces(vdot: float) -> dict[str, dict]:
    """Pace ranges (min/km) per training zone, for a given level."""
    paces = {}
    for zone, label in ZONE_LABELS.items():
        lo_pct, hi_pct = PACE_PCT_MAS[zone]
        paces[zone] = {
            "label": label,
            "pace_fast_min_km": round(pace_s_at_pct_mas(vdot, hi_pct) / 60, 2),
            "pace_slow_min_km": round(pace_s_at_pct_mas(vdot, lo_pct) / 60, 2),
        }
    return paces
