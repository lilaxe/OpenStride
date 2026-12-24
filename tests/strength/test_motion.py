"""Postures of the 3D body (body_pose.js, body_motions.js): pictures of the exercises, cycles of the sports."""

import json
import shutil
import subprocess

import pytest

from app.config import BASE_DIR
from app.strength import anatomy
from app.strength.library import EXERCISES

STATIC = BASE_DIR / "app" / "web" / "static"
pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="needs Node.js")


def _node(code: str):
    """Answer of a script run with Node.js after the files of the postures."""
    files = "".join((STATIC / f"{name}.js").read_text(encoding="utf-8") for name in ("body_pose", "body_things", "body_motions", "body_muscles"))
    done = subprocess.run(["node", "-"], input=f"{files}\nconsole.log(JSON.stringify((() => {{ {code} }})()));", capture_output=True,
                          text=True, encoding="utf-8", timeout=60)
    assert done.returncode == 0, done.stderr[-1500:]
    return json.loads(done.stdout)


def test_each_exercise_has_its_pictures():
    """Every exercise of the library has its postures, one name for each, and no posture is left without exercise."""
    drawn = _node("return Object.fromEntries(Object.keys(MO_EXERCISES).map((id) => [id, moExercise(id).map((p) => p.name)]));")
    assert set(drawn) == {e["id"] for e in EXERCISES}
    assert all(names and all(isinstance(n, str) for n in names) for names in drawn.values())


def test_postures_are_whole_and_above_the_floor():
    """No joint is lost (NaN), no part of the body goes more than 6 cm under the floor, repetitions included."""
    wrong = _node("""return Object.keys(MO_EXERCISES).flatMap((id) => [0, 0.2, 0.35, 0.5].flatMap((t) => {
      const { body } = moRepetition(id, t);
      const low = Math.min(...poseEnds(body).map((p) => p[1]));
      return body.turns.flat().every(Number.isFinite) && low > BODY_GROUND - 60 ? [] : [[id, t, Math.round(low)]];
    }));""")
    assert wrong == []


def test_repetitions_do_not_enter_the_boxes():
    """Every moment of every exercise: no sole more than 3 cm in a box, a step or the floor, no limb that jumps
    from one place to another."""
    wrong = _node("""const inside = (mesh, p) => { const at = [0, 1, 2].map((c) => mesh.filter((_, i) => i % 6 === c));
        return Math.min(...at.flatMap((v, c) => [p[c] - Math.min(...v), Math.max(...v) - p[c]])); };
      return Object.keys(MO_EXERCISES).flatMap((id) => { let deep = 0; let jump = 0; let last = null;
        for (let i = 0; i <= 80; i++) { const { body, things } = moRepetition(id, (i % 80) / 80);
          const boxes = things.filter(([mesh, tone]) => mesh.length === 216 && tone !== "band").map(([mesh]) => Array.from(mesh));
          MO_SOLES.forEach(([j, v]) => [false, true].forEach((left) => { const p = body.place(j, left, v);
            deep = Math.max(deep, BODY_GROUND - p[1], ...boxes.map((mesh) => inside(mesh, p))); }));
          const ends = poseEnds(body);
          if (last) ends.forEach((p, k) => { jump = Math.max(jump, Math.hypot(...poseSub(p, last[k]))); });
          last = ends; }
        return deep > 30 || jump > 140 ? [[id, Math.round(deep), Math.round(jump)]] : []; });""")
    assert wrong == []


def test_limbs_reach_the_place_asked():
    """Feet flat and hands on a bar are where the posture puts them, on both sides."""
    gaps = _node("""const body = poseBody({ hips: [0, 500, 0], tilt: 40, leg: { at: [-100, 55, 60], foot: 0 }, arm: { at: [-250, 700, 420] } });
      const gap = (a, b) => Math.hypot(...poseSub(a, b));
      const sole = (left) => body.place(12, left, [0, -69, 0])[1];
      return [gap(body.place(12, false), [-100, 55, 60]), gap(body.place(12, true), [100, 55, 60]), gap(body.place(8, false), [-250, 700, 420]),
        gap(body.place(8, true), [250, 700, 420]), Math.abs(sole(false) - BODY_GROUND), Math.abs(sole(true) - BODY_GROUND)];""")
    assert max(gaps) < 3


def test_cycles_are_smooth_and_closed():
    """Every sport: no jump from one moment to the next, the end joins the start; feet stay on the pedals."""
    steps = _node("""const jump = (key) => { let most = 0; let last = null;
        for (let i = 0; i <= 200; i++) { const ends = poseEnds(MO_SPORTS[key].frame((i % 200) / 200).body);
          if (last) ends.forEach((p, k) => { most = Math.max(most, Math.hypot(...poseSub(p, last[k]))); }); last = ends; }
        return most; };
      const feet = Array.from({ length: 12 }, (_, i) => { const t = i / 12; const p = moBike(t).body.place(13, false);
        return Math.hypot(p[1] - 22 - MO_BIKE.axle[1] - MO_BIKE.crank * Math.cos(2 * Math.PI * t), p[2] - MO_BIKE.axle[2] - MO_BIKE.crank * Math.sin(2 * Math.PI * t)); });
      return { jumps: Object.fromEntries(Object.keys(MO_SPORTS).map((key) => [key, jump(key)])), feet: Math.max(...feet) };""")
    assert set(steps["jumps"]) == {"run", "walk", "climb", "down", "ride", "swim"}
    assert max(steps["jumps"].values()) < 75, steps
    assert steps["feet"] < 12


