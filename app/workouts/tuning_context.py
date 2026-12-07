"""Overrides of the Tuning tab that apply to the computation in progress (a plan, or its display).

Set by `app.plan.tuning.using`; read by `app.plan.tuning.get` for the plan parameters and here for the
pace zones, which the workout paces (app.workouts.intensities) need below the plan package.

Overrides are a dict: `{key: value}` for the plan parameters, plus the pace zones under ZONES_KEY
and the paces fixed by hand under PACES_KEY.
"""

from contextvars import ContextVar

ZONES_KEY = "pace_zones"  # override: {intensity: [slow bound, fast bound]} in fraction of MAS
PACES_KEY = "pace_fixed"  # override: {intensity: [fast pace, slow pace]} in s/km: a pace chosen by hand, which does not follow the MAS

ACTIVE: ContextVar[dict | None] = ContextVar("plan_tuning", default=None)


def pace_zone(key: str, default: tuple[float, float]) -> tuple[float, float]:
    """Range (slow, fast) in fraction of MAS of an intensity for the plan being computed."""
    zone = ((ACTIVE.get() or {}).get(ZONES_KEY) or {}).get(key)
    return (zone[0], zone[1]) if zone else default


def fixed_paces() -> dict[str, tuple[float, float]]:
    """Paces (fast, slow, s/km) chosen by hand in the Tuning tab for the plan being computed."""
    paces = (ACTIVE.get() or {}).get(PACES_KEY) or {}
    return {k: (float(v[0]), float(v[1])) for k, v in paces.items()}


def pace_signature() -> tuple | None:
    """Hashable form of the tuned zones (key of the caches that depend on the paces)."""
    zones = (ACTIVE.get() or {}).get(ZONES_KEY)
    return tuple(sorted((k, tuple(v)) for k, v in zones.items())) if zones else None
