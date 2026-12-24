"""Season plan: every race of the season with its own preparation, joined into one plan.

The races that end a preparation ("anchors", chosen by app.plan.service.season_anchors) are taken in date order.
The plan is a sequence of blocks:

1. a preparation per anchor, built like any plan for that race (its distance, road or trail, its priority: A full
   peak and taper, B / C only a lightened race week), with the B / C races that fall inside it placed by their own
   rules (app.plan.season_races);
2. after each anchor, the recovery: a reverse taper by race (RECOVERY: weekly volume as a share of the previous
   peak, fewer runs in the first weeks, no quality), never shortened by the next race;
3. the preparation of the next anchor from the Monday after the transition.

When an anchor leaves fewer than MIN_BUILD_WEEKS of build after the recovery, it gets no preparation: it is placed
in the recovery as a race run for the finish, and the recovery goes on after it (the lower of the two reverse tapers
week by week, then the rest of the finish race's own). The frozen trajectory
holds one trajectory per preparation (`season.parts`, by race), so that a saved plan is recomputed block by block.
"""

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date, timedelta

from app.plan.meta import plan_meta
from app.season.model import SeasonRace
from app.season.spacing import spacing_of

MIN_BUILD_WEEKS = 2  # fewer weeks between the recovery and the race: no preparation of its own

# Recovery after a race (reverse taper): weekly volume as a share of the previous preparation's peak, week by week
# from the Monday after the race; no quality workout. [assumption] Shares are an application rule built on coaching
# guidance, not measured: 5-10 km a few easy days; half marathon 4-5 days off then about 2 easy weeks; marathon 1-2
# weeks with little or no running, back to normal over 3-4 weeks (COROS, Brooks, ASICS coaching guides); ultra
# trail 2-6 weeks by length, the first week mostly walking or cross-training (TrainRight, iRunFar, Run-Motion).
RECOVERY = {
    "5k": (0.75,), "10k": (0.7,), "half": (0.5, 0.75), "marathon": (0.25, 0.45, 0.65),
    "trail-xxs": (0.5, 0.75), "trail-xs": (0.4, 0.65), "trail-s": (0.3, 0.5, 0.7),
    "trail-m": (0.2, 0.4, 0.6), "trail-l": (0.15, 0.35, 0.55, 0.7), "trail-xl": (0.1, 0.25, 0.45, 0.6),
    "trail-xxl": (0.1, 0.2, 0.35, 0.5, 0.65),
}
# Days without running after a race (from the day after it): marathon and trail from M up at least 4 (coaching
# guides: 4-7 days off after a marathon) [assumption]; the shorter races keep the recovery week as built.
REST_DAYS = {"marathon": 4, "trail-m": 4, "trail-l": 5, "trail-xl": 6, "trail-xxl": 7}
C_RACE_LIFT = 0.2  # a C race, run at controlled effort: shares raised, half the weeks (at least one) [assumption]


