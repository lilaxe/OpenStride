"""Terrain in the plan (2.0.0, M4): means a workout requires and the means of a day (V2-4.2).

A workout requires one of the means listed for it (`requires`): hill and uphill work needs a slope (hilly routes
`nature`, a hill to repeat `road_hills`, or a treadmill), stair work needs stairs (or a stair machine for the climbs),
descent work needs a real descent (routes, hill) or stairs walked down. Flat workouts require nothing. The means of a
day are the places of the terrain profile (app.terrain.profile); without a profile every day has hilly routes.
"""

import math
from datetime import date, timedelta

from app.goals.races import km_effort
from app.terrain.profile import LONG_PLACES, OUTDOOR, STAIRS_CLIMB_M, clean, default_profile, is_default, means_of, place_climb, place_outing
from app.workouts.fit_export import fit_blocks
from app.workouts.library import LIBRARY_BY_ID
from app.workouts.structures import STRUCTURES_BY_ID

SLOPE = ("nature", "road_hills", "treadmill")
STAIRS_UP = ("stairs", "stair_machine")
DESCENT = ("nature", "road_hills")
STAIRS_DOWN = ("stairs",)
TRAILS_OR_HILLS = ("nature", "road_hills")

# structures (dosed variants) by domain
DOMAIN_REQUIRES = {
    "hills": SLOPE,
    "trail_uphill": SLOPE,
    "trail_hike": SLOPE,
    "trail_stairs": STAIRS_UP,
}
# by structure or library id (overrides the domain)
TREADMILL_ONLY = ("treadmill",)
SHORT_CLIMB = ("nature", "road_hills", "stairs")
ID_REQUIRES = {
    "treadmill-hike": TREADMILL_ONLY,
    "trail-treadmill-hike": TREADMILL_ONLY,
    "prefatigue-uphill": SHORT_CLIMB,
    "trail-prefatigue": SHORT_CLIMB,
    "downhill-reps": DESCENT,
    "downhill-stairs": STAIRS_DOWN,
    "easy-hilly": TRAILS_OR_HILLS,
    "trail-downhill": DESCENT,
    "trail-downhill-stairs": STAIRS_DOWN,
}
# library workouts by the intensity of their blocks
INTENSITY_REQUIRES = {
    "hill": SLOPE,
    "uphill_z3": SLOPE,
    "uphill_z4": SLOPE,
    "power_hike": SLOPE,
    "stairs": STAIRS_UP,
    "downhill": DESCENT,
    "downhill_slow": STAIRS_DOWN,
}


def requires(workout: dict) -> tuple[str, ...]:
    """Means of which one is needed to run the workout; () = anywhere (flat). Read from its id when the workout
    carries neither its domain nor its blocks (alternatives of a plan workout)."""
    wid = workout.get("structure") or str(workout.get("id", "")).split(":")[0]
    if wid in ID_REQUIRES:
        return ID_REQUIRES[wid]
    domain = workout.get("domain") or (STRUCTURES_BY_ID[wid].domain if wid in STRUCTURES_BY_ID else None)
    if domain in DOMAIN_REQUIRES:
        return DOMAIN_REQUIRES[domain]
    blocks = workout.get("blocks") or (LIBRARY_BY_ID.get(workout.get("id")) or {}).get("blocks", ())
    for block in blocks:
        need = INTENSITY_REQUIRES.get(block.get("intensity"))
        if need:
            return need
    return ()


def allows(workout: dict, means: set[str] | frozenset | None) -> bool:
    """The workout can be run with these means (None: no terrain constraint)."""
    if means is None:
        return True
    need = requires(workout)
    return not need or any(m in means for m in need)


PREFATIGUE_IDS = ("prefatigue-uphill", "trail-prefatigue")
PREFATIGUE_CLIMB_M = 30  # pre-fatigue when the longest climb nearby is under 2 min of hard running (proposal A § 2)
CLIMB_MARGIN = 1.1  # a rep may climb 10 % more than the longest climb


