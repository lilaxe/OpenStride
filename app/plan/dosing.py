"""Dosing of the workout structures (Help › Plan, stages 4-5) and load index B.

A structure (`app.workouts.structures`) gives the format; the dose (rep length x number of reps) is
solved here from the domain's dose range, the level and the athlete's pace. The variants returned
form a ladder of sizes per structure; the plan draws among them by km budget and rotates on the
structures (`Rotation`, `app.plan.sessions`), so a workout is sized to its budget instead of being a
fixed library entry.

Load index B: cost of a session in "min-eq" (minutes at threshold pace), all blocks counted
(warm-up, cool-down, active recoveries) and weighted by (speed / threshold speed)^LOAD_EXPONENT.
It measures cost, not benefit: the benefit is carried by the domain (valid rep lengths and dose).
"""

from collections.abc import Callable
from functools import lru_cache

from app.plan import tuning
from app.workouts.intensities import INTENSITIES, estimation_pace_s, override_signature
from app.workouts.library import LEVELS, b, cd, wu
from app.workouts.render import fmt_distance, fmt_duration
from app.workouts.structures import LEVEL_FACTOR, STRUCTURES, Structure

REF_VDOT = 50.0  # reference level of the ladder when the caller gives none
VDOT_STEP = 2.0  # the ladder is computed per level bucket (paces vary little within it)

# Load index B
LOAD_EXPONENT = 4  # assumption: running fatigue rises faster than speed above threshold
QUALITY_MIN_PCT = 0.75  # blocks at marathon pace or faster make the "quality B"


def _vdot_bucket(vdot: float | None) -> float:
    return round((vdot or REF_VDOT) / VDOT_STEP) * VDOT_STEP


def _rep_s(structure: Structure, rep: int, vdot: float) -> float:
    if structure.rep_type == "time":
        return float(rep)
    return rep / 1000 * estimation_pace_s(vdot, structure.intensity, structure.pct_mas)


def _min_level(structure: Structure, rep: int) -> str:
    """Minimum level of the workout: the structure's, raised by the rep length (long reps)."""
    level = structure.level
    for threshold, required in structure.min_level_by_rep:
        if rep >= threshold and LEVELS.index(required) > LEVELS.index(level):
            level = required
    return level


def _rep_text(structure: Structure, rep: int) -> str:
    return fmt_distance(rep) if structure.rep_type == "distance" else fmt_duration(rep)


def _has_sets(structure: Structure) -> bool:
    return structure.sets_range[1] > 1


def _recovery(structure: Structure, rep: int, rep_s: float, n: int) -> int:
    """Recovery (s) between the reps: by rep length if the structure says so, else its rule."""
    if structure.recovery_by_rep:
        return [sec for threshold, sec in structure.recovery_by_rep if rep >= threshold][-1]
    return structure.recovery(rep_s, n)


def _variant(structure: Structure, n: int, rep: int, rec_s: int, level: str, sets: int = 1) -> dict:
    multi = n > 1 or sets > 1
    block = b(structure.intensity, reps=n, sets=sets, rec=rec_s if multi else None,
              set_rec=structure.set_recovery_s if sets > 1 else None, pct=structure.pct_mas,
              note=structure.note, label=structure.name[:1].upper() + structure.name[1:],
              **({"m": rep} if structure.rep_type == "distance" else {"s": rep}))
    shape = f"{sets}x{n}x{rep}" if _has_sets(structure) else f"{n}x{rep}"
    count = f"{sets} × {n}" if sets > 1 else f"{n}"
    return {
        "id": f"{structure.id}:{shape}",
        "structure": structure.id,
        "domain": structure.domain,
        # continuous effort (one rep, no set): "45 min uphill tempo", not "1 × 45 min"
        "name": (f"{_rep_text(structure, rep)} {structure.name}" if structure.n_range[1] == 1 and sets == 1
                 else f"{count} × {_rep_text(structure, rep)} {structure.name}"),
        "category": structure.category,
        "goals": list(structure.goals),
        "level": level,
        "description": structure.description,
        "benefits": list(structure.benefits),
        "when": structure.when,
        "source": structure.source,
        "blocks": [wu(structure.warmup_min), block, cd()],
        "custom": False,
        "phases": structure.phases,
    }


def dose(structure: Structure, n: int, rep: int, vdot: float, sets: int = 1) -> float:
    """Work of a dosed workout: minutes ("min") or km ("km") at the domain intensity."""
    if structure.dose_unit == "km":
        return sets * n * rep / 1000
    return sets * n * _rep_s(structure, rep, vdot) / 60


def _ladder(structure_id: str, level: str, vdot: float) -> tuple[dict, ...]:
    """Dosed variants of a structure at a level (cached; the key includes the tuned pace zones)."""
    return _ladder_cached(structure_id, level, vdot, tuning.pace_signature(), override_signature())


