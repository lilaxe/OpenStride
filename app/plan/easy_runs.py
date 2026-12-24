"""Easy runs by function and adaptation to perceived effort (RPE).

Each easy run is given a function according to the workouts around it, instead of an equal share of the
remaining volume:
- recovery: day after a long run, a test race or a race; very easy;
- assimilation: day after a quality workout (very easy, all the shorter as the workout
  was the hardest of the week or a hard workout follows; not after a light one, LIGHT_QUALITY_SHARE),
  day before a quality workout, or recovery / taper week;
- aerobic development: away from quality workouts; longer;
- strides: once a week at most, on an assimilation easy run the day before
  quality (never the day after a hard workout).
Each easy run is run by feel: distance + RPE (1-2, development 3-4), estimated time
(see sessions.EASY_ROLES).
An easy run is never turned into a quality workout; quality and long runs are not
touched. Volume is not pursued at the expense of recovery: a recovery
easy run stays short, the surplus goes to the other easy runs within their caps, and what remains
is removed from the week's volume (see generator).

Adaptation to perceived effort (layer applied at display time, without regenerating the plan): the last 5
recorded RPE are compared with the expected RPE of the workout planned that day. Fatigue (average gap of at
least +1, 2 of the last 3 at +2 or more, or pain): the easy runs of the next days become
recovery / assimilation, shortened, without strides. Well-absorbed workouts (last 3
RPE at most as expected, without pain): development easy runs lengthen a little.
"""

from contextlib import nullcontext
from datetime import date, timedelta

from app.plan import feedback as fb
from app.plan import long_runs as lr
from app.plan import sessions as ss
from app.plan.effort import retotal
from app.plan.intensity import session_km
from app.workouts.intensities import pace_overrides
from app.workouts.render import RacePace

ROLES = ("recovery", "assimilation", "development", "strides")
# share of the remaining volume of an easy run, relative (a development easy run carries more)
ROLE_WEIGHTS = {"recovery": 0.6, "assimilation": 1.0, "strides": 1.0, "development": 1.4}
# Shortest easy run worth running, in minutes (at the athlete's easy pace): below
# it, the remaining volume of the week is spread over fewer easy runs (one more rest
# day) rather than crumbled (2 × 4 km in a marathon prep). Published plans do not go
# below ~30-40 min in a marathon prep (Pfitzinger recovery runs: 6-8 km), 25-30 min
# over short distances.
EASY_MIN_MINUTES = {"marathon": 30, "half": 28}
EASY_MIN_MINUTES_DEFAULT = 25
HARD_KINDS = ("Q", "L", "T", "R")
QUALITY_KINDS = ("Q", "T", "R")
RECOVERY_AFTER = ("L", "T", "R")  # day after: recovery; day after a quality workout: assimilation
# Fixed durations (× the goal's minimal easy run), never lengthened to hold the volume:
RECOVERY_FACTOR = 1.3  # day after a long run (marathon: ~40 min)
ASSIM_AFTER_FACTOR = (1.15, 1.35)  # day after quality: from the hardest of the week to the lightest
NEXT_HARD_CUT = 0.1  # hard workout the next day: easy run shortened by as much
EVE_MAX_FACTOR = 1.4  # day before quality: at most 1.4 × the minimum
DEV_MIN_FACTOR = 1.5  # aerobic development served first up to 1.5 × the minimum (marathon: ~45 min)
# Volume left over by the function caps (e.g. a quality workout shorter than its share of the week):
# each easy run except a recovery run takes up to this many km more, within its weekly cap, so that
# the week stays close to its planned volume instead of dropping by the whole gap. 1.5 km left the
# weeks with a short 2nd quality 5-8 km under the others (volume in saw teeth, one week in two).
ABSORB_MAX_KM = 6.0
# A quality workout whose load is at most this share of the week's hardest (accelerations, strides,
# short hill sprints) needs no assimilation: the next day's easy run is not capped by it (the weeks
# holding such a workout otherwise fell short of their volume, one week in two).
LIGHT_QUALITY_SHARE = 0.5
# Load of a workout (comparison between workouts of the same week): km weighted by intensity
LOAD_WEIGHTS = {"speed": 1.4, "threshold": 1.0, "marathon": 0.6}
LOAD_TOTAL_WEIGHT = 0.3
PLACE_LABELS = {"L": "the long run", "T": "the test race", "R": "the race"}
HEAVY_WEEK_FACTOR = 1.15  # quality of the week > 1.15 × the strongest of the 4 before: long run softened