def _base_id(workout: dict) -> str:
    return workout.get("structure") or str(workout.get("id", "")).split(":")[0]


def _longest_rep_m(workout: dict) -> float:
    """D+ of its longest uphill rep, at the climbing speed of the plan."""
    blocks = (workout.get("blocks") or workout.get("fit")
              or (LIBRARY_BY_ID.get(workout.get("id")) or {}).get("blocks", ()))
    rates = {"uphill_z3": SLOPE_RATE_M_H["uphill_z3"], "uphill_z4": SLOPE_RATE_M_H["uphill_z4"], "hill": SLOPE_RATE_M_H["uphill_z4"]}
    return max(((b.get("duration_s") or 0) * rates[b["intensity"]] / 3600 for b in blocks if b.get("intensity") in rates), default=0)


def fits_terrain(workout: dict, means: frozenset | None, profile: dict | None) -> bool:
    """Local climbs (V2-4.7): pre-fatigued climbs only when the longest climb nearby is under 30 m of D+; on a
    day whose only slopes are that hill, no uphill rep climbs more than it; treadmill-only sessions need a treadmill
    (never drawn without a terrain profile)."""
    climb = nearby_climb(profile, means)
    if _base_id(workout) in PREFATIGUE_IDS:
        return bool(climb) and climb < PREFATIGUE_CLIMB_M
    if requires(workout) == TREADMILL_ONLY and means is None:
        return False
    if climb and means is not None and requires(workout) == SLOPE and "treadmill" not in means:
        return _longest_rep_m(workout) <= climb * CLIMB_MARGIN
    return True


def nearby_climb(profile: dict | None, means) -> int | None:
    """D+ of the longest outdoor climb of a day with these means; None: no such place, or not told."""
    if not profile or is_default(profile) or means is None:
        return None
    climbs = [place_climb(profile, m) for m in OUTDOOR if m in means]
    return max(climbs) if climbs and None not in climbs else None


def keep_allowed(found: list[dict], means: set[str] | frozenset | None, profile: dict | None = None) -> list[dict]:
    """Workouts the day's means and local climbs allow."""
    return [w for w in found if (means is None or allows(w, means)) and fits_terrain(w, means, profile)]


def plan_terrain(plan: dict) -> dict | None:
    """Terrain a plan was drawn with, in the present shape (saved plans may hold an earlier one); None: not described."""
    stored = (plan.get("meta") or {}).get("terrain")
    return clean(stored)[0] if stored else None


def profile_or_default(profile: dict | None) -> dict:
    return profile if profile else default_profile()


def day_means(profile: dict | None, day: date | str) -> frozenset | None:
    """Means of a day for its workouts, a treadmill almost flat left out; None when the terrain is not described (no constraint)."""
    if not profile or is_default(profile):
        return None
    flat = treadmill_incline(profile) < MIN_INCLINE
    return frozenset(m for m in means_of(profile, date.fromisoformat(day) if isinstance(day, str) else day) if m != "treadmill" or not flat)


# === Conversions and session D+ (V2-4.3, proposal § 4.4; A § 2) ===================================
STAIR_MACHINE_STEP_M = 0.2  # height of one machine step: 60 steps/min ≈ 720 m/h
STAIRS_HEIGHT_M = float(STAIRS_CLIMB_M)
# vertical rate of the work (m/h) [assumption: uphill running at HR zone 3-5 and hiking on 10-25 % grades]
SLOPE_RATE_M_H = {"uphill_z4": 900, "uphill_z3": 750, "power_hike": 650}
STAIRS_RATE_M_H = 1300  # hard stair climbing (a 36 m flight in about 1'40)
FLIGHT_TOLERANCE = 0.15  # a rep of whole flights may last this much more or less than planned
DOWNHILL_RATE_M_H = 1500  # descent run in downhill reps
DOWN_STAIRS_RATE_M_H = 900  # stairs walked down slowly
TREADMILL_SPEED_KMH = {"uphill_z4": 7.0, "uphill_z3": 6.0, "power_hike": 5.0}
TREADMILL_INCLINE_PCT = 15.0  # treadmill of unknown slope
MIN_INCLINE = 8.0  # treadmill below this slope: no climbing there
FLAT_EQUIVALENT_MAX_GRADE = 0.04  # above, no flat-equivalent pace (Foreman 2022): run by heart rate / effort
UP_INTENSITIES = ("uphill_z4", "uphill_z3", "power_hike", "stairs")
DOWN_INTENSITIES = ("downhill", "downhill_slow")
PREFERENCE = {SLOPE: ("nature", "road_hills", "treadmill"), STAIRS_UP: ("stairs", "stair_machine"),
              DESCENT: ("nature", "road_hills"), STAIRS_DOWN: ("stairs",)}


