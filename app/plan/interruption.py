"""Interruption mode (2.0.0, ticket V2-5.5; proposal § 4.9): an injury, an illness or another break during which
running stops, and what the plan does about it.

Declared interruption (one at a time, kept in the database as a JSON setting):
`{"start": ISO date, "end": ISO date or None, "cause": injury | illness | other, "allowed": [mode, ...], "note": text,
"expected_days": int (open-ended only, optional)}`.
`end` empty = open-ended: the plan assumes `expected_days` more days (OPEN_ENDED_DAYS when not given) from today
(or from the start, if later) and extends at each update. Running is never allowed: `allowed` lists the cross-training the athlete tolerates (MODES).

What the plan does with it (app.plan.generator):
- during the interruption every run (easy, long, quality, test) becomes a cross-training session of the allowed
  modes (kind "X": mode, duration, D+ where the mode climbs); a day without an allowed mode becomes a rest day;
  strength stays only when allowed; a race on those days stays in the plan (the decision below is the proposal);
- return ramp (`ramp`): the volume restarts at 50-75 % and climbs back over 2-6 weeks by break length
  (<= 3 weeks: 2-3 weeks to full volume, 3-6 weeks: 4-5 weeks, proposal S 42);
- easy return (`easy_return`): after an injury, or any break longer than 3 weeks, the first 7 days of running carry
  no fast running (quality workout, test, strides, fast part of a long run); a race on those days stays; their first
  long run is at most 60 % of the longest one before the break, then they climb back by 15 points (`long_run_caps`);
- load channels: the cross-training time counts in the metabolic channel (planned hours and time of the week) and the
  climbing modes (incline walking, treadmill, stairs) in the vertical channel (`channels`, week field
  `cross_training`);
- goal decision (`decide`), shown in the update preview before anything is applied: keep the goal, finish goal,
  finish goal or shorter course, shorter course (the athlete keeps the decision). The training done before the
  break counts (`prior_training`): weeks already held at the category minimum, a week at half the race D+.

Values tagged [assumption] or [inference] like the proposal (Koop's minimum-maximum, S 18; S 37-42).
"""

import json
from datetime import date, datetime, timedelta

from sqlalchemy.orm import Session

from app.db.models import Activity, AppSetting
from app.fitness.activity_types import HIKE_TYPES, RUN_TYPES

KEY = "plan_interruption"
CAUSES = ("injury", "illness", "other")
OPEN_ENDED_DAYS = 14  # open-ended interruption: assumed length from today (or the start), extended at each update
MAX_EXPECTED_DAYS = 365
LONG_BEFORE_WEEKS = 6  # weeks before the break read for its longest run
LONG_RETURN_WEEKS = 4  # after the break: long runs no longer limited by it
PRIOR_WEEKS_WINDOW = 12  # training counted in the goal decision: the weeks before the break [assumption]

# Cross-training modes, in the order the plan prefers them: trail goals start with incline walking (specific),
# road goals with the bike (proposal § 4.9). `factor`: duration of the session as a share of the run it replaces
# (the bike takes 1.5 times the running time, bike.ENDURANCE_FACTOR); `cap_min`: longest session (weekday, weekend);
# `gain_m_h`: D+ per hour of the mode [assumption: hiking 10-15 %, treadmill walk at 12 % and 5 km/h, stairs].
MODES = {
    "walking": {"label": "Walking / hiking", "factor": 1.3, "cap_min": (90, 180), "gain_m_h": 300,
                "text": "Brisk walk or hike on hills, easy effort (HR zone 1-2)"},
    "treadmill_walk": {"label": "Treadmill walking", "factor": 1.2, "cap_min": (75, 150), "gain_m_h": 600,
                       "text": "Walk on a treadmill at 10-15 % incline, 4-5 km/h (HR zone 2)"},
    "stairs": {"label": "Stairs", "factor": 0.7, "cap_min": (60, 90), "gain_m_h": 900,
               "text": "Stair climbing, steady rhythm, walk down slowly (HR zone 2-3)"},
    "bike": {"label": "Bike", "factor": 1.5, "cap_min": (90, 180), "gain_m_h": 0,
             "text": "Endurance ride (56-75 % FTP, conversation possible)"},
    "elliptical": {"label": "Elliptical", "factor": 1.0, "cap_min": (75, 120), "gain_m_h": 0,
                   "text": "Elliptical trainer, steady effort (HR zone 2)"},
    "swimming": {"label": "Swimming", "factor": 1.0, "cap_min": (60, 75), "gain_m_h": 0,
                 "text": "Easy continuous swim, varied strokes"},
    "strength": {"label": "Strength", "factor": 0.0, "cap_min": (0, 0), "gain_m_h": 0, "text": ""},
}
CROSS_ORDER = {"trail": ("walking", "treadmill_walk", "stairs", "bike", "elliptical", "swimming"),
               "road": ("bike", "elliptical", "walking", "treadmill_walk", "stairs", "swimming")}
