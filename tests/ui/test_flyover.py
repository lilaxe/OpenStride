"""Flyover of an activity (flyover.js): place, distance and direction along the track. The page script runs in Node.js."""

import json
import shutil
import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "app" / "web" / "static" / "flyover.js"
pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="needs Node.js")


def run(code: str):
    """Value of `code`. Track: 0.01 degree east, then as much north (on the equator: two halves of the same length)."""
    page = SCRIPT.read_text(encoding="utf-8") + "\nconst coords = [[0, 0], [0.01, 0], [0.01, 0.01]];\n"
    done = subprocess.run(["node", "-e", page + f"console.log(JSON.stringify((() => {{ {code} }})()));"], capture_output=True, text=True, timeout=30)
    assert done.returncode == 0, done.stderr[-1500:]
    return json.loads(done.stdout)


def test_marker_follows_the_recorded_pace():
    """First half in 100 s, second in 300 s: at 100 s the marker is at the corner, at 250 s in the middle of the second half."""
    out = run("""const t = flyTrack(coords, { distance_m: [0, 1000, 2000], time_s: [0, 100, 400], altitude_m: [10, 20, 50], heartrate: null }, { distance_km: 2 });
        return [100, 250, 400].map((s) => t.along(s));""")
    assert [s["part"] for s in out] == [0.5, 0.75, 1]
    assert out[0]["place"] == pytest.approx([0.01, 0], abs=1e-6)
    assert out[1]["place"] == pytest.approx([0.01, 0.005], abs=1e-6)
    assert (out[1]["km"], out[1]["altitude"], out[1]["bpm"]) == (1.5, 35, None)


def test_even_speed_without_a_recording():
    """No stored stream: half of the moving time is half of the track, and there is no altitude nor heart rate."""
    out = run("const t = flyTrack(coords, null, { distance_km: 2, moving_time_s: 600 }); return [t.seconds, t.along(300)];")
    assert out[0] == 600
    assert (out[1]["part"], out[1]["altitude"], out[1]["bpm"]) == (0.5, None, None)


def test_recording_shorter_than_the_activity():
    """Heart rate from 1 km to 3 km of a 4 km run: the marker is at the right kilometre, the ends are run at the average speed,
    without altitude nor heart rate there."""
    out = run("""const t = flyTrack(coords, { distance_m: [1000, 2000, 3000], time_s: [0, 300, 600], altitude_m: [10, 20, 30], heartrate: null }, { distance_km: 4 });
        return [t.seconds, ...[150, 600, 1100].map((s) => { const at = t.along(s); return [at.km, at.altitude]; })];""")
    assert out == [1200, [0.5, None], [2, 20], [pytest.approx(3.667, abs=0.001), None]]


def test_camera_turns_with_the_track_the_short_way():
    """East on the first half, north on the second; from 350 to 10 degrees the camera turns by 20, not by 340."""
    east, north, *turns = run("const t = flyTrack(coords, null, {}); return [t.heading(0.2), t.heading(0.8), flyTurn(350, 10), flyTurn(10, 350), flyTurn(0, -90)];")
    assert (east, north) == (pytest.approx(90, abs=0.1), pytest.approx(0, abs=0.1))
    assert turns == [20, -20, -90]


def test_length_played():
    """Between 30 s and 4 min at normal speed, a minute for a 10 km."""
    assert run("return [1, 10, 170].map(flyLength);") == [30, 60, 240]
