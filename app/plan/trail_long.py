"""Trail long efforts in km-effort (km + D+ / 100, app.plan.effort).

Size: the long run climbs a Koop ladder (+20 % steps while far from the cap, then +10 %, then +5 %), one long effort
near the current maximum every other build week (the others at LIGHT_SHARE of it). It is capped by a share of the week,
by the longest duration of the category (app.plan.trail_goals longest_hours, counted at the easy speed: fatigue and
fuelling follow the duration) and, from S up, by RACE_KM_SHARE of the race distance. Back-to-back weekends (a second day
of B2B_SHARE of the first) come in the last big weeks of the specific block, by category.

Content: a long effort is a distance and a D+ (`outing`). The D+ is the one set for that run (app.plan.load_channels, the
means of its day), it weighs D+ / 100, the distance is the rest. The slope is that of the outing, not of the race: a
flatter outing is longer for the same km-effort. The time is an estimate, the km-effort at the easy speed.

Sources: Koop, "Training Essentials for Ultrarunning" (ladder, back-to-back weekends; longest runs 20-80 % of the race
distance); Uphill Athlete; published 50 km-100 mile plans (proposal S 18-22, S 26-29). Values [assumption].
"""

from dataclasses import dataclass

from app.fitness.vdot import fmt_pace_s
from app.plan import tuning
from app.plan.trail_goals import TRAIL_GOALS, easy_kmh
from app.workouts.intensities import estimation_pace_s, pace_overrides
from app.workouts.library import LIBRARY_BY_ID, b
from app.workouts.render import render_workout

LONG_WEEK_SHARE = 0.65  # long effort: at most this share of the week (back-to-back weekends go beyond)
LIGHT_SHARE = 0.7  # long run of the weeks between two long efforts, share of the current maximum
RECOVERY_SHARE = 0.55  # recovery week
TAPER_SHARES = (0.5, 0.35, 0.25)  # taper weeks, share of the longest effort (dated long runs of D-14 / D-7)
MIN_HOURS = 1.25  # shortest long run, at the easy speed
B2B_SHARE = 0.6  # second day of a back-to-back weekend, share of the first (M: 5 h + 3 h; L: 6 h + 4 h)
LADDER = ((0.6, 1.2), (0.85, 1.1), (1.0, 1.05))  # (share of the cap below which, step factor)
MAX_STEP = 1.2  # largest step: a placed long effort stays within +20 % of the longest one already placed
RACE_KM_SHARE = 0.7  # S and beyond: longest run, share of the race distance
SHORT_CATEGORIES = ("XXS", "XS")  # long runs may cover the race distance: only the duration caps them
MAX_SLOPE_M_KM = 100  # D+ per km of an outing at most (20 % up, 20 % down), unless the race is steeper
KM_STEP = 0.5
tuning.provide({"trail_long_week_share": LONG_WEEK_SHARE, "trail_light_share": LIGHT_SHARE,
                "trail_max_step": MAX_STEP, "trail_b2b_share": B2B_SHARE})


@dataclass(frozen=True)
class Course:
    """What the race sets for the long efforts: the longest distance (None: no limit) and the steepest outing."""

    max_km: float | None = None
    max_slope: float = MAX_SLOPE_M_KM

    @classmethod
    def of(cls, goal: str, distance_km: float | None, gain_m: float | None) -> "Course":
        if not distance_km:
            return cls()
        short = TRAIL_GOALS[goal].category in SHORT_CATEGORIES
        return cls(None if short else RACE_KM_SHARE * distance_km, max(MAX_SLOPE_M_KM, (gain_m or 0) / distance_km))

    def max_effort(self, gain_m: float) -> float:
        """Largest km-effort of an outing with `gain_m` of D+."""
        return float("inf") if self.max_km is None else self.max_km + min(gain_m, self.max_km * self.max_slope) / 100


def outing(effort: float, gain_m: float, course: Course) -> tuple[float, int]:
    """(km, D+) of a long effort of `effort` km-effort asked to climb `gain_m`: less D+ when the outing would be
    steeper than the course allows, shorter when it would be too long."""
    km = max(effort - gain_m / 100, effort / (1 + course.max_slope / 100))
    if course.max_km is not None:
        km = min(km, course.max_km)
    km = max(int(km / KM_STEP + 1e-6), 1) * KM_STEP  # rounded down: the largest step and the caps hold
    return km, int(round(min(gain_m, km * course.max_slope), -1))


def _step(level: float, cap: float) -> float:
    for share, factor in LADDER:
        if level < share * cap:
            return min(level * factor, cap)
    return cap