def stairs_gain(climbs: int, height_m: float) -> float:
    """D+ of `climbs` climbs of a flight `height_m` high."""
    return climbs * height_m


def _stairs_up(rep_s: float, reps: int, flight: float) -> float:
    """D+ of `reps` climbs of `rep_s` seconds: whole flights in each rep when they last about as long as it, otherwise
    whole flights over the workout (rounded rep by rep, a tall staircase would double the climbing speed)."""
    per_rep = rep_s * STAIRS_RATE_M_H / 3600
    climbs = max(1, round(per_rep / flight))
    if abs(climbs * flight / per_rep - 1) <= FLIGHT_TOLERANCE:
        return stairs_gain(climbs * reps, flight)
    return stairs_gain(max(1, round(per_rep * reps / flight)), flight)


def treadmill_vertical_m_h(speed_kmh: float, grade: float) -> float:
    """Vertical metres per hour on a treadmill: speed along the belt × sin(slope) (grade = rise / run)."""
    return speed_kmh * 1000 * grade / (1 + grade * grade) ** 0.5


def stair_machine_m_h(steps_per_min: float, step_m: float = STAIR_MACHINE_STEP_M) -> float:
    return steps_per_min * step_m * 60


def treadmill_incline(profile: dict | None) -> float:
    """Largest incline (%) of the treadmill of the profile (0: flat only), 15 when it is not told."""
    incline = ((profile or {}).get("treadmill") or {}).get("incline_max_pct")
    return TREADMILL_INCLINE_PCT if incline is None else incline


def flat_equivalent_allowed(grade: float) -> bool:
    """A pace may be shown as a flat-equivalent pace only up to 4 % (steeper: heart rate or effort)."""
    return grade <= FLAT_EQUIVALENT_MAX_GRADE


def means_for(workout: dict, means: frozenset | None) -> str | None:
    """Means a workout is run on, the first of its preference order the day has (None: no vertical work)."""
    need = requires(workout)
    if not need:
        return None
    order = PREFERENCE.get(need, need)
    return next((m for m in order if means is None or m in means), order[0])


def _work_blocks(workout: dict) -> list[tuple[str, float, int]]:
    """(intensity, seconds of one rep, reps × sets) of the vertical work blocks (FIT steps of the workout)."""
    return [(b["intensity"], float(b["duration_s"]), int(b.get("reps") or 1) * int(b.get("sets") or 1))
            for b in workout.get("fit") or ()
            if b.get("intensity") in UP_INTENSITIES + DOWN_INTENSITIES and b.get("duration_s")]