def recovery_shares(goal: str, priority: str = "A") -> tuple[float, ...]:
    """Reverse taper after a race of `goal`, weekly shares of the previous peak."""
    shares = RECOVERY.get(goal, (0.6,))
    if priority == "C":
        shares = tuple(min(0.9, s + C_RACE_LIFT) for s in shares[: max(1, (len(shares) + 1) // 2)])
    return shares


def rest_layout(race: dict, monday: date, runs: int) -> dict:
    """Week layout of a recovery week that starts inside the rest days after `race` (REST_DAYS): the runs only on
    the days after them (easy runs, the last free day for the longest); {} when the week is clear of them."""
    days = REST_DAYS.get(race.get("goal") or "", 0)
    if not days or (race.get("priority") or "A") == "C":
        return {}
    rest_end = date.fromisoformat(race["event_date"]) + timedelta(days=days)
    free = [d for d in range(7) if monday + timedelta(days=d) > rest_end]
    if len(free) == 7:
        return {}
    if not free:
        return {"runs_per_week": 0}
    # the template's quality slot (dropped in a recovery week) goes in the window too, so that no run lands earlier;
    # no strength session in the rest days either (the week has none)
    return {"long_day": free[-1], "quality_days": free[:1], "easy_days": free, "runs_per_week": min(runs, len(free)),
            "strength": False}


def _runs_for(share: float, runs: int) -> int:
    """Runs of a recovery week: 2 below 30 % of the peak, 3 below 50 %, otherwise the usual number."""
    return min(runs, 2 if share < 0.3 else 3 if share < 0.5 else runs)


def _monday(day: date) -> date:
    return day - timedelta(days=day.weekday())


def race_key(race: dict) -> str:
    return f"{race['event_date']} {race.get('name') or ''}"


@dataclass
class _Block:
    kind: str  # "prep" or "transition"
    start: date  # Monday of its first week
    end: date  # Monday of its last week
    part: int | None = None  # index of the anchor prepared ("prep")
    after: dict | None = None  # race the transition follows
    sides: list[dict] = field(default_factory=list)  # races run for the finish inside a transition
    shares: list[float] = field(default_factory=list)  # recovery share of each week (transition)


def _race(e: dict) -> SeasonRace:
    return SeasonRace.from_event({"name": "", **e, "priority": e.get("priority") or "A"})


def _shares(race: dict) -> tuple[float, ...]:
    return recovery_shares(race.get("goal") or "", race.get("priority") or "A")


def _resume(race: dict) -> date:
    """First Monday after the recovery of a race."""
    week = _monday(date.fromisoformat(race["event_date"]))
    return week + timedelta(weeks=1 + len(_shares(race)))


def _layout(origin: date, parts: list[dict]) -> tuple[list[_Block], list[int]]:
    """Blocks of the season from `origin` (Monday of week 1), and the anchors that got no preparation."""
    blocks: list[_Block] = []
    short: list[int] = []
    previous = None
    for i, p in enumerate(parts):
        p = {**p, "race": {**p["race"], "goal": p["goal"]}}
        week = _monday(date.fromisoformat(p["race"]["event_date"]))
        if previous is None:
            blocks.append(_Block("prep", origin, week, part=i))
            previous = p["race"]
            continue
        resume = _resume(previous)
        tail = blocks[-1] if blocks[-1].kind == "transition" else None
        if (week - resume).days // 7 < MIN_BUILD_WEEKS:  # no room to build: run for the finish in the transition
            short.append(i)
            begin = _monday(date.fromisoformat(previous["event_date"])) + timedelta(weeks=1)
            if tail:
                tail.end = max(tail.end, week)
                tail.sides.append(p["race"])
            else:
                blocks.append(_Block("transition", begin, week, after=previous, sides=[p["race"]]))
            blocks[-1].shares = _merge(blocks[-1].shares, begin, previous, blocks[-1].start)
            previous = {**p["race"], "priority": "B"}
            continue
        begin = _monday(date.fromisoformat(previous["event_date"])) + timedelta(weeks=1)
        if tail:
            tail.end = max(tail.end, resume - timedelta(weeks=1))
            tail.shares = _merge(tail.shares, begin, previous, tail.start)
        elif resume > begin:
            blocks.append(_Block("transition", begin, resume - timedelta(weeks=1), after=previous,
                                 shares=_merge([], begin, previous, begin)))
        blocks.append(_Block("prep", resume, week, part=i))
        previous = p["race"]
    for b in blocks:  # weeks of a transition beyond the reverse tapers (race week of a finish race): its last share
        if b.kind == "transition":
            n = (b.end - b.start).days // 7 + 1
            b.shares = (b.shares + [b.shares[-1] if b.shares else 0.6] * n)[:n]
    return blocks, short


def _merge(shares: list[float], begin: date, race: dict, start: date) -> list[float]:
    """Recovery shares of a transition starting `start`, with the reverse taper of `race` from `begin` (Monday after
    it): the lower of the two week by week."""
    out = list(shares)
    k0 = (begin - start).days // 7
    for k, s in enumerate(_shares(race)):
        j = k0 + k
        if j < len(out):
            out[j] = min(out[j], s)
        else:
            out += [out[-1] if out else s] * (j - len(out)) + [s]
    return out


@dataclass
class _Season:
    """Season plan being built: its weeks, and the volume passed from one block to the next."""

    build: Callable[..., dict]
    kwargs: dict
    parts: list[dict]
    maintenance_goal: str
    offset: int  # weeks elapsed
    start_km: float
    stored_parts: dict  # race key -> frozen trajectory of its preparation
    stored_km: dict  # start of a transition -> peak it was computed from
    peak: float | None = None
    weeks: list[dict] = field(default_factory=list)
    built: dict[int, dict] = field(default_factory=dict)  # part -> plan of its preparation
    last: dict | None = None  # last plan built
    layout_parts: list[dict] = field(default_factory=list)
    layout_transitions: list[dict] = field(default_factory=list)

    def add_preparation(self, b, s: int, e: int) -> None:
        """Preparation of a race, weeks `s` to `e` of the season."""
        p, key = self.parts[b.part], race_key(self.parts[b.part]["race"])
        plan = None if e <= self.offset else self._prepare(b, p, key, s)
        self.last = plan
        if plan:
            self.built[b.part] = plan
            self.weeks += [_season_week(w, b.part, p, s) for w in plan["weeks"] if w["index"] + s - 1 <= e]
            self.peak = plan.get("peak_km") or self.peak
        self.layout_parts.append({"key": key, "start": s, "n": e - s + 1,
                                  "trajectory": (plan or {}).get("trajectory") or self.stored_parts.get(key)})
        if self.peak:
            self.start_km = self.peak

    def _prepare(self, b, p: dict, key: str, s: int) -> dict:
        kwargs, first = self.kwargs, b.part == 0
        local = (dict(today=b.start, week_offset=0) if s > self.offset
                 else dict(today=kwargs["today"], week_offset=self.offset - s + 1))
        return self.build(**{
            **kwargs, **local, "race": p["race"], "goal": p["goal"], "target_s": p.get("target_s"),
            "target_vdot": p.get("target_vdot"), "season_races": p.get("season_races") or [],
            "trajectory": self.stored_parts.get(key), "start_km": self.start_km,
            # the runner's km-effort before the plan: only for the preparation it starts with
            "effort_start": kwargs.get("effort_start") if first and self.start_km == kwargs["start_km"] else None,
            "endurance_now": p.get("endurance_now"), "race_fraction": p.get("race_fraction"),
            **({} if first else {
                "start_km_min": None, "longest_recent_run_km": None,
                # after a recovery the volume climbs back from its last week (no jump to the old level)
                "prior_km": self.start_km,
                "capacity_km": None})})

    def add_transition(self, b, s: int, e: int) -> None:
        """Recovery after a race, one week at a time: the volume of the reverse taper and fewer runs early on."""
        top = self.stored_km.get(s) or self.peak or self.start_km  # peak the recovery shares apply to
        kms = [round(top * x, 1) for x in b.shares]
        self.start_km = kms[-1]
        self.layout_transitions.append({"start": s, "n": e - s + 1, "km": top})
        sides = [{**b.after, "priority": b.after.get("priority") or "A"}] + [
            {**r, "priority": "B" if (r.get("priority") or "A") == "A" else r["priority"]} for r in b.sides]
        for g in range(max(s, self.offset + 1), e + 1):
            share, km = b.shares[g - s], kms[g - s]
            plan = self.last = self._recover(b, b.start + timedelta(weeks=g - s), g, share, km, sides)
            for w in plan["weeks"][:1]:
                w["index"] = g
                w.update(transition=True, recovery_share=share, phase_label=f"Recovery ({round(share * 100)} % of the peak)")
                self.weeks.append(w)
                self.start_km = w["target_km"] or self.start_km  # the next block climbs from the volume really planned

    def _recover(self, b, monday: date, g: int, share: float, km: float, sides: list[dict]) -> dict:
        kwargs = self.kwargs
        runs = _runs_for(share, kwargs["runs_per_week"])
        return self.build(**{
            **kwargs, "today": monday if g > self.offset + 1 else kwargs["today"], "week_offset": 0,
            "race": None, "goal": self.maintenance_goal, "transition": True,
            "maintenance_weeks": 1, "maintenance_km": km, "start_km": km, "start_km_min": None,
            "quality_delta": -2, "test_races": False, "target_s": None, "target_vdot": None, "trajectory": None,
            "season_races": sides, "interruption": kwargs.get("interruption"),
            "recovery_weeks": {monday.isoformat(): True}, "endurance_now": None, "race_fraction": None,
            "runs_per_week": runs, **rest_layout(b.after, monday, runs)})  # no running in the days after a long race


def _season_week(w: dict, part: int, p: dict, s: int) -> dict:
    """Week of a preparation starting at week `s` of the season, numbered in the season."""
    w["index"] += s - 1
    w["part"] = part
    w["part_goal"] = p["goal"]  # goal of the preparation the week belongs to (race-week content)
    for x in (x for d in w["days"] for x in d["sessions"] if x["kind"] == "R"):
        x["chain_race"] = True
        # the race this preparation ends with (not a side race: no "double peak" tag)
        w["part_race"] = f"{p['race'].get('name') or 'Race'} ({p['race'].get('priority') or 'A'})"
    return w


def _stored(trajectory: dict, main_race: dict) -> tuple[dict, dict]:
    """Frozen trajectories by race and volumes of the transitions of a stored plan."""
    stored = trajectory.get("season") or {}
    parts = {p["key"]: p["trajectory"] for p in stored.get("parts", [])}
    if trajectory and not stored:  # a plan of one race now seen with its season: its preparation is kept
        parts[race_key(main_race)] = trajectory
    return parts, {t["start"]: t["km"] for t in stored.get("transitions", [])}


def build_season(build: Callable[..., dict], kwargs: dict, parts: list[dict], main: int,
                 maintenance_goal: str) -> dict:
    """One plan made of the preparation of each part's race, with a transition after each.
    `build`: app.plan.generator.build_plan. `kwargs`: build_plan arguments shared by the blocks (`today`: start of
    the plan or today, `week_offset`: weeks elapsed, `trajectory`: the stored one). `parts`: in date order,
    {"race", "goal", "target_s", "target_vdot", "season_races"} and optionally "endurance_now", "race_fraction".
    `main`: index of the part the plan was asked for: its goal, estimate and weekly figures describe the plan."""
    offset = kwargs.get("week_offset") or 0
    origin = _monday(kwargs["today"]) - timedelta(weeks=offset)
    index = lambda monday: (monday - origin).days // 7 + 1  # noqa: E731 - global week number
    blocks, short = _layout(origin, parts)
    trajectory = kwargs.get("trajectory") or {}
    stored_parts, stored_km = _stored(trajectory, parts[main]["race"])
    season = _Season(build, kwargs, parts, maintenance_goal, offset, kwargs["start_km"], stored_parts, stored_km)
    for b in blocks:
        add = season.add_preparation if b.kind == "prep" else season.add_transition
        add(b, index(b.start), index(b.end))

    weeks, built = season.weeks, season.built
    out = dict(built.get(main) or next((built[k] for k in sorted(built)), None) or season.last)
    out.update(weeks=sorted(weeks, key=lambda w: w["index"]), goal=parts[main]["goal"], maintenance=False)
    out["peak_km"] = max((w["target_km"] for w in weeks), default=0)
    out["trajectory"] = _trajectory(blocks, index, season.layout_parts, season.layout_transitions, parts, main, trajectory, built)
    out["season_plan"] = _summary(blocks, index, parts, main, short)
    for i, r in enumerate(out["season_plan"]["races"]):  # what the advice reads of each preparation
        r["coverage"] = (built.get(i) or {}).get("vertical_coverage")
        r["suggestions"] = (built.get(i) or {}).get("shock_suggestions") or []
    out["shock_suggestions"] = [{**s, "race": r["name"]} for r in out["season_plan"]["races"] for s in r["suggestions"]]
    if not built.get(main):
        out.pop("vertical_coverage", None)
    out["meta"] = plan_meta(out)
    return out


def _summary(blocks: list[_Block], index, parts: list[dict], main: int, short: list[int]) -> dict:
    """What the plan shows of its season: each race, its preparation weeks (or none), the transitions, warnings."""
    races, warnings, previous = [], [], None
    for i, p in enumerate(parts):
        r = p["race"]
        prep = next((b for b in blocks if b.kind == "prep" and b.part == i), None)
        races.append({"name": r.get("name") or "Race", "date": r["event_date"], "priority": r.get("priority") or "A",
                      "kind": r.get("kind") or ("trail" if p["goal"].startswith("trail-") else "road"),
                      "goal": p["goal"], "main": i == main,
                      "weeks": [index(prep.start), index(prep.end)] if prep else None, "finish_only": i in short})
        if previous is not None and (r.get("priority") or "A") in ("A", "B") and previous.get("priority", "A") != "C":
            gap = (date.fromisoformat(r["event_date"]) - date.fromisoformat(previous["event_date"])).days / 7
            spacing = spacing_of(_race(previous))
            needed = (spacing.gap_a_weeks if r.get("priority", "A") == "A" else spacing.gap_b_weeks)[0]
            if gap < needed:
                warnings.append(f"{r.get('name') or 'This race'} comes {gap:.0f} week(s) after "
                                f"{previous.get('name') or 'the previous race'}, {needed:g} advised: run it easy, "
                                "for the finish, or drop it.")
        previous = r
    transitions = [{"after": b.after.get("name") or "Race", "weeks": [index(b.start), index(b.end)],
                    "shares": b.shares} for b in blocks if b.kind == "transition"]
    return {"races": races, "transitions": transitions, "warnings": warnings, "main": main}


def _trajectory(blocks, index, layout_parts, layout_transitions, parts, main, previous, built) -> dict:
    """Composite frozen trajectory: flat weekly volumes of the whole plan and one trajectory per preparation."""
    volumes: list = []
    by_key = {p["key"]: p for p in layout_parts}
    for b in blocks:
        s, e = index(b.start), index(b.end)
        if b.kind == "prep":
            t = by_key[race_key(parts[b.part]["race"])]["trajectory"] or {}
            vols = list(t.get("volumes") or [])
            vols = (vols + [None] * (e - s + 1))[: e - s + 1] if b.part else (vols + [None] * e)[s - 1: e]
            volumes += vols
        else:
            km = next(t["km"] for t in layout_transitions if t["start"] == s)
            volumes += [round(km * x, 1) for x in b.shares]
    race = parts[main]["race"]
    # a race run for the finish has no preparation: the figures of the last one before it
    own = by_key.get(race_key(race)) or next((p for p in reversed(layout_parts) if p["trajectory"]), {})
    main_t = (built.get(main) or {}).get("trajectory") or own.get("trajectory") or {}
    return {"version": main_t.get("version"), "goal": parts[main]["goal"], "race_date": race["event_date"],
            "n_weeks": len(volumes), "volumes": volumes, "long_runs": [None] * len(volumes),
            "adjustments": list(previous.get("adjustments") or []), "start_km": main_t.get("start_km"),
            "peak_km": main_t.get("peak_km"),
            "season": {"parts": layout_parts, "transitions": layout_transitions}}