VERTICAL_MODES = tuple(k for k, m in MODES.items() if m["gain_m_h"])
MIN_SESSION_MIN = 20
REPLACED_KINDS = ("E", "Q", "L", "T", "V")  # sessions replaced by cross-training (V: a bike ride stays bike if allowed)

# Return ramp by break length: (longest break in days, restart share of the previous volume, weeks to full volume)
RAMP_TABLE = ((7, 0.75, 2), (21, 0.65, 3), (42, 0.55, 5), (10**6, 0.50, 6))
EASY_RETURN_DAYS = 7  # first days of running without any fast running [choice of the athlete]
LONG_RETURN_SHARE, LONG_RETURN_STEP = 0.60, 0.15  # long runs after it, share of the longest one before [assumption]
LONG_RETURN_MIN_KM = 5.0
NO_QUALITY_BREAK_DAYS = 21  # a longer break has the easy return whatever its cause (an injury: any length)

# Goal decision: weekly hours x weeks of the category before the taper [assumption, from Koop's minimum-maximum]
MINIMUM_BY_CATEGORY = {"XXS": (4.0, 2), "XS": (4.0, 2), "S": (6.0, 3), "M": (6.0, 3),
                       "L": (9.0, 6), "XL": (9.0, 6), "XXL": (9.0, 6)}
MINIMUM_ROAD = {"5k": (4.0, 2), "10k": (4.0, 2), "half": (5.0, 3), "marathon": (6.0, 3)}
TAPER_DAYS_ROAD = {"5k": 7, "10k": 10, "half": 14, "marathon": 21}
VERTICAL_WEEK_DAYS = 7  # one week at >= 50 % of the race D+ needs this much room before the taper
OUTCOMES = {
    "keep": ("Keep the goal", "the category minimum is reachable before the taper"),
    "finish": ("Finish goal", "conservative pacing, at least 15 % margin on the cut-off"),
    "finish_or_shorter": ("Finish goal or shorter course",
                          "finish goal with conservative pacing and at least 15 % margin on the cut-off, or the "
                          "shorter course of the same event"),
    "shorter": ("Shorter course", "the shorter course of the same event, or a later race"),
}


# --- Declaration --------------------------------------------------------------------------------------------

def _errors(raw: dict, start: date | None, end: date | None) -> list[str]:
    """What is wrong in a declared interruption."""
    errors: list[str] = []
    if start is None:
        errors.append("start: a date (YYYY-MM-DD) is required")
    if raw.get("end") and end is None:
        errors.append("end: not a date (YYYY-MM-DD)")
    if start and end and end < start:
        errors.append("end: before the start")
    if (raw.get("cause") or "injury") not in CAUSES:
        errors.append(f"cause: one of {', '.join(CAUSES)}")
    unknown = [a for a in raw.get("allowed") or [] if a not in MODES]
    if unknown:
        errors.append(f"allowed: unknown {', '.join(map(str, unknown))} (running is never allowed)")
    expected = raw.get("expected_days")
    if expected not in (None, "") and not (str(expected).isdigit() and 1 <= int(expected) <= MAX_EXPECTED_DAYS):
        errors.append(f"expected_days: 1 to {MAX_EXPECTED_DAYS}")
    return errors


