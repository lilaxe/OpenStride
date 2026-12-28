"""Saved maps window (offline_maps.js): the page script runs in Node.js with a stub page."""

import json
import shutil
import subprocess
from pathlib import Path

import pytest

STATIC = Path(__file__).resolve().parents[2] / "app" / "web" / "static"

SCRIPT = """
const fs = require("fs"), vm = require("vm");
const stub = () => new Proxy(function () {}, { get: () => stub(), apply: () => stub() });
const page = { console, setTimeout, clearTimeout, document: { getElementById: () => stub(), querySelector: () => stub() }, MP_ZONE_DEG: 5 };
vm.createContext(page);
vm.runInContext(fs.readFileSync(process.argv[1], "utf8") + `
offRender = () => { calls.render += 1; }; offRedraw = () => {}; offProgress = () => { calls.progress += 1; }; mpRoadsLoad = () => {};
const calls = { render: 0, progress: 0 };
offKept = {};
const roads = (waiting, done = 0) => ({ squares: {}, waiting, errors: {}, progress: { done, total: 9 } });
const images = (n) => ({ zones: { E0_N45: { osm: n } }, cells: {}, world: 0 });
offTake({ turn: 1, roads: roads([]), images: images(5) });
offTake({ turn: 3, roads: roads(["E0_N45"]) }); // download started after a deletion, answered before it
offTake({ turn: 2, roads: roads([]), images: images(0) });
const late = JSON.stringify([offKept.roads.waiting, offKept.images.zones.E0_N45.osm]);
const before = { ...calls };
offTake({ turn: 4, roads: roads(["E0_N45"], 4) }); // only the progress moved
console.log(JSON.stringify([late, calls.render - before.render, calls.progress - before.progress, offKept.roads.progress.done]));
`, page);
process.exit(0);
"""


@pytest.mark.skipif(shutil.which("node") is None, reason="needs Node.js")
def test_late_answer_and_progress():
    """A slow deletion answered after a download has started changes the images, not the queue; while a download moves on, the lists
    are not drawn again (a button would move under the pointer)."""
    done = subprocess.run(["node", "-e", SCRIPT, str(STATIC / "offline_maps.js")], capture_output=True, text=True, encoding="utf-8", timeout=30)
    assert done.returncode == 0, done.stderr[-1500:]
    late, renders, progress, moved = json.loads(done.stdout)
    assert json.loads(late) == [["E0_N45"], 0]
    assert (renders, progress, moved) == (0, 1, 4)