def session_vertical(workout: dict, means: str | None, profile: dict | None) -> tuple[int, int] | None:
    """(D+, D-) of a workout run on `means`, in whole tens of metres; None without vertical work. Uphill work is
    walked or jogged back down (D- = D+) except on a treadmill or a stair machine; stairs are climbed by whole
    flights over the workout; descent work climbs back up between its reps."""
    blocks = _work_blocks(workout)
    if not blocks or means is None:
        return None
    profile = profile_or_default(profile)
    incline = treadmill_incline(profile) / 100
    height = profile.get("stairs_height_m")
    gain = descent = 0.0
    for intensity, rep_s, reps in blocks:
        if intensity in DOWN_INTENSITIES:
            rate = DOWN_STAIRS_RATE_M_H if means == "stairs" else DOWNHILL_RATE_M_H
            d = rep_s * reps * rate / 3600
            gain, descent = gain + d, descent + d
            continue
        if means == "treadmill":
            up = rep_s * reps * treadmill_vertical_m_h(TREADMILL_SPEED_KMH.get(intensity, 5.0), incline) / 3600
        elif means == "stair_machine":
            up = rep_s * reps * stair_machine_m_h(60) / 3600
        elif means == "stairs" or intensity == "stairs":
            up = _stairs_up(rep_s, reps, height or STAIRS_HEIGHT_M)
        else:
            up = rep_s * reps * SLOPE_RATE_M_H.get(intensity, 650) / 3600
        gain += up
        if means not in ("treadmill", "stair_machine"):
            descent += up
    return int(round(gain, -1)), int(round(descent, -1))


def climb_rate(workout: dict, means: str | None, profile: dict | None) -> int | None:
    """Vertical speed (m/h, whole tens) planned on the climbing reps of a workout; None without climbing reps."""
    up = [b for b in workout.get("fit") or () if b.get("intensity") in UP_INTENSITIES and b.get("duration_s")]
    vertical = session_vertical({**workout, "fit": up}, means, profile)
    hours = sum(rep_s * reps for _, rep_s, reps in _work_blocks({"fit": up})) / 3600
    return int(round(vertical[0] / hours, -1)) if vertical and hours else None


def workout_effort(workout: dict, means: frozenset | None, profile: dict | None) -> float:
    """Km-effort of a rendered workout run with the means of its day: its km and the D+ of its climbs."""
    vertical = session_vertical({**workout, "fit": fit_blocks(workout)}, means_for(workout, means), profile)
    return km_effort(workout["total_km"], vertical[0] if vertical else 0)


def add_vertical(view: dict, means: frozenset | None, profile: dict | None) -> None:
    """Means, D+, D- and climbing speed of a quality workout of a trail plan (fields `means`, `gain_m`,
    `descent_m`, `climb_m_h`)."""
    chosen = means_for(view, means)
    vertical = session_vertical(view, chosen, profile)
    if not vertical:
        return
    view["means"] = chosen
    view["gain_m"], view["descent_m"] = vertical
    if rate := climb_rate(view, chosen, profile):
        view["climb_m_h"] = rate
    view["description"] = " ".join([view.get("description", ""), means_text(chosen, vertical, profile, _work_blocks(view))]).strip()


# one line in the plan warnings (with its "Open Terrain" link); what to fill in is told in Help and in the card
TERRAIN_NOTICE = "The sessions assume hilly loops every day and default climb rates. Say where you train in Tuning › Terrain."
MEANS_PLACES = {"nature": "on the climbs of a hilly loop", "road_hills": "on your hill", "treadmill": "on the treadmill",
                "stairs": "on stairs", "stair_machine": "on a stair machine"}


