"""Intensities usable in a workout, converted into pace ranges for a
given reference level (see app.fitness.vdot).

Families:
- "mas_range": fixed range in % of MAS (PACE_PCT_MAS table);
- "mas"   : percentage of MAS chosen per workout (30/30 at 105 %...);
- "yasso": time per 800 m derived from the predicted marathon time;
- "mp_offset": marathon pace shifted by a few s/km (Hansons "strength"); follows the
  target time when there is one (see render_block);
- "effort": no pace displayed (hills); an estimation pace is only used for the
  computation of total distance/duration.

Entered sector paces (SECTORS): the user can fix the pace of an intensity (5 km, 10 km, half,
marathon pace, VT1, aerobic endurance, base endurance, recovery...) instead of the % MAS range:
in the Tuning tab (pace zones, `tuning_context.PACES_KEY`, same data as the % of MAS) or with the `paces`
request parameter. They apply during the rendering of a plan (`pace_overrides` context); MAS, for
its part, is set through the plan's MAS field.
"""

import re
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar

from app.fitness.vdot import PACE_PCT_MAS, fmt_pace_s, pace_s_at_pct_mas, race_time_s
from app.workouts import tuning_context

RACE_SPREAD = 0.01  # +/- 1 % around a precise race pace (target time, Yasso)
MAS_SPREAD = 0.015
# Half pace and threshold: vdot.PACE_PCT_MAS makes them almost coincide (0.83-0.87 / 0.83-0.88).
# Here, the range is split in two: slow half = half pace, centred on the fraction held
# for the half (0.85 in vdot.RACE_PCT_MAS: the centre of the range = target / predicted time pace),
# fast half = threshold.
SEMI_PCT_MAS = PACE_PCT_MAS["half"]
THRESHOLD_PCT_MAS = PACE_PCT_MAS["threshold"]
# Hansons "strength": marathon pace minus 10 s/mile, i.e. about 6 s/km
MP_STRENGTH_OFFSET_S = -6

# key -> (label, family, parameter)
INTENSITIES: dict[str, tuple[str, str, object]] = {
    "recovery": ("Recovery", "mas_range", PACE_PCT_MAS["recovery"]),
    "easy_low": ("Base endurance", "mas_range", PACE_PCT_MAS["easy_low"]),
    "easy": ("Aerobic endurance", "mas_range", PACE_PCT_MAS["easy"]),
    "aerobic": ("VT1", "mas_range", PACE_PCT_MAS["aerobic"]),
    "marathon": ("Marathon pace", "mas_range", PACE_PCT_MAS["marathon"]),
    # "Norwegian" sub-threshold (lactate ~2-3 mmol): between marathon pace and threshold
    "subthreshold": ("Sub-threshold", "mas_range", PACE_PCT_MAS["subthreshold"]),
    "mp_strength": ("Marathon pace − 6 s/km", "mp_offset", MP_STRENGTH_OFFSET_S),
    "half": ("Half marathon pace", "mas_range", SEMI_PCT_MAS),
    "threshold": ("Threshold (T)", "mas_range", THRESHOLD_PCT_MAS),
    "10k": ("10 km pace", "mas_range", PACE_PCT_MAS["10k"]),
    "5k": ("5 km pace", "mas_range", PACE_PCT_MAS["5k"]),
    "interval": ("VO2max (I)", "mas_range", PACE_PCT_MAS["interval"]),
    "1500": ("1500 m pace", "mas_range", PACE_PCT_MAS["1500"]),
    "repetition": ("Speed (R)", "mas_range", PACE_PCT_MAS["repetition"]),
    "mas": ("% MAS", "mas", None),
    "yasso": ("Yasso 800", "yasso", None),
    "hill": ("Hill effort", "effort", "interval"),
    # fartlek by feel: no pace displayed, distances estimated at marathon pace
    "fartlek": ("Fartlek by feel", "effort", "marathon"),
    # trail efforts (V2-3.5): by heart-rate zone or RPE, no pace (a pace means nothing on a climb); the parameter
    # gives the estimation pace of the distance covered: an intensity, or a fixed pace in s/km
    "uphill_z3": ("Uphill, HR zone 3 (race effort)", "effort", "easy_low"),
    "uphill_z4": ("Uphill, HR zone 4-5", "effort", "easy"),
    "power_hike": ("Power hike, HR zone 2-3", "effort", 720),  # 12-15 % grade: ~5 km/h
    "stairs": ("Stairs, RPE 7-8", "effort", 900),
    "downhill": ("Downhill, relaxed, quick cadence", "effort", "marathon"),
    "downhill_slow": ("Downhill, slow and controlled (eccentric)", "effort", 900),
}

# Travel paces (s/km) during recoveries
WALK_PACE_S = 600

# Work sectors whose pace can be entered (intensity key, label), from fastest to
# slowest; a single pace becomes a range of +/- SECTOR_SPREAD
SECTORS = (("5k", "5 km pace"), ("10k", "10 km pace"), ("half", "Half marathon pace"), ("marathon", "Marathon pace"),
           ("aerobic", "VT1"), ("easy", "Aerobic endurance"), ("easy_low", "Base endurance"), ("recovery", "Recovery"))
SECTOR_SPREAD = 0.01
PACE_LIMITS_S = (120, 720)  # 2:00 to 12:00 /km
_PACE_RE = re.compile(r"^(\d{1,2}):([0-5]\d)$")
_overrides: ContextVar[dict[str, tuple[float, float]]] = ContextVar("pace_overrides", default={})