# Perceived effort adaptation
RPE_WINDOW = 5  # last recorded RPE analysed
RPE_MAX_AGE_DAYS = 14  # older RPE ignored
FATIGUE_MEAN_GAP = 1.0  # average gap (actual - expected) signalling accumulated fatigue
FATIGUE_BIG_GAP, FATIGUE_BIG_COUNT = 2, 2  # or 2 of the last 3 RPE at +2 or more
FRESH_MIN_RATED = 3  # well-absorbed workouts: the last 3 RPE at most as expected
ADAPT_HORIZON_DAYS = 9  # adapted easy runs: from the same day to D+9
FATIGUE_FACTOR = 0.85  # easy runs shortened in case of fatigue
FRESH_FACTOR = 1.1  # development easy runs lengthened (within their cap)
SEVERE_MEAN_GAP = 2.0  # accumulated fatigue: long run entirely easy
# Long runs: intense part × this factor (fatigue: half; well absorbed: +15 %)
LONG_FATIGUE_WORK, LONG_FRESH_WORK = 0.5, 1.15


def session_load(s: dict, vdot: float, goal: str | None) -> float:
    """Load of a hard workout. Quality (Q): quality load index B (min-eq, `load_b_quality`, see
    app.plan.dosing); legacy plans without it: km weighted by intensity (speed > threshold > marathon
    pace) plus a share of the total volume. Long run, test and race keep the km-based values: they are
    never compared with Q loads (only Q-vs-Q comparisons exist, see `quality_loads`)."""
    kind = s.get("kind")
    if kind == "Q" and s.get("load_b_quality") is not None:
        return float(s["load_b_quality"])
    if kind == "R":
        return 100.0
    km = s.get("total_km") or s.get("test_distance_km") or 0
    if kind == "L":
        return 0.5 * km + LOAD_WEIGHTS["marathon"] * ((s.get("mp_km") or 0) + (s.get("rp_km") or 0))
    by_group = session_km(s, vdot, goal)
    return LOAD_TOTAL_WEIGHT * km + sum(LOAD_WEIGHTS[g] * by_group.get(g, 0) for g in LOAD_WEIGHTS)


def quality_loads(sessions: list[dict], vdot: float, goal: str | None) -> list[float]:
    """Loads of quality workouts for one comparison: all in unit B, or, if one lacks `load_b_quality`
    (saved legacy plan), all with the km-based formula (units are never mixed)."""
    if all(s.get("load_b_quality") is not None for s in sessions):
        return [float(s["load_b_quality"]) for s in sessions]
    return [session_load({k: v for k, v in s.items() if k != "load_b_quality"}, vdot, goal) for s in sessions]


def _hard(sessions: list[dict]) -> dict | None:
    """Hard workout (quality, long, test, race) of a day, or None."""
    return next((s for s in sessions if s.get("kind") in HARD_KINDS), None)


def _place(s: dict) -> str:
    return PLACE_LABELS.get(s["kind"]) or f"\"{s.get('name', 'the workout')}\""