def clean(raw: dict | None) -> tuple[dict | None, list[str]]:
    """Validated interruption and the errors found ({} or None in: nothing declared)."""
    if not raw:
        return None, []
    start = _day(raw.get("start"))
    end = _day(raw.get("end")) if raw.get("end") else None
    if errors := _errors(raw, start, end):
        return None, errors
    allowed, expected = raw.get("allowed") or [], raw.get("expected_days")
    value = {"start": start.isoformat(), "end": end.isoformat() if end else None, "cause": raw.get("cause") or "injury",
             "allowed": [m for m in MODES if m in allowed], "note": str(raw.get("note") or "")[:200]}
    if expected not in (None, "") and end is None:  # absent otherwise: stored declarations stay comparable
        value["expected_days"] = int(expected)
    return value, []


def _day(value) -> date | None:
    try:
        return date.fromisoformat(str(value)[:10])
    except ValueError:
        return None


def load(db: Session) -> dict | None:
    """The declared interruption, None when there is none (or the stored value is no longer valid)."""
    row = db.get(AppSetting, KEY)
    if not row or not row.value:
        return None
    try:
        return clean(json.loads(row.value))[0]
    except ValueError:
        return None


def save(db: Session, raw: dict) -> dict:
    """Store a validated interruption; raises ValueError with the validation errors."""
    value, errors = clean(raw)
    if errors or value is None:
        raise ValueError("; ".join(errors) or "nothing to store")
    db.merge(AppSetting(key=KEY, value=json.dumps(value, ensure_ascii=False)))
    db.commit()
    return value


def clear(db: Session) -> None:
    """Interruption over: nothing declared any more."""
    row = db.get(AppSetting, KEY)
    if row:
        db.delete(row)
        db.commit()


def span(it: dict, today: date) -> tuple[date, date]:
    """First and last day of the interruption (open-ended: `expected_days`, else OPEN_ENDED_DAYS, from today, or
    from the start if later)."""
    start = date.fromisoformat(it["start"])
    ahead = it.get("expected_days") or OPEN_ENDED_DAYS
    end = date.fromisoformat(it["end"]) if it.get("end") else max(today, start) + timedelta(days=ahead - 1)
    return start, end


def break_days(it: dict, today: date) -> int:
    start, end = span(it, today)
    return (end - start).days + 1


# --- Return ramp --------------------------------------------------------------------------------------------

def ramp(days: int) -> tuple[float, int]:
    """(restart share of the previous volume, weeks to full volume) for a break of `days` days."""
    for longest, share, weeks in RAMP_TABLE:
        if days <= longest:
            return share, weeks
    return RAMP_TABLE[-1][1:]  # unreachable: the last row has no limit


def ramp_factor(it: dict, today: date, monday: date) -> float:
    """Volume factor of the week starting `monday`: 1 outside the ramp, else from the restart share to 1 (linear)."""
    _, end = span(it, today)
    share, weeks = ramp(break_days(it, today))
    back = end + timedelta(days=1)
    k = (monday - (back - timedelta(days=back.weekday()))).days // 7
    if k < 0 or k >= weeks:
        return 1.0
    return round(share + (1 - share) * k / weeks, 3)


def easy_return_days(it: dict, today: date) -> int:
    """Days without fast running after the break: after an injury, or a long break of any cause."""
    return EASY_RETURN_DAYS if it["cause"] == "injury" or break_days(it, today) > NO_QUALITY_BREAK_DAYS else 0


def easy_return(it: dict, today: date, day: date) -> bool:
    """`day` is one of the first days of running after the break, kept easy."""
    _, end = span(it, today)
    return 1 <= (day - end).days <= easy_return_days(it, today)


def _longest_before(done: list[float | None], day: list[date | None], start: date, today: date,
                    recent_km: float | None) -> float:
    """Longest run of the weeks before the break."""
    before = [km for km, at in zip(done, day, strict=False) if km and at and start - timedelta(weeks=LONG_BEFORE_WEEKS) <= at < start]
    if recent_km and (start <= today or not before):
        before.append(recent_km)
    return max(before, default=0)


