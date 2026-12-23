"""Formatting of a workout for a reference VO2: target paces per block,
readable text, estimated total distance and duration.

A block = `sets` sets of `reps` repetitions of an effort (distance OR duration) at an
intensity, with a recovery between repetitions and another between sets:
    {"label", "sets", "reps", "distance_m" | "duration_s", "intensity", "pct_mas",
     "recovery_s" | "recovery_m", "recovery_kind": jog|walk|static,
     "set_recovery_s", "note", "rpe"}
"rpe" ("1-2"): block run by feel, without a target pace; the intensity is only used to estimate
the time.
"""

from typing import NamedTuple

from app.fitness.laps import EASY_INTENSITIES  # planned blocks that are not work (single definition)
from app.fitness.vdot import fmt_pace_s
from app.workouts import tuning_context
from app.workouts.intensities import (
    INTENSITIES,
    RACE_SPREAD,
    has_override,
    override_signature,
    WALK_PACE_S,
    estimation_pace_s,
    pace_range_s,
)

RECOVERY_KINDS = {"jog": "jog", "walk": "walk", "static": "standing"}


class RacePace(NamedTuple):
    """Race pace imposed (s/km) on the blocks of a race intensity ("half", "marathon"...)
    instead of its % MAS range: target-time pace, or the pace of the plan week that
    rises towards it (app.fitness.endurance). For the marathon, "mp_offset" blocks are also derived from it."""

    intensity: str
    pace_s: float

    def applies(self, key: str, family: str) -> bool:
        return key == self.intensity or (self.intensity == "marathon" and family == "mp_offset")


def fmt_duration(seconds: float) -> str:
    """Readable duration: 45 s, 12 min, 12 min 30, 1 h 05."""
    seconds = round(seconds)
    if seconds < 60:
        return f"{seconds} s"
    m, s = divmod(seconds, 60)
    if m < 60:
        return f"{m} min" if s == 0 else f"{m} min {s:02d}"
    h, m = divmod(m, 60)
    return f"{h} h {m:02d}"


def fmt_clock(seconds: float) -> str:
    """Time of a repetition: 1:15, 11:04, 1:02:30."""
    seconds = round(seconds)
    m, s = divmod(seconds, 60)
    if m < 60:
        return f"{m}:{s:02d}"
    h, m = divmod(m, 60)
    return f"{h}:{m:02d}:{s:02d}"


def fmt_distance(meters: float) -> str:
    """Round kilometres in km (8 km), long distances to the 100 m in km (13.5 km), otherwise in
    metres (1600 m) as on a track."""
    meters = round(meters)
    if meters >= 1000 and meters % 1000 == 0:
        return f"{meters // 1000} km"
    if meters >= 5000 and meters % 100 == 0:
        return f"{meters / 1000:g} km"
    return f"{meters} m"


def _effort_text(block: dict) -> str:
    """Effort of a repetition: distance or duration."""
    if block.get("distance_m"):
        return fmt_distance(block["distance_m"])
    return fmt_duration(block.get("duration_s") or 0)


def _intensity_text(block: dict, pace: tuple[float, float] | None) -> str:
    """Intensity label, with the pace range when it is known."""
    key = block["intensity"]
    label = INTENSITIES[key][0]
    if key == "mas":
        label = f"{block.get('pct_mas') or 100:g} % MAS"
    if pace is None:
        return label
    return f"{label} ({fmt_pace_s(pace[0])}-{fmt_pace_s(pace[1])}/km)"


def _intensity_label(block: dict) -> str:
    """Intensity name without the pace ("100 % MAS", "Threshold")."""
    key = block["intensity"]
    return f"{block.get('pct_mas') or 100:g} % MAS" if key == "mas" else INTENSITIES[key][0]


# Short notation of intensities (plan week by week): race-pace and Daniels based
SHORT_INTENSITY = {
    "recovery": "recup", "easy_low": "Base endur.", "easy": "Aerobic endur.", "aerobic": "VT1", "marathon": "42K",
    "subthreshold": "sub-Thresh.", "mp_strength": "42K−6\"", "half": "21K", "threshold": "Thresh.", "10k": "10K",
    "5k": "5K", "interval": "I", "1500": "1500", "repetition": "R", "yasso": "Yasso", "hill": "hill",
    "fartlek": "fartlek",
}


