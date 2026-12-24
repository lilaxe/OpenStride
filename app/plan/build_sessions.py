"""Quality workouts and long run placed in a week of the plan, its volume limits (part of the build of app.plan.generator)."""

from datetime import date, timedelta

from app.plan import (
    easy_runs as er,
    effort as ef,
    long_runs as lr,
    season_races as sr,
    sessions as ss,
    terrain as pt,
    trail_long as tl,
    tuning,
)
from app.plan.build_week import PRE_RACE_EASY_MAX_KM, WeekCarry, WeekWork, choose_q3_day, moved_long_km
from app.plan.goal_profile import RACE_WEEK_REMINDERS
from app.plan.periodization import TAPER
from app.plan.trail_goals import TRAIL_GOALS, easy_kmh
from app.plan.trajectory import easy_cap, ramp_limit
from app.plan.week_sessions import Q3_EXTRA_SHARE

Q2_DROP_TOLERANCE = 0.06  # minimum volume of the runs above the target by more than this (+ 1 km): 2nd quality dropped
OVERFILL_TOLERANCE = 0.1  # beyond, the week's optional easy runs are removed

# Selection rule shown for the dated workouts of the taper (workout detail, see special_session)
TAPER_RULES = {
    "long": "taper calendar: dated long run before the race, distance reduced from the peak",
    "taper_quality": "taper calendar: dated quality workout, shortened, race pace kept",
    "reminder": "race week: race-pace reminder, a few km at race pace",
    "reminder_short": "race week: short race-pace reminder",
}

# Plan update (build_plan's `previous_quality`): the workout the stored plan had on a day is kept if it
# still fits, unless the quality level of the week (VDOT of its paces) moved by at least this much
# (intensity slider, quality workouts run clearly faster / slower than planned): then the day's
# workout is chosen again for the new level.
QUALITY_REPICK_VDOT = 0.5


