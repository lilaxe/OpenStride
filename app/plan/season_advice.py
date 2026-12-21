"""Advice on the choices behind a plan or a season plan: warnings shown above the weeks, nothing is changed.

Each item is {"level": "alert" | "warn" | "info", "topic", "text"}, plus "action" (a link to the place where it is
fixed: {"label", "tab", "anchor"} for a card of another tab, {"label", "option"} for a plan option) when there is
one; items come sorted by level. Checked, for every race with a preparation of its own:
- season: more than A_RACES_ADVISED A races within 12 months; an A race merged into the next preparation (double
  peak); a race too soon after the previous one (spacing table); a preparation shorter than advised;
- trail: shock weekends planned against those the category advises, trips that cannot count as one (last 21 days,
  less than 3 weeks after the previous one), vertical demand of the specific block placed below 80 %;
- strength switched off for a marathon or a trail race.
Values are application rules [assumption], read from the trail category table (app.plan.trail_goals), the spacing
table (app.season.spacing) and MIN_PREP_WEEKS below.
"""

from datetime import date, timedelta

from app.plan import terrain as pt
from app.plan.trail_goals import TRAIL_GOALS, is_trail_goal

A_RACES_ADVISED = 2  # A races within 12 months (3 at most, app.season.spacing)
# shortest preparation advised for an A road race, weeks [assumption: Pfitzinger / Daniels plan lengths, lower edge]
MIN_PREP_WEEKS = {"5k": 6, "10k": 8, "half": 10, "marathon": 12}
STRENGTH_GOALS = ("marathon",)  # road goals for which strength work is advised (all trail goals too)


LEVEL_RANK = {"alert": 0, "warn": 1, "info": 2}  # alert: to act on (red), warn: a choice to check, info: a note


def _item(level: str, topic: str, text: str, action: dict | None = None) -> dict:
    item = {"level": level, "topic": topic, "text": text}
    if action:
        item["action"] = action
    return item


def _day(iso: str) -> str:
    return date.fromisoformat(iso).strftime("%d %b").lstrip("0")


def advise(races: list[dict], *, merged: list[dict], warnings: list[str], profile: dict | None, strength: bool,
           today: date) -> list[dict]:
    """`races`: those with a preparation of their own, each {"name", "date", "priority", "goal", "prep_start"
    (Monday of its first week, ISO, None when run for the finish), "prep_weeks", "coverage" (vertical coverage of
    its plan or None), "suggestions" (shock weekends proposed)}. `merged`: A races run inside a later preparation.
    `warnings`: spacing warnings of the season plan. Returned sorted by level (LEVEL_RANK)."""
    out = [_item("warn", "spacing", w) for w in warnings]
    # trail preparation on the default terrain profile: once, in red, with a link to Tuning › Terrain
    if (not profile or pt.is_default(profile)) and any(is_trail_goal(r["goal"]) and r["prep_start"] for r in races):
        out.append(_item("alert", "terrain", pt.TERRAIN_NOTICE,
                         {"label": "Open Terrain", "tab": "tuning", "anchor": "terrain-card"}))
    a_races = [r for r in races if r["priority"] == "A"] + merged
    if len(a_races) > A_RACES_ADVISED:
        out.append(_item("warn", "season", f"{len(a_races)} A races within 12 months: {A_RACES_ADVISED} advised, "
                                           "3 at most. Each A race asks for a full peak, taper and recovery."))
    for m in merged:
        out.append(_item("info", "season", f"{m['name']} ({_day(m['date'])}) is less than a macrocycle before the next "
                                           "A race: run inside its preparation as a double peak, no full block of its own."))
    for r in races:
        if r["prep_start"] is None:
            continue
        goal, name = r["goal"], r["name"]
        if r["priority"] == "A":
            low = TRAIL_GOALS[goal].plan_weeks[0] if is_trail_goal(goal) else MIN_PREP_WEEKS.get(goal)
            if low and r["prep_weeks"] < low:
                out.append(_item("warn", "length", f"{name}: {r['prep_weeks']} weeks of preparation, {low} or more "
                                                   "advised. The build is compressed; consider a lower priority or a later race."))
        if is_trail_goal(goal):
            out += _trail(r, profile, today)
        if not strength and (is_trail_goal(goal) or goal in STRENGTH_GOALS):
            out.append(_item("warn", "strength", f"{name}: strength is switched off. 1-2 short sessions a week are "
                                                 "advised (descents, injury prevention).",
                             {"label": "Switch strength on", "option": "strength"}))
    return sorted(out, key=lambda a: LEVEL_RANK[a["level"]])  # stable: order kept within a level


def _trail(r: dict, profile: dict | None, today: date) -> list[dict]:
    out = []
    goal, name = r["goal"], r["name"]
    race_day = date.fromisoformat(r["date"])
    first = max(date.fromisoformat(r["prep_start"]), today)
    trips = pt.classify_trips(profile, race_day, first)
    wanted = TRAIL_GOALS[goal].shock_weekends[0]
    planned = sum(t["shock"] for t in trips)
    for t in trips:
        if not t["shock"]:
            out.append(_item("warn", "shock", f"{name}: the trip of {_day(t['trip']['start'])} ({t['trip'].get('place') or 'trip'}) "
                                              f"is {t['reason']}."))
    if planned < wanted:
        free = r.get("suggestions") or []
        when = ", ".join(_day(s["start"]) for s in free)
        if free:
            out.append(_item("warn", "shock", f"{name}: {planned} of {wanted} shock weekend(s) planned "
                                              f"(5-6 weeks before the race first). Free weekends: {when}."))
        else:
            out.append(_item("warn", "shock", f"{name}: {planned} of {wanted} shock weekend(s) planned and no free "
                                              f"weekend left for one in its {r['prep_weeks']}-week preparation (none in "
                                              "the last 21 days). Its D+ rests on the long runs and the work done before."))
    specific = TRAIL_GOALS[goal].specific_weeks[0]
    if r["prep_weeks"] < specific + 2:
        out.append(_item("info", "length", f"{name}: {r['prep_weeks']} weeks of trail preparation; a specific block of "
                                           f"{specific} weeks or more is advised for {TRAIL_GOALS[goal].category}. "
                                           "The vertical sessions placed earlier in the season count towards it."))
    cov = r.get("coverage") or {}
    spec = next((b for b in cov.get("blocks", []) if b["phase"] == "specific"), None)
    if spec and spec["coverage"] < pt.COVERAGE_ALERT:
        out.append(_item("warn", "vertical", f"{name}: {round(spec['coverage'] * 100)} % of the D+ of the specific "
                                             "block can be placed with your terrain (80 % advised). "
                                             + ((cov.get("substitutes") or [""])[0])))
    return out


def week_monday(weeks: list[dict], index: int) -> str | None:
    """Monday of global week `index` of a plan, from any of its weeks."""
    if not weeks:
        return None
    w = weeks[0]
    return (date.fromisoformat(w["monday"]) + timedelta(weeks=index - w["index"])).isoformat()
