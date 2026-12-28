"""What is laid over the placed sessions of a week: back-to-back weekend, mountain trips, doses of the B races,
strength, rides, interruption (part of the build of app.plan.generator)."""

import math
from datetime import date, timedelta

from app.fitness.vdot import race_time_s
from app.plan import interruption as ir, season_dose as sd, sessions as ss, terrain as pt, trail_long as tl, tuning
from app.plan.build_week import WeekWork, race_day_of_week
from app.plan.periodization import TAPER
from app.plan.placement import add_rides, add_strength, strength_count
from app.plan.trail_goals import TRAIL_GOALS, easy_kmh
from app.plan.trajectory import MIN_EASY_KM
from app.workouts.render import RacePace

STRIDES_SESSION = "easy-strides"
STRENGTH_TAPER = 1  # strength sessions of a taper week


class WeekOverlays:
    """Methods of the plan build that change a week once its sessions are placed (`WeekWork`)."""

    def _back_to_back(self, days: dict, slots: dict, specials: dict, effort: float) -> float:
        """Second day of a back-to-back weekend, the day after the long run (long run on the last day: moved one day
        earlier when that day is free, so the long day comes first), in place of an easy run or rest, on a day with
        hilly routes or a hill when the terrain is described; returns the km-effort added."""
        long_day = next((d for d in range(7) if any(s["kind"] == "L" for s in days[d])), None)
        if long_day is None:
            return 0.0

        def free(d):
            return (0 <= d < 7 and d not in specials and slots.get(d) in ("E", None, "rest") and not days[d]
                    and self._long_means_ok(d))
        if long_day == 6 and free(5) and 6 not in specials:  # long run first, then the second day
            days[5], days[6] = days[6], []
            slots[5], long_day = "L", 5
            slots.pop(6, None)
        for d in (long_day + 1, long_day - 1):
            if free(d):
                view = self.view_of("L", self._render_outing(effort, self._long_gain(d, True), True), self.vdot)
                view["b2b"] = True
                days[d].append(view)
                slots[d] = "B2B"
                return self.load_km(view)
        return 0.0

    def _long_means_ok(self, d: int) -> bool:
        """Day `d` has hilly routes or a hill (always true when the terrain is not described)."""
        p = self.terrain_profile
        return not p or pt.is_default(p) or any(m in p["days"].get(str(d), []) for m in pt.LONG_MEANS)

    def _apply_trips(self, days: dict, slots: dict, monday: date) -> list[dict]:
        """Mountain trips falling in the week. Shock weekend: its days carry long efforts at low intensity (hours by
        category, D+ of the trip shared out), which replace the week's long run and back-to-back; the day before
        carries no quality workout and the day after is a rest day (no quality the next day either). A trip that
        cannot be a shock weekend gives easy outings. Returns the trips shown on the week."""
        shown = []
        week = [monday + timedelta(days=d) for d in range(7)]
        for item in self.trips:
            trip, dates = item["trip"], pt.trip_dates(item["trip"])
            place = trip.get("place") or "Mountain trip"
            inside = [d for d in range(7) if week[d] in dates]
            if inside:
                shown.append({"place": place, "start": trip["start"], "days": trip["days"], "shock": item["shock"],
                              **({"reason": item["reason"]} if item["reason"] else {})})
            efforts = self._trip_efforts(item, dates, days)
            added = 0
            if inside and item["shock"]:  # the trip replaces the week's long run and back-to-back
                for d in range(7):
                    days[d] = [s for s in days[d] if s["kind"] != "L"]
                added = sum(1 for d in inside if not any(x["kind"] in ("Q", "E", "L") for x in days[d]))
            for d in inside:
                self._place_trip_day(days, slots, d, i=dates.index(week[d]), item=item, dates=dates, efforts=efforts,
                                     place=place)
            self._drop_easy_before(days, slots, min(inside, default=0), added)
            if item["shock"]:
                self._ease_around(days, slots, week, dates)
        return shown

    @staticmethod
    def _drop_easy_before(days: dict, slots: dict, first: int, added: int) -> None:
        """Trip days on a rest day: as many easy runs of the week before the trip are dropped (same number of runs)."""
        for d in reversed(range(first)):
            if added <= 0:
                break
            if days[d] and all(x["kind"] == "E" for x in days[d]):
                days[d], added = [], added - 1
                slots.pop(d, None)

    def _ease_around(self, days: dict, slots: dict, week: list[date], dates: list[date]) -> None:
        """Load reduced the day before a shock weekend, recovery after it."""
        for d in range(7):
            if week[d] == dates[0] - timedelta(days=1) or week[d] == dates[-1] + timedelta(days=2):
                days[d] = [self._easy_instead(s) if s["kind"] == "Q" else s for s in days[d]]
            elif week[d] == dates[-1] + timedelta(days=1):
                days[d] = [s for s in days[d] if s["kind"] not in ("Q", "E", "L")]
                slots.pop(d, None)

    def _trip_efforts(self, item: dict, dates: list, days: dict) -> list[float]:
        """Km-effort of each day of a trip: hours of a shock weekend by category, otherwise of easy outings, at the
        easy speed."""
        easy = easy_kmh(self.vdot)
        hours = pt.shock_day_hours(self.goal, len(dates)) if item["shock"] else [pt.TRIP_EASY_HOURS] * len(dates)
        efforts = [h * easy for h in hours]
        if item["shock"]:  # no jump beyond the long effort step from the longest effort so far (before any: the
            # week's own long run, which the trip replaces), nor beyond the category's longest effort
            week_long = max((self.load_km(x) for k in range(7) for x in days[k]
                             if x["kind"] == "L" and not x.get("b2b") and not x.get("trip")), default=0)
            base = self.trail_best * tuning.get("trail_max_step") if self.trail_best else max(week_long, easy)
            cap = min(base, TRAIL_GOALS[self.goal].longest_hours[1] * easy)
            efforts = [min(e, cap) for e in efforts]
            if self.max_week_km:
                # The trip dates are fixed. Scale their training together, separately for each calendar week.
                for monday in {day - timedelta(days=day.weekday()) for day in dates}:
                    indices = [i for i, day in enumerate(dates) if 0 <= (day - monday).days < 7]
                    total = sum(efforts[i] for i in indices)
                    if total > self.max_week_km:
                        for i in indices:
                            efforts[i] = math.floor(efforts[i] * self.max_week_km / total * 10) / 10
        return efforts

    def _place_trip_day(self, days: dict, slots: dict, d: int, *, i: int, item: dict, dates: list, efforts: list[float],
                        place: str) -> None:
        """Day `d` (day `i` of the trip) of a trip inside the week: its long effort or easy outing."""
        trip = item["trip"]
        effort = efforts[i]
        keep_long = None
        if not item["shock"]:  # easy outing: only instead of a planned run, never longer than it
            planned = max((self.load_km(x) for x in days[d] if x["kind"] in ("E", "L", "Q")), default=0)
            if not planned:
                return
            effort = min(effort, planned)
            # the week's long run (outside the last 21 days) keeps its size and its D+
            keep_long = next((x for x in days[d] if x["kind"] == "L" and not x.get("b2b")), None)
            if keep_long is not None and not item["reason"].startswith("too close"):
                effort = planned
            else:
                keep_long = None
        gain = (trip.get("gain_m") or 0) * effort / max(sum(efforts), 0.1)
        if keep_long is not None:
            gain = keep_long.get("gain_m") or 0
        elif not item["shock"]:  # easy outing: no more climbing than an easy walk-run carries
            gain = min(gain, effort / easy_kmh(self.vdot) * pt.EASY_OUTING_M_H)
        view = self.view_of("L", self._render_outing(effort, gain, i > 0), self.vdot)
        gain = view["gain_m"]
        view.update(trip=place, means="nature")
        kind_text = (f"shock weekend, day {i + 1} of {len(dates)}: long, low intensity (HR zone 1-2, hike the "
                     "steep parts)") if item["shock"] else f"easy outing ({item['reason'].split(':')[0]})"
        view["description"] = f"{place}: {kind_text}" + ("." if keep_long is not None else f"; about {gain} m D+.")
        if keep_long is not None:
            view["_long"] = True  # the texts of the week's long run apply (consumed in the week record)
        days[d] = [view]
        slots[d] = "L" if i == 0 else "B2B"

    def _apply_interruption(self, days: dict, i: int, monday: date) -> int:
        """Days of the week inside the declared interruption: runs become cross-training of the allowed modes (app.plan.
        interruption); no fast running on the first days back (`easy_return`). Returns the days replaced."""
        it = self.interruption
        start, end = ir.span(it, self.today)
        count = 0
        for d in range(7):
            day = monday + timedelta(days=d)
            if start <= day <= end:
                days[d] = ir.replace_day(days[d], it, self.trail, i * 7 + d, d)
                count += 1
            elif ir.easy_return(it, self.today, day):
                days[d] = [self._easy_return_run(s) for s in days[d]]
        return count

    def _easy_day_back(self, d: int) -> bool:
        """Weekday `d` of the week being built is one of the first days of running after the interruption."""
        day = self.first_monday + timedelta(weeks=self.g_now[0] - self.offset, days=d)
        return bool(self.interruption) and ir.easy_return(self.interruption, self.today, day)

    def _easy_return_run(self, s: dict) -> dict:
        """Session of the first days back without its fast running (long runs: see `long_view`)."""
        reason = "first days back after the interruption."
        if s["kind"] == "Q":
            return self._easy_instead(s, f"Easy instead of a quality workout: {reason}")
        if s["kind"] == "T":  # the test takes the place of a long run: about one easy hour at most
            return self._easy_instead(s, f"Easy instead of the test: {reason}", max_km=easy_kmh(self.vdot))
        if s.get("id") == STRIDES_SESSION:
            return self._easy_instead(s, f"Without strides: {reason}", share=1.0)
        s.pop("alternatives", None)  # the other formats of a long run hold fast parts
        return s

    def _apply_doses(self, days: dict, g: int, monday: date, q_vdot: float) -> list[str]:
        """Maintenance dose of a B race of the other family in week `g` (app.plan.season_dose): race-pace session
        (trail plan), vertical session and hilly long run (road plan). Returns the lines shown on the week."""
        shown = []
        if g in self.doses.race_pace:
            shown += self._dose_race_pace(days, self.doses.race_pace[g], monday, q_vdot)
        if g in self.doses.vertical:
            shown += self._dose_vertical(days, *self.doses.vertical[g], monday)
        if g in self.doses.hilly_long:
            shown += self._dose_hilly_long(days, *self.doses.hilly_long[g])
        return shown

    def _dose_race_pace(self, days: dict, r, monday: date, q_vdot: float) -> list[str]:
        """One quality workout of the week at the race pace of `r`, rather not a hill one."""
        qs = [(d, i, x) for d in range(7) for i, x in enumerate(days[d]) if x["kind"] == "Q"]
        flat = [q for q in qs if q[2].get("category") != "Hills"] or qs[1:] or qs
        view = self._race_pace_dose(r, q_vdot, monday + timedelta(days=flat[0][0])) if flat else None
        if not view:
            return []
        d, i, _ = flat[0]
        days[d][i] = view
        return [f"{r.name}: one session at its race pace (B race on {r.date.isoformat()})"]

    def _dose_vertical(self, days: dict, r, gain: int, monday: date) -> list[str]:
        """Vertical session instead of the longest easy run whose day has the means for it."""
        easy = [d for d in range(7) if days[d] and all(x["kind"] == "E" for x in days[d])]
        easy.sort(key=lambda d: -sum(x.get("total_s", 0) for x in days[d]))
        for d in easy:
            view = self._vertical_dose(r, gain, monday + timedelta(days=d))
            if view:
                days[d] = [view]
                return [f"{r.name}: a vertical session of about {view['gain_m']} m D+ (trail B race on "
                        f"{r.date.isoformat()})"]
        return []

    @staticmethod
    def _dose_hilly_long(days: dict, r, gain: int) -> list[str]:
        """Long run of the week on a hilly route."""
        shown = []
        for x in (x for d in range(7) for x in days[d] if x["kind"] == "L" and not x.get("b2b") and not x.get("gain_m")):
            x["gain_m"] = gain
            x["description"] = (x.get("description", "") + f" Hilly long run for {r.name}: a route with "
                                f"about {gain} m D+, easy effort on the climbs.").strip()
            shown.append(f"{r.name}: hilly long run, about {gain} m D+")
        return shown

    def _race_pace_dose(self, r, q_vdot: float, day: date) -> dict | None:
        """Session at the race pace of a road B race (shortest of its race-pace workouts)."""
        key = ss.RACE_INTENSITY.get(r.goal)
        km = r.distance_km or sd.ROAD_KM.get(r.goal)
        if not key or not km:
            return None
        means = pt.day_means(self.terrain_profile, day)
        cands = pt.keep_allowed(ss.pool(["Race pace"], r.goal, self.level, "specific"), means, self.terrain_profile)
        rp = RacePace(key, race_time_s(self.level_vdot, km) / km)
        w = ss.Rotation().pick(cands, q_vdot, shortest=True, race_pace=rp)
        if not w:
            return None
        view = ss.session_view("Q", w, q_vdot, race_intensity=key)
        view["selection"] = ss.selection(w, "work_km", None, [f"maintenance dose of the B race {r.name}"])
        view["description"] = (view.get("description", "") + f" Maintenance dose for {r.name}: its race pace, "
                               "without a full taper.").strip()
        view["season_dose"] = r.name
        return view

    def _vertical_dose(self, r, gain: int, day: date) -> dict | None:
        """Low-intensity vertical session (power hike, else stairs) closest to `gain` m D+ on that day's means."""
        means = pt.day_means(self.terrain_profile, day)
        pool = pt.keep_allowed(ss.pool(["Hills"], r.goal, self.level, "build"), means, self.terrain_profile)
        best = None
        for domain in ("trail_hike", "trail_stairs"):
            for w in (w for w in pool if w.get("domain") == domain):
                view = ss.session_view("Q", ss.by_id(w["id"], self.vdot), self.vdot)
                pt.add_vertical(view, means, self.terrain_profile)
                if view.get("gain_m") and (best is None or abs(view["gain_m"] - gain) < abs(best["gain_m"] - gain)):
                    best = view
            if best:
                break
        if best:
            best["description"] = (best.get("description", "") + f" Maintenance dose for {r.name} (trail B race).").strip()
            best["season_dose"] = r.name
        return best

    def _easy_instead(self, session: dict, reason: str = "Easy instead of a quality workout: shock weekend next to it.",
                      *, share: float = 0.7, max_km: float | None = None) -> dict:
        """Easy run of about the same time instead of a workout with fast running (around a shock weekend, first days
        back after an interruption)."""
        km = max(MIN_EASY_KM, round(min(session.get("total_km", 8) * share, max_km or math.inf), 1))
        view = ss.session_view("E", ss.role_easy_run("assimilation", km, self.vdot, min_minutes=20), self.vdot)
        view.update(role="assimilation", role_cap_km=km)
        view["description"] = f"{view.get('description', '')} {reason}".strip()
        return view

    def _add_second_day(self, w: WeekWork) -> None:
        """Back-to-back weekend: the second outing is reserved before filling the easy days."""
        if w.stub or w.src not in self.b2b:
            return
        second = self.b2b[w.src]
        if first := next((s for d in w.days for s in w.days[d] if s["kind"] == "L" and not s.get("b2b")), None):
            # the first day may have been shortened (progression, share of the week): the second follows it
            second = min(second, max(tl.MIN_HOURS * easy_kmh(self.vdot), tuning.get("trail_b2b_share") * self.load_km(first)))
        if self.max_week_km:
            second = min(second, self.max_week_km - w.planned_km)
        if not self.max_week_km or second >= tl.MIN_HOURS * easy_kmh(self.vdot):
            w.planned_km += self._back_to_back(w.days, w.slots, w.specials, second)

    def _overlay_week(self, w: WeekWork) -> tuple[list[dict], list[str], int]:
        """Trips, season doses, extras and interruption laid over the placed sessions, in this order. Returns the
        trips shown on the week, the dose lines and the number of days replaced by the interruption."""
        trips = self._apply_trips(w.days, w.slots, w.monday) if self.trips and not w.stub else []
        doses = self._apply_doses(w.days, w.g, w.monday, w.q_vdot) if self.doses and not w.stub else []
        self._add_extras(w)
        interrupted = self._apply_interruption(w.days, w.i, w.monday) if self.interruption and not w.stub else 0
        return trips, doses, interrupted

    def _annotate_record(self, record: dict, w: WeekWork, trips: list[dict], doses: list[str]) -> None:
        """Trips, return ramp, cross-training and season doses of the week, added to its record."""
        if trips:
            record["trips"] = trips
        if self.interruption and not w.stub and (factor := ir.ramp_factor(self.interruption, self.today, w.monday)) < 1.0:
            record["return_ramp"] = factor  # volume share of the return weeks (app.plan.interruption)
        if self.interruption and record["test"] and not any(s["kind"] == "T" for s in w.sessions):
            record["test"] = None  # test of the week replaced: during the break, or on the first days back
        cross = ir.channels(w.sessions)
        if cross["sessions"]:
            record["cross_training"] = cross  # metabolic minutes and D+ of the climbing modes
        if doses:
            record["season_doses"] = doses

    def _add_vertical(self, record, days, f, g) -> None:
        """Trail: D+ / D- targets of the week in its record, texts of its long run about its D+ and descent. A race without D+
        has no target: its long runs still progress and carry their notes."""
        if not self.trail:
            return
        v = self.vertical[g] if g < len(self.vertical) else None  # app.plan.load_channels
        if v:
            record["vertical"] = {"gain_m": v.gain_m, "descent_m": v.descent_m, "big_descent": v.big_descent}
        for d in range(7):
            for s in days[d]:
                if s["kind"] == "L" and not s.get("b2b") and (not s.get("trip") or s.pop("_long", None)):  # other trip days carry their own D+
                    if not (f.recovery or f.phase == TAPER or f.race_week) and s.get("trail_hours"):
                        self.trail_best = max(self.trail_best, self.load_km(s))
                    if v and s["gain_m"] < v.long_gain_m:
                        terrain = pt.capped_long_gain(v.long_gain_m, self.terrain_profile, d) < v.long_gain_m
                        s["description"] = (s.get("description", "") + (
                            (f" Your places give about {s['gain_m']} m D+ on this run (target {v.long_gain_m} m)." if s["gain_m"] else
                             f" Flat day: none of the {v.long_gain_m} m D+ aimed at; climbing sessions and strength make up for part of it.")
                            if terrain else f" D+ kept to what this distance allows (target {v.long_gain_m} m).")).strip()
                    if g in self.long_notes:  # gut training, night run, gear test (app.plan.trail_content)
                        s["description"] = " ".join([s.get("description", ""), *self.long_notes[g]]).strip()
                    if v and v.big_descent and s["gain_m"]:
                        s["description"] = (s.get("description", "") + " Big descent this week: choose a route "
                                            f"whose {s['gain_m']} m D- come in long continuous descents, run relaxed "
                                            "with short steps." + (
                                                f" The stimulus asks for about {v.descent_m} m D-: more than your "
                                                "terrain gives on this run, a mountain trip that week reaches it."
                                                if s["gain_m"] < v.descent_m else ""))

    def _add_extras(self, w: WeekWork) -> None:
        """Strength, endurance rides and the race itself added to the week."""
        if self.strength and not w.f.race_week:
            count = STRENGTH_TAPER if w.f.taper_step is not None else strength_count(self.strength_per_week, self.strength_days)
            add_strength(w.days, w.slots, w.f.phase, count, trail=self.trail, chosen=self.strength_days,
                         machine=pt.machine_days(self.terrain_profile))
        if self.hours_per_week and not w.f.race_week:
            reached = max(v for v in self.volumes[: w.g + 1] if v is not None)
            add_rides(w.days, w.slots, self.hours_per_week * 3600 * min(w.target / max(reached, 1), 1.0))

        race_day = race_day_of_week(w.f.race_date, w.monday)
        if race_day >= 0:
            w.days[race_day].append({
                "kind": "R", "id": "race", "name": self.race["name"],
                "total_text": f"{self.race['distance_km']:g} km" if self.race.get("distance_km") else "",
                "race_km": self.race.get("distance_km"),  # shown beside the week total (not in planned_km)
                **({"race_gain_m": self.race.get("elevation_gain_m")} if self.trail else {}),
            })