def _role(prev: dict | None, nxt: dict | None, light_week: bool, light_prev: bool, load_share: float) -> dict:
    """Function of an easy run between the hard workouts `prev` (the day before) and `nxt` (the day after).
    `light_prev`: `prev` is a light quality workout; `load_share`: its load compared with the hardest of the week."""
    cut = NEXT_HARD_CUT if nxt else 0.0
    after_txt = f" and before {_place(nxt)}" if nxt else ""
    if prev and prev["kind"] in RECOVERY_AFTER:
        return {"role": "recovery", "factor": RECOVERY_FACTOR - cut, "context": f"Recovery after {_place(prev)}{after_txt}"}
    if prev and not light_prev:
        # day after quality: the hardest of the week -> the shortest
        lo, hi = ASSIM_AFTER_FACTOR
        return {"role": "assimilation", "factor": hi - (hi - lo) * load_share - cut, "after_quality": True,
                "context": f"Assimilation after {_place(prev)}{after_txt}"}
    if nxt and nxt["kind"] in QUALITY_KINDS:
        return {"role": "assimilation", "factor": None, "context": f"Day before {_place(nxt)}"}
    if light_week:
        return {"role": "assimilation", "factor": None, "context": "Recovery week"}
    return {"role": "development", "factor": None,
            "context": f"Aerobic development, after a light workout ({_place(prev)})" if prev
            else "Aerobic development, away from quality workouts"}


def assign_roles(easy_days: list[int], sessions_by_day: dict[int, list[dict]], light_week: bool,
                 strides: bool, vdot: float, goal: str | None) -> dict[int, dict]:
    """Function of each easy run of the week: {day: {"role", "factor" (fixed duration, × minimum, or
    None: share of the remaining volume), "context" (text)}}. `sessions_by_day`: workouts per day (-1 =
    Sunday of the previous week). `light_week`: recovery, taper or race week (no
    development). `strides`: strides possible."""
    hard = {d: h for d, ss_ in sessions_by_day.items() if (h := _hard(ss_))}
    q_days = [d for d, h in hard.items() if h["kind"] == "Q"]
    q_loads = dict(zip(q_days, quality_loads([hard[d] for d in q_days], vdot, goal)))
    top_q = max(q_loads.values(), default=0.0)

    def light(day: int) -> bool:
        """Light quality workout on `day` (several in the week, this one at most LIGHT_QUALITY_SHARE of the hardest)."""
        return len(q_loads) > 1 and day in q_loads and top_q > 0 and q_loads[day] <= LIGHT_QUALITY_SHARE * top_q

    out = {d: _role(hard.get(d - 1), hard.get(d + 1), light_week, light(d - 1),
                    q_loads.get(d - 1, top_q) / top_q if top_q else 1.0) for d in easy_days}
    if strides:
        eve = next((x for d, x in out.items() if x["role"] == "assimilation" and x["factor"] is None
                    and (h := hard.get(d + 1)) and h["kind"] in QUALITY_KINDS), None)
        if eve:
            eve["role"] = "strides"
    return out


def allocate(roles: dict[int, dict], remaining: float, min_km: float, caps: dict[int, float]) -> dict[int, float]:
    """Km of each easy run, by priority, without exceeding the remaining volume:
    1. the minimal easy run for all;
    2. aerobic development up to DEV_MIN_FACTOR × minimum (the longest of the week);
    3. recovery and day-after-quality assimilation up to their fixed duration (never beyond);
    4. the rest pro rata of the function weights, up to each one's cap (day before quality:
       EVE_MAX_FACTOR × minimum);
    5. what is still left: up to ABSORB_MAX_KM more per easy run (recovery runs excluded), within
       `caps`. Volume beyond that is not run."""
    hi = {}
    for d, x in roles.items():
        if x["factor"] is not None:
            hi[d] = min(caps[d], min_km * x["factor"])
        elif x["role"] in ("assimilation", "strides"):
            hi[d] = min(caps[d], min_km * EVE_MAX_FACTOR)
        else:
            hi[d] = caps[d]
    km = {d: min(min_km, hi[d]) for d in roles}
    spare = remaining - sum(km.values())

    def fill(days: list[int], limit: dict[int, float]) -> None:
        nonlocal spare
        open_days = [d for d in days if km[d] < limit[d] - 1e-6]
        while spare > 0.05 and open_days:
            weight = sum(ROLE_WEIGHTS[roles[d]["role"]] for d in open_days)
            given = 0.0
            for d in list(open_days):
                add = min(spare * ROLE_WEIGHTS[roles[d]["role"]] / weight, limit[d] - km[d])
                km[d] += add
                given += add
                if km[d] >= limit[d] - 1e-6:
                    open_days.remove(d)
            spare -= given
            if given < 1e-6:
                break

    dev = [d for d, x in roles.items() if x["role"] == "development"]
    fill(dev, {d: min(hi[d], min_km * DEV_MIN_FACTOR) for d in dev})
    fill([d for d, x in roles.items() if x["factor"] is not None], hi)
    fill([d for d, x in roles.items() if x["factor"] is None], hi)
    absorb = [d for d, x in roles.items() if x["role"] != "recovery"]
    fill(absorb, {d: max(km[d], min(caps[d], km[d] + ABSORB_MAX_KM)) for d in absorb})
    return km