def _parse_pace(text: str) -> float | None:
    m = _PACE_RE.match(text.strip())
    if not m:
        return None
    s = int(m[1]) * 60 + int(m[2])
    return s if PACE_LIMITS_S[0] <= s <= PACE_LIMITS_S[1] else None


def parse_paces(text: str | None) -> dict[str, tuple[float, float]]:
    """"5k=3:35;easy=4:50-5:10" -> {"5k": (3:35 -1 %, 3:35 +1 %), "easy": (290, 310)} (fast
    pace, slow pace, s/km). Unknown sectors and invalid paces ignored."""
    out = {}
    keys = dict(SECTORS)
    for part in (text or "").split(";"):
        key, _, value = part.partition("=")
        key = key.strip()
        if key not in keys:
            continue
        bounds = [_parse_pace(v) for v in value.split("-")]
        if not bounds or None in bounds or len(bounds) > 2:
            continue
        if len(bounds) == 1:
            out[key] = (bounds[0] * (1 - SECTOR_SPREAD), bounds[0] * (1 + SECTOR_SPREAD))
        else:
            out[key] = (min(bounds), max(bounds))
    return out


def format_paces(paces: dict[str, tuple[float, float]]) -> str | None:
    """Inverse of parse_paces (text stored with a plan)."""
    parts = [f"{k}={fmt_pace_s(paces[k][0])}-{fmt_pace_s(paces[k][1])}" for k, _ in SECTORS if k in paces]
    return ";".join(parts) or None


def override_signature() -> tuple:
    """Hashable form of the entered sector paces (key of the caches that depend on the paces)."""
    return tuple(sorted(_overrides.get().items()))


def has_override(key: str) -> bool:
    """Sector pace entered for this intensity (it takes precedence over the target-time pace)."""
    return key in _overrides.get()


@contextmanager
def pace_overrides(paces: dict | None) -> Iterator[None]:
    """Sector paces imposed during the block (rendering of a plan). `paces`: {key: (fast,
    slow)}; None or empty: % MAS ranges."""
    token = _overrides.set({k: tuple(v) for k, v in (paces or {}).items()})
    try:
        yield
    finally:
        _overrides.reset(token)


def sector_table(vdot: float, paces: dict | None) -> list[dict]:
    """Work sectors: pace computed from the level's MAS and possible entered pace."""
    rows = []
    for key, label in SECTORS:
        lo, hi = tuning_context.pace_zone(key, INTENSITIES[key][2])
        own = (paces or {}).get(key)
        rows.append({"key": key, "label": label, "pct_mas": [lo, hi],
                     "pace_fast_s": round(pace_s_at_pct_mas(vdot, hi)), "pace_slow_s": round(pace_s_at_pct_mas(vdot, lo)),
                     "override": [round(own[0]), round(own[1])] if own else None})
    return rows


def pace_range_s(vdot: float, key: str, pct_mas: float | None = None) -> tuple[float, float] | None:
    """(fast pace, slow pace) in s/km, or None for an intensity without a pace."""
    _, family, param = INTENSITIES[key]
    own = _overrides.get().get(key)
    if own:
        return own
    if family == "mas_range":
        lo, hi = tuning_context.pace_zone(key, param)
        return pace_s_at_pct_mas(vdot, hi), pace_s_at_pct_mas(vdot, lo)
    if family == "mas":
        pct = (pct_mas or 100) / 100
        return pace_s_at_pct_mas(vdot, pct * (1 + MAS_SPREAD)), pace_s_at_pct_mas(vdot, pct * (1 - MAS_SPREAD))
    if family == "mp_offset":
        own = _overrides.get().get("marathon")
        lo, hi = tuning_context.pace_zone("marathon", PACE_PCT_MAS["marathon"])
        # pace at the centre of the marathon range (or of the entered marathon pace)
        mp = (sum(own) / 2 if own else pace_s_at_pct_mas(vdot, (lo + hi) / 2)) + param
        return mp * (1 - RACE_SPREAD), mp * (1 + RACE_SPREAD)
    if family == "yasso":
        # Yasso: time per 800 m in min:s = target marathon time in h:min -> s/800 m = t_marathon / 60
        pace = race_time_s(vdot, 42.195) / 60 / 0.8
        return pace * (1 - RACE_SPREAD), pace * (1 + RACE_SPREAD)
    return None


def estimation_pace_s(vdot: float, key: str, pct_mas: float | None = None) -> float:
    """Average pace (s/km) used to estimate distances and durations, including for 'effort'."""
    _, family, param = INTENSITIES[key]
    if family == "effort" and isinstance(param, (int, float)):
        return float(param)  # fixed estimation pace (power hike, stairs)
    if family == "effort":
        key = param
        family = INTENSITIES[key][1]
    own = _overrides.get().get(key)
    if own:
        return sum(own) / 2
    if family == "mas_range":
        # pace at the centre of the % MAS range (= race pace for race ranges),
        # not the average of the two paces, which is slightly slower
        lo, hi = tuning_context.pace_zone(key, INTENSITIES[key][2])
        return pace_s_at_pct_mas(vdot, (lo + hi) / 2)
    fast, slow = pace_range_s(vdot, key, pct_mas)
    return (fast + slow) / 2


def intensity_table(vdot: float) -> list[dict]:
    """All intensities with their pace range, for the reference display."""
    rows = []
    for key, (label, family, _) in INTENSITIES.items():
        if family in ("effort", "yasso"):
            continue
        rng = pace_range_s(vdot, key, 100 if family == "mas" else None)
        rows.append({
            "key": key,
            "label": "MAS (100 %)" if family == "mas" else label,
            "pace_fast_s": round(rng[0]),
            "pace_slow_s": round(rng[1]),
        })
    return rows
