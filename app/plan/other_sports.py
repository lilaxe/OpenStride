"""Other sports of a plan (skiing, tennis...): a sport and a duration, shown on their day and nothing more.

Two origins: every week, chosen in the layout of a new plan (`sports` setting, "5:ski:180,2:tennis:90": day of the
week, sport, minutes), or one day of a saved plan, added by hand (app.plan.overrides, extra workouts of kind "O").
They count neither in the km, nor in the running time, nor in the load, and never move a workout of the plan.

The weekly ones are left out on the days already past, during a declared interruption, on race days, on the two days
before the race of the plan and after it.
"""
from __future__ import annotations

from datetime import date, timedelta

from app.workouts.render import fmt_duration

KIND = "O"
SPORTS = {
    "ski": "Skiing", "xc_ski": "Cross-country skiing", "snowshoe": "Snowshoeing", "tennis": "Tennis", "padel": "Padel",
    "badminton": "Badminton / squash", "football": "Football", "team": "Team sport", "swim": "Swimming", "cycling": "Cycling",
    "climbing": "Climbing", "hike": "Hiking", "rowing": "Rowing", "combat": "Combat sport", "yoga": "Yoga / Pilates",
    "dance": "Dance", "other": "Other sport",
}
MINUTES_RANGE = (15, 600)
QUIET_DAYS = 2  # days before the race of the plan without a weekly sport


def problem(sport: str | None, minutes: int | None) -> str | None:
    """Reason to refuse a sport, or None."""
    if sport not in SPORTS:
        return "unknown sport"
    if minutes is None or not MINUTES_RANGE[0] <= minutes <= MINUTES_RANGE[1]:
        return f"duration of a sport between {MINUTES_RANGE[0]} min and {MINUTES_RANGE[1] // 60} h"
    return None


def parse(text: str | None) -> dict[int, tuple[str, int]]:
    """Weekly sports by day of the week (0 = Monday); ValueError if the text is not valid."""
    out = {}
    for item in (text or "").split(","):
        if not item:
            continue
        day, sport, minutes = item.split(":")
        if not 0 <= int(day) <= 6:
            raise ValueError("invalid day")
        if refused := problem(sport, int(minutes)):
            raise ValueError(refused)
        out[int(day)] = (sport, int(minutes))
    return out


def session(sport: str, minutes: int) -> dict:
    return {"kind": KIND, "id": f"sport-{sport}", "sport": sport, "name": SPORTS[sport], "total_km": 0,
            "total_s": minutes * 60, "total_text": f"≈ {fmt_duration(minutes * 60)}"}


def place(plan: dict, weekly: str | None, today: date, race_date: str | None = None) -> None:
    """Add the weekly sports to the days of a generated plan (in place)."""
    chosen = parse(weekly)
    if not chosen:
        return
    off = plan.get("interruption") or {}
    last = (date.fromisoformat(race_date) - timedelta(days=QUIET_DAYS + 1)).isoformat() if race_date else None
    for week in plan["weeks"]:
        for d in week["days"]:
            day = d["date"]
            wanted = chosen.get(date.fromisoformat(day).weekday())
            if (not wanted or day < today.isoformat() or (last and day > last)
                    or (off.get("start") and off.get("end") and off["start"] <= day <= off["end"])
                    or any(s["kind"] == "R" or s.get("season_race") or s.get("chain_race") for s in d["sessions"])):
                continue
            d["sessions"].append(session(*wanted))
