"""Plan on one printable page: a table of the coming weeks (one row per week, one column per day), landscape, in the colours
of the application, with a box to tick for each workout. Opened in the browser; print.js fits the text to the page and shows
the print window (paper or PDF)."""

import re
from datetime import date, timedelta
from html import escape

from app.workouts.render import fmt_duration

DAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")
# Kinds of workouts, in the order of the legend: (class of print.css, icon of icons.js, label), as in the plan (plan.js)
KINDS = {
    "E": ("easy", "run", "Easy"), "L": ("long", "run", "Long"), "Q": ("quality", "quality", "Quality"),
    "S": ("strength", "strength", "Strength"), "V": ("bike", "ride", "Bike"), "X": ("bike", "hike", "Cross-training"),
    "O": ("sport", "other", "Other sport"), "R": ("race", "race", "Race"), "T": ("race", "race", "Race"),
}
LONG_NAME = 26  # characters: a longer strength name keeps its first words, the rest goes with the details
# a line is never cut between a number and its unit or its repetitions ("8 km", "4 × 2 km", "1 h 05")
_TOGETHER = re.compile(r"(?<=\d) (?=(?:km|min|m|s|h)\b|[%×])|(?<=×) (?=\d)|(?<=\d h) (?=\d)|(?<=D\+) (?=\d)|(?<=≈) (?=\d)|(?<=RPE) (?=\d)")


def _icon(key: str) -> str:
    return f'<i class="icon" data-icon="{key}"></i>'  # drawn by print.js


def _text(text: str) -> str:
    """HTML text whose numbers stay on the line of their unit."""
    return escape(re.sub(r"(?<=\d)-(?=\d)", "-\u2060", _TOGETHER.sub("\u00a0", text)))


def _workout(s: dict, day: dict) -> str:
    """Tile of a workout: box, name, size (km, D+), then what a long plan leaves out to hold on the page (time, detail)."""
    kind, icon, _ = KINDS.get(s["kind"], KINDS["E"])
    name, detail = s["name"], ""
    if s["kind"] == "S":
        name, _, detail = name.rstrip(")").partition(" (")
        if len(name) > LONG_NAME and ": " in name:
            name, _, detail = name.partition(": ")
    km = s.get("race_km") or s.get("total_km")
    in_all = " in all" if s["kind"] == "T" else ""  # a race inside the plan: warm-up and cool-down included
    size = [f"{round(km, 1):g} km{in_all}" if km else "", f'D+ {round(s["gain_m"]):,} m' if s.get("gain_m") else ""]
    size = " · ".join(t for t in size if t and t not in name)
    more = " · ".join(t for t in (detail, f'≈ {fmt_duration(round(s["total_s"] / 60) * 60)}' if s.get("total_s") else "") if t)
    done = (s.get("tracking") or {}).get("status") == "done" or (s["kind"] == "S" and day.get("strength_done"))
    return (f'<div class="workout {kind}"><i class="box{" done" if done else ""}"></i><div>{_icon(icon)}<b>{_text(name)}</b>'
            + (f' <span class="size">{_text(size)}</span>' if size else "")
            + (f'<span class="more">{" · " if size else " "}{_text(more)}</span>' if more else "") + "</div></div>")


def _day(day: dict | None, race: dict) -> str:
    if day is None:
        return "<td></td>"
    sessions = day["sessions"]
    if day["date"] == race.get("event_date") and not sessions:
        sessions = [{"kind": "R", "name": race.get("name") or "Race", "race_km": race.get("distance_km")}]
    text = "".join(_workout(s, day) for s in sessions) or '<div class="rest">Rest</div>'
    return f'<td><div class="day">{text}</div></td>'


def _dates(monday: date) -> str:
    sunday = monday + timedelta(days=6)
    return f"{monday.day} – {sunday.day} {sunday:%b}" if monday.month == sunday.month else f"{monday.day} {monday:%b} – {sunday.day} {sunday:%b}"


def _week(week: dict, race: dict) -> str:
    monday = date.fromisoformat(week["monday"])
    by_day = {d["date"]: d for d in week["days"]}
    label = "recovery" if week.get("recovery_week") else week.get("phase") or ""
    climb = (week.get("vertical") or {}).get("gain_m")
    about = [f"<em>{escape(label)}</em>" if label else "", _text(f'{week["planned_km"]:g} km') if week.get("planned_km") else "",
             _text(f"D+ {climb:,} m") if climb else ""]
    head = (f'<th scope="row"><div class="week{" light" if week.get("recovery_week") else ""}"><b>W{week["index"]}</b> {_text(_dates(monday))}'
            f'<br>{" · ".join(a for a in about if a)}</div></th>')
    return "<tr>" + head + "".join(_day(by_day.get((monday + timedelta(days=i)).isoformat()), race) for i in range(7)) + "</tr>"


def _columns(weeks: list[dict]) -> str:
    """Width of the columns: narrow for a weekday at rest most weeks."""
    used = {d["date"] for w in weeks for d in w["days"] if d["sessions"]}
    count = [sum(date.fromisoformat(d).weekday() == i for d in used) for i in range(7)]
    return '<col class="week-col">' + "".join('<col class="rest-col">' if n < len(weeks) / 4 else "<col>" for n in count)


def _legend(weeks: list[dict]) -> str:
    """Kinds of workouts of the page, each colour once."""
    met = {s["kind"] for w in weeks for d in w["days"] for s in d["sessions"]}
    shown = {}
    for key, (kind, icon, label) in KINDS.items():
        if key in met:
            shown.setdefault(kind, (icon, label))
    return "".join(f'<span class="{kind}">{_icon(icon)}{label}</span>' for kind, (icon, label) in shown.items())


def render(payload: dict, today: date, colours: str = "forest") -> str | None:
    """HTML page of the weeks from the current one, in a colour set of Light paper (colors.js); None without a plan or once
    it is over."""
    weeks = [w for w in (payload.get("plan") or {}).get("weeks") or []
             if date.fromisoformat(w["monday"]) + timedelta(days=6) >= today]
    if not weeks:
        return None
    race = payload.get("race") or {}
    title = (payload.get("saved") or {}).get("name") or race.get("name") or "Training plan"
    about = [race.get("name") if race.get("name") != title else None,
             f"{date.fromisoformat(race['event_date']):%d %B %Y}".lstrip("0") if race.get("event_date") else None,
             f"{round(race['distance_km'], 1):g} km" if race.get("distance_km") else None,
             f"D+ {round(race['elevation_gain_m']):,} m" if race.get("elevation_gain_m") else None,
             f"target {race['target']}" if race.get("target") else None]
    rows = "".join(_week(w, race) for w in weeks)
    return f"""<!DOCTYPE html>
<html lang="en" data-theme="paper" data-accent="{escape(colours)}">
<head><meta charset="utf-8"><title>{escape(title)}</title>
<script src="/static/colors.js"></script><link rel="stylesheet" href="/static/print.css"></head>
<body>
<header><div><h1>{escape(title)}</h1><p>{escape(" · ".join(a for a in about if a))}</p></div>
<div class="side"><p class="brand">OPENSTRIDE</p><p class="legend">{_legend(weeks)}<span><i class="box done"></i>Done</span></p></div></header>
<table><colgroup>{_columns(weeks)}</colgroup><thead><tr><th scope="col">Week</th>{"".join(f'<th scope="col">{d}</th>' for d in DAYS)}</tr></thead><tbody>{rows}</tbody></table>
<footer>Printed on {today.day} {today:%B %Y}</footer>
<script src="/static/icons.js"></script><script src="/static/print.js"></script>
</body></html>"""
