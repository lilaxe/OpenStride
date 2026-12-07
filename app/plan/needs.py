"""Dose ramp along a phase (Help › Plan, stage 3).

Inside a block, the work per session of a domain rises from the low end to the peak of its dose range;
recovery weeks carry a lighter dose at the same intensity (the taper workouts are fixed or the shortest variant:
no dose window).
"""

from app.plan import tuning
from app.plan.periodization import WeekFrame
from app.workouts.structures import LEVEL_FACTOR, Structure

RECOVERY_DOSE_FACTOR = 0.65  # dose of a recovery week, relative to a load week
WINDOW = 0.2  # half-width of the accepted dose window, as a fraction of the target dose


def _is_load(frame: WeekFrame) -> bool:
    return not (frame.recovery or frame.taper_step is not None or frame.race_week or frame.test)


def week_progress(frame: WeekFrame, frames: list[WeekFrame]) -> float:
    """Position of the week among the load weeks of its phase, in [0, 1] (first = 0, last = 1; a single
    load week = 1). A recovery or test week takes the progress of the previous load week of the phase."""
    load = [f.index for f in frames if f.phase == frame.phase and _is_load(f)]
    if _is_load(frame):
        rank = load.index(frame.index) if frame.index in load else 0
    else:
        rank = sum(1 for i in load if i < frame.index) - 1
        if rank < 0:
            return 0.0
    return 1.0 if len(load) <= 1 else rank / (len(load) - 1)


def dose_factor(frame: WeekFrame) -> float:
    """Multiplier of the dose of the week: 1 for a load week, lighter in a recovery week (the taper workouts are
    fixed or the shortest variant: no dose applies)."""
    if frame.recovery and frame.taper_step is None:
        return tuning.get("recovery_dose_factor")
    return 1.0


def dose_window(structure: Structure, level: str, progress: float, factor: float) -> tuple[float, float]:
    """Accepted dose range (min or km, as the structure's `dose_unit`) around the ramp target."""
    lo, peak = structure.dose_range
    target = LEVEL_FACTOR[level] * (lo + (peak - lo) * progress) * factor
    window = tuning.get("dose_window")
    return target * (1 - window), target * (1 + window)


tuning.provide({"recovery_dose_factor": RECOVERY_DOSE_FACTOR, "dose_window": WINDOW})