def test_feet_and_poles_hold_the_ground():
    """Walking, uphill, downhill: ankle where the gait puts it, no sole more than 1 cm under the slope; hands on the poles, their
    tips on the ground while they push."""
    gaps = _node("""const out = { ankle: 0, under: 0, hand: 0, tip: 0 };
      const most = (key, v) => { out[key] = Math.max(out[key], v); };
      const above = (g, p) => { const [, y, z] = poseSub(p, [0, BODY_GROUND, MO_HIPS_Z]); return poseDot([0, y, z], poseApply(poseX(-g.slope), [0, 1, 0])); };
      Object.entries({ walk: MO_WALK, climb: MO_CLIMB, down: MO_DOWN }).forEach(([key, g]) => { for (let i = 0; i < 100; i++) {
        const t = i / 100; const { body } = MO_SPORTS[key].frame(t);
        most("ankle", Math.hypot(...poseSub(moGaitLeg(g, t).at, body.place(12, false))));
        MO_SOLES.forEach(([j, v]) => [false, true].forEach((left) => most("under", -above(g, body.place(j, left, v)))));
        if (key !== "climb") continue;
        const pole = moPole(t + 0.5);
        most("hand", Math.hypot(...poseSub(moPalm(body, false), pole.hand)));
        if ((t + 0.5) % 1 < MO_POLE.hold) most("tip", Math.abs(above(g, pole.tip)));
      } });
      return out;""")
    assert gaps["ankle"] < 20 and gaps["under"] < 10 and gaps["hand"] < 10 and gaps["tip"] < 1, gaps


def test_muscles_at_work_have_a_card():
    """The muscles lit in each sport are in the catalogue, with a part of the cycle; the running ones follow their cards."""
    data = anatomy.catalog()
    work = _node(f"const muscles = {json.dumps(data['muscles'])}; return Object.fromEntries(Object.keys(MO_SPORTS).map((s) => [s, moWork(s, muscles)]));")
    keys = {m["key"] for m in data["muscles"]}
    for sport, muscles in work.items():
        assert len(muscles) > 10 and set(muscles) <= keys, sport
        assert all(0 < b - a <= 1 for parts in muscles.values() for a, b in parts), sport
    assert set(work["run"]) == {m["key"] for m in data["muscles"] if m["stride"]}


def test_muscles_shorten_and_lengthen_as_expected():
    """Colours of In motion: the thigh is stretched at the bottom of a squat and contracted at the top, the calf the
    reverse of the shin on tiptoe, the arm likewise in a push-up; a muscle that keeps its length is not coloured by it."""
    cards = json.dumps([{k: m[k] for k in ("key", "from_bones", "to_bones")} for m in anatomy.MUSCLES])
    folder = json.dumps((STATIC / "anatomy").as_posix())
    tones = _node(f"""const fs = require("fs"); const header = JSON.parse(fs.readFileSync({folder} + "/body.json", "utf8"));
      const raw = fs.readFileSync({folder} + "/body.bin"); const n = header.vertices; const place = new Uint16Array(n * 4); const surface = new Uint8Array(n * 8);
      for (let i = 0; i < n; i++) {{ for (let c = 0; c < 3; c++) place[i * 4 + c] = raw.readUInt16LE((i * 3 + c) * 2); surface.set(raw.subarray(n * 10 + i * 4, n * 10 + i * 4 + 3), i * 8 + 4); }}
      const paths = musclePaths(header, {{ place, surface }}, bodyShares(header, place, surface), {cards});
      const at = (id, name) => {{ const p = header.parts.find((x) => x.name === name); const s = muscleStretch(paths, [p], (t) => moRepetition(id, t).body).get(p)[0];
        return [muscleTone(s.tones, 0), muscleTone(s.tones, 0.5), s.moves]; }};
      return {{ squat: ["right vastus lateralis", "right gluteus maximus", "right rectus femoris"].map((m) => at("squat-bw", m)),
        calf: ["right soleus", "medial head of right gastrocnemius", "right tibialis anterior"].map((m) => at("calf-raise", m)),
        push: ["lateral head of right triceps brachii", "long head of right biceps brachii"].map((m) => at("push-up", m)) }};""")
    short, long = [pytest.approx(1, abs=0.1)] * 3, [pytest.approx(-1, abs=0.1)] * 3
    top, bottom, moves = zip(*tones["squat"][:2])
    assert list(top) == short[:2] and list(bottom) == long[:2] and min(moves) == 1
    assert tones["squat"][2][2] < 0.2, "over the hip and the knee: its length holds in a squat"
    assert [m[0] for m in tones["calf"]] == [long[0], long[0], short[0]] and [m[1] for m in tones["calf"]] == [short[0], short[0], long[0]]
    assert [m[0] for m in tones["push"]] == [short[0], long[0]] and [m[1] for m in tones["push"]] == [long[0], short[0]]
