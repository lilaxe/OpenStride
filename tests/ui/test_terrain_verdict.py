"""Terrain card (terrain.js): the sentence that says whether the places are enough for the race."""

import json
import shutil
import subprocess
from pathlib import Path

import pytest

STATIC = Path(__file__).resolve().parents[2] / "app" / "web" / "static"

SCRIPT = """
const fs = require("fs"), vm = require("vm");
const stub = () => new Proxy(function () {}, { get: () => stub(), apply: () => stub() });
const ctx = { document: { getElementById: () => stub() }, el: stub() };
vm.createContext(ctx);
vm.runInContext(fs.readFileSync(process.argv[1], "utf8"), ctx);
console.log(vm.runInContext(`trVerdict(${process.argv[2]})`, ctx));
"""


def _verdict(mine: float, stairs: float, treadmill: float) -> str:
    cases = [{"case": c, "share": s} for c, s in (("mine", mine), ("terrain", mine), ("stairs", stairs), ("treadmill", treadmill))]
    done = subprocess.run(["node", "-e", SCRIPT, str(STATIC / "terrain.js"), json.dumps(cases)],
                          capture_output=True, text=True, encoding="utf-8", timeout=30)
    assert done.returncode == 0, done.stderr[-1500:]
    return done.stdout.strip().replace("\u00a0", " ")


@pytest.mark.skipif(shutil.which("node") is None, reason="needs Node.js")
def test_verdict_names_the_smallest_change_that_is_enough():
    """Enough: nothing advised. Else the first place that reaches the target, failing that the best one with a mountain trip."""
    assert _verdict(1.04, 1.1, 1.2).startswith("Enough: your places cover 104 % of the target")
    assert "With stairs from Monday to Friday: 102 %." in _verdict(0.75, 1.02, 1.2)
    assert "With a treadmill from Monday to Friday: 119 %." in _verdict(0.75, 0.9, 1.19)
    assert "The most here is 75 %, with a treadmill from Monday to Friday" in _verdict(0.5, 0.6, 0.75)
    assert _verdict(0.998, 0.9, 0.9).startswith("Not enough: your places cover 99 %")  # never rounded up to the target
    assert _verdict(0.5, 0.5, 0.5).endswith("Mountain trips (Calendar) would help.")
