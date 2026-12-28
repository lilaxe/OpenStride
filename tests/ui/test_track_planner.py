"""Map tab (map_planner.js): changes made while an answer of the server is awaited. The page script runs in Node.js with
a stub page; the test decides when each request is answered."""

import json
import shutil
import subprocess
from pathlib import Path

import pytest

STATIC = Path(__file__).resolve().parents[2] / "app" / "web" / "static"
pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="needs Node.js")

SCRIPT = """
const fs = require("fs"), vm = require("vm");
const stub = (kept = {}) => new Proxy(function () {}, { apply: () => stub(), get: (_, k) => (k in kept ? kept[k] : stub()),
  set: (_, k, v) => { kept[k] = v; return true; } });
const nodes = { "mp-name": stub({ value: "" }) };
const clicks = {}; // handler of each button
const node = (id) => (nodes[id] ??= stub({ addEventListener: (type, f) => { if (type === "click") clicks[id] = f; } }));
const waiting = []; // requests without an answer yet
const page = { console, setTimeout, clearTimeout, currentTab: "map", el: () => stub(), document: stub({ getElementById: node }),
  encodeURIComponent, localStorage: { getItem: () => null, setItem() {}, removeItem() {} },
  fetch: (url, options = {}) => new Promise((done) => waiting.push({ url, method: options.method || "GET", body: options.body,
    answer: (data, status = 200) => done({ ok: status < 400, status, json: async () => data }) })) };
["fmtKm", "fmtDuration", "fmtElevation"].forEach((f) => { page[f] = String; });
["textIcon", "signIcon", "setEnlarged", "stopSlider", "mpDrawTrack", "mpFit", "mpShowPlace", "mpShowHover", "mpOpenMap"].forEach((f) => { page[f] = () => stub(); });
page.mpLoop = () => false; // map_view.js: start and finish at the same place
page.mpMap = stub();
vm.createContext(page);
vm.runInContext(fs.readFileSync(process.argv[1], "utf8"), page);
const run = (code) => vm.runInContext(code, page);
const asked = (url, method = "POST") => waiting.filter((r) => r.url === url && r.method === method);
// the way of every leg, and figures that tell how many points they are for
const drawn = async () => {
  for (const r of asked("/api/tracks/draw")) {
    const { points, legs } = JSON.parse(r.body);
    waiting.splice(waiting.indexOf(r), 1);
    r.answer({ points, legs: legs.map((leg) => ({ ...leg, track: leg.track || [[0, 0, 0], [1, 1, 0]] })),
      figures: { distance_km: points.length, profile: [], legs: legs.map(() => ({})) } });
  }
  await new Promise((r) => setTimeout(r, 5));
};
const point = async (lat, name = null) => { run(`mpAddPoint({ lat: ${lat}, lng: ${lat}, name: ${JSON.stringify(name)} })`); };
(async () => {
  const out = await (async () => { STEPS })();
  console.log(JSON.stringify(out));
  process.exit(0);
})();
"""


def play(steps: str):
    done = subprocess.run(["node", "-e", SCRIPT.replace("STEPS", steps), str(STATIC / "map_planner.js")],
                          capture_output=True, text=True, timeout=30)
    assert done.returncode == 0, done.stderr[-1500:]
    return json.loads(done.stdout)


def test_save_buttons_save():
    """A click on Save adds the track, then changes it; Duplicate adds another one."""
    sent = play("""await point(1); await point(2); await drawn(); const sent = [];
        for (const id of ["mp-save", "mp-save", "mp-copy"]) {
          clicks[id]();
          const r = waiting.find((w) => w.method !== "GET"); waiting.splice(waiting.indexOf(r), 1); sent.push(`${r.method} ${r.url}`);
          r.answer({ id: 7, name: "Track" }); await new Promise((f) => setTimeout(f, 5));
        } return sent;""")
    assert sent == ["POST /api/tracks", "PUT /api/tracks/7", "POST /api/tracks"]


def test_undo_before_the_answer():
    """Two changes in a row, then Ctrl+Z: the figures are those of the track shown, not of the one before."""
    assert play("""
      for (const lat of [1, 2, 3]) { point(lat); await drawn(); }
      run("mpRemovePoint(2)"); point(4); run("mpUndo(mp.past, mp.future)"); await drawn();
      return [run("mp.points.length"), run("mp.figures.distance_km")];""") == [2, 2]