def means_text(means: str, vertical: tuple[int, int], profile: dict | None, blocks: list[tuple] = ()) -> str:
    """Sentence added to the workout: where it is run, its D+ / D- and which terrain values set them (treadmill: by
    effort above 4 %). Without a terrain profile it says the D+ rests on default rates. `blocks` (_work_blocks): a rep or
    a continuous climb higher than the longest climb nearby is split into ups and downs of it."""
    gain, descent = vertical
    text = f"Run {MEANS_PLACES.get(means, means)}: about {gain} m D+" + (f" and {descent} m D-." if descent else ".")
    profile = profile_or_default(profile)
    if is_default(profile):
        return text + " Terrain not set: D+ from default rates (Tuning › Terrain)."
    if means == "treadmill":
        incline = treadmill_incline(profile)
        text += f" Set at your max incline, {incline:g} %."
        if not flat_equivalent_allowed(incline / 100):
            text += " The pace means little: go by heart rate or effort."
    elif means == "stairs":
        flight = profile.get("stairs_height_m")
        if flight:
            text += f" About {max(1, round(gain / flight))} climbs of your {flight:g} m stairs."
        else:
            text += f" Stairs height not set: {STAIRS_HEIGHT_M:g} m assumed."
    elif means in OUTDOOR and (climb := place_climb(profile, means)):
        highest = max((s * (DOWNHILL_RATE_M_H if i in DOWN_INTENSITIES else SLOPE_RATE_M_H.get(i, 650)) / 3600 for i, s, _ in blocks), default=0)
        if highest <= climb * CLIMB_MARGIN:
            text += f" Each rep fits your {climb} m climb: up, then back down."
        else:
            text += f" Go up and down your {climb} m climb about {math.ceil(gain / climb)} times."
            if any(i == "power_hike" for i, _, _ in blocks):
                text += " The planned time counts the way up only."
    return text


# === Terrain-aware placement and mountain trips (V2-4.4) ===========================================
LONG_MEANS = LONG_PLACES  # where the long effort and its back-to-back day find D+
VERTICAL_MEANS = tuple(dict.fromkeys(SLOPE + STAIRS_UP))
REAL_MEANS = ("nature", "road_hills", "stairs")  # climbs that go up for real, machines left out
WEEKEND = (5, 6)
# shock weekend: total hours on foot by category (A § 3: 4-18 h) [assumption]
SHOCK_HOURS = {"xxs": 4.0, "xs": 5.0, "s": 6.0, "m": 9.0, "l": 12.0, "xl": 15.0, "xxl": 18.0}
SHOCK_DAY_SHARES = {1: (1.0,), 2: (0.6, 0.4), 3: (0.4, 0.35, 0.25)}
SHOCK_LAST_DAYS = 21  # no shock weekend in the last 21 days (nor in the taper)
SHOCK_GAP_DAYS = 21  # shock weekends at least 3 weeks apart
TRIP_EASY_HOURS = 1.5  # easy outing: a trip day beyond the 3rd, or a trip that cannot be a shock weekend
SHOCK_IDEAL_WEEKS = 5.5  # weeks before the race: the middle of SHOCK_ADVICE_WEEKS
EASY_OUTING_M_H = 300  # D+ per hour of an easy outing [assumption]


def _has(profile: dict, day: int, wanted: tuple[str, ...]) -> bool:
    return any(m in profile["days"].get(str(day), []) for m in wanted)


def machine_days(profile: dict | None) -> set[int]:
    """Weekdays with a stair machine; none when the terrain is not described."""
    return {d for d in range(7) if _has(profile, d, ("stair_machine",))} if profile and not is_default(profile) else set()


def _long_day_with_means(profile: dict, long_day: int | None, fixed: bool) -> int | None:
    """Day of the long run: its own when fixed; else the best place for D+, hilly routes before a hill to repeat, weekend
    first, then the closest day. Stairs never move it."""
    if long_day is None or fixed or _has(profile, long_day, ("nature",)):
        return long_day
    fits = [d for d in range(7) if _has(profile, d, OUTDOOR) and (d in WEEKEND or not _has(profile, long_day, OUTDOOR))]
    return min(fits, key=lambda d: (not _has(profile, d, ("nature",)), d not in WEEKEND, abs(d - long_day))) if fits else long_day


def _quality_days_with_means(profile: dict, q_days: list[int], long_day: int | None) -> list[int]:
    """Days of the quality workouts with vertical means, the least adjacent to the long run first; unchanged when they are
    too few. Hills and stairs first: a machine added elsewhere does not move the workouts away from them."""
    for wanted in (REAL_MEANS, VERTICAL_MEANS):
        if days := _days_with(profile, wanted, q_days, long_day):
            return days
    return q_days