# --- Perceived effort adaptation --------------------------------------------------------------------

def rpe_state(plan: dict, today: date) -> dict:
    """Fitness state from the last recorded RPE: "fatigue", "fresh" or "neutral", with the average
    gap from the expected RPE and the reasons (text)."""
    since = (today - timedelta(days=RPE_MAX_AGE_DAYS)).isoformat()
    rated = []
    for week in plan.get("weeks", []):
        for day in week["days"]:
            if not since <= day["date"] <= today.isoformat():
                continue
            expected = fb.expected_rpe(day)
            for r in day.get("done", []):
                if r.get("sport") == "run" and (r.get("rpe") or r.get("pain")):
                    rated.append({"date": day["date"], "rpe": r.get("rpe"), "expected": expected,
                                  "pain": bool(r.get("pain"))})
    rated.sort(key=lambda x: x["date"])
    last = rated[-RPE_WINDOW:]
    gaps = [x["rpe"] - x["expected"] for x in last if x["rpe"]]
    state = {"state": "neutral", "rated": len(gaps), "mean_gap": None, "reasons": []}
    if gaps:
        state["mean_gap"] = round(sum(gaps) / len(gaps), 1)
    state["severe"] = False
    if any(x["pain"] for x in last):
        state.update(state="fatigue", severe=True, reasons=["pain reported recently"])
    elif gaps and len(gaps) >= 2 and state["mean_gap"] >= FATIGUE_MEAN_GAP:
        state.update(state="fatigue", severe=state["mean_gap"] >= SEVERE_MEAN_GAP, reasons=[
            f"RPE {_signed(state['mean_gap'])} vs plan (last {len(gaps)})"])
    elif sum(g >= FATIGUE_BIG_GAP for g in gaps[-3:]) >= FATIGUE_BIG_COUNT:
        state.update(state="fatigue", severe=True, reasons=["2 of the last 3 much harder than planned"])
    elif len(gaps) >= FRESH_MIN_RATED and all(g <= 0 for g in gaps[-FRESH_MIN_RATED:]):
        state.update(state="fresh", reasons=[f"last {FRESH_MIN_RATED} well absorbed"])
    return state


def _signed(x: float) -> str:
    return f"{'+' if x > 0 else ''}{x:g}"


def _adapted_role(role: str, state: str) -> str:
    if state == "fatigue" and role in ("development", "strides"):
        return "assimilation"
    return role