@pytest.mark.parametrize("opened", [True, False])
def test_restored_tracks_detach_the_draft(opened):
    """After restore the draft keeps its geometry, and Save creates a track even if the previous ID now exists."""
    out = play("""
      let draft;
      page.localStorage.getItem = key => key === 'map-draft' ? draft : null;
      page.localStorage.setItem = (key, value) => { if (key === 'map-draft') draft = value; };
      for (const lat of [1, 2]) { point(lat); await drawn(); }
      run("mpStarted = OPENED; mp.id = 7; mp.name = 'South'; mpKeepDraft(); mpDetachDraft()");
      const kept = JSON.parse(draft);
      run("Object.assign(mp, JSON.parse(localStorage.getItem('map-draft'))); mpSave(false)");
      return [kept.id, kept.dirty, kept.name, kept.points.map(p => p.lat), asked('/api/tracks').length];
    """.replace("OPENED", json.dumps(opened)))
    assert out == [None, True, "South", [1, 2], 1]


def test_change_made_while_saving_is_still_to_save():
    """A point added between Save and its answer: the track is saved, the change is not said to be."""
    assert play("""
      for (const lat of [1, 2]) { point(lat); await drawn(); }
      run("mpSave(false)"); point(3); await drawn();
      asked("/api/tracks")[0].answer({ id: 7, name: "Tour" }); await drawn();
      return [run("mp.id"), run("mp.dirty"), node("mp-save").disabled];""") == [7, True, False]


def test_track_opened_while_saving_stays_itself():
    """Another track opened before the answer to Save does not take the number of the saved one."""
    assert play("""
      for (const lat of [1, 2]) { point(lat); await drawn(); }
      run("mpSave(false)");
      run("mpOpen({ id: 3, name: 'Other', points: mp.points, legs: mp.legs, figures: mp.figures })");
      asked("/api/tracks")[0].answer({ id: 7, name: "Tour" }); await drawn();
      return [run("mp.id"), run("mp.name")];""") == [3, "Other"]


def test_double_click_on_save_makes_one_track():
    """Save pressed twice: one track in the list."""
    assert play("""
      for (const lat of [1, 2]) { point(lat); await drawn(); }
      run("mpSave(false)"); run("mpSave(false)");
      return asked("/api/tracks").length;""") == 1


def test_unfinished_track_is_neither_saved_nor_shared():
    """Coming back to the tab while the way is looked for: Save, GPX and Passport wait, and it is asked for once."""
    assert play("""
      point(1); await drawn(); point(2);
      run("loadMap()"); await new Promise((r) => setTimeout(r, 5));
      return [...["mp-save", "mp-gpx", "mp-passport"].map((id) => node(id).disabled), asked("/api/tracks/draw").length];
    """) == [True, True, True, 1]


def test_name_given_to_a_track_is_accepted():
    """Between two places with long names, the name proposed is cut to what the server takes."""
    name = play("""
      point(1, "Refuge ".repeat(9)); await drawn(); point(2, "Sommet ".repeat(9)); await drawn();
      return run("mpName()");""")
    assert name.startswith("Refuge") and len(name) <= 80


def test_places_are_suggested_while_typing():
    """One request once the typing pauses, none under 3 letters nor for a text already asked; an answer that comes after more
    typing is left out."""
    asked = play("""const field = nodes["mp-search"] ??= stub({ value: "" }), log = [];
      page.mpMap = null; page.mpPlaceRow = () => 0; run("mpPlaceRow = (p) => p.name");
      const list = stub({ hidden: true, querySelector: () => null, replaceChildren: (...rows) => log.push(rows) }); nodes["mp-places"] = list;
      const type = async (text, ms = 450) => { node("mp-search").value = text; run("mpSuggest()"); await new Promise((f) => setTimeout(f, ms)); };
      const sent = () => waiting.map((r) => r.url.split("q=")[1]);
      await type("ch"); await type("cha", 20); await type("cham"); const first = sent();
      await type("chamo"); log.length = 0;
      waiting[0].answer({ places: [{ name: "late" }] }); await new Promise((f) => setTimeout(f, 5)); const late = log.flat();
      waiting[1].answer({ places: [{ name: "Chamonix" }] }); await new Promise((f) => setTimeout(f, 5)); const shown = log.flat();
      await type("cham"); return { first, late, shown, all: sent(), again: log.at(-1) };""")
    assert asked == {"first": ["cham"], "late": [], "shown": ["Chamonix"], "all": ["cham", "chamo"], "again": ["late"]}
