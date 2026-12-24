"""Export of a plan's workouts as a .zip archive, to send to oneself in one go:

- workouts/YYYY-MM-DD_name.fit: one structured running workout per file (app.workouts.fit_export),
  to copy onto the Garmin watch (USB, GARMIN/NewFiles folder);
- plan.ics: all the workouts in a calendar (Google, Outlook, phone), steps in the description;
- plan.txt: week-by-week summary, readable as is (email, notes);
- LISEZMOI.txt : mode d'emploi.

By default, only today's and upcoming workouts are exported.
"""

import io
import re
import unicodedata
import zipfile
from datetime import date, datetime, timedelta, timezone

from app.workouts.fit_export import workout_fit

RUN_KINDS = ("E", "Q", "L")  # running workouts exported as .fit
KIND_LABELS = {"E": "Easy run", "Q": "Quality", "L": "Long run", "T": "Test race", "V": "Bike",
               "S": "Strength", "X": "Cross-training", "O": "Other sport"}


def _slug(text: str, size: int = 40) -> str:
    ascii_text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    return re.sub(r"[^A-Za-z0-9]+", "-", ascii_text).strip("-")[:size] or "workout"


def fit_filename(name: str, day: str | None = None) -> str:
    """.fit file name of a workout (ASCII, date first if known)."""
    return f"{day + '_' if day else ''}{_slug(name)}.fit"


def _step_lines(session: dict) -> list[str]:
    lines = []
    for st in session.get("steps") or []:
        text = (f"{st['label']} : " if st.get("label") else "") + st["text"]
        lines.append(text + (f" ({st['note']})" if st.get("note") else ""))
    return lines


def _vertical_text(session: dict) -> str:
    """Trail session: its time and D+ / D- targets ("≈ 4 h 30 · D+ 1200 m · D- 1500 m"), else ""."""
    parts = []
    if session.get("trail_hours"):
        h, m = divmod(round(session["trail_hours"] * 60), 60)
        parts.append(f"≈ {h} h {m:02d}" if h else f"≈ {m} min")
    if session.get("gain_m"):
        parts.append(f"D+ {round(session['gain_m'])} m")
    if session.get("descent_m"):
        parts.append(f"D- {round(session['descent_m'])} m")
    return " · ".join(parts)


def _trail_notes(session: dict) -> str:
    """Instructions of a trail long effort (big descent, gut training, night run, gear test), else ""."""
    return (session.get("description") or "") if session.get("trail_hours") else ""


def _sessions(plan: dict, start: date):
    """(date, workout) of the days >= `start`, in plan order."""
    for week in plan["weeks"]:
        for day in week["days"]:
            if day["date"] < start.isoformat():
                continue
            for s in day.get("sessions", []):
                yield date.fromisoformat(day["date"]), s


def _ics_escape(text: str) -> str:
    return text.replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\n", "\\n")


def _ics_fold(line: str) -> str:
    """Lines of 75 bytes at most (RFC 5545), continuation preceded by a space."""
    out, raw = [], line.encode("utf-8")
    while len(raw) > 75:
        cut = 75 if not out else 74
        while cut and (raw[cut] & 0xC0) == 0x80:  # do not cut a UTF-8 character
            cut -= 1
        out.append(raw[:cut].decode("utf-8"))
        raw = raw[cut:]
    out.append(raw.decode("utf-8"))
    return "\r\n ".join(out)


def _ics(plan_name: str, items: list[tuple[date, dict]]) -> str:
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")  # noqa: UP017 (datetime.UTC : Python 3.11+)
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//dashboard//plan//FR", "CALSCALE:GREGORIAN",
             f"X-WR-CALNAME:{_ics_escape(plan_name)}"]
    for n, (day, s) in enumerate(items):
        summary = f"{KIND_LABELS.get(s.get('kind'), 'Workout')}: {s.get('name', '')}"
        desc = "\n".join([s.get("total_text") or "", _vertical_text(s), *_step_lines(s), _trail_notes(s)])
        desc = "\n".join(line for line in desc.split("\n") if line).strip()
        lines += ["BEGIN:VEVENT", f"UID:{day:%Y%m%d}-{n}@dashboard", f"DTSTAMP:{stamp}",
                  f"DTSTART;VALUE=DATE:{day:%Y%m%d}", f"DTEND;VALUE=DATE:{day + timedelta(days=1):%Y%m%d}",
                  f"SUMMARY:{_ics_escape(summary)}", f"DESCRIPTION:{_ics_escape(desc)}", "END:VEVENT"]
    lines.append("END:VCALENDAR")
    return "\r\n".join(_ics_fold(line) for line in lines) + "\r\n"


