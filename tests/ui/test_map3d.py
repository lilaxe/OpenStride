"""3D maps (map3d.js): height given to the camera. The page script runs in Node.js with a stub map; the test decides
when the server answers."""

import json
import shutil
import subprocess
from pathlib import Path

import pytest

STATIC = Path(__file__).resolve().parents[2] / "app" / "web" / "static"
pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="needs Node.js")

SCRIPT = """
const fs = require("fs"), vm = require("vm");
let answer = null; // of the altitude asked from the server
const page = { console, performance, AbortSignal, location: { origin: "" }, localStorage: { getItem: () => null },
  document: { addEventListener() {}, getElementById: () => null, documentElement: { dataset: {} } },
  MODES: { paper: { vars: {} } }, themeMode: () => "paper", MutationObserver: class { observe() {} },
  fetch: () => new Promise((done) => { answer = (altitude_m) => done({ json: async () => ({ altitude_m }) }); }) };
vm.createContext(page);
for (const file of process.argv.slice(1)) vm.runInContext(fs.readFileSync(file, "utf8"), page);
const run = (code) => vm.runInContext(code, page);
const m = { height: 0, moves: [], getCenterElevation: () => m.height, setCenterElevation: (h) => { m.height = h; }, getBearing: () => 0,
  getPitch: () => 0, cameraForBounds: () => ({ zoom: 14 }), once: (_, f) => { m.arrived = f; }, easeTo: (to) => m.moves.push(to) };
page.m = m;
(async () => {
  const fit = run("map3dFit(0, m, [[6.86, 45.92], [6.88, 45.94]])");
  const out = await (async () => { STEPS })();
  console.log(JSON.stringify(out));
  process.exit(0);
})();
"""


def play(steps: str):
    done = subprocess.run(["node", "-e", SCRIPT.replace("STEPS", steps), str(STATIC / "map3d.js"), str(STATIC / "flyover.js")],
                          capture_output=True, text=True, timeout=30)
    assert done.returncode == 0, done.stderr[-1500:]
    return json.loads(done.stdout)


def test_camera_at_the_height_of_the_ground():
    """The camera aims at the ground as it is drawn (relief exaggerated 1.4 times), in the move and after it: at sea level it
    would be under a high valley, and the map empty."""
    height = play("""answer(1000); await fit; await new Promise((r) => setTimeout(r, 5));
        const during = m.transformCameraUpdate().elevation; m.arrived(); return [m.moves.length, during, m.height, m.transformCameraUpdate];""")
    assert height == [1, 1400, 1400, None]


GROUND = """const ground = { eye: 1500, centre: 1200 }; let height = 1300; page.answers = [];
  Object.assign(m, { height: 640, terrain: { getMinMaxElevation: (id) => (id === "known" ? { minElevation: 5, maxElevation: 9 } : { minElevation: null, maxElevation: null }) },
    getTerrain: () => m.terrain, isMoving: () => false, getCenter: () => "centre", queryTerrainElevation: (p) => ground[p], jumpTo: (to) => m.moves.push(to),
    calculateCameraOptionsFromTo: (from, h, to, at) => ({ center: to, zoom: h, pitch: at }),
    transform: { center: "centre", elevation: 640, getCameraLngLat: () => "eye", getCameraAltitude: () => height, recalculateZoomAndCenter: () => m.moves.push("on the ground") } });
  m.above = m.transformCameraUpdate = (tr) => run("map3dAbove")(m, tr);"""


def test_camera_stays_above_the_ground():
    """Zoomed in towards a hillside, the camera would go under the ground, where nothing is drawn: it is kept 100 m above it,
    looking at the same place. High enough, or on a flat map, it is left alone."""
    low, high, flat = play(GROUND + """const low = m.above(m.transform); height = 1700; const high = m.above(m.transform);
        height = 0; m.terrain = null; return [low, high, m.above(m.transform)];""")
    assert low == {"zoom": 1600, "pitch": 640}
    assert high == flat == {}