def long_efforts(goal: str, frames: list, volumes: list, vdot: float, longest_recent: float | None,
                 course: Course | None = None, gains: list | None = None, offset: int = 0) -> list:
    """Km-effort of the long run of each week (None: race week or no volume). `longest_recent`: longest run of the
    last 30 days, in km-effort: the ladder starts from it at week `offset` (weeks elapsed of a plan recomputed; unknown:
    from the first week); `gains`: D+ of each long run (None: flat)."""
    trail, easy, course = TRAIL_GOALS[goal], easy_kmh(vdot), course or Course()
    shortest = MIN_HOURS * easy
    level = max(shortest, longest_recent or 0)
    top = level
    big = False
    start = offset if longest_recent else 0
    out: list = []
    for i, (f, vol) in enumerate(zip(frames, volumes, strict=True)):
        if vol is None or f.race_week:
            out.append(None)
            continue
        cap = max(shortest, min(trail.longest_hours[1] * easy, tuning.get("trail_long_week_share") * vol,
                                course.max_effort((gains[i] if gains else 0) or 0)))
        if f.taper_step is not None:
            effort = top * TAPER_SHARES[min(f.taper_step, len(TAPER_SHARES) - 1)]
        elif f.recovery:
            effort = level * RECOVERY_SHARE
        else:
            big = not big
            if big:  # long effort: next rung of the ladder
                level = _step(level, cap) if i >= start else level
                top = max(top, level)
                effort = level
            else:
                effort = min(level * tuning.get("trail_light_share"), cap)
        out.append(round(max(shortest, effort), 1))
    return out


def back_to_back_weeks(goal: str, frames: list, efforts: list, vdot: float) -> dict[int, float]:
    """Weeks with a back-to-back weekend (week index -> km-effort of the second day): the last long-effort weeks of
    the specific block, as many as the category advises (high end; S: none)."""
    count = TRAIL_GOALS[goal].back_to_back[1] if TRAIL_GOALS[goal].back_to_back[0] else 0
    peaks = [f.index for f, e in zip(frames, efforts, strict=True)
             if e and f.phase == "specific" and not f.recovery and f.taper_step is None and not f.race_week]
    # long efforts are every other build week: keep the weeks holding a local maximum
    local = [g for g in peaks if efforts[g] >= max(efforts[g - 1] or 0, efforts[g + 1] or 0 if g + 1 < len(efforts) else 0)]
    chosen = local[-count:] if count else []
    return {g: round(max(MIN_HOURS * easy_kmh(vdot), efforts[g] * tuning.get("trail_b2b_share")), 1) for g in chosen}


def render(km: float, gain_m: int, vdot: float, second_day: bool = False) -> dict:
    """Long run of `km` with `gain_m` of D+ and as much D- (a loop or an out-and-back): easy, steep climbs hiked; its
    time is the one of its km-effort at the easy speed (`trail_hours`)."""
    seconds = round((km + gain_m / 100) / easy_kmh(vdot) * 3600 * _easy_pace_ratio(vdot))
    label = "Back-to-back, day 2" if second_day else "Trail long run"
    w = {
        **LIBRARY_BY_ID["long-trail"],
        "id": "trail-b2b" if second_day else "trail-long",
        "name": f"{label} {km:g} km",
        "description": ("Second day on tired legs: easy, steady, the same gear and food as the race."
                        if second_day else
                        "Set by its km and its D+, on the most race-like terrain available: easy (HR zone 1-2), steep "
                        "climbs hiked, eat and drink as on race day."),
        "blocks": [b("easy", m=km * 1000, label="Easy")],
    }
    out = render_workout(w, vdot)
    _on_terrain(out["blocks"], seconds)
    out.update(total_km=km, total_s=seconds, total_text=f"≈ {_fmt_h(seconds)} · {km:g} km",
               trail_hours=round(seconds / 3600, 2), gain_m=gain_m, descent_m=gain_m)
    return out


def _easy_pace_ratio(vdot: float) -> float:
    """Easy pace set in the Tuning tab / the usual one (1: not changed)."""
    tuned = estimation_pace_s(vdot, "easy")
    with tuning.using(None), pace_overrides(None):
        return tuned / estimation_pace_s(vdot, "easy")


def _on_terrain(blocks: list[dict], seconds: float) -> None:
    """Time and pace of the steps on the terrain: they cover the same distance in `seconds` in all, so each km takes
    proportionally longer than on the flat."""
    flat_s = sum(blk["total_s"] for blk in blocks)
    if not flat_s or seconds <= flat_s:
        return
    scale = seconds / flat_s
    for blk in blocks:
        for key in ("rep_s", "rec_s", "set_rec_s", "total_s"):
            blk[key] = round(blk[key] * scale)
        if blk.get("pace_fast_s"):
            old = f"{fmt_pace_s(blk['pace_fast_s'])}-{fmt_pace_s(blk['pace_slow_s'])}"
            blk["pace_fast_s"], blk["pace_slow_s"] = round(blk["pace_fast_s"] * scale), round(blk["pace_slow_s"] * scale)
            new = f"{fmt_pace_s(blk['pace_fast_s'])}-{fmt_pace_s(blk['pace_slow_s'])}"
            blk["text"], blk["short"] = blk["text"].replace(old, new), blk["short"].replace(old, new)


def _fmt_h(seconds: float) -> str:
    minutes = round(seconds / 300) * 5
    return f"{minutes // 60} h {minutes % 60:02d}" if minutes >= 60 else f"{minutes} min"