def _text(plan_name: str, plan: dict, items: list[tuple[date, dict]]) -> str:
    out = [plan_name, "=" * len(plan_name), ""]
    by_week: dict[str, list[tuple[date, dict]]] = {}
    week_of = {d["date"]: w for w in plan["weeks"] for d in w["days"]}
    for day, s in items:
        by_week.setdefault(week_of[day.isoformat()]["monday"], []).append((day, s))
    for week in plan["weeks"]:
        rows = by_week.get(week["monday"])
        if not rows:
            continue
        km = week.get("planned_km")
        gain = (week.get("vertical") or {}).get("gain_m")
        out.append(f"W{week['index'] + 1} · week of {date.fromisoformat(week['monday']):%d %b} · "
                   f"{week.get('phase', '')}" + (f" · {km} km" if km else "") + (f" · D+ {gain} m" if gain else ""))
        for day, s in rows:
            out.append(f"  {_DAYS[day.weekday()]} {day:%d %b} — {KIND_LABELS.get(s.get('kind'), 'Workout')}: "
                       f"{s.get('name', '')}"
                       + (f" ({s['total_text']})" if s.get("total_text") else "")
                       + (f" · {v}" if (v := _vertical_text(s)) else ""))
            out.extend(f"      {line}" for line in _step_lines(s))
        out.append("")
    return "\n".join(out)


_DAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")

README = """Workouts exported from OpenStride
======================================

workouts/*.fit One structured running workout per file (steps, repetitions, target paces;
               trail climbs and hikes: a heart-rate zone of the watch, stairs and descents by feel).
               Garmin watch connected via USB: copy the files into the GARMIN/NewFiles folder,
               unplug; they appear under Training > Workouts.
               Garmin Connect (website) in principle only imports activities and courses,
               not workouts: go through the watch via USB.
plan.ics       All the workouts in a calendar: to open with Google Calendar, Outlook or the
               phone (one workout per day, steps in the description).
plan.txt       Week-by-week summary, to keep or to email to yourself.

Target paces: computed for the plan level at the time of export. After an update
of the plan (Update › From performed workouts), export again.
"""


def plan_zip(payload: dict, today: date | None = None, all_weeks: bool = False) -> tuple[str, bytes] | None:
    """(file name, .zip archive) of the plan's workouts; None without a plan."""
    plan = payload.get("plan")
    if not plan:
        return None
    today = today or date.today()
    start = date.min if all_weeks else today
    items = list(_sessions(plan, start))
    saved = payload.get("saved") or {}
    race = payload.get("race") or {}
    name = saved.get("name") or race.get("name") or "Plan"
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        used: set[str] = set()
        for day, s in items:
            if s.get("kind") not in RUN_KINDS or not s.get("fit"):
                continue
            title = f"{day:%d/%m} {s.get('name', '')}"
            data = workout_fit(title, s["fit"])
            if not data:
                continue
            fname = f"workouts/{day:%Y-%m-%d}_{_slug(s.get('name', ''))}.fit"
            while fname in used:
                fname = fname.replace(".fit", "-2.fit")
            used.add(fname)
            zf.writestr(fname, data)
        zf.writestr("plan.ics", _ics(name, items))
        zf.writestr("plan.txt", _text(name, plan, items))
        zf.writestr("LISEZMOI.txt", README)
    return f"{_slug(name)}_{today:%Y-%m-%d}.zip", buf.getvalue()