def adapt_upcoming(plan: dict, today: date, min_minutes: int = 25) -> dict:
    """Easy runs and long runs from the same day to D+ADAPT_HORIZON_DAYS rewritten according to the fitness state
    (rpe_state); returns the state, with the modified dates. Workouts of an earlier plan (without function
    nor long-run content): unchanged."""
    state = rpe_state(plan, today)
    state["changed"] = []
    plan["easy_adapt"] = state
    vdot = plan.get("vdot")
    if state["state"] == "neutral" or not vdot:
        return state
    horizon = (today + timedelta(days=ADAPT_HORIZON_DAYS)).isoformat()
    for week in plan.get("weeks", []):
        touched = False
        for day in week["days"]:
            if not today.isoformat() <= day["date"] <= horizon or day.get("done"):
                continue
            for i, s in enumerate(day["sessions"]):
                if s.get("kind") == "L" and s.get("long_spec"):
                    view = _adapted_long(plan, week, s, state)
                    if view:
                        day["sessions"][i] = view
                        state["changed"].append(day["date"])
                        touched = True
                    continue
                role = s.get("role")
                if s.get("kind") != "E" or role not in ROLES:
                    continue
                new_role = _adapted_role(role, state["state"])
                cap = s.get("role_cap_km") or s["total_km"]
                if state["state"] == "fatigue":
                    km = s["total_km"] * FATIGUE_FACTOR
                elif role == "development":
                    km = min(s["total_km"] * FRESH_FACTOR, cap)
                else:
                    continue
                w = ss.role_easy_run(new_role, km, vdot, max_km=cap, min_minutes=min_minutes,
                                     after_quality=bool(s.get("after_quality")), context=s.get("role_context"))
                if abs(w["total_km"] - s["total_km"]) < 0.3 and new_role == role:
                    continue
                view = ss.session_view("E", w, vdot)
                view.update(role=new_role, role_base=role, role_cap_km=cap, adapted=state["state"],
                            role_context=s.get("role_context"),
                            **({"after_quality": True} if s.get("after_quality") else {}))
                day["sessions"][i] = view
                state["changed"].append(day["date"])
                touched = True
        if touched:
            retotal(week)
    return state


def _adapted_long(plan: dict, week: dict, s: dict, state: dict) -> dict | None:
    """Long run adapted to perceived effort, same distance: accumulated fatigue -> entirely easy;
    RPE too high -> intense part halved (removed if too short); workouts well
    absorbed -> varied formats slightly longer (race pace unchanged). None: unchanged (a trail one is already easy)."""
    if s.get("trail_hours"):
        return None
    run = lr.LongRun(**s["long_spec"])
    if run.variant == "test" or (run.variant == "easy" and not (state["state"] == "fatigue" and state["severe"])):
        return None
    if state["state"] == "fatigue":
        if state["severe"]:  # accumulated fatigue: entirely at base endurance
            new = lr.replace(run, variant="easy", mp_km=0.0, rp_km=0.0, work_km=0.0, low=True)
        else:
            new = lr.scale_work(run, LONG_FATIGUE_WORK)
    else:
        new = lr.scale_work(run, LONG_FRESH_WORK)
    if new == run:
        return None
    goal, vdot = plan.get("goal"), plan.get("vdot")
    q_vdot = week.get("quality_vdot") or vdot
    rp = s.get("race_pace")
    race_pace = RacePace(rp[0], rp[1]) if rp else None
    w = lr.render_long_run(goal, new, vdot, q_vdot, race_pace)
    road = goal in ("5k", "10k", "half")
    view = ss.session_view("L", w, q_vdot, race_intensity=ss.RACE_INTENSITY.get(goal) if road else None)
    view.update(long_spec=lr.asdict(new), long_base=run.variant, adapted=state["state"],
                **({"race_pace": rp} if rp else {}),
                **({"alternatives": s["alternatives"]} if s.get("alternatives") else {}))
    return view


def adapt_plan(plan: dict, today: date) -> dict:
    """adapt_upcoming with the minimal easy-run duration of the plan's goal and its entered
    sector paces (already in place during generation)."""
    paces = plan.get("pace_overrides")
    with pace_overrides(paces) if paces else nullcontext():
        return adapt_upcoming(plan, today, EASY_MIN_MINUTES.get(plan.get("goal"), EASY_MIN_MINUTES_DEFAULT))
