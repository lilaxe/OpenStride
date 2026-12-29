"""Prediction history drawn with the bundled Chart.js in Node.js."""

import json
import shutil
import subprocess
from pathlib import Path

import pytest

STATIC = Path(__file__).resolve().parents[2] / "app" / "web" / "static"


@pytest.mark.skipif(shutil.which("node") is None, reason="needs Node.js")
def test_prediction_gaps_and_isolated_points():
    """All three lines stop at missing weeks and mark a lone prediction. The last estimate stays marked."""
    # Let Chart.js compute the segments and point sizes without painting pixels.
    page = """
    const Chart = require("./vendor/chart.umd.min.js");
    const THEME = { green: "#336655", text: "#445566", grid: "#666666" };
    const canvas = { width: 760, height: 320, setAttribute() {} };
    const ctx = new Proxy({
      canvas, measureText(s) { return { width: String(s).length * 6 }; },
      createLinearGradient() { return { addColorStop() {} }; },
    }, { get: (target, key) => target[key] ?? (() => {}) });
    canvas.getContext = () => ctx;
    const document = { getElementById: id => id === "chart-prediction" ? canvas : { addEventListener() {} } };
    """
    scripts = ["format.js", "chart_style.js", "prediction_history.js"]
    draw = """
    const dates = ["2026-11-02", "2026-11-09", "2026-11-16", "2026-11-23", "2026-11-30", "2026-12-07", "2026-12-14"];
    function draw(times) {
      const mid = times(2700);
      phDraw(dates.slice(-mid.length), {label: "10 km", distance_km: 10, low_s: times(2500), mid_s: mid, high_s: times(2900)});
      const lines = phChart.data.datasets.map((_, i) => {
        const meta = phChart.getDatasetMeta(i);
        return {segments: meta.dataset.segments.map(s => [s.start, s.end]), marked: meta.data.map(p => p.options.radius > 0)};
      });
      phChart.destroy();
      return lines;
    }
    console.log(JSON.stringify([draw(t => [t, t, null, t, null, t, t]), draw(t => [null, t])]));
    """
    code = "\n".join([page, *((STATIC / name).read_text(encoding="utf-8") for name in scripts), draw])
    done = subprocess.run(["node", "-"], cwd=STATIC, input=code, capture_output=True, text=True, encoding="utf-8", timeout=30)
    assert done.returncode == 0, done.stderr[-1500:]
    lines, single = json.loads(done.stdout)
    assert len(lines) == len(single) == 3
    for i, line in enumerate(lines):
        assert line["segments"] == [[0, 1], [3, 3], [5, 6]]
        assert line["marked"] == [False, False, False, True, False, False, i == 1]
        assert single[i]["marked"] == [False, True]