def _days_with(profile: dict, wanted: tuple[str, ...], q_days: list[int], long_day: int | None) -> list[int] | None:
    """As many days as `q_days` with one of the means `wanted`, those of `q_days` kept first; None when they are too few."""
    keep = [d for d in q_days if d != long_day and _has(profile, d, wanted)]
    free = [d for d in range(7) if d != long_day and d not in keep and _has(profile, d, wanted)]
    while len(keep) < len(q_days) and free:
        taken = {*keep, long_day}
        best = min(free, key=lambda d: (((d - 1) % 7 in taken) + ((d + 1) % 7 in taken),
                                        min(abs(d - q) for q in q_days), d))
        keep.append(best)
        free.remove(best)
    return sorted(keep) if len(keep) == len(q_days) else None


def terrain_template(template: dict[int, str], profile: dict | None, long_fixed: bool = False,
                     quality_fixed: bool = False) -> dict[int, str]:
    """Week template moved to the days whose means fit (non-default profile, days not chosen by the user): the long
    run to a day with hilly routes, else a hill (weekend first, then the closest), the quality workouts to days with
    vertical means (the least adjacent to the long run first). Unchanged when no better day exists."""
    from app.plan.week_layout import QUALITY, custom_template

    if not profile or is_default(profile):
        return template
    long_day = next((d for d, k in template.items() if k == "L"), None)
    new_long = _long_day_with_means(profile, long_day, long_fixed)
    q_days = sorted(d for d, k in template.items() if k in QUALITY)
    new_q = q_days if quality_fixed or not q_days else _quality_days_with_means(profile, q_days, new_long)
    if new_long == long_day and new_q == q_days:
        return template
    return custom_template(template, long_day=new_long, quality_days=new_q)


def trip_dates(trip: dict) -> list[date]:
    start = date.fromisoformat(trip["start"])
    return [date.fromordinal(start.toordinal() + i) for i in range(trip["days"])]


def classify_trips(profile: dict | None, race_date: date | None, first_day: date) -> list[dict]:
    """Mountain trips of the plan period, each {"trip", "shock": bool, "reason"}: a shock weekend unless it falls in
    the last 21 days before the race (taper included) or less than 3 weeks after the previous shock weekend."""
    if not profile or race_date is None:
        return []
    out, last = [], None
    for trip in profile.get("trips", []):
        days = trip_dates(trip)
        if days[-1] < first_day or days[0] >= race_date:
            continue
        reason = None
        if (race_date - days[0]).days <= SHOCK_LAST_DAYS:
            reason = "too close to the race for a shock weekend: easy outing"
        elif last is not None and (days[0] - last).days < SHOCK_GAP_DAYS:
            reason = "less than 3 weeks after the previous shock weekend: easy outing"
        else:
            last = days[0]
        out.append({"trip": trip, "shock": reason is None, "reason": reason})
    return out


def suggest_shock_weekends(goal: str, weeks: list[dict], profile: dict | None, race_date: date | None,
                           today: date, wanted: int) -> list[dict]:
    """Free weekends where a shock weekend is advised, the athlete deciding: {"start" (Saturday), "days", "gain_m",
    "hours", "weeks_before"}. `wanted`: as many as the category advises (low end of its range), minus those already planned; in a load week of the
    specific block (failing that, of the build), outside the last SHOCK_LAST_DAYS, without another race, at least
    SHOCK_GAP_DAYS from the other shock weekends and trips; closest to 5-6 weeks out first. `gain_m`: the week's D+
    target."""
    if not wanted or race_date is None:
        return []
    trips = [date.fromisoformat(t["start"]) for t in (profile or {}).get("trips", [])]
    wanted -= sum(1 for t in classify_trips(profile, race_date, today) if t["shock"])
    candidates = []
    for w in weeks:
        saturday = date.fromisoformat(w["monday"]) + timedelta(days=5)
        before = (race_date - saturday).days
        if (w.get("phase") not in ("specific", "build") or w.get("recovery_week") or w.get("race_week")
                or w.get("season_races") or w.get("trips") or saturday <= today or before <= SHOCK_LAST_DAYS):
            continue
        candidates.append((w["phase"] != "specific", abs(before / 7 - SHOCK_IDEAL_WEEKS), saturday, w))
    out: list[dict] = []
    for _, _, saturday, w in sorted(candidates, key=lambda c: c[:3]):
        if len(out) >= wanted:
            break
        taken = trips + [date.fromisoformat(s["start"]) for s in out]
        if any(abs((saturday - other).days) < SHOCK_GAP_DAYS for other in taken):
            continue
        gain = (w.get("vertical") or {}).get("gain_m") or 0
        out.append({"start": saturday.isoformat(), "days": 2, "gain_m": int(round(gain, -2)),
                    "hours": sum(shock_day_hours(goal, 2)), "weeks_before": round((race_date - saturday).days / 7)})
    return sorted(out, key=lambda s: s["start"])