@lru_cache(maxsize=512)
def _ladder_cached(structure_id: str, level: str, vdot: float, zones: tuple | None,
                   sector_paces: tuple) -> tuple[dict, ...]:
    structure = next(s for s in STRUCTURES if s.id == structure_id)
    factor = LEVEL_FACTOR[level]
    lo, peak = (x * factor for x in structure.dose_range)
    out = []
    for rep in structure.reps:
        rep_s = _rep_s(structure, rep, vdot)
        bounds = structure.rep_s_bounds
        if bounds and not bounds[0] <= rep_s <= bounds[1]:
            continue
        needed = _min_level(structure, rep)
        if LEVELS.index(needed) > LEVELS.index(level):
            continue
        for sets in range(structure.sets_range[0], structure.sets_range[1] + 1):
            for n in range(structure.n_range[0], structure.n_range[1] + 1):
                if lo * 0.999 <= dose(structure, n, rep, vdot, sets) <= peak * 1.001:
                    out.append(_variant(structure, n, rep, _recovery(structure, rep, rep_s, n), needed, sets))
    return tuple(out)


WINDOW_MIN_VARIANTS = 4  # per structure: the window never leaves fewer variants (variety, no repeated workout)
WINDOWED_DOMAINS = frozenset({"threshold", "subthreshold", "mas_long"})  # race-pace domains have their own ramp


def variants(categories: list[str], goal: str, level: str, phase: str | None,
             vdot: float | None = None,
             window_of: Callable[[Structure], tuple[float, float]] | None = None) -> list[dict]:
    """Dosed workouts (library format) of the structures of `categories` valid for the goal, the
    level and the phase (`phase` None: no filter). `window_of`: dose window (min or km) per structure;
    for the windowed domains the ladder is restricted to it (at least WINDOW_MIN_VARIANTS per structure)."""
    v = _vdot_bucket(vdot)
    found: list[dict] = []
    for s in STRUCTURES:
        if s.category in categories and goal in s.goals and (phase is None or phase in s.phases):
            ladder = _ladder(s.id, level, v)
            if window_of is not None and s.domain in WINDOWED_DOMAINS:
                lo, hi = window_of(s)
                kept = [w for w in ladder if lo <= variant_dose(s, w["id"], v) <= hi]
                n_min = tuning.get("window_min_variants")
                if len(kept) < n_min:  # too narrow a window: the closest to its centre complete it
                    centre = (lo + hi) / 2
                    kept = sorted(ladder, key=lambda w: abs(variant_dose(s, w["id"], v) - centre))[:n_min]
                ladder = tuple(kept)
            found += ladder
    return found


def variant_dose(structure: Structure, variant_id: str, vdot: float) -> float:
    """Work (`dose`) of a dosed variant id."""
    n, rep, sets = shape_of(variant_id)
    return dose(structure, n, rep, vdot, sets)


def shape_of(variant_id: str) -> tuple[int, int, int]:
    """(reps per set, rep, sets) of a dosed variant id: "<structure>:<n>x<rep>" or
    "<structure>:<sets>x<n>x<rep>"."""
    parts = [int(x) for x in variant_id.partition(":")[2].split("x")]
    if len(parts) == 3:
        return parts[1], parts[2], parts[0]
    n, rep = parts
    return n, rep, 1


def workout_from_id(workout_id: str | None, vdot: float | None = None) -> dict | None:
    """Library-format workout of a dosed variant id ("thr-time:4x480"), or None (library id, unknown id).
    Recovery of distance reps: from the rep duration at `vdot` (REF_VDOT if not given)."""
    if not workout_id or ":" not in workout_id:
        return None
    sid, _, shape = workout_id.partition(":")
    structure = next((s for s in STRUCTURES if s.id == sid), None)
    try:
        n, rep, sets = shape_of(workout_id)
    except ValueError:
        return None
    if structure is None or (len(shape.split("x")) == 3) != _has_sets(structure):
        return None
    rep_s = _rep_s(structure, rep, vdot or REF_VDOT)
    return _variant(structure, n, rep, _recovery(structure, rep, rep_s, n), _min_level(structure, rep), sets)


# Daniels' caps of the work of one session, in share of the weekly volume (secondary sources, to check in the
# book): T pace 10 %, I pace (long MAS) 8 % and at most 10 km. Soft rule: see `within_weekly_cap`.
# Tuning: threshold_weekly_cap, mas_weekly_cap, mas_weekly_cap_km.
THRESHOLD_CAP_SHARE = 0.10
MAS_CAP_SHARE = 0.08
MAS_CAP_KM = 10.0
CAPPED_DOMAINS = ("threshold", "mas_long")


def _weekly_cap(domain: str, weekly_km: float) -> float:
    """Km of work allowed in one session of this domain (Daniels' caps, see above)."""
    if domain == "threshold":
        return tuning.get("threshold_weekly_cap") * weekly_km
    return min(tuning.get("mas_weekly_cap") * weekly_km, tuning.get("mas_weekly_cap_km"))


