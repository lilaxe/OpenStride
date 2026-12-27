"""Mountain trips drawn on the calendar (performance.js), run with Node.js."""

import json
import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest

SOURCE = Path(__file__).resolve().parents[2] / "app" / "web" / "static" / "performance.js"
pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="needs Node.js")


@pytest.mark.parametrize("zone", ["Europe/Paris", "America/New_York"])
def test_trip_marks_each_of_its_days(zone):
    """Three days from the 27 February 2027: 27, 28 and 1 March, each with its rank; over the change to summer time (27 to 29
    March) no day is lost. The calendar already shown is drawn again."""
    source = SOURCE.read_text(encoding="utf-8")
    parts = [re.search(rf"^function {name}\(.*?\n}}\n", source, re.S | re.M)[0] for name in ("isoDate", "calSetTrips")]
    code = "\n".join(["let calTripDays = {}, calData = {}, drawn = 0; const calDraw = () => { drawn += 1; }, fmtElevation = (m) => `${m} m`;", *parts, """
      calSetTrips([{ start: "2027-02-27", days: 3, place: "Font Romeu", gain_m: 2500 }, { start: "2027-03-27", days: 3, place: "", gain_m: 0 }]);
      console.log(JSON.stringify([calTripDays, drawn]));"""])
    done = subprocess.run(["node", "-"], input=code, capture_output=True, text=True, encoding="utf-8", timeout=30, env={**os.environ, "TZ": zone})
    assert done.returncode == 0, done.stderr[-1500:]
    days, drawn = json.loads(done.stdout)
    assert list(days) == ["2027-02-27", "2027-02-28", "2027-03-01", "2027-03-27", "2027-03-28", "2027-03-29"] and drawn == 1
    assert days["2027-03-01"] == {"label": "Font Romeu", "title": "Mountain trip: Font Romeu (day 3 of 3, D+ 2500 m)"}
    assert days["2027-03-27"]["title"] == "Mountain trip (day 1 of 3)"
