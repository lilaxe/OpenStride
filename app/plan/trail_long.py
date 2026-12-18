"""Trail long efforts in time (2.0.0, ticket V2-3.3): the long run of a trail plan is set in hours, climbs a Koop
ladder (+20 % steps while far from the cap, then +10 %, then +5 %) capped by the category (app.plan.trail_goals
longest_hours) and by a share of the week, with one long effort near the current maximum every other build week
(the others at LIGHT_SHARE of it), and back-to-back weekends (a second day of B2B_SHARE of the first) in the last
big weeks of the specific block, by category.

Sources: Koop, "Training Essentials for Ultrarunning" (ladder on duration, back-to-back weekends); Uphill Athlete
(long efforts by time); published 50 km-100 mile plans (proposal S 18-22, S 26-29). Values [assumption].

Units: a long run is planned in hours; for the week volume (set in hours, counted in km at the easy speed,
V2-3.2) it weighs its hours at the easy speed (`volume_km`), while the km shown are those of the terrain: hours at
the easy speed slowed by the race profile (1 + D+ per km / 100, the km-effort rule).
"""

from app.fitness.vdot import fmt_pace_s
from app.plan import tuning
from app.plan.trail_goals import TRAIL_GOALS, easy_kmh
from app.workouts.library import LIBRARY_BY_ID, b
from app.workouts.render import render_workout

LONG_WEEK_SHARE = 0.65  # long effort: at most this share of the week's hours (back-to-back weekends go beyond)
LIGHT_SHARE = 0.7  # long run of the weeks between two long efforts, share of the current maximum
RECOVERY_SHARE = 0.55  # recovery week
TAPER_SHARES = (0.5, 0.35, 0.25)  # taper weeks, share of the longest effort (dated long runs of D-14 / D-7)
MIN_HOURS = 1.25
B2B_SHARE = 0.6  # second day of a back-to-back weekend, share of the first (M: 5 h + 3 h; L: 6 h + 4 h)
LADDER = ((0.6, 1.2), (0.85, 1.1), (1.0, 1.05))  # (share of the cap below which, step factor)
MAX_STEP = 1.2  # largest step: a placed long effort stays within +20 % of the longest one already placed
tuning.provide({"trail_long_week_share": LONG_WEEK_SHARE, "trail_light_share": LIGHT_SHARE,
                "trail_max_step": MAX_STEP, "trail_b2b_share": B2B_SHARE})


def terrain_factor(distance_km: float | None, gain_m: float | None) -> float:
    """Slowing of the race profile: 1 + D+ per km / 100 (a km climbing 67 m costs 1.67 km-effort)."""
    if not distance_km or not gain_m:
        return 1.0
    return 1.0 + gain_m / distance_km / 100


def _step(level: float, cap: float) -> float:
    for share, factor in LADDER:
        if level < share * cap:
            return min(level * factor, cap)
    return cap


def long_hours(goal: str, frames: list, volumes: list, vdot: float, longest_recent_km: float | None) -> list:
    """Hours of the long run of each week (None: race week or no volume)."""
    trail = TRAIL_GOALS[goal]
    easy = easy_kmh(vdot)
    level = max(MIN_HOURS, (longest_recent_km or 0) / easy)
    top = level
    big = False
    out: list = []
    for f, vol in zip(frames, volumes, strict=True):
        if vol is None or f.race_week:
            out.append(None)
            continue
        week_h = vol / easy
        cap = max(MIN_HOURS, min(trail.longest_hours[1], tuning.get("trail_long_week_share") * week_h))
        if f.taper_step is not None:
            out.append(round(max(MIN_HOURS, top * TAPER_SHARES[min(f.taper_step, len(TAPER_SHARES) - 1)]), 2))
        elif f.recovery:
            out.append(round(max(MIN_HOURS, level * RECOVERY_SHARE), 2))
        else:
            big = not big
            if big:  # long effort: next rung of the ladder
                level = _step(level, cap)
                top = max(top, level)
                out.append(round(level, 2))
            else:
                out.append(round(max(MIN_HOURS, min(level * tuning.get("trail_light_share"), cap)), 2))
    return out


def back_to_back_weeks(goal: str, frames: list, hours: list) -> dict[int, float]:
    """Weeks with a back-to-back weekend (week index -> hours of the second day): the last long-effort weeks of the
    specific block, as many as the category advises (high end; S: none)."""
    count = TRAIL_GOALS[goal].back_to_back[1] if TRAIL_GOALS[goal].back_to_back[0] else 0
    peaks = [f.index for f, h in zip(frames, hours, strict=True)
             if h and f.phase == "specific" and not f.recovery and f.taper_step is None and not f.race_week]
    # long efforts are every other build week: keep the weeks holding a local maximum
    local = [g for g in peaks if hours[g] >= max(hours[g - 1] or 0, hours[g + 1] or 0 if g + 1 < len(hours) else 0)]
    chosen = local[-count:] if count else []
    return {g: round(max(MIN_HOURS, hours[g] * tuning.get("trail_b2b_share")), 2) for g in chosen}


def render(hours: float, vdot: float, terrain: float, name: str | None = None, second_day: bool = False) -> dict:
    """Long run of `hours`: easy block by time (HR zone 1-2, steep climbs hiked); km of the terrain shown, the
    week volume counted at the easy speed (`volume_km`)."""
    flat_km = hours * easy_kmh(vdot)
    km = round(flat_km / terrain, 1)
    label = "Back-to-back, day 2" if second_day else "Trail long run"
    w = {
        **LIBRARY_BY_ID["long-trail"],
        "id": "trail-b2b" if second_day else "trail-long",
        "name": name or f"{label} {_fmt_h(hours)}",
        "description": ("Second day on tired legs: easy, steady, the same gear and food as the race."
                        if second_day else
                        "Long effort by time, on the most race-like terrain available: easy (HR zone 1-2), steep "
                        "climbs hiked, eat and drink as on race day."),
        "blocks": [b("easy", s=round(hours * 3600), label="Easy, by time")],
    }
    out = render_workout(w, vdot)
    _on_terrain(out["blocks"], km)
    out["total_km"] = km
    out["total_text"] = f"≈ {_fmt_h(hours)} · {km:.1f} km"
    out["volume_km"] = round(flat_km, 1)
    out["trail_hours"] = round(hours, 2)
    return out


def _on_terrain(blocks: list[dict], km: float) -> None:
    """Distance and pace of the steps on the terrain (the km shown, not the flat km of the easy speed): the steps last
    the same time and cover `km` in all, so each km takes proportionally longer."""
    flat_m = sum(blk["total_m"] for blk in blocks)
    if not flat_m or km * 1000 >= flat_m:
        return
    scale = km * 1000 / flat_m
    for blk in blocks:
        for key in ("rep_m", "rec_m", "set_rec_m", "total_m", "work_m"):
            blk[key] = round(blk[key] * scale)
        if blk.get("pace_fast_s"):
            old = f"{fmt_pace_s(blk['pace_fast_s'])}-{fmt_pace_s(blk['pace_slow_s'])}"
            blk["pace_fast_s"], blk["pace_slow_s"] = round(blk["pace_fast_s"] / scale), round(blk["pace_slow_s"] / scale)
            new = f"{fmt_pace_s(blk['pace_fast_s'])}-{fmt_pace_s(blk['pace_slow_s'])}"
            blk["text"], blk["short"] = blk["text"].replace(old, new), blk["short"].replace(old, new)


def _fmt_h(hours: float) -> str:
    minutes = round(hours * 60 / 5) * 5
    return f"{minutes // 60} h {minutes % 60:02d}" if minutes >= 60 else f"{minutes} min"