def long_run_caps(it: dict, today: date, first_monday: date, offset: int, long_days: list[int | None],
                  kms: list[float | None], recent_km: float | None, credited: list[float | None] | None = None) -> dict[int, float]:
    """Longest long run of each week after the break (index in `kms` -> km, km-effort in a trail plan), for the breaks
    with an easy return: LONG_RETURN_SHARE of the longest one before it, then LONG_RETURN_STEP more than the longest one
    run since, until that distance is back; nothing LONG_RETURN_WEEKS after the break.
    `long_days`: weekday of the long run of each week; `recent_km`: longest run of the last 30 days, a run from before
    once the break has started; `credited`: long runs really done in the weeks before `offset` (saved plan)."""
    if not easy_return_days(it, today):
        return {}
    start, end = span(it, today)
    if today - end >= timedelta(weeks=LONG_RETURN_WEEKS):
        return {}
    day = [None if d is None else first_monday + timedelta(weeks=g - offset, days=d) for g, d in enumerate(long_days)]
    done = [credited[g] if credited and g < min(offset, len(credited)) else km for g, km in enumerate(kms)]
    longest = _longest_before(done, day, start, today, recent_km)
    if not longest:
        return {}
    since = max((km for g, km in enumerate(done[:offset]) if km and day[g] and day[g] > end), default=0)
    first = LONG_RETURN_SHARE
    if not credited:  # new plan: the weeks since the return are not known, taken as run
        first += LONG_RETURN_STEP * max((today - end).days // 7, 0)
    caps = {}
    for g in range(offset, len(kms)):
        if not kms[g] or not day[g] or day[g] <= end:
            continue
        if since >= longest:
            break
        share = since / longest + LONG_RETURN_STEP if since else first
        caps[g] = max(round(longest * min(max(share, LONG_RETURN_SHARE), 1) * 2) / 2, LONG_RETURN_MIN_KM)
        since = max(since, min(kms[g], caps[g]))
    return caps


def apply_ramp(it: dict, today: date, first_monday: date, offset: int, frames: list, volumes: list,
               scale: dict[int, float]) -> tuple[list, dict[int, float]]:
    """Volumes of the return weeks scaled by the ramp (taper and race week left alone); `scale` (global week ->
    factor) is completed like the forced recovery weeks, so that the frozen trajectory keeps its structural values."""
    scale = dict(scale)
    for g in range(offset, len(frames)):
        f = frames[g]
        if f.taper_step is not None or f.race_week or volumes[g] is None:
            continue
        factor = ramp_factor(it, today, first_monday + timedelta(weeks=g - offset))
        if factor < 1.0:
            volumes[g] = round(volumes[g] * factor, 1)
            scale[g] = scale.get(g, 1.0) * factor
    return volumes, scale


# --- Cross-training sessions --------------------------------------------------------------------------------

def mode_order(allowed: list[str], trail: bool) -> list[str]:
    """Allowed cross-training modes in the order the plan prefers them (strength is not a replacement)."""
    return [m for m in CROSS_ORDER["trail" if trail else "road"] if m in allowed]


def cross_session(mode: str, replaced: dict, weekday: int) -> dict:
    """Cross-training session in place of the run `replaced`: same kind of day, duration by the mode's factor
    (a quality workout at 80 %), rounded to 5 min within the mode's cap."""
    spec = MODES[mode]
    run_min = (replaced.get("total_s") or 2700) / 60
    minutes = run_min * spec["factor"] * (0.8 if replaced.get("kind") == "Q" else 1.0)
    minutes = int(max(MIN_SESSION_MIN, min(round(minutes / 5) * 5, spec["cap_min"][1 if weekday >= 5 else 0])))
    gain = int(round(spec["gain_m_h"] * minutes / 60, -1)) if spec["gain_m_h"] else 0
    view = {"kind": "X", "id": f"xt-{mode}", "name": f"{spec['label']}: cross-training", "mode": mode,
            "category": "Cross-training", "total_km": 0, "total_s": minutes * 60, "total_text": f"≈ {_hm(minutes)}",
            "description": f"{spec['text']}. Interruption: no running.",
            "steps": [{"label": spec["label"], "text": f"{_hm(minutes)}: {spec['text']}", "note": None}]}
    if gain:
        view["gain_m"] = gain
    return view


def _hm(minutes: int) -> str:
    return f"{minutes} min" if minutes < 60 else f"{minutes // 60} h {minutes % 60:02d}"  # format.js fmtDuration


def replace_day(sessions: list[dict], it: dict, trail: bool, index: int, weekday: int) -> list[dict]:
    """Sessions of a day inside the interruption: runs become cross-training of an allowed mode (the long run and
    the day's first session take the preferred mode, the others rotate), strength stays when allowed, a race stays.
    `index`: rank of the day in the plan (rotation of the modes)."""
    order = mode_order(it["allowed"], trail)
    out, k = [], 0
    for s in sessions:
        if s["kind"] in REPLACED_KINDS:
            if order:
                mode = order[0] if s["kind"] == "L" else order[(index + k) % len(order)]
                out.append(cross_session(mode, s, weekday))
                k += 1
        elif s["kind"] == "S":
            if "strength" in it["allowed"]:
                out.append(s)
        else:
            out.append(s)  # race, already cross-training
    return out


def channels(sessions: list[dict]) -> dict:
    """Load channels fed by the cross-training of a week: metabolic (minutes) and vertical (D+ of climbing modes)."""
    cross = [s for s in sessions if s.get("kind") == "X"]
    return {"sessions": len(cross), "minutes": round(sum(s.get("total_s", 0) for s in cross) / 60),
            "gain_m": int(sum(s.get("gain_m", 0) for s in cross))}


# --- Goal decision ------------------------------------------------------------------------------------------

def category_rules(goal: str | None, category: str | None) -> tuple[float, int, int, str]:
    """(hours per week, weeks, taper days, label) of the goal's category (trail: ITRA category; road: distance)."""
    from app.plan.trail_goals import TRAIL_GOALS  # local: trail_goals imports the goals package

    if goal in TRAIL_GOALS:
        cat = TRAIL_GOALS[goal].category
        hours, weeks = MINIMUM_BY_CATEGORY[cat]
        return hours, weeks, TRAIL_GOALS[goal].taper_days, cat
    if category in MINIMUM_BY_CATEGORY:
        hours, weeks = MINIMUM_BY_CATEGORY[category]
        return hours, weeks, 14, category
    key = goal if goal in MINIMUM_ROAD else "marathon"
    hours, weeks = MINIMUM_ROAD[key]
    return hours, weeks, TAPER_DAYS_ROAD[key], key


def decide(*, days_to_race: int, break_len: int, goal: str | None = None, category: str | None = None,
           allowed: list[str] | tuple = (), prior_weeks: float = 0.0, vertical_done: bool = False) -> dict:
    """Goal decision of proposal § 4.9 for an interruption starting `days_to_race` days before the race and lasting
    `break_len` days.
    - Build: the days between the start of the interruption and the taper (the cross-training keeps the hours);
      the return ramp costs the running volume it does not carry; `prior_weeks`: weeks already held at the
      category minimum before the interruption.
    - Minimum hours reached: build weeks (ramp loss deducted) + prior weeks >= the category weeks.
    - Vertical readiness: a week at >= 50 % of the race D+ done before (`vertical_done`), or room for it after
      the return, or room in the window with a climbing mode allowed (walking, treadmill, stairs).
    Both: keep the goal; hours only: finish goal; vertical only: finish goal or shorter course; neither: shorter
    course (or a later race). A race inside the break: shorter course / later race."""
    hours, weeks_min, taper, label = category_rules(goal, category)
    share, ramp_weeks = ramp(break_len)
    return_day = days_to_race - break_len  # days left to the race on the first day back
    build_days = days_to_race - taper  # days of build left from the start of the interruption
    window_days = return_day - taper  # days of running between the return and the taper
    # the break keeps its hours through cross-training; the ramp costs the running volume it does not carry,
    # within the window only (a ramp running into the taper loses nothing of the build)
    ramp_loss = sum(1 - (share + (1 - share) * k / ramp_weeks) for k in range(ramp_weeks))
    ramp_loss = min(ramp_loss, max(window_days, 0) / 7)
    hours_weeks = max(0.0, build_days / 7 - ramp_loss)
    climbing = any(m in VERTICAL_MODES for m in allowed)
    vertical = vertical_done or window_days >= VERTICAL_WEEK_DAYS or (climbing and build_days >= VERTICAL_WEEK_DAYS)
    hours_ok = hours_weeks + prior_weeks >= weeks_min
    if return_day <= 0:
        outcome = "shorter"
    elif hours_ok and vertical:
        outcome = "keep"
    elif hours_ok:
        outcome = "finish"
    elif vertical:
        outcome = "finish_or_shorter"
    else:
        outcome = "shorter"
    title, why = OUTCOMES[outcome]
    return {"outcome": outcome, "title": title, "text": f"{title}: {why}.",
            "facts": {"category": label, "days_to_race": days_to_race, "break_days": break_len,
                      "return_days_to_race": return_day, "taper_days": taper,
                      "minimum": {"hours_per_week": hours, "weeks": weeks_min},
                      "weeks_at_minimum": round(hours_weeks + prior_weeks, 1), "vertical_ready": bool(vertical),
                      "ramp": {"start_share": share, "weeks": ramp_weeks}}}


def prior_training(db: Session, it: dict, today: date, goal: str | None, race_gain_m: float | None = None) -> dict:
    """Training done before the break, for the goal decision: `weeks`, the number of the PRIOR_WEEKS_WINDOW weeks
    before it (only those already run) holding the category's weekly hours on foot, and `vertical_done`, whether
    one of them reached half the race D+."""
    start = date.fromisoformat(it["start"])
    last = min(start, today + timedelta(days=1))  # break declared in advance: only what has been run
    first = last - timedelta(weeks=PRIOR_WEEKS_WINDOW)
    hours_needed = category_rules(goal, None)[0]
    seconds = [0.0] * PRIOR_WEEKS_WINDOW
    gain = [0.0] * PRIOR_WEEKS_WINDOW
    rows = db.query(Activity.start_date_local, Activity.moving_time_s, Activity.total_elevation_gain).filter(
        Activity.type.in_(RUN_TYPES | HIKE_TYPES), Activity.start_date_local >= datetime.combine(first, datetime.min.time()),
        Activity.start_date_local < datetime.combine(last, datetime.min.time()))
    for when, moving, climbed in rows:
        k = (when.date() - first).days // 7
        seconds[k] += moving or 0
        gain[k] += climbed or 0
    return {"weeks": sum(s / 3600 >= hours_needed for s in seconds),
            "vertical_done": bool(race_gain_m) and max(gain) >= race_gain_m / 2}


def describe(it: dict, today: date, race_date: date | None, goal: str | None, category: str | None = None,
             prior: dict | None = None) -> dict:
    """Interruption as the plan shows it: the declaration, its span, the return ramp and the goal decision (None
    without a race)."""
    start, end = span(it, today)
    days = break_days(it, today)
    share, weeks = ramp(days)
    out = {"declared": it, "start": start.isoformat(), "end": end.isoformat(), "open_ended": not it.get("end"),
           "break_days": days, "ramp": {"start_share": share, "weeks": weeks},
           "easy_days": easy_return_days(it, today)}
    if race_date is not None:
        out["decision"] = decide(days_to_race=(race_date - start).days, break_len=days, goal=goal, category=category,
                                 allowed=it["allowed"], prior_weeks=(prior or {}).get("weeks", 0),
                                 vertical_done=(prior or {}).get("vertical_done", False))
        out["decision"]["facts"]["prior_weeks"] = (prior or {}).get("weeks", 0)
    return out