class SessionPlacement:
    """Methods of the plan build that place the sessions of a week (`WeekWork`)."""

    def _render_long(self, run: lr.LongRun, q_vdot: float, d: int) -> dict:
        """Rendered long run of weekday `d`: a distance and a D+ for a trail goal (`run.km` in km-effort,
        app.plan.trail_long), the road formats otherwise."""
        if self.trail:
            effort = run.km
            # Koop step on the efforts actually placed (shortened ones lower the reference), on the recent runs before
            best = self.trail_best or self.longest_recent_run_km
            if best:
                effort = min(effort, max(best * tuning.get("trail_max_step"), tl.MIN_HOURS * easy_kmh(self.vdot)))
            return self._render_outing(effort, self._long_gain(effort, d))
        return lr.render_long_run(self.goal, run, self.vdot, q_vdot, self.picker.race_pace)

    def _render_outing(self, effort: float, gain_m: float, second_day: bool = False) -> dict:
        return tl.render(*tl.outing(effort, gain_m, self.course), self.vdot, second_day)

    def _long_gain(self, effort: float, d: int, second_day: bool = False) -> int:
        """D+ asked of the long run (or second day) of weekday `d` in the week being built: the target of the week,
        within what the means of that day give."""
        g = self.g_now[0]
        v = self.vertical[g] if g < len(self.vertical) else None
        if not v:
            return 0
        target = int(round(v.long_gain_m * pt.B2B_GAIN_SHARE, -1)) if second_day else v.long_gain_m
        outing = {"total_s": effort / easy_kmh(self.vdot) * 3600, "b2b": second_day}
        return pt.capped_long_gain(outing, target, self.terrain_profile, d)

    def special_session(self, name: str, j: int, q_vdot: float, vol_factor: float = 1.0) -> tuple[str, dict] | None:
        """Dated workout of the last days before the race (taper calendar); its `selection` says so.
        `vol_factor`: reduction of the week, the dated long run follows it as any other long run."""
        picked = self._special_session(name, j, q_vdot, vol_factor)
        if picked and picked[0] in ("Q", "L"):
            kind, w = picked
            w = {**w, "selection": ss.selection(w, "work_km" if kind == "Q" else "total_km", None, [TAPER_RULES.get(name, TAPER_RULES["long"])])}
            return kind, w
        return picked

    def _special_session(self, name: str, j: int, q_vdot: float, vol_factor: float) -> tuple[str, dict] | None:
        if name == "long":
            gk = len(self.frames) - 1 - j // 7
            run = self.long_plan[gk] if 0 <= gk < len(self.frames) else None
            if not run or run.variant == "test":
                return None
            if vol_factor < 1 and not self.trail:
                run = lr.shorten(run, vol_factor)
            d = (self.calendar.race_date - timedelta(days=j)).weekday()
            return "L", self._render_long(lr.steady(run) if self._easy_day_back(d) else run, q_vdot, d)
        if name == "taper_quality":
            return "Q", self.picker.taper_quality(q_vdot, self.volumes[min(self.g_now[0], self.last)] or 0)
        if name == "reminder":
            km, minutes = self.profile.reminder
            return "Q", ss.race_reminder(self.goal, km, minutes, q_vdot, self.picker.race_pace)
        if name == "reminder_short" and self.goal == "marathon":
            km, minutes = RACE_WEEK_REMINDERS[1]
            return "Q", ss.race_reminder(self.goal, km, minutes, q_vdot, self.picker.race_pace)
        cap = easy_cap(self.volumes[min(self.g_now[0], self.last)] or 0, None, self.wk["profile"]["easy_share"])
        if j == 2:  # strides of D-2 (short races): day-before easy run shortened
            cap = min(cap, PRE_RACE_EASY_MAX_KM)
        return "E", ss.strides_run(cap, self.vdot)

    def long_view(self, run: lr.LongRun, q_vdot: float, d: int, days: dict[int, list[dict]]) -> dict:
        """Rendered long run; demanding format softened if the week carries a demanding quality (the
        day before, a 3rd quality, or a quality load above the strongest of the 4 previous weeks).
        The content is kept in the workout for the adaptation to perceived effort (app.plan.easy_runs)."""
        easy_back = self._easy_day_back(d) and run.variant != "easy"
        if easy_back:
            run = lr.steady(run)
        planned_variant = run.variant
        if run.variant in lr.DEMANDING:
            qs = [s for k in range(7) for s in days[k] if s["kind"] == "Q"]
            load = sum(er.quality_loads(qs, q_vdot, self.goal))
            recent = self.q_load_history[-4:]
            heavy = (any(s["kind"] == "Q" for s in days.get(d - 1, [])) or len(qs) >= 3
                     or (recent and load > er.HEAVY_WEEK_FACTOR * max(recent)))
            if heavy:
                run = lr.soften(run)
        view = self.view_of("L", self._render_long(run, q_vdot, d), q_vdot)
        view["long_spec"] = lr.asdict(run)
        if self.trail:
            view["selection"] = {"metric": "Km-effort", "value": self.load_km(view), "target": None, "rules": [
                "ladder: every other week, at most +20 % on your longest effort so far; about 70 % of it in between",
                f"at most {round(tuning.get('trail_long_week_share') * 100)} % of the week"
                + (f", {round(tl.RACE_KM_SHARE * 100)} % of the race distance" if self.course.max_km else "")
                + f" and about {TRAIL_GOALS[self.goal].longest_hours[1]:g} h"]}
            return view
        rules = ["distance: share of the week's volume, at most +10 % on the longest run of the last 4 weeks",
                 f"format: {lr.FORMAT_NAMES.get(run.variant, run.variant)} (formats of the phase in turn, "
                 "one run in two entirely easy)"]
        if run.variant != planned_variant:
            rules.append("softened: demanding quality workout in the same week")
        if easy_back:
            rules.append("kept easy: first days back after the interruption")
        view["selection"] = {"metric": "Distance", "value": run.km, "target": None, "rules": rules}
        if self.picker.race_pace:
            view["race_pace"] = [self.picker.race_pace.intensity, self.picker.race_pace.pace_s]
        return view

    def _recheck_limits(self, w: WeekWork, carry: WeekCarry, trips: list, adapted: bool) -> None:
        """Rendered workouts checked again: individual rounding and dated sessions can put the actual week over the limit
        even when its target was compliant. `adapted`: season doses or interruption in the week."""
        f = w.f
        taper = self.trail and f.phase == TAPER and not (f.race_week or w.stub)
        if w.upcoming and not (f.test or f.race_week):
            if taper and carry.taper_seconds and not adapted:
                self._trim_easy(w.days, carry.taper_seconds, "total_s")
            elif self.max_week_km and not (self.trail or adapted or trips):
                self._trim_easy(w.days, self.max_week_km, "total_km")
            if self.trail and self.max_week_km:
                self._fit_trail_cap(w)
        carry.taper_seconds = sum(s.get("total_s", 0) for s in w.sessions) if taper else None

    def _fit_trail_cap(self, w: WeekWork) -> None:
        """Trail week within the cap: easy runs shortened, then quality workouts dropped (a trip or a dated session can use
        the space previously left for quality)."""
        self._trim_easy(w.days, self.max_week_km, "total_km")
        for d in reversed(range(7)):
            if ef.total_effort(w.sessions) <= self.max_week_km + 1e-6:
                return
            w.days[d] = [s for s in w.days[d] if s["kind"] != "Q" or s.get("season_dose")]

    def _trim_easy(self, days, limit, metric):
        """Shorten ordinary easy runs before touching key workouts or fixed calendar events."""
        rows = [s for items in days.values() for s in items]
        if self.trail and metric == "total_km":
            excess = ef.total_effort(rows) - limit
        else:
            excess = sum(s.get(metric, 0) for s in rows if metric == "total_s" or s["kind"] in ("E", "Q", "L")) - limit
        if excess <= 1e-6:
            return
        easy = [(d, s) for d, items in days.items() for s in items if s["kind"] == "E" and not s.get("trip")
                and (s.get("role") in ss.EASY_ROLES or s.get("id") == "easy-strides")]
        for _, s in sorted(easy, key=lambda x: -x[1][metric]):
            excess -= self._shorten_easy(s, metric, excess)
        # Keep at least one aerobic run during the taper when no other easy day fits.
        for left, (d, s) in enumerate(sorted(easy, key=lambda x: x[1][metric])):
            if excess <= 1e-6 or self.maintenance or (metric == "total_s" and len(easy) - left == 1):
                break
            days[d].remove(s)
            excess -= s[metric]

    def _shorten_easy(self, s: dict, metric: str, excess: float) -> float:
        """Easy run `s` shortened in place by up to `excess` (km or s); returns what it lost."""
        old, km = s[metric], s["total_km"]
        role = s.get("role") or "strides"
        minimum = er.EASY_MIN_MINUTES.get(self.goal, er.EASY_MIN_MINUTES_DEFAULT)
        while old - s[metric] < excess - 1e-6 and km > 0:
            km -= ss.EASY_KM_STEP
            run = ss.role_easy_run(role, km, self.vdot, max_km=km, min_minutes=minimum,
                                   after_quality=bool(s.get("after_quality")), context=s.get("role_context"))
            if run["total_km"] >= s["total_km"]:
                if metric != "total_s" or role != "strides":
                    break
                # Preserve the easy outing when there is no time for optional strides.
                role, km = "assimilation", s["total_km"]
                continue
            view = self.view_of("E", run, self.vdot)
            view.update({key: s[key] for key in ("role", "role_context", "role_cap_km", "after_quality") if key in s})
            view["role"] = role
            s.clear()
            s.update(view)
        return old - s[metric]

    def _set_target(self, w: WeekWork, carry: WeekCarry) -> None:
        """Volume of the week after the dated long runs moved between weeks, the user's cap and the forward ramp.
        Dated long runs (D-14 / D-7) of a race at the start of the week fall in the calendar week following the one whose
        content they take. Their volume is counted where they are run: removed from the original week (its easy runs do
        not absorb it), added to the one receiving them (race week without a false alert)."""
        if w.stub:
            return
        w.moved_km = moved_long_km(w.specials, w.f.race_date, w.monday, w.g, self.last, self.long_plan, self.calendar.moved_long)
        w.target = max(w.target + w.moved_km, 0.0) * w.vol_factor
        if self.max_week_km and w.upcoming and w.vol_factor > 1:  # slider / forced load week never exceed the user's cap
            w.target = min(w.target, self.max_week_km)
        if w.upcoming and carry.prev_load_target is not None:  # forward ramp bounded by the achieved volume
            limit = ramp_limit(w.f, w.is_load, carry.prev_load_target, carry.peak_load_target, self.n_taper,
                               w.g in self.mini_weeks)
            if limit is not None and w.target > limit > 0:
                w.vol_factor *= limit / w.target
                w.target = limit

    def _add_third_quality(self, w: WeekWork) -> int | None:
        """3rd quality (+1 setting): a template easy run of the upcoming load weeks, subject to volume and budget
        (see WeekSessions.q3); a day without a neighbouring hard workout. Returns its day, if placed."""
        if not (w.upcoming and self.quality_delta >= 1 and self.picker.has_q2 and w.is_load):
            return None
        # chosen day: an easy run there becomes the 3rd quality; a rest day receives it and the easy run
        # best placed for a quality is removed (same number of runs); day taken by another
        # workout: the furthest from hard workouts
        q3_day, donor = choose_q3_day(w.slots, w.specials, self.q3_day_choice)
        if (q3_day is None or not self.picker.has_two_quality(w.f, w.quality, w.target, self.quality_budget(w.f, w.target))
                or sr.quiet_day(self.side, w.date_of(q3_day))):
            return None
        if donor is not None:
            del w.slots[donor]
        w.slots[q3_day] = "Q3"
        self.picker.n_extra = 1
        self.week_extra_easy[0] -= 1
        return q3_day

    def _prefer_stored(self, day: date, q_vdot: float, stub: bool) -> None:
        """Workouts of the stored plan on `day` kept by the rotation if they still fit (plan update,
        see `previous_quality`); none if the week's quality level moved by QUALITY_REPICK_VDOT or more."""
        stored = None if stub else (self.previous_quality or {}).get(day.isoformat())
        keep = stored and abs(stored["q_vdot"] - q_vdot) < QUALITY_REPICK_VDOT - 1e-6
        self.picker.rotation.prefer = set(stored["ids"]) if keep else set()

    def _place_sessions(self, w: WeekWork, q3_day: int | None) -> None:
        """Quality workouts, long run and test race of the week, the easy runs completing the volume afterwards."""
        if not w.stub:
            w.budget = self.quality_budget(w.f, w.target)
            w.free = self.quality_free_km(w.f, w.target)
        if q3_day is not None and w.budget is not None:
            w.budget = min(w.free, w.budget + Q3_EXTRA_SHARE * w.target)
        for d, kind in sorted(w.slots.items()):
            self._prefer_stored(w.date_of(d), w.q_vdot, w.stub)
            # workouts drawn for this day: those its means allow (terrain profile, V2-4.2)
            self.picker.day_means = self.alternatives.day_means = pt.day_means(self.terrain_profile, w.date_of(d), road=not self.trail)
            view = self._slot_view(w, d, kind)
            if view is None:
                continue
            if self.trail and view["kind"] == "Q":  # means, D+ and D- of the vertical work (app.plan.terrain)
                pt.add_vertical(view, self.picker.day_means, self.terrain_profile)
            self._put(w, d, view)
        if q3_day is not None:
            self._place_third_quality(w, q3_day)
        self.picker.rotation.prefer = set()
        if self.max_week_km and not (w.f.race_week or w.f.test or w.stub):
            self._fit_weekly_cap(w)
        # low volume: the dated easy runs (strides) are skipped if the week already overflows
        for d in sorted((d for d in w.specials if w.days[d] and w.days[d][0]["kind"] == "E"), reverse=True):
            if w.planned_km <= w.target * (1 + OVERFILL_TOLERANCE):
                break
            w.planned_km -= w.days[d][0]["total_km"]
            w.days[d] = []
            w.slots.pop(d)
        self.picker.day_means = self.alternatives.day_means = None

    def _put(self, w: WeekWork, d: int, view: dict) -> None:
        w.days[d].append(view)
        w.planned_km += self.load_km(view)

    def _make_easy(self, w: WeekWork, d: int) -> None:
        """Quality workout of day `d` taken out: an easy run fills its slot."""
        w.planned_km -= self.load_km(w.days[d][0])
        w.days[d].clear()
        w.slots[d] = "E"

    def _slot_view(self, w: WeekWork, d: int, kind: str) -> dict | None:
        """Session of a slot; None for an easy run and for the 3rd quality, placed after the others (km already taken)."""
        if d in w.specials:
            picked = self.special_session(w.specials[d], (w.f.race_date - w.date_of(d)).days, w.q_vdot, w.vol_factor)
            return self.view_of(picked[0], picked[1], w.q_vdot) if picked else None
        if kind == "Q1":
            return self._first_quality(w)
        if kind == "Q2":
            return self._second_quality(w, d)
        if kind == "L" and not w.stub and self.long_plan[w.src]:
            return self._long_session(w, d)
        if kind == "T" and w.f.test and w.f.test["key"] in self.tests:
            return dict(self.tests[w.f.test["key"]])
        if kind == "RC":  # B / C race of the season
            return dict(self.side_views[w.date_of(d)])
        return None

    def _first_quality(self, w: WeekWork) -> dict | None:
        w.q1 = self.picker.q1(w.f, w.quality, w.target, w.q_vdot, w.budget, w.free)
        w.q1_km = self.picker.size(w.q1)
        if not w.q1:
            return None
        view = self.view_of("Q", w.q1, w.q_vdot)
        self.with_alternatives(view, w.f, w.q_vdot)
        return view

    def _second_quality(self, w: WeekWork, d: int) -> dict | None:
        """2nd quality workout; it becomes an easy run, with a week warning, when the minimum volume of the week's runs is
        far above the target (low cap for the number of runs)."""
        picked = self.picker.q2(w.f, w.quality, w.target, w.q_vdot, w.budget, w.q1_km, w.free, w.q1)
        if not picked:
            return None
        w.q2, w.q2_km = picked[1], self.picker.size(picked[1])
        if w.ordinary:
            minimum = (w.q1_km + w.q2_km + (self.long_plan[w.src].km if self.long_plan[w.src] else 0.0)
                       + sum(1 for k in w.slots.values() if k == "E") * self.easy_floor(w.target))
            if minimum > w.target * (1 + Q2_DROP_TOLERANCE) + 1:
                w.q2, w.q2_km, w.q2_dropped = None, 0.0, True
                w.slots[d] = "E"
                return None
        view = self.view_of(picked[0], picked[1], w.q_vdot)
        self.with_alternatives(view, w.f, w.q_vdot)
        return view

    def _long_session(self, w: WeekWork, d: int) -> dict:
        run = self.long_plan[w.src]
        if self.trail:  # long effort on its ladder: only kept within its share of the reduced week
            share = tuning.get("trail_long_week_share")
            run = lr.shorten(run, min(1.0, share * w.target / run.km)) if run.km else run
        elif w.vol_factor < 1:
            run = lr.shorten(run, w.vol_factor)
        view = self.long_view(run, w.q_vdot, d, w.days)
        self.with_alternatives(view, w.f, w.q_vdot)
        return view

    def _place_third_quality(self, w: WeekWork, d: int) -> None:
        self._prefer_stored(w.date_of(d), w.q_vdot, w.stub)
        picked = self.picker.q3(w.f, w.quality, w.target, w.q_vdot, w.budget, w.free, w.q1_km + w.q2_km, [w.q1, w.q2])
        if not picked:
            w.slots[d] = "E"  # no room: becomes an easy run again
            return
        view = self.view_of(picked[0], picked[1], w.q_vdot)
        self.with_alternatives(view, w.f, w.q_vdot)
        if self.trail:
            pt.add_vertical(view, pt.day_means(self.terrain_profile, w.date_of(d), road=not self.trail), self.terrain_profile)
        self._put(w, d, view)

    def _fit_weekly_cap(self, w: WeekWork) -> None:
        """The weekly maximum is stricter than the normal target tolerance: optional quality dropped first, regardless of
        which weekday holds the primary."""
        for slot in (("Q3", "Q2", "Q1") if self.trail else ("Q3", "Q2")):
            if w.planned_km <= self.max_week_km + 1e-6:
                return
            d = next((d for d, kind in w.slots.items()
                      if kind == slot and d not in w.specials and w.days[d] and w.days[d][0]["kind"] == "Q"), None)
            if d is not None:
                self._make_easy(w, d)
                w.q2_dropped |= slot == "Q2"
        if w.f.phase != TAPER:
            return
        # A weekday race can place two dated quality workouts and a long run
        # in one taper week. Keep the final reminder, turn the earlier quality
        # into an easy slot and let the normal allocator fit the remaining km.
        qualities = [d for d in sorted(w.days) if w.days[d] and w.days[d][0]["kind"] == "Q"]
        for d in (qualities if self.trail else qualities[:-1]):
            if w.planned_km <= self.max_week_km + 1e-6:
                return
            self._make_easy(w, d)
            w.specials.pop(d, None)

    def _reach_target(self, w: WeekWork, remaining: float) -> None:
        """Target brought down to the volume the planned runs can carry (long run keeps its share)."""
        if remaining <= self.easy_floor(w.target) / 2 or self.bike_easy:
            return
        # the planned runs cannot carry this volume: the target becomes the achievable one
        w.target -= remaining
        # the long run was sized on the volume before this reduction: it keeps its share of the achieved week
        long_item = next(((d, s) for d, items in w.days.items() for s in items if s["kind"] == "L"), None)
        if long_item and self.long_plan[w.src] and not (self.road or w.f.test or w.f.race_week or w.stub):
            d, shown = long_item
            share = (lr.TWO_RUNS_LONG_SHARE if self.wk["profile"]["runs"] == 2
                     else tuning.get("trail_long_week_share" if self.trail else "long_max_share"))
            km = self.load_km(shown)
            allowed = share * (w.target - km) / (1 - share)
            if km > allowed >= lr.LONG_MIN_KM:
                run = lr.shorten(self.long_plan[w.src], allowed / self.long_plan[w.src].km)
                shorter = self.long_view(run, w.q_vdot, d, w.days)
                w.days[d] = [shorter if s is shown else s for s in w.days[d]]
                w.target += self.load_km(shorter) - km
        # short road race and trail: the trajectory keeps the volume before workout placement, so that
        # the recomputation of a frozen plan finds exactly the same workouts (a volume brought down to
        # the achievable then rounded would shorten easy runs and long runs at each recomputation)
        if self.store and self.traj and not w.stub and not self.road and not self.trail:
            self.traj["volumes"][w.g] = round((w.target / w.vol_factor - w.moved_km) / self.recovery_scale.get(w.g, 1.0), 1)
