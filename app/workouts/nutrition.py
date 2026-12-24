"""Energy and carbohydrate of a run, planned or done (exploration: orders of magnitude, not a diet).

Energy: oxygen cost of the speed (Daniels, the equation behind the VDOT) × time, 20.9 J per ml of oxygen. Hills:
flat cost × the mean of going up and down the same slope (Minetti 2002, running, up to 45 %).
Carbohydrate: share of the energy by intensity (van Loon 2001, 8 trained cyclists: 46 %, 51 % and 76 % at 44, 57 and
72 % of VO2max), all of it at VO2max [assumption]; 4 kcal per gram. The share differs between runners and with meals.
Intake during the run: by duration (Jeukendrup 2014, ACSM; ISSN 2017 for the 70 min).
"""

from app.fitness.vdot import race_time_s, vdot_from_mas
from app.workouts.render import render_block

KCAL_PER_ML_O2 = 20.9 / 4184
KCAL_PER_G = 4
CARB_SHARE = ((0.44, 0.46), (0.57, 0.51), (0.72, 0.76), (1.0, 1.0))  # (share of VO2max, share of the energy)

# Efforts without a pace: share of VO2max held [assumption]
EFFORT_SHARE = {"hill": 0.95, "uphill_z3": 0.8, "uphill_z4": 0.9, "power_hike": 0.7, "stairs": 0.85,
                "downhill": 0.6, "downhill_slow": 0.5}

# (from this duration in minutes, g/h low, g/h high)
INTAKE = ((180, 60, 90), (120, 60, 60), (70, 30, 60))


def carb_share(intensity: float) -> float:
    """Share of the energy from carbohydrate at this share of VO2max, straight lines between the measures."""
    x0, y0 = CARB_SHARE[0]
    if intensity <= x0:
        return y0
    for x1, y1 in CARB_SHARE[1:]:
        if intensity <= x1:
            return y0 + (y1 - y0) * (intensity - x0) / (x1 - x0)
        x0, y0 = x1, y1
    return 1.0


def hill_factor(km: float, gain_m: float) -> float:
    """Cost of a hilly run / cost on the flat: half of the way up, half down, at the mean slope."""
    slope = min(0.45, 2 * gain_m / (km * 1000)) if km else 0.0
    return 1 + (46.3 * slope ** 2 - 30.4 * slope ** 4) / 3.6


def _pieces(blocks: list[dict], vdot: float) -> list[tuple[float, float]]:
    """(seconds, ml of oxygen per kg and minute) of each part of a workout, recoveries included."""
    out = []
    for block in blocks:
        b = render_block({k: v for k, v in block.items() if not k.startswith("pace_")}, vdot)
        n = max(1, int(block.get("sets") or 1)) * max(1, int(block.get("reps") or 1))
        work_s = b["rep_s"] * n if "rep_s" in b else b["total_s"]
        effort = EFFORT_SHARE.get(block["intensity"])
        if effort:
            vo2 = effort * vdot
        elif block.get("pace_fast_s") and block.get("pace_slow_s"):  # paces of the plan: target time included
            pace = (block["pace_fast_s"] + block["pace_slow_s"]) / 2
            vo2 = vdot_from_mas(3600 / pace)
            if block.get("distance_m"):
                work_s = block["distance_m"] / 1000 * pace * n
        else:
            km = b["rep_m"] * n / 1000 if "rep_m" in b else b["total_m"] / 1000
            vo2 = vdot_from_mas(km / work_s * 3600) if work_s else 0
        out.append((work_s, vo2))
        if "rep_s" in b:  # recoveries
            rest_s, rest_m = b["total_s"] - b["rep_s"] * n, b["total_m"] - b["rep_m"] * n
            if rest_s > 0:
                out.append((rest_s, vdot_from_mas(max(4.0, rest_m / rest_s * 3.6))))
    return out


def intake(minutes: float) -> dict | None:
    """Carbohydrate to take during a run of that duration: g per hour and total, None when it is not needed."""
    for start, low, high in INTAKE:
        if minutes >= start:
            return {"per_h": [low, high], "total_g": [int(round(g * minutes / 60, -1)) for g in (low, high)]}
    return None


def estimate(vdot: float, weight_kg: float | None, blocks: list[dict] | None = None, km: float | None = None,
             seconds: float | None = None, gain_m: float = 0) -> dict | None:
    """Energy (kcal), carbohydrate burnt (g) and to take during the run. With the total distance, time and D+ of a hilly
    or steady run, its mean speed is used; otherwise the steps. A flat race without a time: the predicted one.
    None when nothing can be computed; kcal and carbs_g are None without a weight."""
    if km and not seconds and not blocks and not gain_m:
        seconds = race_time_s(vdot, km)
    if km and seconds and (gain_m or not blocks):
        pieces = [(seconds, vdot_from_mas(km / seconds * 3600) * hill_factor(km, gain_m or 0))]
    else:
        pieces = _pieces(blocks or [], vdot)
    total_s = sum(s for s, _ in pieces)
    if not total_s:
        return None
    kcal_kg = carbs_kg = 0.0
    for s, vo2 in pieces:
        energy = max(0.0, vo2) * s / 60 * KCAL_PER_ML_O2
        kcal_kg += energy
        carbs_kg += energy * carb_share(vo2 / vdot) / KCAL_PER_G
    return {"minutes": round(total_s / 60),
            "kcal": int(round(kcal_kg * weight_kg, -1)) if weight_kg else None,
            "carbs_g": 5 * round(carbs_kg * weight_kg / 5) if weight_kg else None,
            "intake": intake(total_s / 60)}
