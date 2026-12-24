"""3D anatomy, In motion (anatomy_motion.js): what moves is what the panel shows, whatever was open before. The script runs in
Node.js with a stub page; `log` keeps the order of the calls."""

import json
import shutil
import subprocess
from pathlib import Path

import pytest

from app.strength import anatomy

STATIC = Path(__file__).resolve().parents[2] / "app" / "web" / "static"
pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="needs Node.js")

SCRIPT = """
const log = []; const nodes = {}; let quiet = false;
const node = () => ({ dataset: {}, style: { setProperty(k, v) { this[k] = v; } }, replaceChildren(...x) { this.text = x.join(" "); }, setAttribute() {}, focus() {} });
const window = { matchMedia: () => ({ matches: quiet }) };
const document = { documentElement: {}, activeElement: null, querySelectorAll: () => [] };
class MutationObserver { observe() {} }
const textIcon = (name) => name; const signIcon = textIcon;
const anId = (id) => nodes[id] || null;
const an = { data: { muscles: [], exercises: [] }, tab: "atlas", view: { setLooks() {}, setPose(body) { an.pose = body; }, resize() {}, flyTo() {}, fitPlaces() {}, draw() {} } };
FILES
an.tints = {}; anExerciseLevel = () => null;
an.natural = true; an.tones = { veil: [100, 100, 100] }; an.bone = an.tones.veil;
globalThis.AN_NATURAL = { from: [250, 0, 0], to: [200, 0, 0] };
globalThis.AN_STRETCHED = [[0, 0, 250], [0, 0, 200]];
// the panel of a sport has its bars, that of an exercise has none
const anRender = () => { log.push("panel"); nodes["an-panel"] = node(); nodes["an-play"] = node(); nodes["an-work"] = an.motion.sport ? node() : undefined; };
const anRefresh = () => { log.push("body"); anMotionFrame(); };
const exercise = (id) => ({ ex: { id, primary: [], secondary: [] } });
console.log(JSON.stringify((() => { STEPS })()));
"""


def play(steps: str):
    """Answer of the steps, run after the scripts of the postures and of In motion."""
    files = "\n".join((STATIC / f"{name}.js").read_text(encoding="utf-8") for name in ("body_pose", "body_things", "body_motions", "body_muscles", "anatomy_motion"))
    done = subprocess.run(["node", "-"], input=SCRIPT.replace("STEPS", steps).replace("FILES", files), capture_output=True, text=True,
                          encoding="utf-8", timeout=30)
    assert done.returncode == 0, done.stderr[-1500:]
    return json.loads(done.stdout)


def test_exercise_after_a_paused_sport():
    """Swimming paused, then an exercise opened: the exercise plays, its panel built before its first posture."""
    out = play("""anShowMotion({ sport: "swim" }); anMotionPlay(false); const held = anPlay(100);
      log.length = 0; anShowMotion(exercise("box-jump")); const first = an.pose; const moved = anPlay(300);
      return { held, log, moved, other: an.pose !== first, t: an.motion.t, sport: an.motion.sport ?? null };""")
    assert out == {"held": False, "log": ["panel", "body"], "moved": True, "other": True, "t": pytest.approx(out["t"]), "sport": None}
    assert out["t"] > 0


def test_bar_stops_with_the_body():
    """Paused, neither the time nor the line on the bars moves; four times slower than real when it plays."""
    out = play("""anShowMotion({ sport: "walk" }); anPlay(1050); const bar = () => nodes["an-work"].style["--t"]; const going = [an.motion.t, bar()];
      anMotionPlay(false); anPlay(1000); return { going, held: [an.motion.t, bar()] };""")
    assert out["going"] == [pytest.approx(0.25), "25.0%"] and out["held"] == out["going"]


def test_position_held_does_not_play():
    """An exercise of one position, or movements reduced in the system settings: nothing plays by itself."""
    out = play("""anShowMotion(exercise("plank")); const still = [an.motion.still, an.motion.playing];
      quiet = true; anShowMotion({ sport: "run" }); return [...still, an.motion.playing];""")
    assert out == [True, False, False]


def test_natural_colours_do_not_follow_the_theme():
    """Natural colours: the muscles at work keep the red of the body, whatever the theme."""
    out = play("""globalThis.AN_NATURAL = { from: [1, 0, 0], to: [0.5, 0, 0] }; globalThis.anThemeRgb = () => { throw new Error("theme read"); };
      an.natural = true; return anWorkColors();""")
    assert out == [[1, 0, 0], [0.5, 0, 0]]


def test_hidden_parts_are_not_drawn():
    """The body view sends the graphics card the parts shown only, neighbours together, for each side of the body."""
    code = (STATIC / "anatomy_gl.js").read_text(encoding="utf-8") + """
      const alpha = [255, 255, 0, 255, 60, 0, 0, 0, 0, 0, 255, 0, 0, 0, 0, 0]; // 4 parts: right side, its second colour, left side, its second colour
      const view = { parts: [[0, 30], [30, 60], [90, 9], [99, 3]].map((i) => ({ i, kind: "muscle" })), bytes: Uint8Array.from(alpha.flatMap((a) => [0, 0, 0, a])) };
      const lists = AnatomyView.prototype.partLists.call(view);
      console.log(JSON.stringify(lists, (k, v) => (v instanceof Int32Array ? [...v] : v)));"""
    done = subprocess.run(["node", "-"], input=code, capture_output=True, text=True, encoding="utf-8", timeout=30)
    assert done.returncode == 0, done.stderr[-1500:]
    out = json.loads(done.stdout)
    assert out["solid"] == [{"counts": [90, 3], "offsets": [0, 396]}, {"counts": [9], "offsets": [360]}]
    assert out["veil"] == [{"counts": [], "offsets": []}, {"counts": [], "offsets": []}]
    assert out["pick"] == out["solid"]