def fmt_duration_short(seconds: float) -> str:
    """Duration in training notation: 30", 20', 1'30, 1h05."""
    seconds = round(seconds)
    if seconds < 60:
        return f'{seconds}"'
    m, s = divmod(seconds, 60)
    if m < 60:
        return f"{m}'" if s == 0 else f"{m}'{s:02d}"
    h, m = divmod(m, 60)
    return f"{h}h{m:02d}"


def _short_effort(block: dict, pace: tuple[float, float] | None) -> str:
    """"400 m 5K @3:25-3:32", "30" 105 % MAS @3:00-3:05", "20' Base endur. @4:26-4:46"."""
    what = fmt_distance(block["distance_m"]) if block.get("distance_m") else fmt_duration_short(block.get("duration_s") or 0)
    key = block["intensity"]
    label = f"{block.get('pct_mas') or 100:g} % MAS" if key == "mas" else SHORT_INTENSITY.get(key, INTENSITIES[key][0])
    at = f" @{fmt_pace_s(pace[0])}-{fmt_pace_s(pace[1])}" if pace and key != "recovery" else ""
    return f"{what} {label}{at}"


def _recovery_move(vdot: float, kind: str, seconds: float | None, meters: float | None) -> tuple[float, float]:
    """(seconds, metres) of a recovery according to its form (jog / walk / standing)."""
    if kind == "static":
        return seconds or 0, 0
    pace = WALK_PACE_S if kind == "walk" else estimation_pace_s(vdot, "recovery")
    if meters:
        return meters / 1000 * pace, meters
    return seconds or 0, (seconds or 0) / pace * 1000


_blocks: dict[tuple, dict] = {}  # rendered blocks: a plan renders the same ones hundreds of times
MAX_BLOCKS = 20_000


def render_block(block: dict, vdot: float, race_pace: RacePace | None = None) -> dict:
    """_render_block, kept for the same block, level, race pace, entered paces and tuned zones."""
    try:
        key = (tuple(block.items()), vdot, race_pace, override_signature(), tuning_context.pace_signature())
        found = _blocks.get(key)
    except TypeError:  # block with a list or a dict
        return _render_block(block, vdot, race_pace)
    if found is None:
        if len(_blocks) >= MAX_BLOCKS:
            _blocks.clear()
        found = _blocks[key] = _render_block(block, vdot, race_pace)
    return dict(found)


