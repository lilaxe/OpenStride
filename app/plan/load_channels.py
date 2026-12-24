"""Trail load channels D+ and D- (2.0.0, ticket V2-3.4): weekly vertical targets of a trail plan, next to its
volume in km-effort, which does not tell a climb from flat km nor counts the descents (app.plan.effort).

- Vertical (D+): the weekly D+ climbs towards a peak set as a share of the race D+ by category
  (app.plan.trail_goals peak_gain_share, middle of the range), from START_SHARE of it, by at most RAMP (+15 %) a
  load week; recovery weeks at RECOVERY_GAIN of the current level, taper weeks at TAPER_GAIN of the peak reached,
  nothing in race week.
- Descent (D-): the weekly D- follows the D+ (loops) and is the channel of the muscle damage of descents
  (eccentric work: repeated-bout effect, Maeo 2017; proposal S 25-26, S 34-37). Its schedule:
  - primer: the first big descent 10 to 12 weeks before the race (later if the plan is shorter, never a first big
    descent in the last FIRST_CUTOFF_WEEKS = 4 weeks: without a primer, no big descent at all);
  - stimulus: a big descent every STIMULUS_EVERY (3) weeks after it, moved off recovery weeks;
  - cut-off: no big descent in the last 14 days (21 for XL-XXL);
  - a big-descent week holds at least BIG_SHARE of the race D- in one outing (long run or downhill session);
  - recovery weeks at RECOVERY_DESCENT (-50 %) of the D+ target; small exposures (~100 m of slow downhill stairs
    or walking) stay allowed at any time and are not counted.
Values [assumption]; the trail structures that hold the D+ / D- (uphill sessions, downhill repeats, stairs) come
with V2-3.5.
"""

from dataclasses import dataclass

from app.plan import tuning
from app.plan.trail_goals import TRAIL_GOALS

START_SHARE = 0.35  # first week, share of the peak D+
RAMP = 1.15  # load week to load week, at most
RECOVERY_GAIN = 0.6
TAPER_GAIN = (0.6, 0.4, 0.25)
LONG_GAIN_SHARE = 0.5  # share of the week's D+ placed in the long run
PRIMER_WEEKS = (10, 12)  # weeks before the race of the first big descent
FIRST_CUTOFF_WEEKS = 4  # never a first big descent closer than this
STIMULUS_EVERY = 3
tuning.provide({"trail_gain_ramp": RAMP, "trail_gain_start_share": START_SHARE,
                "trail_long_gain_share": LONG_GAIN_SHARE, "trail_descent_every": STIMULUS_EVERY})
CUTOFF_DAYS = {"XL": 21, "XXL": 21}
DEFAULT_CUTOFF_DAYS = 14
BIG_SHARE = 0.5
RECOVERY_DESCENT = 0.5


@dataclass(frozen=True)
class WeekVertical:
    gain_m: int  # weekly D+ target
    descent_m: int  # weekly D- target
    big_descent: bool  # week of a big descent (primer or stimulus)
    long_gain_m: int  # D+ of the long run


def peak_gain(goal: str, race_gain_m: float) -> float:
    lo, hi = TRAIL_GOALS[goal].peak_gain_share
    return race_gain_m * (lo + hi) / 2


def descent_cutoff_weeks(goal: str) -> int:
    """Weeks before the race without a big descent nor a descent session (14 d: 2, 21 d: 3)."""
    return -(-CUTOFF_DAYS.get(TRAIL_GOALS[goal].category, DEFAULT_CUTOFF_DAYS) // 7)


def big_descent_weeks(goal: str, frames: list) -> set[int]:
    """Indices of the weeks with a big descent (see header)."""
    cutoff_weeks = descent_cutoff_weeks(goal)
    candidates = [f for f in frames if not f.race_week and f.weeks_to_race >= cutoff_weeks]
    primer = next((f for f in candidates if f.weeks_to_race <= PRIMER_WEEKS[1] and not f.recovery), None)
    if primer is None or primer.weeks_to_race < FIRST_CUTOFF_WEEKS:
        return set()
    out, due = set(), primer.index
    for f in candidates:
        if f.index < due:
            continue
        if f.recovery:
            continue  # moved to the next week
        out.add(f.index)
        due = f.index + int(tuning.get("trail_descent_every"))
    return out


def week_targets(goal: str, frames: list, race_gain_m: float | None, race_descent_m: float | None) -> list:
    """WeekVertical of each week (None without race D+)."""
    if not race_gain_m:
        return [None] * len(frames)
    peak = peak_gain(goal, race_gain_m)
    descent = race_descent_m or race_gain_m
    big = big_descent_weeks(goal, frames)
    level = tuning.get("trail_gain_start_share") * peak
    top = level
    started = False
    out = []
    for f in frames:
        if f.race_week:
            gain = 0.0
        elif f.taper_step is not None:
            gain = top * TAPER_GAIN[min(f.taper_step, len(TAPER_GAIN) - 1)]
        elif f.recovery:
            gain = level * RECOVERY_GAIN
        else:
            if started:
                level = min(level * tuning.get("trail_gain_ramp"), peak)
            started = True
            top = max(top, level)
            gain = level
        d_minus = gain * (RECOVERY_DESCENT if f.recovery else 1.0)
        if f.index in big:
            d_minus = max(d_minus, BIG_SHARE * descent)
        out.append(WeekVertical(gain_m=int(round(gain, -1)), descent_m=int(round(d_minus, -1)), big_descent=f.index in big,
                                long_gain_m=int(round(gain * tuning.get("trail_long_gain_share"), -1))))
    return out