def shock_day_hours(goal: str, n_days: int) -> list[float]:
    """Hours on foot of each day of a shock weekend of `n_days` days (category total, A § 3)."""
    total = SHOCK_HOURS.get(goal.removeprefix("trail-"), 6.0)
    shares = SHOCK_DAY_SHARES.get(min(max(n_days, 1), 3))
    return [round(total * s, 2) for s in shares] + [TRIP_EASY_HOURS] * max(n_days - 3, 0)


# === Vertical coverage and substitutes (V2-4.5, proposal § 4.4) ====================================
B2B_GAIN_SHARE = 0.6  # second day of a back-to-back: D+ target as a share of the long run's
COVERAGE_ALERT = 0.8  # below, in the specific block: substitutes proposed
SHOCK_ADVICE_WEEKS = (5, 6)  # a shock weekend or trip is advised 5-6 weeks before the race


def capped_long_gain(target_m: int, profile: dict | None, weekday: int) -> int:
    """D+ the long run can carry on its day: the target, within the most D+ of one run in the places of that day; none on a
    flat day."""
    if not profile or is_default(profile):
        return target_m
    place = long_place(profile, weekday)
    limit = place_outing(profile, place) if place else 0
    return target_m if limit is None else min(target_m, limit)


def long_place(profile: dict | None, weekday: int) -> str | None:
    """Place of the long run of that weekday: the one that allows the most D+ in a run; None on a flat day."""
    def most(place):
        limit = place_outing(profile, place)
        return math.inf if limit is None else limit
    return max((m for m in LONG_MEANS if profile and _has(profile, weekday, (m,))), key=most, default=None)


def long_climb_text(session: dict, profile: dict | None, weekday: int) -> str:
    """Sentence of a long run saying how its D+ is reached on the climbs of its place. Empty when they are not told."""
    gain, place = session.get("gain_m") or 0, long_place(profile, weekday)
    if not gain or not place or is_default(profile):
        return ""
    climb = place_climb(profile, place)
    if place != "nature":
        return f" Pass by your {climb} m {'hill' if place == 'road_hills' else 'stairs'}: about {math.ceil(gain / climb)} times up and down, the rest on the flat."
    return f" The climbs of your routes reach {climb} m D+ at most: link several." if climb and gain > climb * CLIMB_MARGIN else ""


def session_gain(s: dict, weekday: int, profile: dict) -> float:
    """D+ a session places on its day: its own, or for an easy run on hilly routes an easy walk-run rate. An easy run does
    not go up and down a hill."""
    if s.get("gain_m") is not None:
        return s["gain_m"]
    if s.get("kind") != "E" or not _has(profile, weekday, ("nature",)):
        return 0.0
    limit = place_outing(profile, "nature")
    return min(s.get("total_s", 0) / 3600 * EASY_OUTING_M_H, math.inf if limit is None else limit)


def week_placed(week: dict, profile: dict) -> int:
    """D+ the week's sessions place with the means of their days."""
    placed = sum(session_gain(s, date.fromisoformat(d["date"]).weekday(), profile) for d in week["days"] for s in d["sessions"])
    return int(round(placed, -1))