def _render_block(block: dict, vdot: float, race_pace: RacePace | None = None) -> dict:
    """Block with its readable text, its target paces and its totals (time, distance).
    `race_pace`: race pace imposed on its intensity (see RacePace)."""
    sets = max(1, int(block.get("sets") or 1))
    reps = max(1, int(block.get("reps") or 1))
    _, family, param = INTENSITIES[block["intensity"]]
    # entered sector pace (new plan): takes precedence over the target-time pace
    own = has_override("marathon" if family == "mp_offset" else block["intensity"])
    if race_pace and race_pace.applies(block["intensity"], family) and not own:
        center = race_pace.pace_s + (param if family == "mp_offset" else 0)
        pace = (center * (1 - RACE_SPREAD), center * (1 + RACE_SPREAD))
        est_pace = center
    else:
        pace = pace_range_s(vdot, block["intensity"], block.get("pct_mas"))
        est_pace = estimation_pace_s(vdot, block["intensity"], block.get("pct_mas"))

    if block.get("distance_m"):
        rep_m = block["distance_m"]
        rep_s = rep_m / 1000 * est_pace
        rep_time_txt = None
        if pace:
            lo, hi = rep_m / 1000 * pace[0], rep_m / 1000 * pace[1]
            rep_time_txt = fmt_clock(lo) if round(lo) == round(hi) else f"{fmt_clock(lo)}-{fmt_clock(hi)}"
    else:
        rep_s = block.get("duration_s") or 0
        rep_m = rep_s / est_pace * 1000
        rep_time_txt = None

    kind = block.get("recovery_kind") or "jog"
    rec_s, rec_m = _recovery_move(vdot, kind, block.get("recovery_s"), block.get("recovery_m"))
    set_rec_s, set_rec_m = _recovery_move(vdot, "jog", block.get("set_recovery_s"), None)

    n_rec = sets * (reps - 1)
    total_s = sets * reps * rep_s + n_rec * rec_s + (sets - 1) * set_rec_s
    total_m = sets * reps * rep_m + n_rec * rec_m + (sets - 1) * set_rec_m

    # km at the effort intensity (work): warm-up, cool-down, recoveries and easy blocks excluded
    is_work = block.get("label") not in ("Warm-up", "Cool-down") and block["intensity"] not in EASY_INTENSITIES
    work_m = sets * reps * rep_m if is_work else 0.0

    if block.get("rpe"):
        # easy run by feel: no target pace, time estimated from the % MAS range
        est = fmt_duration(round(total_s / 60) * 60)
        return {
            **block,
            "text": f"{_effort_text(block)} RPE {block['rpe']} (≈ {est}, pace by feel)",
            "short": f"{_effort_text(block)} RPE {block['rpe']} ≈ {fmt_duration_short(round(total_s / 60) * 60)}",
            "pace_fast_s": None,
            "pace_slow_s": None,
            "total_s": round(total_s),
            "total_m": round(total_m),
            "work_m": round(work_m),
        }

    effort = f"{_effort_text(block)} {_intensity_text(block, pace)}"
    if rep_time_txt and reps * sets > 1:
        effort += f" — {rep_time_txt} per repetition"
    if reps > 1:
        effort = f"{reps} × {effort}"
        if rec_s or rec_m:
            amount = fmt_distance(block["recovery_m"]) if block.get("recovery_m") else fmt_duration(rec_s)
            effort += f", recovery {amount} {RECOVERY_KINDS.get(kind, kind)}"
    if sets > 1:
        effort = f"{sets} sets of [{effort}]"
        if block.get("set_recovery_s"):
            effort += f", {fmt_duration(block['set_recovery_s'])} jog between sets"

    # short notation (plan): "2 × (10 × 30" 105 % MAS @3:00-3:05, r 30"), 3' between sets"
    short = _short_effort(block, pace)
    if reps > 1:
        short = f"{reps} × {short}"
        if rec_s or rec_m:
            amount = fmt_distance(block["recovery_m"]) if block.get("recovery_m") else fmt_duration_short(rec_s)
            short += f", r {amount}" + ("" if kind == "jog" else f" {RECOVERY_KINDS.get(kind, kind)}")
    if sets > 1:
        short = f"{sets} × ({short})"
        if block.get("set_recovery_s"):
            short += f", {fmt_duration_short(block['set_recovery_s'])} between sets"

    return {
        **block,
        "text": effort,
        "short": short,
        # one repetition, its recovery and the recovery between sets (workout flow, app.plan.sessions.flow)
        "rep_s": round(rep_s), "rep_m": round(rep_m), "rec_s": round(rec_s), "rec_m": round(rec_m),
        "set_rec_s": round(set_rec_s), "set_rec_m": round(set_rec_m),
        "intensity_label": _intensity_label(block),
        "pace_fast_s": round(pace[0]) if pace else None,
        "pace_slow_s": round(pace[1]) if pace else None,
        "total_s": round(total_s),
        "total_m": round(total_m),
        "work_m": round(work_m),
    }


def render_workout(workout: dict, vdot: float, race_pace: RacePace | None = None) -> dict:
    """Full workout rendered for a VDOT: blocks, totals and summary text."""
    blocks = [render_block(b, vdot, race_pace) for b in workout["blocks"]]
    total_s = sum(b["total_s"] for b in blocks)
    total_m = sum(b["total_m"] for b in blocks)
    work_m = sum(b.get("work_m", 0) for b in blocks)
    return {
        **workout,
        "blocks": blocks,
        "total_s": total_s,
        "total_km": round(total_m / 1000, 1),
        "work_km": round(work_m / 1000, 1),
        "total_text": f"≈ {fmt_duration(round(total_s / 60) * 60)} · {total_m / 1000:.1f} km",
        "intensities": sorted({b["intensity"] for b in workout["blocks"]}),
    }
