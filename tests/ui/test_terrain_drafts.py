"""Terrain form (terrain.js): half-filled paired fields are kept as drafts instead of being wiped by the re-render."""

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
const typed = JSON.parse(process.argv[2]);
const profile = JSON.parse(process.argv[3]);
const out = vm.runInContext("trDrafts(" + JSON.stringify(profile) + ", (id) => (" + JSON.stringify(typed) + ")[id] || '')", ctx);
console.log(JSON.stringify(out));
"""


def _drafts(typed: dict, profile: dict) -> dict:
    done = subprocess.run(["node", "-e", SCRIPT, str(STATIC / "terrain.js"), json.dumps(typed), json.dumps(profile)],
                          capture_output=True, text=True, timeout=30)
    assert done.returncode == 0, done.stderr[-1500:]
    return json.loads(done.stdout)


EMPTY = {"longest_climb": None, "weekend_gain_m": None, "treadmill": None}


@pytest.mark.skipif(shutil.which("node") is None, reason="needs Node.js")
def test_half_filled_pair_is_kept_as_draft():
    """A climb duration typed without its grade is not saved, so it is restored after the re-render."""
    assert _drafts({"terrain-climb-min": "12"}, EMPTY) == {"terrain-climb-min": "12"}


@pytest.mark.skipif(shutil.which("node") is None, reason="needs Node.js")
def test_saved_pair_has_no_draft():
    """A pair present in the saved profile is redrawn from it: no draft."""
    profile = {**EMPTY, "weekend_gain_m": [500, 1500]}
    assert _drafts({"terrain-weekend-lo": "500", "terrain-weekend-hi": "1500"}, profile) == {}