def coverage(weeks: list[dict], profile: dict | None, race_date: date | None, gain_per_km: float | None = None) -> dict | None:
    """Vertical coverage of a trail plan with a terrain profile: placed / demand per week (written into each week's
    `vertical`) and per block, and the substitutes when the specific block is below 80 % (in order: trip or shock
    weekend, climbing sessions, time on feet and strength). Terrain not filled in: the D+ placed is that of the
    planned km at the athlete's recent D+ per km (`gain_per_km`, app.plan.urban); unknown too, no coverage."""
    unknown = not profile or is_default(profile)
    if unknown and gain_per_km is None:
        return None
    blocks: dict[str, list[int]] = {}
    for w in weeks:
        v = w.get("vertical")
        if not v or not v.get("gain_m"):
            continue
        v["placed_m"] = int(round((w.get("planned_km") or 0) * gain_per_km, -1)) if unknown else week_placed(w, profile)
        v["coverage"] = round(v["placed_m"] / v["gain_m"], 2)
        if w["phase"] != "taper" and not w.get("recovery_week"):
            b = blocks.setdefault(w["phase"], [0, 0, 0])
            b[0] += v["gain_m"]
            b[1] += v["placed_m"]
            b[2] += 1
    if not blocks:
        return None
    where = "at your recent D+ per km" if unknown else "with your terrain"
    out = {"blocks": [{"phase": p, "demand_m": d, "placed_m": pl, "coverage": round(pl / d, 2) if d else 1.0,
                       "missing_per_week_m": int(round(max(d - pl, 0) / n, -1))} for p, (d, pl, n) in blocks.items()]}
    if unknown:
        out["estimated"] = True
    spec = next((b for b in out["blocks"] if b["phase"] == "specific"), None)
    if spec and spec["coverage"] < COVERAGE_ALERT:
        out["alert"] = (f"Specific block: {round(spec['coverage'] * 100)} % of the vertical demand placed {where}; "
                        f"about {spec['missing_per_week_m']} m D+ missing per week.")
        out["substitutes"] = substitutes(profile_or_default(profile), race_date)
    return out


def substitutes(profile: dict, race_date: date | None) -> list[str]:
    """Ways to close a vertical gap, in order (the plan does not pretend the gap is closed)."""
    out = []
    trip_days = {d for t in profile.get("trips", []) for d in trip_dates(t)}
    free = []
    if race_date:
        for weeks in sorted(SHOCK_ADVICE_WEEKS, reverse=True):
            sat = race_date - timedelta(weeks=weeks)
            sat += timedelta(days=(5 - sat.weekday()) % 7)
            if sat not in trip_days and sat + timedelta(days=1) not in trip_days:
                free.append(sat)
    if free:
        out.append(f"A mountain trip or a shock weekend on a free weekend 5-6 weeks before the race (e.g. the weekend "
                   f"of {free[0]:%d/%m}): add it in Calendar › Shock weekends and mountain trips.")
    elif race_date:
        out.append("Another mountain trip or shock weekend, earlier in the specific block (at least 3 weeks from the "
                   "others): add it in Calendar › Shock weekends and mountain trips.")
    else:
        out.append("A mountain trip or a shock weekend on a free weekend: add it in Calendar › Shock weekends and mountain trips.")
    names = {"stairs": "stairs", "stair_machine": "stair machine", "treadmill": "inclined treadmill"}
    has = {m for means in profile["days"].values() for m in means}
    mine = [label for m, label in names.items() if m in has]
    if mine:  # only what the terrain profile gives
        out.append(f"Climbing sessions in place of easy runs ({' or '.join(mine)}): added by the plan on the days that have them.")
    out.append("Time on feet, and strength: with it on, the weeks below 80 % get a climbing circuit (step-ups, lunges, "
               "squats). It trains the climbing muscles, about 100-200 m of climbing work, and does not close the gap.")
    return out