def work_km(workout: dict, vdot: float) -> float:
    """Km run at the effort intensity of a dosed workout (recoveries, warm-up and cool-down excluded)."""
    km = 0.0
    for block in workout["blocks"]:
        if block.get("label") in ("Warm-up", "Cool-down") or block["intensity"] in ("recovery", "easy"):
            continue
        effort, _, _ = _block_seconds(block, vdot)
        km += effort / estimation_pace_s(vdot, block["intensity"], block.get("pct_mas")) if effort else 0.0
    return km


def within_weekly_cap(candidates: list[dict], weekly_km: float, vdot: float) -> list[dict]:
    """Dosed workouts whose work respects Daniels' weekly caps; library entries are kept. Soft: if no dosed
    workout of a domain respects the cap (low volume), the one with the least work stays."""
    out: list[dict] = []
    by_domain: dict[str, list[dict]] = {}
    for w in candidates:
        domain = w.get("domain")
        if domain not in CAPPED_DOMAINS:
            out.append(w)
        else:
            by_domain.setdefault(domain, []).append(w)
    for domain, ws in by_domain.items():
        cap = _weekly_cap(domain, weekly_km)
        kept = [w for w in ws if work_km(w, vdot) <= cap]
        out += kept or [min(ws, key=lambda w: work_km(w, vdot))]
    return out


# --- Load index B -----------------------------------------------------------------------------

def _threshold_ref() -> float:
    """Threshold speed in fraction of MAS (centre of the threshold zone, tuned or not): the reference of the load index."""
    return sum(tuning.pace_zone("threshold", INTENSITIES["threshold"][2])) / 2


# Trail efforts (V2-3.5): metabolic cost as a fraction of MAS (HR zone 3 ~ marathon-threshold, zone 4-5 ~ threshold-
# VO2max, power hike zone 2-3, stairs RPE 7-8), not the horizontal speed used to estimate their distance [assumption]
TRAIL_LOAD_PCT = {"uphill_z3": 0.80, "uphill_z4": 0.92, "power_hike": 0.70, "stairs": 0.85, "downhill": 0.75,
                  "downhill_slow": 0.60}


def _pct_mas(key: str, pct_mas: float | None) -> float:
    """Fraction of MAS of an intensity (centre of its range)."""
    if key in TRAIL_LOAD_PCT:
        return TRAIL_LOAD_PCT[key]
    _, family, param = INTENSITIES[key]
    if family == "mas":
        return (pct_mas or 100) / 100
    if family == "mas_range":
        return sum(tuning.pace_zone(key, param)) / 2
    if family == "mp_offset":
        return sum(tuning.pace_zone("marathon", INTENSITIES["marathon"][2])) / 2
    if family == "effort":
        return _pct_mas(param, None)
    return sum(tuning.pace_zone("marathon", INTENSITIES["marathon"][2])) / 2  # yasso: marathon-like effort


def intensity_weight(key: str, pct_mas: float | None = None) -> float:
    """IF^k of an intensity (IF = speed / threshold speed)."""
    return (_pct_mas(key, pct_mas) / _threshold_ref()) ** LOAD_EXPONENT


def _block_seconds(block: dict, vdot: float) -> tuple[float, float, float]:
    """(effort seconds, active recovery seconds, effort fraction of MAS) of a block, all repetitions."""
    sets = max(1, int(block.get("sets") or 1))
    reps = max(1, int(block.get("reps") or 1))
    pace = estimation_pace_s(vdot, block["intensity"], block.get("pct_mas"))
    rep_s = block["duration_s"] if block.get("duration_s") else (block.get("distance_m") or 0) / 1000 * pace
    effort = sets * reps * rep_s
    kind = block.get("recovery_kind") or "jog"
    if kind != "jog":
        return effort, 0.0, _pct_mas(block["intensity"], block.get("pct_mas"))
    rec_each = block.get("recovery_s") or (block.get("recovery_m") or 0) / 1000 * estimation_pace_s(vdot, "recovery")
    recovery = sets * (reps - 1) * rec_each + (sets - 1) * (block.get("set_recovery_s") or 0)
    return effort, recovery, _pct_mas(block["intensity"], block.get("pct_mas"))


def load_index(workout: dict, vdot: float, quality_only: bool = False) -> float:
    """Load index B of a workout (library or rendered format), in min-eq. `quality_only`: only the
    blocks at marathon pace or faster (quality B, for the balance of the week)."""
    total = 0.0
    for block in workout["blocks"]:
        effort, recovery, pct = _block_seconds(block, vdot)
        weight = (pct / _threshold_ref()) ** LOAD_EXPONENT
        if not quality_only or pct >= QUALITY_MIN_PCT:
            total += effort * weight
        if not quality_only:
            total += recovery * intensity_weight("recovery")
    return total / 60


tuning.provide({
    "threshold_weekly_cap": THRESHOLD_CAP_SHARE,
    "mas_weekly_cap": MAS_CAP_SHARE,
    "mas_weekly_cap_km": MAS_CAP_KM,
    "window_min_variants": WINDOW_MIN_VARIANTS,
})