def test_centre_put_on_the_ground_once_still():
    """Centre left 560 m under the ground by a move: put on the ground when the map is still, so that the next zoom goes there.
    Not when it is already on it, during a fit, nor on a flat map."""
    moves = play(GROUND + """height = 1700; const settle = () => { m.moves.length = 0; run("map3dSettle")(m); return m.moves.length; };
        const out = [settle()]; ground.centre = 650; out.push(settle()); ground.centre = 1200;
        m.transformCameraUpdate = () => ({}); out.push(settle()); m.transformCameraUpdate = m.above; m.terrain = null; return [...out, settle()];""")
    assert moves == [1, 0, 0, 0]


def test_hillside_of_unknown_height_is_asked_for():
    """A tile without its relief yet may be as high as the camera (MapLibre: as the centre, and the hillside in front was a hole);
    a known one keeps its own heights."""
    unknown, known = play(GROUND + """run("map3dUnknownRelief")(m); run("map3dUnknownRelief")(m);
        return [m.terrain.getMinMaxElevation("new"), m.terrain.getMinMaxElevation("known")];""")
    assert unknown == {"minElevation": 0, "maxElevation": 1300}
    assert known == {"minElevation": 5, "maxElevation": 9}


def test_maps_open_on_openstreetmap():
    """Without a choice, or with one that no longer exists, the background is OpenStreetMap, first of the list; a choice is kept."""
    seen = play("""const look = (kept) => { page.localStorage.getItem = (k) => (k === "map3d-base" ? kept : null); return run("map3dBaseKey()"); };
        return [look(null), look("gone"), look("ign-plan"), run("Object.keys(MAP3D_BASES)[0]")];""")
    assert seen == ["osm", "osm", "ign-plan", "osm"]


def test_overview_map_is_dark_in_a_dark_theme():
    """Flat map of the Overview in a dark theme: the drawn backgrounds are inverted (darkest value above the lightest); not
    in relief, nor the aerial photos, nor in a light theme."""
    inverted = play("""answer(1000); await fit; const seen = {};
        const look = (name) => { const p = run("map3dOverviewStyle()").layers[0].paint; seen[name] = p["raster-brightness-min"] > (p["raster-brightness-max"] ?? 1); };
        look("light"); page.MODES.paper.vars["color-scheme"] = "dark"; look("dark");
        page.localStorage.getItem = (k) => (k === "map3d-base" ? "ign-ortho" : null); look("photos");
        page.localStorage.getItem = () => null; run("map3dRelief = true"); look("relief"); return seen;""")
    assert inverted == {"light": False, "dark": True, "photos": False, "relief": False}


MOVING = """const calls = []; let relief = {}, moving = true; const on = {};
  page.maplibregl = { ScaleControl: class { constructor() { this._onMove = () => calls.push("scale"); } },
    Marker: class { constructor() { this._map = m; } _updateOpacity(now) { calls.push(now ? "pin now" : "pin"); } } };
  Object.assign(m, { getTerrain: () => relief, isMoving: () => moving, off: (e, f) => { on[e] = on[e].filter((g) => g !== f); },
    on: (e, f) => (on[e] ??= []).push(f), addControl: (c) => { m.on("move", c._onMove); }, fire: (e) => on[e].forEach((f) => f()) });"""


def test_nothing_read_back_while_the_relief_moves():
    """The scale and the pins wait for the end of a move in relief: worked out at each frame, they halve its speed. Flat, the
    scale follows."""
    out = play(MOVING + """run("map3dScale(m)"); const pin = run("map3dPin({})");
        m.fire("move"); pin._updateOpacity(); const during = calls.splice(0); moving = false; m.fire("moveend"); pin._updateOpacity(); const after = calls.splice(0);
        relief = null; m.fire("move"); moving = true; pin._updateOpacity(true); return [during, after, calls];""")
    assert out == [[], ["scale", "pin"], ["scale", "pin now"]]