def test_skin_and_nerves_leave_the_muscles_in_sight():
    """Atlas: the skin is drawn after the other translucent parts, so that it hides none; with the nerves on, the muscles
    ticked keep their colour, translucent."""
    atlas = (STATIC / "anatomy.js").read_text(encoding="utf-8")
    look = atlas[atlas.index("function anLook("):atlas.index("function anRefresh(")]
    code = (STATIC / "anatomy_gl.js").read_text(encoding="utf-8") + look + """
      const an = { show: { muscle: true, tendon: true, bone: true, skin: true, nerve: true }, tones: { veil: [1, 1, 1], tendon: [2, 2, 2] }, bone: [3, 3, 3], veil: 1.5,
        depth: 1, cards: new Map([["soleus", { layer: 1 }], ["tibial", {}]]), palette: new Map([["soleus", { from: [9, 0, 0], to: [5, 0, 0] }]]) };
      const AN_NERVE = [4, 4, 4];
      const parts = ["muscle", "nerve", "skin"].map((kind, k) => ({ kind, key: ["soleus", "tibial", "skin"][k], i: [k * 3, 3] }));
      const shown = parts.map((p) => anLook(p, false));
      const view = { parts, bytes: Uint8Array.from([0, 1, 2, 3].flatMap((row) => shown.flatMap((l) => [0, 0, 0, row ? 0 : l.show * 255]))) };
      const lists = AnatomyView.prototype.partLists.call(view);
      console.log(JSON.stringify([shown[0].show, shown[0].from, ...["solid", "veil", "skin"].map((k) => [...lists[k][0].offsets])]));"""
    done = subprocess.run(["node", "-"], input=code, capture_output=True, text=True, encoding="utf-8", timeout=30)
    assert done.returncode == 0, done.stderr[-1500:]
    show, colour, solid, veil, skin = json.loads(done.stdout)
    assert 0.6 <= show < 1 and colour == [9, 0, 0]
    assert (solid, veil, skin) == ([12], [0], [24])


def test_each_side_of_the_menu_keeps_its_choice():
    """Sports and Exercises each remember the last one shown; the tab opens again on the last movement."""
    out = play("""anShowMotion({ sport: "climb" }); anShowMotion(exercise("squat-bw")); const kept = [an.lastMotion.sport, an.lastMotion.ex.id];
      an.tab = "atlas"; anShowMotion(); return [...kept, an.motion.ex.id, an.tab];""")
    assert out == ["climb", "squat-bw", "squat-bw", "motion"]


def test_red_contracted_blue_stretched():
    """Colour of a muscle: by its length when it changes, by its work when it does not; the longest in blue."""
    out = play("""const part = { mirror: true }; const sides = (moves) => [{ tones: [1, -1], moves }, { tones: [-1, 1], moves }];
      const at = (moves, left, t, works) => { anStretch = () => new Map([[part, sides(moves)]]); return anTone(part, left, t, works); };
      return [at(1, false, 0, 0), at(1, false, 0.5, 1), at(1, true, 0, 0), at(0, false, 0.5, 0.8), at(0, false, 0.5, 0)];""")
    assert out == [1, -1, -1, 0.8, 0]


def test_pole_push_colours():
    """All three triceps heads are red through each pole push, including across the cycle boundary, and blue on the return."""
    path = json.dumps((STATIC / "anatomy").as_posix())
    cards = json.dumps([m for m in anatomy.MUSCLES if m["key"] == "triceps_brachii"])
    out = play((STATIC / "anatomy_gl.js").read_text(encoding="utf-8") + f"""
      const fs = require("fs"), folder = {path};
      const header = JSON.parse(fs.readFileSync(folder + "/body.json", "utf8"));
      const raw = fs.readFileSync(folder + "/body.bin");
      an.data.muscles = {cards};
      """ + """
      const data = AnatomyView.unpack(header, raw.buffer.slice(raw.byteOffset, raw.byteOffset + raw.byteLength));
      const parts = header.parts.filter(p => p.key === "triceps_brachii");
      Object.assign(an.view, { header, data, parts });
      anShowMotion({ sport: "climb" });
      const look = anMotionLook(anMotionLevel());
      const colours = (t, left) => {
        an.motion.t = t;
        return parts.map(p => { const [r, , b] = look(p, left).from; return Math.sign(r - b); });
      };
      return [false, true].map(left => [0.12, 0.3, 0.54, 0.85].map(u => colours((u + (left ? 0 : 0.5)) % 1, left)));
    """)
    assert out == [[[1] * 3] * 3 + [[-1] * 3]] * 2


def test_sport_bars_wrap_at_both_ends():
    """The thick bars cover the same working phases as the body, even when a phase spans two cycles."""
    out = play("""
      const missed = [];
      for (const [sport, muscles] of Object.entries(MO_WORK)) {
        for (const [key, windows] of Object.entries(muscles)) {
          const segments = anWorkSegments(windows);
          for (let i = 0; i < 100; i++) {
            const t = (i + 0.5) / 100;
            if (segments.some(([a, b]) => a <= t && t < b) !== (moLevel(windows, t) > 0.5)) missed.push([sport, key, t]);
          }
        }
      }
      return missed;
    """)
    assert out == []
