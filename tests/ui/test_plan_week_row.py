"""Figures of a week row of the plan (plan.js planWeekTotal), run with Node.js."""

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

SOURCE = Path(__file__).resolve().parents[2] / "app" / "web" / "static" / "plan.js"
pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="needs Node.js")

PAGE = """
const el = (tag, cls, text = "") => ({ text, children: [], append(...x) { this.children.push(...x); }, appendChild(x) { this.children.push(x); } });
const fmtElevation = (m) => `${Math.round(m).toLocaleString("en")} m`, fmtKm = (km) => `${km} km`;
const show = (w) => { const t = planWeekTotal(w); return { cells: t.children.map((c) => c.text), title: t.title || "" }; };
const days = (past, sessions = []) => Array.from({ length: 7 }, (_, i) => ({ past: i < past, sessions: i ? [] : sessions }));
"""


def _run(steps: str):
    source = SOURCE.read_text(encoding="utf-8")
    parts = [re.search(r"^const planWeekVolume = .*?$", source, re.M)[0],
             re.search(r"^function planWeekTotal\(.*?\n}\n", source, re.S | re.M)[0]]
    done = subprocess.run(["node", "-"], input="\n".join([PAGE, *parts, steps]), capture_output=True, text=True, encoding="utf-8", timeout=30)
    assert done.returncode == 0, done.stderr[-1500:]
    return json.loads(done.stdout)


def test_trail_week_in_three_columns():
    """Trail week: D+, km and time apart, in this order; the done figures come before the planned ones once started, km-effort stays on hover."""
    week = """const w = (past) => ({ days: days(past), planned_km: 55, planned_effort_km: 63, planned_time: "6 h 20", done_km: past ? 62 : 0, done_effort_km: past ? 65 : 0,
        vertical: { gain_m: 960, placed_m: 770 }, vertical_done: past ? { gain_m: 341 } : null });"""
    ahead, running, over = _run(week + "console.log(JSON.stringify([show(w(0)), show(w(3)), show(w(7))]));")
    assert ahead["cells"] == ["terrain 770 / 960 m D+", "55 km", "≈ 6 h 20"]
    assert running["cells"] == over["cells"] == ["done 341 / 960 m D+", "done 62 km / 55 km", "≈ 6 h 20"]
    assert ahead["title"] == "Planned: 63 km-effort (km + D+ / 100).\nD+ your terrain allows: 770 m, target 960 m."
    assert "done: 65" in running["title"]


def test_week_under_way_from_its_first_run():
    """Monday, the run of the day done: the km run show at once, without waiting for a past day; before any run, only the planned ones."""
    before, after = _run("""const w = (km) => ({ days: days(0), planned_km: 70, planned_time: "5 h 45", done_km: km });
        console.log(JSON.stringify([show(w(0)), show(w(14))]));""")
    assert before["cells"] == ["70 km", "≈ 5 h 45"]
    assert after["cells"] == ["done 14 km / 70 km", "≈ 5 h 45"]


def test_terrain_shown_only_when_short():
    """Terrain that allows the D+ target or more: the target alone in the row, both figures on hover."""
    week = _run("""console.log(JSON.stringify(show({ days: days(0), planned_km: 85, planned_effort_km: 121, planned_time: "11 h 50",
        vertical: { gain_m: 2520, placed_m: 3620 } })));""")
    assert week["cells"][0] == "2,520 m D+"
    assert "allows: 3,620 m, target 2,520 m" in week["title"]


def test_road_and_race_weeks():
    """Road week: no D+ column and no tooltip. A week with nothing but the race shows its distance, without "0 km"."""
    road, race = _run("""console.log(JSON.stringify([show({ days: days(0), planned_km: 52, planned_time: "5 h 40", done_km: 0 }),
        show({ days: days(0, [{ kind: "R", race_km: 21.1 }]), planned_km: 0, planned_time: "0 s", done_km: 0 })]));""")
    assert road == {"cells": ["52 km", "≈ 5 h 40"], "title": ""}
    assert race["cells"] == ["race 21.1 km", ""]