def test_shift_drag_turns_without_a_click():
    """Shift + drag: one continued move, not one at each step of the mouse, and no click at its end (it would add a point to a
    track); Shift + click stays a click. The map is at once where the hand puts it: late, it would still turn the other way."""
    out = play("""const ears = () => { const all = {}; return { all, addEventListener: (e, f) => { (all[e] ??= new Set()).add(f); }, removeEventListener: (e, f) => all[e]?.delete(f),
          say: (e, ev) => { let stopped = false; [...(all[e] || [])].forEach((f) => f({ preventDefault() {}, stopPropagation() { stopped = true; }, ...ev })); return stopped; } }; };
        const box = Object.assign(ears(), { classList: { add() {}, remove() {} } }); page.window = ears(); page.setTimeout = setTimeout; m.getContainer = () => box; m.moves = [];
        run("map3dShiftRotate(m)"); const down = { shiftKey: true, button: 0, target: { closest: () => true }, clientX: 0, clientY: 0 };
        const drag = (x) => { box.say("mousedown", down); if (x) page.window.say("mousemove", { clientX: x, clientY: 0 }); page.window.say("mouseup", { clientX: x, clientY: 0 }); return box.say("click", {}); };
        const turned = drag(50); await new Promise((r) => setTimeout(r, 5)); const later = box.say("click", {}); const still = drag(0);
        return { turned, later, still, moves: m.moves.map((to) => [to.bearing, to.easeId, to.easing(0)]) };""")
    assert out == {"turned": True, "later": False, "still": False, "moves": [[-20, "steer", 1]]}


def test_pad_moves_the_camera_while_held():
    """Pad of the 3D maps: a click moves for a quarter of a second, a button held goes on; the tilt stops at the view from above."""
    out = play("""let now = 0; const frames = []; page.performance = { now: () => now }; page.requestAnimationFrame = (f) => frames.push(f);
        run("performance = { now: () => clock() }"); page.clock = () => now; const at = (ms) => { now = ms; frames.splice(0).forEach((f) => f()); };
        m.getPitch = () => 10; m.moves = []; page.change = { turn: 60 }; run("map3dHold(m, change)")(); [100, 260, 400, 500].forEach(at); const click = m.moves.map((to) => to.bearing);
        now = 0; m.moves = []; page.change = { tilt: -30 }; const release = run("map3dHold(m, change)"); [200, 1000].forEach(at); release(); [1010, 1100].forEach(at);
        return { click, held: m.moves.map((to) => to.pitch) };""")
    assert out == {"click": pytest.approx([6, 15.6]), "held": pytest.approx([4, 0, 0])}


def test_height_of_the_camera():
    """Height: twice as high above the ground, over the same place; the centre moves away as much. Never under the ground."""
    out = play("""page.maplibregl = { MercatorCoordinate: class { constructor(x, y) { this.x = x; this.y = y; } static fromLngLat(p) { return new this(p.lng, p.lat); } toLngLat() { return [this.x, this.y]; } } };
        Object.assign(m, { height: 1000, transform: { getCameraLngLat: () => ({ lng: 0, lat: 0 }), getCameraAltitude: () => 2000 }, getCenter: () => ({ lng: 0, lat: 1 }), getZoom: () => 12,
          getMaxZoom: () => 18, getMinZoom: () => 0, queryTerrainElevation: () => 1400 });
        const rise = run("map3dRise(m)"); return [rise(2), rise(0.1)];""")
    assert out[0] == {"center": [0, 2], "zoom": 11}
    assert out[1]["center"] == [0, 0.5]  # 500 m above the centre: 100 m above the ground under the camera


def test_flat_view_chosen_before_the_answer():
    """2D chosen while the height is awaited: the map is not tilted afterwards."""
    assert play("run('map3dFlat(m)'); answer(1000); await fit; return [m.moves.length, m.height];") == [0, 0]
