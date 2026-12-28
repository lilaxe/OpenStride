"""Texts of numbers (format.js) and the plan opened first (plan.js), run with Node.js."""

import json
import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest

STATIC = Path(__file__).resolve().parents[2] / "app" / "web" / "static"
pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="needs Node.js")


def _run(code: str, zone: str = "Europe/Paris"):
    done = subprocess.run(["node", "-"], input=f"{code}\nconsole.log(JSON.stringify(out));", capture_output=True, text=True, encoding="utf-8", timeout=30,
                          env={**os.environ, "TZ": zone})
    assert done.returncode == 0, done.stderr[-1500:]
    return json.loads(done.stdout)


def _pieces(texts: list[str]) -> list[list[str]]:
    """What a browser may put on different lines (spaces, and the end of a dash without a word joiner)."""
    code = (STATIC / "format.js").read_text(encoding="utf-8")
    out = _run(f"{code}\nconst out = {json.dumps(texts)}.map(together);")
    return [[p.replace("\u00a0", " ").replace("\u2060", "") for p in re.split(r" |(?<=–)(?!\u2060)", t)] for t in out]


def test_numbers_stay_with_their_unit():
    """A line is never cut between a number and its unit, its repetitions or the other end of its range (two times in hours excepted)."""
    assert _pieces(["Long run 1 h 05 · 12.5 km", "4 × 2 km at 4:10 /km", "D+ 430 m", "0.8 – 1.3 optimal", "14 °C", "18 / 19.5 km", "3 × 9 × 30 s",
                    "8 h 35 – 12 h 17"]) == [
        ["Long", "run", "1 h 05", "·", "12.5 km"], ["4 × 2 km", "at", "4:10 /km"], ["D+ 430 m"], ["0.8 – 1.3", "optimal"], ["14 °C"],
        ["18 /", "19.5 km"], ["3 × 9 ×", "30 s"], ["8 h 35 –", "12 h 17"]]


def test_dates_and_numbers_read_alike_in_every_tab():
    """Dates as dd/mm/yyyy, numbers with a comma every three digits, a dash for a date that does not exist."""
    code = (STATIC / "format.js").read_text(encoding="utf-8")
    assert _run(code + """
      const day = new Date(2026, 11, 4, 9, 5);
      const out = [fmtDate(day), fmtDate(day, { hour: "2-digit", minute: "2-digit" }), fmtDate(new Date("no date")), fmtNumber(1234.56), fmtNumber(1234.56, 0), fmtNumber(-0.4, 0)];
      """) == ["04/12/2026", "09:05", "—", "1,234.6", "1,235", "0"]


@pytest.mark.parametrize("zone", ["Europe/Paris", "America/New_York"])
def test_weeks_of_a_curve_keep_their_day_in_every_time_zone(zone):
    """The dates under a weekly curve (VO2max, prediction history) are those of the data, west of Greenwich too."""
    code = "".join((STATIC / name).read_text(encoding="utf-8") for name in ("format.js", "chart_style.js"))
    assert _run(f'{code}\nconst out = chartWeekLabels(["2026-12-21", "2026-12-28"]);', zone) == ["21/12", "28/12"]


def test_plan_opened_first_is_that_of_the_next_race():
    """No plan ever chosen on this computer: the plan of the nearest race to come, otherwise the last one updated."""
    first = re.search(r"function planFirstChoice\(.*?\n}\n", (STATIC / "plan.js").read_text(encoding="utf-8"), re.S)[0]
    date = re.search(r"function isoDate\(.*?\n}\n", (STATIC / "performance.js").read_text(encoding="utf-8"), re.S)[0]
    assert _run(date + first + """
      const plans = [{ id: 1, race_date: "2020-05-01" }, { id: 2, race_date: "2999-06-01" }, { id: 3, race_date: "2999-02-01" }, { id: 4, race_date: null }];
      const out = [planFirstChoice(plans).id, planFirstChoice([plans[3], plans[0]]).id];""") == [3, 4]
