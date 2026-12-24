// Postures of the strength exercises (app/strength/library.py) and cycles of running, walking, climbing, cycling and front
// crawl, for the 3D body: described as in body_pose.js, objects as in body_things.js. Millimetres, degrees; head to the back when lying.

const MO_ARMS = { shoulder: [2, 5], elbow: 8, twist: 75, fist: 25 };
const MO_FLOOR_HAND = [[0, 0, 1], [0, -1, 0]]; // fingers to the front, palm on the floor
const moFlat = (x = 77, z = 68, y = 0) => ({ at: [-x, 55 + y, z], foot: 0 });

// Foot on its ball (at z, height y), heel up by `a` degrees (down when negative)
function moTip(x, z, a, y = 0) {
  const [s, c] = [Math.sin(poseRad(a)), Math.cos(poseRad(a))];
  return { at: [-x, y + 2 + 53 * c + 92 * s, z + 53 * s - 92 * c], foot: a, toes: Math.max(0, a) };
}

// --- objects: [mesh, tone] ---
const moBox = (centre, size) => [thingBox(centre, size), "wood"];
const moBench = (x, z, width, length, top = 420) => [moBox([x, top - 30, z], [width, 60, length]),
  ...[-1, 1].map((k) => [thingBox([x, (top - 60 + BODY_GROUND) / 2, z + k * (length / 2 - 60)], [width * 0.7, top - 60 - BODY_GROUND, 40]), "steel"])];
const moStep = (z, depth, height, width = 520, x = 0) => moBox([x, BODY_GROUND + height / 2, z], [width, height, depth]); // stands on the floor
const moWall = (z) => [thingBox([0, 700, z - 20], [1100, 1430, 40]), "wall"];
const moBand = (...points) => [thingPath(points, 9), "band"];
const moPalm = (body, left) => body.place(8, left, [-8, -62, 34]);
const moDumbbell = (body, left) => [thingDumbbell(moPalm(body, left), body.axis(8, left, [1, 0, 0])), "steel"];
const moBothDumbbells = (body) => [moDumbbell(body, false), moDumbbell(body, true)];
const moBar = (y, z) => [[thingRod([-620, y, z], [620, y, z], 17), "steel"]];
function moBarbell(body) {
  const at = (x) => body.place(2, false, [x, 172, -78]);
  return [[thingRod(at(-820), at(820), 15), "steel"], [thingRod(at(-760), at(-700), 215, 26), "steel"], [thingRod(at(700), at(760), 215, 26), "steel"]];
}

// --- postures used by several exercises ---
const MO_STAND = { hips: [0, 813, 92], leg: moFlat(), arm: MO_ARMS };
const MO_SQUAT = { hips: [0, 405, -135], tilt: 42, neck: -26, leg: { at: [-115, 55, 62], bend: [-0.35, 0, 1], out: 14 } };
const MO_HALF = { hips: [0, 590, -75], tilt: 38, neck: -20, leg: { ...moFlat(100), bend: [-0.15, 0, 1] }, arm: { shoulder: [-35, 8], elbow: 25, twist: 75 } };
const MO_FORWARD = { shoulder: [122, 0], elbow: 4, twist: 80 };
const MO_ON_HIPS = { on: 0, at: [-205, 905, 120], bend: [-1, 0, -0.5], twist: 60 };
const MO_BACK = { hips: [0, 120, 0], tilt: -90, neck: 8, leg: { at: [-90, 55, 400], foot: 0 }, arm: { shoulder: [0, 16], elbow: 6, twist: 120 } }; // on the back
const MO_BRIDGE = { hips: [0, 305, -48], tilt: -116, neck: 28, leg: { at: [-90, 55, 340], foot: 0 }, arm: { shoulder: [-26, 16], elbow: 6, twist: 120 } };
const MO_SIDE_ARM = { at: [-532, 14, 316], bend: [0, -1, -0.15], palm: [[0, 0, 1], [0, -1, 0]] };
const MO_SIDE_LEGS = { leg: { at: [722, 52, 92], bend: [0, 0, 1], loose: 0 }, legL: { at: [-752, 142, 92], bend: [0, 0, 1], loose: 0 } };
const MO_SIDE = { hips: [0, 322, 92], roll: 76, ...MO_SIDE_LEGS, arm: MO_SIDE_ARM, armL: { at: null, shoulder: [0, 4], elbow: 6, twist: 75 } };
const MO_FOUR = { hips: [0, 432, 0], tilt: 82, neck: -20, leg: { at: [-85, 45, -372], bend: [0, -1, 1], loose: 55 }, arm: { at: [-185, 24, 510], bend: [-0.3, 0, -1], palm: MO_FLOOR_HAND } };
const MO_PRONE = { hips: [0, 104, 0], tilt: 90, neck: -8, leg: { hip: [0, 3], knee: 2, foot: 60 } };
const MO_LUNGE = { hips: [0, 462, -15], tilt: 6, leg: moFlat(85, 372), legL: moTip(85, -395, 66), arm: MO_ARMS };
const MO_HANG = { hips: [0, 1000, 92], leg: { hip: [6], knee: 12, foot: 35 }, arm: { at: [-235, 2012, 84], bend: [-0.6, 0, 1], palm: [[0, 1, 0.1], [0, 0, 1]], fist: 85 } };
const MO_ROW_LEGS = { leg: { at: [-150, 55, -90], foot: 0, out: 10 }, legL: { at: [-77, 462, -165], bend: [0, -1, 1], loose: 60 } };
const MO_ROW = { hips: [0, 772, 0], tilt: 74, neck: -12, ...MO_ROW_LEGS, armL: { at: [-150, 446, 505], bend: [-0.4, 0, -1], palm: MO_FLOOR_HAND } };
const MO_JUMP = { hips: [0, 1010, 80], leg: { hip: [2, 3], knee: 6, foot: 48 }, arm: { shoulder: [165, 8], elbow: 8, twist: 40 } };
const MO_TALL = { hips: [0, 858, 144], leg: moTip(77, 160, 40), arm: MO_ARMS };
const moHeel = (z, a) => { // foot on its heel (at z), toes up by `a`
  const [s, c] = [Math.sin(poseRad(a)), Math.cos(poseRad(a))];
  return { at: [-77, BODY_GROUND + 69 * c + 58 * s, z - 69 * s + 58 * c], foot: -a };
};
const moMid = (body, joint, offset) => { const [a, b] = [body.place(joint, false, offset), body.place(joint, true, offset)]; return a.map((x, i) => (x + b[i]) / 2); };

// id -> { side: working side when there is one; view: [turn, height] of the camera in degrees (0 front, -90 right side), poses, names of the pictures,
//         things(body, picture): objects }
const MO_EXERCISES = {
  "squat-bw": { view: [-58, 6], poses: [MO_STAND, { ...MO_SQUAT, arm: MO_FORWARD }] },
  "goblet-squat": { view: [-52, 6], poses: [MO_STAND, MO_SQUAT].map((p) => ({ ...p, arm: { on: 2, at: [-62, 1215, 262], bend: [-0.5, -1, 0], palm: [[0.3, 1, 0.3], [1, 0, 0]], fist: 20 } })),
    things: (b) => { const c = moMid(b, 8, [0, -40, 40]); const up = b.axis(2, false, [0, 1, 0]); return [[thingDumbbell(c, up, 95, 50), "steel"]]; } },
  "back-squat": { view: [-50, 8], poses: [MO_STAND, { ...MO_SQUAT, hips: [0, 420, -125] }].map((p) => ({ ...p, arm: { on: 2, at: [-330, 1318, -28], bend: [0, -1, -0.5], palm: [[0.2, 1, 0], [0, 0, 1]], fist: 70 } })), things: moBarbell },
  "split-squat": { side: "right", view: [-72, 5], poses: [[640, -30, 8], [470, -60, 18]].map(([y, z, tilt]) => ({ hips: [0, y, z], tilt, leg: moFlat(85, 270), legL: { at: [-85, 448, -500], bend: [0, -1, 0.6], foot: 160 }, arm: MO_ARMS })),
    things: () => moBench(60, -580, 420, 300, 400) },
  "split-jump-squat": { view: [-72, 5], names: ["Lower", "Jump, switch legs"], poses: [{ ...MO_LUNGE, arm: { shoulder: [-30, 6], elbow: 60, twist: 80 }, armL: { shoulder: [35, 6], elbow: 60, twist: 80 } },
    { hips: [0, 1000, -10], leg: { hip: [22], knee: 14, foot: 40 }, legL: { hip: [-20], knee: 22, foot: 40 }, arm: { shoulder: [40, 6], elbow: 60, twist: 80 } }] },
  "squat-jump": { view: [-62, 5], names: ["Half squat", "Jump"], poses: [MO_HALF, MO_JUMP] },
  lunge: { view: [-72, 5], lift: [110, 0], poses: [{ ...MO_STAND, hips: [0, 813, -463], leg: moFlat(77, -487) }, MO_LUNGE] }, // the back foot stays where it is
  "step-up": { side: "right", view: [-72, 6], pass: { hips: [0, 1010, 150], tilt: 14, neck: -7, leg: moFlat(85, 330, 350), legL: { at: [-85, 720, -70], foot: 20 }, arm: MO_ARMS }, poses: [{ hips: [0, 770, 70], tilt: 20, neck: -10, leg: moFlat(85, 330, 350), legL: moTip(85, 60, 25), arm: MO_ARMS },
    { hips: [0, 1160, 340], leg: moFlat(85, 330, 350), legL: { hip: [34], knee: 72, foot: 15 }, arm: MO_ARMS }], things: () => [moStep(400, 460, 350, 560)] },
  "step-down": { side: "right", view: [-72, 6], poses: [{ hips: [0, 1012, 60], leg: moFlat(85, 40, 200), arm: MO_ON_HIPS },
    { hips: [0, 772, 45], tilt: 14, leg: moFlat(85, 40, 200), legL: { ...moHeel(270, 8) }, arm: MO_ON_HIPS }], things: () => [moStep(10, 340, 200, 300, -90)] },
  "eccentric-squat": { view: [-58, 6], names: ["Start", "Down in 5 s"], poses: [MO_STAND, { ...MO_SQUAT, hips: [0, 432, -130] }].map((p) => ({ ...p, arm: { on: 2, at: [60, 1255, 235], bend: [-0.6, -0.4, 1], twist: 90 } })) },
  "wall-sit": { view: [-66, 6], names: ["Hold"], poses: [{ hips: [0, 424, -90], leg: moFlat(95, 304), arm: { shoulder: [12, 8], elbow: 10, twist: 75 } }], things: () => [moWall(-226)] },
  "single-leg-squat": { side: "right", view: [-68, 5], poses: [{ ...MO_STAND, legL: { hip: [28], knee: 10, foot: 5 }, arm: { shoulder: [70, 5], elbow: 6, twist: 80 } },
    { hips: [0, 470, -100], tilt: 42, neck: -24, leg: moFlat(40, 66), legL: { hip: [112], knee: 16, foot: 0 }, arm: MO_FORWARD }] },
  "hip-thrust": { view: [-70, 6], poses: [{ hips: [0, 238, -86], tilt: -56, neck: 25 }, { hips: [0, 500, 0], tilt: -90, neck: 25 }].map((p) => ({ ...p, leg: { at: [-100, 55, 385], foot: 0 }, arm: { shoulder: [-12, 58], elbow: 30, twist: 60 } })),
    things: () => moBench(0, -580, 1000, 330, 385) },
  "glute-bridge": { view: [-70, 8], poses: [MO_BACK, MO_BRIDGE] },
  "single-leg-bridge": { side: "right", view: [-70, 8], poses: [{ ...MO_BACK, legL: { hip: [42], knee: 6, foot: 5 } }, { ...MO_BRIDGE, legL: { hip: [4], knee: 4, foot: 5 } }] },
  clamshell: { side: "left", view: [-14, 24], poses: [0, 1].map((open) => ({ hips: [0, 165, 92], roll: 90, neck: [10, 0, 6], leg: { hip: [48], knee: 88, foot: 5 }, legL: { hip: [48, open * 34, open * 50], knee: 88, foot: 5 },
    arm: { shoulder: [150, 0], elbow: 60, twist: 20 }, armL: { at: null, shoulder: [45, 0], elbow: 40, twist: 75 } })) },
  "side-plank-abduction": { side: "left", view: [-8, 10], poses: [MO_SIDE, { ...MO_SIDE, legL: { hip: [0, 32], knee: 2, foot: 0 } }] },
  "band-walk": { view: [-24, 6], lift: [55, 0], names: ["Feet apart", "Side step"], poses: [[0, 115, 115], [-75, 250, 115]].map(([x, r, l]) => ({ hips: [x, 660, -15], tilt: 26, neck: -14, leg: moFlat(r), legL: moFlat(l), arm: MO_ON_HIPS })),
    things: (b) => { const [r, l] = [false, true].map((s) => b.place(12, s, [0, 60, 0])); return [moBand([r[0] - 45, r[1], r[2] + 30], [l[0] + 45, l[1], l[2] + 30]), moBand([r[0] - 45, r[1], r[2] - 40], [l[0] + 45, l[1], l[2] - 40])]; } },
  copenhagen: { side: "left", view: [-10, 10], poses: [{ hips: [14, 285, 92], roll: 72 }, { hips: [0, 424, 92], roll: 87 }].map((p, i) => ({ ...p, leg: { at: i ? [742, 318, 92] : [690, 52, 92], bend: [0, 0, 1], loose: 0 },
    legL: { at: [-770, 470, 92], bend: [0, 0, 1], loose: 0 }, arm: { ...MO_SIDE_ARM, at: [-520, 14, 316] }, armL: { at: null, shoulder: [0, 4], elbow: 6, twist: 75 } })), things: () => moBench(780, 92, 300, 460, 425) },
  "adductor-squeeze": { view: [-40, 22], names: ["Squeeze"], poses: [{ ...MO_BACK, leg: { at: [-105, 55, 400], foot: 0, bend: [-0.05, 1, 0.4] } }],
    things: (b) => { const c = moMid(b, 11, [0, 30, 0]); const w = Math.abs(b.place(11, false)[0]) * 2 - 90; return [[thingBox(c, [w, 120, 95], poseX(40)), "band"]]; } },
  rdl: { view: [-72, 5], poses: [{ ...MO_STAND, arm: { shoulder: [12, 2], elbow: 4, twist: 90, fist: 80 } }, { hips: [0, 752, -120], tilt: 78, neck: -18, leg: moFlat(), arm: { shoulder: [80, 0], elbow: 4, twist: 90, fist: 80 } }], things: moBothDumbbells },
  "single-leg-rdl": { side: "right", view: [-72, 5], poses: [{ ...MO_STAND, legL: { hip: [12], knee: 60, foot: 20 }, arm: { shoulder: [8, 2], elbow: 4, twist: 90, fist: 80 } },
    { hips: [0, 772, 10], tilt: 80, neck: -18, leg: moFlat(50), legL: { hip: [0], knee: 4, foot: 10 }, arm: { shoulder: [82, 0], elbow: 4, twist: 90, fist: 80 } }], things: moBothDumbbells },
  nordic: { view: [-74, 5], pass: { hips: [0, 435, 249], tilt: 24, leg: { at: [-80, 46, -276], bend: [0, -1, 1], loose: 55 }, arm: { shoulder: [48, 6], elbow: 82, twist: 80 } }, poses: [[434, 92, 2], [316, 378, 46]].map(([y, z, tilt]) => ({ hips: [0, y, z], tilt, leg: { at: [-80, 46, -276], bend: [0, -1, 1], loose: 55 }, arm: { shoulder: [48, 6], elbow: 82, twist: 80 } })),
    things: () => [[thingRod([-190, 98, -262], [190, 98, -262], 42, 16), "wood"]] },
  "hamstring-bridge-walkout": { view: [-70, 8], names: ["Bridge", "Heels far"], poses: [MO_BRIDGE, { ...MO_BRIDGE, hips: [0, 205, -32], tilt: -102, neck: 18, leg: { at: [-90, 62, 640], foot: -30 }, arm: { shoulder: [-12, 16], elbow: 6, twist: 120 } }] },
  "calf-raise": { view: [-68, 3], poses: [MO_STAND, MO_TALL] },
  "eccentric-calf": { view: [-68, 5], names: ["Up on both feet", "Down on one, slowly"], poses: [{ hips: [0, 1050, 144], leg: moTip(77, 160, 36, 200), arm: { shoulder: [55, 5], elbow: 40, twist: 80 } },
    { hips: [0, 980, 84], leg: moTip(77, 160, -20, 200), legL: { hip: [8], knee: 55, foot: 20 }, arm: { shoulder: [55, 5], elbow: 40, twist: 80 } }], things: () => [moStep(290, 340, 200)] },
  "single-leg-calf-raise": { side: "right", view: [-68, 5], poses: [{ hips: [0, 980, 84], leg: moTip(77, 160, -20, 200) }, { hips: [0, 1050, 144], leg: moTip(77, 160, 38, 200) }].map((p) => ({ ...p, legL: { hip: [8], knee: 60, foot: 20 }, arm: { ...MO_ARMS, fist: 80 }, armL: { shoulder: [55, 5], elbow: 40 } })),
    things: (b) => [moStep(290, 340, 200), moDumbbell(b, false)] },
  "tibialis-raise": { view: [-70, 3], poses: [moFlat(77, 128), moHeel(70, 26)].map((leg) => ({ hips: [0, 800, -50], leg, arm: { shoulder: [4, 10], elbow: 8, twist: 75 } })), things: () => [moWall(-186)] },
  "single-leg-balance": { side: "right", view: [-42, 4], names: ["Hold"], poses: [{ hips: [-28, 862, 92], leg: moFlat(50, 68, 55), legL: { hip: [42], knee: 72, foot: 15 }, arm: { shoulder: [8, 52], elbow: 12, twist: 60 } }], things: () => [[thingBox([-50, 20, 120], [300, 66, 400]), "band"]] },
  pogo: { view: [-68, 3], names: ["Contact", "In the air"], poses: [{ hips: [0, 822, 118], leg: moTip(77, 160, 16), arm: { shoulder: [10, 12], elbow: 60, twist: 80 } }, { hips: [0, 920, 100], leg: { hip: [6, 2], knee: 10, foot: 20 }, arm: { shoulder: [16, 12], elbow: 62, twist: 80 } }] },
  "box-jump": { view: [-72, 6], pass: { ...MO_HALF, hips: [0, 1170, -70], leg: { ...moFlat(100, -60, 700), foot: 20 }, arm: { shoulder: [95, 8], elbow: 30, twist: 80 } }, names: ["Take-off", "Soft landing"], poses: [{ ...MO_HALF, hips: [0, 590, -235], leg: moFlat(100, -90) }, { ...MO_HALF, hips: [0, 995, 235], leg: moFlat(100, 380, 400), arm: { shoulder: [70, 8], elbow: 30, twist: 80 } }], things: () => [moStep(430, 500, 400, 640)] },
  bounding: { view: [-74, 4], names: ["Push", "In the air"], poses: [{ hips: [0, 800, 40], tilt: 10, leg: moTip(77, -190, 48), legL: { hip: [78], knee: 82, foot: -5 }, arm: { shoulder: [55, 8], elbow: 80, twist: 80 }, armL: { shoulder: [-45, 8], elbow: 70, twist: 80 } },
    { hips: [0, 985, 40], tilt: 8, leg: { hip: [-22], knee: 42, foot: 35 }, legL: { hip: [66], knee: 48, foot: 0 }, arm: { shoulder: [55, 8], elbow: 80, twist: 80 }, armL: { shoulder: [-45, 8], elbow: 70, twist: 80 } }] },
  plank: { view: [-74, 8], names: ["Hold"], poses: [{ hips: [0, 212, 0], tilt: 81.5, neck: -12, leg: { hip: [0, 0], knee: 0, foot: -4, toes: 70 }, arm: { at: [-150, 14, 742], bend: [0, -1, -0.15], palm: MO_FLOOR_HAND } }] },
  "side-plank": { view: [-8, 10], poses: [{ ...MO_SIDE, hips: [6, 205, 92], roll: 62 }, MO_SIDE] },
  "dead-bug": { view: [-70, 14], poses: [{ ...MO_BACK, leg: { hip: [90], knee: 90, foot: 0 }, arm: { shoulder: [90, 0], elbow: 4, twist: 75 } },
    { ...MO_BACK, leg: { hip: [90], knee: 90, foot: 0 }, legL: { hip: [14], knee: 6, foot: 10 }, arm: { shoulder: [164, 0], elbow: 4, twist: 60 }, armL: { shoulder: [90, 0], elbow: 4, twist: 75 } }] },
  "bird-dog": { view: [-72, 8], poses: [MO_FOUR, { ...MO_FOUR, leg: { hip: [2], knee: 3, foot: 15 }, legL: { ...MO_FOUR.leg, loose: 55 }, armL: { at: null, shoulder: [172, 0], elbow: 3, twist: 60 } }].map((p, i) => (i ? { ...p, legL: MO_FOUR.leg } : p)) },
  "mcgill-curl-up": { view: [-70, 10], poses: [0, 1].map((up) => ({ ...MO_BACK, chest: up * 14, neck: 8 + up * 16, legL: { hip: [2], knee: 2, foot: 15 }, arm: { on: 0, at: [-95, 975, 0], bend: [-1, 0, 0.2], palm: [[1, 0, 0], [0, 0, -1]] } })) },
  pallof: { view: [-62, 14], poses: [250, 545].map((z) => ({ hips: [0, 770, 60], tilt: 6, leg: moFlat(130), arm: { on: 2, at: [-34, 1232, z], bend: [-1, -0.4, 0], twist: 70, fist: 60 } })),
    things: (b) => { const c = moMid(b, 8, [0, -60, 20]); return [moBand(c, [900, c[1], 60]), [thingRod([900, BODY_GROUND, 60], [900, 1420, 60], 22), "steel"]]; } },
  superman: { view: [-74, 8], poses: [{ ...MO_PRONE, tilt: 88, chest: -4, arm: { shoulder: [180, 0], elbow: 2, twist: 60 } }, { ...MO_PRONE, back: -6, chest: -12, neck: -10, leg: { hip: [-11, 3], knee: 3, foot: 60 }, arm: { shoulder: [176, 0], elbow: 4, twist: 60 } }] },
  "hanging-knee-raise": { view: [-60, 2], poses: [MO_HANG, { ...MO_HANG, hips: [0, 1002, 130], tilt: -16, back: 14, leg: { hip: [98], knee: 98, foot: 20 } }], things: () => moBar(2086, 112) },
  "standing-knee-drive": { side: "right", view: [-74, 4], pass: { hips: [0, 809, 92], legL: moFlat(60), leg: { hip: [20], knee: 105, foot: 10 }, arm: MO_ON_HIPS }, poses: [{ hips: [0, 806, 92], legL: moFlat(60), leg: { hip: [-14], knee: 22, foot: 20 } }, { hips: [0, 812, 92], legL: moFlat(60), leg: { hip: [92], knee: 88, foot: 0 } }].map((p) => ({ ...p, arm: MO_ON_HIPS })),
    things: (b) => [moBand(b.place(12, false, [0, -30, 40]), [-77, 40, -470])] },
  "push-up": { view: [-72, 9], poses: [{ hips: [0, 352, 0], tilt: 70 }, { hips: [0, 172, 34], tilt: 84.5 }].map((p) => ({ ...p, neck: -14, leg: { hip: [0, 0], knee: 0, foot: -4, toes: 66 }, arm: { at: [-262, 24, 592], bend: [-0.8, 0.5, -0.8], palm: MO_FLOOR_HAND } })) },
  "db-row": { side: "right", view: [-66, 10], poses: [[-195, 440, 470, 0], [-205, 690, 330, 1]].map(([x, y, z]) => ({ ...MO_ROW, arm: { at: [x, y, z], bend: [-0.1, 0.8, -1], palm: [[0, -1, 0.05], [1, 0, 0]], fist: 80 } })), things: (b) => [...moBench(95, 190, 250, 1100, 420), moDumbbell(b, false)] },
  "band-row": { view: [-68, 6], poses: [{ on: 2, at: [-110, 1240, 560], bend: [-0.4, -1, 0] }, { on: 2, at: [-196, 1150, 165], bend: [-0.15, -0.2, -1] }].map((a) => ({ hips: [0, 785, 80], leg: moFlat(95), arm: { ...a, twist: 40, fist: 80 } })),
    things: (b) => [false, true].map((s) => moBand(moPalm(b, s), [s ? 40 : -40, 1235, 1080])).concat([[thingRod([0, BODY_GROUND, 1090], [0, 1420, 1090], 22), "steel"]]) },
  "inverted-row": { view: [-68, 8], poses: [{ hips: [0, 200, 0], tilt: -80 }, { hips: [0, 389, 62], tilt: -65 }].map((p) => ({ ...p, neck: 8, leg: { hip: [0, 0], knee: 0, foot: 5 }, arm: { at: [-230, 742, -452], bend: [-0.8, -0.8, 0.3], palm: [[0, 1, -0.2], [0, 0, 1]], fist: 80 } })),
    things: () => [moBox([0, 822, -800], [1050, 34, 720]), ...[-1, 1].flatMap((x) => [-1130, -520].map((z) => [thingRod([x * 480, BODY_GROUND, z], [x * 480, 806, z], 24), "steel"]))] },
  "pull-up": { view: [-52, 2], poses: [MO_HANG, { ...MO_HANG, hips: [0, 1318, 50], tilt: 4, neck: -10, leg: { hip: [4], knee: 40, foot: 35 }, arm: { ...MO_HANG.arm, bend: [-0.8, -1, 0.1] } }], things: () => moBar(2086, 112) },
  "biceps-curl": { view: [-52, 3], poses: [8, 128].map((elbow) => ({ ...MO_STAND, arm: { shoulder: [4, 5], elbow, twist: 0, fist: 80 } })), things: moBothDumbbells },
  dips: { view: [-72, 8], poses: [[438, 0], [262, 0]].map(([y, z]) => ({ hips: [0, y, z], leg: { ...moHeel(505, 14), at: [-85, 62, 560] }, arm: { at: [-205, 446, -112], bend: [-0.15, 0.3, -1], palm: [[0, 0, 1], [0, -1, 0]] } })), things: () => moBench(0, -210, 900, 300, 420) },
  "overhead-press": { view: [-40, 3], poses: [{ on: 2, at: [-225, 1352, 196], bend: [-0.3, -1, 0] }, { on: 2, at: [-215, 1838, 92], bend: [-1, 0, 0.2] }].map((a) => ({ ...MO_STAND, arm: { ...a, palm: [[0, 1, 0], [0, 0, 1]], fist: 80 } })), things: moBothDumbbells },
  ytw: { view: [-90, 62], names: ["Y", "T", "W"], poses: [{ shoulder: [0, 138], elbow: 3, twist: -10 }, { shoulder: [0, 90], elbow: 3, twist: 0 }, { on: 2, at: [-395, 1470, 25], bend: [-0.6, -1, -0.2] }].map((arm) => ({ ...MO_PRONE, chest: -10, arm })) },
  "farmer-carry": { view: [-62, 4], names: ["Walk"], poses: [{ hips: [0, 788, 92], leg: moHeel(330, 14), legL: moTip(77, -160, 32), arm: { shoulder: [2, 5], elbow: 5, twist: 80, fist: 80 } }], things: moBothDumbbells },
  "suitcase-carry": { view: [-48, 4], names: ["Walk"], poses: [{ hips: [0, 788, 92], leg: moHeel(330, 14), legL: moTip(77, -160, 32), arm: { shoulder: [2, 5], elbow: 5, twist: 80, fist: 80 }, armL: { shoulder: [18, 14], elbow: 12, twist: 75, fist: 20 } }], things: (b) => [moDumbbell(b, false)] },
};

// Bodies and objects of an exercise: [{ name, body, things }]
function moExercise(id) {
  const e = MO_EXERCISES[id];
  return e.poses.map((spec, i) => {
    const body = poseBody(spec);
    return { name: (e.names || (e.poses.length > 1 ? ["Start", "End"] : [""]))[i], body, things: e.things ? e.things(body, i) : [] };
  });
}

// Limb of a posture, on one side: { at } or joints, as poseBody reads it
function moLimb(spec, name, left) {
  const limb = { ...spec[name], ...(left ? spec[`${name}L`] : null) };
  const joints = name === "leg" ? "hip" : "shoulder";
  if (left && spec[`${name}L`]?.[joints] && !spec[`${name}L`].at) delete limb.at;
  if (limb.at) delete limb[joints];
  else delete limb.at;
  return limb;
}

// Same limb given by the place of its end, whatever the way it was described: two postures can then be mixed without
// a foot leaving its support
function moPlaced(body, limb, name, left) {
  const side = (v) => (left ? [-v[0], v[1], v[2]] : v);
  if (name === "arm") {
    return { at: side(body.place(8, left)), bend: side(body.axis(5, left, [0, 0, -1])), fist: limb.fist || 0,
      palm: [side(poseUnit(body.axis(8, left, poseSub(BODY_JOINTS[9], BODY_JOINTS[8])))), side(body.axis(8, left, [0, 0, 1]))] };
  }
  const front = side(body.axis(12, left, [0, 0, 1]));
  const up = body.axis(12, left, [0, 1, 0])[1];
  const way = up < 0 ? -1 : 1;
  const deg = (y, x) => (Math.atan2(y, x) * 180) / Math.PI;
  return { at: side(body.place(12, left)), bend: side(body.axis(10, left, [0, 0, 1])), foot: deg(-front[1], up),
    out: Math.hypot(front[0], front[2]) > 0.3 ? deg(-way * front[0], way * front[2]) : 0, toes: limb.toes || 0 };
}

const moSameWay = (a, b) => Boolean(a.at) === Boolean(b.at) && a.on === b.on && Boolean(a.palm) === Boolean(b.palm) && (a.loose === undefined) === (b.loose === undefined);

// Mix of two descriptions; what one of them leaves out counts as 0 (bend: its usual side)
function moMix(a, b, k, usual = {}) {
  if (typeof (a ?? b) === "number") return poseMix(a ?? 0, b ?? 0, k);
  if (Array.isArray(a ?? b)) return Array.from({ length: Math.max(a?.length || 0, b?.length || 0) }, (_, i) => moMix(a?.[i] ?? (Array.isArray(b?.[i]) ? b[i] : 0), b?.[i] ?? (Array.isArray(a?.[i]) ? a[i] : 0), k));
  return Object.fromEntries([...new Set([...Object.keys(a), ...Object.keys(b)])].map((x) => [x, x === "on" ? a.on : moMix(a[x] ?? usual[x], b[x] ?? usual[x], k)]));
}

// Posture between two others
function moBetween(a, b, k) {
  const list = (v) => (Array.isArray(v) || v === undefined ? v : [v]); // a bend alone or with its turn and side
  const trunk = ({ leg, legL, arm, armL, ...rest }) => ({ ...rest, ...Object.fromEntries(["back", "chest", "neck"].filter((x) => x in rest).map((x) => [x, list(rest[x])])) });
  const out = moMix(trunk(a), trunk(b), k);
  const whole = [a, b].map((spec) => { let body; return () => (body ??= poseBody(spec)); });
  ["leg", "arm"].forEach((name) => [false, true].forEach((left) => {
    let ends = [a, b].map((spec) => moLimb(spec, name, left));
    if (!moSameWay(...ends)) ends = ends.map((limb, i) => moPlaced(whole[i](), limb, name, left));
    out[left ? `${name}L` : name] = moMix(...ends, k, { bend: name === "leg" ? [0, 0, 1] : [0, 0, -1] });
  }));
  if (out.legL.at === undefined) delete out.legL.at;
  return out;
}

// Wooden boxes of an exercise, as [low corner, high corner]
const moBoxes = (things) => things.filter(([mesh, tone]) => tone === "wood" && mesh.length === 216).map(([mesh]) => [Math.min, Math.max].map((end) => [0, 1, 2].map((c) => end(...mesh.filter((_, i) => i % 6 === c)))));

// Feet on what carries them: a foot between two postures is raised by what goes under the floor or under the top of a box
function moOnGround(spec, boxes) {
  const body = poseBody(spec);
  const under = (left) => Math.max(0, ...MO_SOLES.map(([j, v]) => {
    const [x, y, z] = body.place(j, left, v);
    const top = Math.max(BODY_GROUND, ...boxes.filter(([a, b]) => x > a[0] && x < b[0] && z > a[2] && z < b[2] && y > b[1] - MO_SINK).map(([, b]) => b[1]));
    return top - y;
  }));
  const [right, left] = [under(false), under(true)];
  if (right + left < 1) return body;
  const raised = (limb, by) => (limb.at ? { ...limb, at: [limb.at[0], limb.at[1] + by, limb.at[2]] } : limb);
  return poseBody({ ...spec, leg: raised(spec.leg, right), legL: raised(spec.legL, left) });
}

const MO_SINK = 60; // mm: a sole less deep than this in a box stands on it
const MO_REP = 3.4; // seconds for one repetition, there and back
// Repetition of an exercise: t from 0 to 1, through its postures and back. `pass`: posture that draws the way to its side (jump,
// circle around the knees); `lift`: height given to the right foot, then to the left one, when they step
function moRepetition(id, t) {
  const { poses, things, pass, lift } = MO_EXERCISES[id];
  if (poses.length === 1) { const body = poseBody(poses[0]); return { body, things: things ? things(body, 0) : [] }; }
  const way = (0.5 - 0.5 * Math.cos(2 * Math.PI * t)) * (poses.length - 1);
  const i = Math.min(poses.length - 2, Math.floor(way));
  const k = way - i;
  const [a, b] = [poses[i], poses[i + 1]];
  const spec = pass ? moBetween(moBetween(a, pass, k), moBetween(pass, b, k), k) : moBetween(a, b, k);
  if (lift) {
    ["leg", "legL"].forEach((x, side) => { spec[x] = { ...spec[x], at: spec[x].at.map((v, c) => v + (c === 1 ? lift[side] * Math.sin(Math.PI * k) : 0)) }; });
  }
  MO_EXERCISES[id].boxes ??= things ? moBoxes(things(poseBody(poses[0]), 0)) : [];
  const body = moOnGround(spec, MO_EXERCISES[id].boxes);
  return { body, things: things ? things(body, k < 0.5 ? i : i + 1) : [] };
}

// --- cycles: t from 0 to 1, the left side half a cycle later ---------------------------------------------------------

// Smooth periodic curve through [t, value] or [t, [x, y, z]]
function moCurve(keys, t) {
  const n = keys.length;
  const u = t - Math.floor(t);
  let i = n - 1;
  while (i > 0 && keys[i][0] > u) i--;
  if (keys[0][0] > u) i = n - 1;
  const key = (k) => { const turn = Math.floor(k / n); const [a, v] = keys[((k % n) + n) % n]; return [a + turn, v]; };
  const now = keys[i][0] > u ? u + 1 : u;
  const [p0, p1, p2, p3] = [key(i - 1), key(i), key(i + 1), key(i + 2)];
  const s = (now - p1[0]) / (p2[0] - p1[0]);
  const at = (f) => {
    const span = p2[0] - p1[0];
    const m1 = ((f(p2[1]) - f(p0[1])) / (p2[0] - p0[0])) * span;
    const m2 = ((f(p3[1]) - f(p1[1])) / (p3[0] - p1[0])) * span;
    return (2 * s ** 3 - 3 * s * s + 1) * f(p1[1]) + (s ** 3 - 2 * s * s + s) * m1 + (-2 * s ** 3 + 3 * s * s) * f(p2[1]) + (s ** 3 - s * s) * m2;
  };
  return Array.isArray(p1[1]) ? p1[1].map((_, k) => at((v) => v[k])) : at((v) => v);
}
const moSin = (t, shift = 0) => Math.sin(2 * Math.PI * (t - shift));

// Running: t = 0 at the landing of the right foot, on the ground until 0.35
const MO_STANCE = 0.35;
const MO_RUN = {
  hip: [[0, 34], [0.12, 24], [0.25, 4], [0.37, -14], [0.48, -4], [0.62, 32], [0.76, 54], [0.88, 48]],
  knee: [[0, 14], [0.12, 40], [0.24, 34], [0.35, 17], [0.48, 62], [0.6, 98], [0.72, 88], [0.86, 32], [0.95, 10]],
  foot: [[0, -4], [0.12, -20], [0.22, -20], [0.36, 24], [0.48, 14], [0.65, -2], [0.88, -6]],
};
function moRunSpec(t) {
  const leg = (u) => ({ hip: [moCurve(MO_RUN.hip, u), 1], knee: moCurve(MO_RUN.knee, u), foot: moCurve(MO_RUN.foot, u), toes: 40 * poseStep(0.2, 0.33, u) * (1 - poseStep(0.36, 0.44, u)) });
  const arm = (k) => ({ shoulder: [2 + 36 * k, 10, 0], elbow: 96 + 12 * k, twist: 60, fist: 60 });
  const swing = Math.cos(2 * Math.PI * t);
  return { tilt: 7, turn: 7 * swing, back: [1, -5 * swing], chest: [2, -9 * swing], neck: [-6, 7 * swing], leg: leg(t % 1), legL: leg((t + 0.5) % 1), arm: arm(-swing), armL: arm(swing) };
}
const MO_SOLES = [[12, [0, -69, -58]], [13, [0, -16, 0]], [13, [0, -14, 62]]];
function moRunHeight(t) { // height of the hips that puts the lower foot on the ground
  const body = poseBody(moRunSpec(t));
  return BODY_JOINTS[0][1] + BODY_GROUND - Math.min(...MO_SOLES.flatMap(([j, v]) => [body.place(j, false, v)[1], body.place(j, true, v)[1]]));
}
let moRunRoad = 0;
function moRun(t) {
  const step = (t * 2) % 1;
  const held = MO_STANCE * 2;
  let y;
  if (step <= held) y = moRunHeight(t);
  else {
    const u = (step - held) / (1 - held);
    y = poseMix(moRunHeight(MO_STANCE), moRunHeight(0.5), u) + 90 * u * (1 - u);
  }
  if (!moRunRoad) { // way of the foot under the body while it is on the ground: speed of the road
    const at = (u) => poseBody(moRunSpec(u)).place(13, false)[2];
    moRunRoad = (at(0.06) - at(0.32)) / 0.26;
  }
  const marks = Array.from({ length: 6 }, (_, i) => (((i / 6 - t + 1) % 1) - 0.5) * moRunRoad);
  return { body: poseBody({ ...moRunSpec(t), hips: [0, y, 92] }), things: [[thingBox([0, BODY_GROUND - 12, 92], [560, 20, moRunRoad]), "ground"], ...marks.map((z) => [thingBox([0, BODY_GROUND - 1, 92 + z], [560, 3, 26]), "mark"])] };
}

// --- gaits drawn from the feet: walking, uphill with poles, downhill. The ground goes by, the hips stay in place. ---
// Places along the slope, from the point of the ground under the hips: `way` in front, `up` above the ground
const MO_HIPS_Z = 92;
const moOnSlope = (slope, x, up, way) => poseAdd([x, BODY_GROUND, MO_HIPS_Z], poseApply(poseX(-slope), [0, up, way]));

// Ground that goes by: `length` in one cycle, marks at each sixth of it
function moRoad(t, length, slope) {
  const gap = length / 6;
  const n = Math.max(6, Math.ceil(1500 / gap));
  const turn = poseX(-slope);
  const slab = (up, way, size, tone) => [thingBox(moOnSlope(slope, 0, up, way), size, turn), tone];
  return [slab(-12, 0, [620, 20, n * gap], "ground"),
    ...Array.from({ length: n }, (_, i) => slab(-1, ((((i - t * 6) / n) % 1 + 1) % 1 - 0.5) * n * gap, [620, 3, 26], "mark"))];
}

// On the ground until `hold`, moving back with it from `front` to `back`; then forward, at the speed of the ground at both ends
function moGlide({ hold, front, back }, u) {
  const speed = (back - front) / hold;
  if (u <= hold) return front + speed * u;
  const k = (u - hold) / (1 - hold);
  const m = speed * (1 - hold);
  return (2 * k ** 3 - 3 * k * k + 1) * back + (k ** 3 - 2 * k * k + k) * m + (3 * k * k - 2 * k ** 3) * front + (k ** 3 - k * k) * m;
}
const moLift = (hold, u, height, early = 1) => (u <= hold ? 0 : height * Math.sin(Math.PI * ((u - hold) / (1 - hold)) ** early) ** 2);

// Right leg at u. pitch: angle of the foot from the ground, on the ball (heel up) or on the heel (toes up, negative)
function moGaitLeg(g, u) {
  u -= Math.floor(u);
  const [ball, up, a] = [moGlide(g, u), moLift(g.hold, u, g.lift, g.early), moCurve(g.pitch, u)];
  const [x, y, z] = (a >= 0 ? moTip(77, ball, a) : moHeel(ball - 150, -a)).at;
  return { at: moOnSlope(g.slope, x, y - BODY_GROUND + up, z), foot: a - g.slope, toes: Math.max(0, a) * (1 - poseStep(g.hold, g.hold + 0.1, u)) };
}

// hips: [mean height, half of the way up and down, time of the lowest place]
const moGaitHips = ({ hips: [y, half, low] }, t) => [0, y - half * Math.cos(4 * Math.PI * (t - low)), MO_HIPS_Z];

// Walking: t = 0 when the right heel lands
const MO_WALK = { slope: 0, hold: 0.62, front: 384, back: -330, lift: 58, early: 0.8, hips: [798, 14, 0.05],
  pitch: [[0, -20], [0.09, 0], [0.34, 0], [0.5, 22], [0.61, 50], [0.7, 48], [0.84, 6], [0.94, -18]] };
function moWalk(t) {
  const swing = Math.cos(2 * Math.PI * t); // 1: right leg in front, left arm in front
  const arm = (k) => ({ shoulder: [1 + 18 * k, 6, 0], elbow: 15 + 8 * k, twist: 70, fist: 30 });
  const body = poseBody({ hips: moGaitHips(MO_WALK, t), tilt: 3, turn: 5 * swing, back: [0, -4 * swing], chest: [0, -6 * swing], neck: [-3, 5 * swing],
    leg: moGaitLeg(MO_WALK, t), legL: moGaitLeg(MO_WALK, t + 0.5), arm: arm(-swing), armL: arm(swing) });
  return { body, things: moRoad(t, (MO_WALK.front - MO_WALK.back) / MO_WALK.hold, 0) };
}

// Uphill with poles, slope of 25 %: each pole is planted with the opposite foot and pushes until the hand passes the hip
const MO_CLIMB = { slope: 14, hold: 0.64, front: 395, back: -215, lift: 70, early: 0.8, hips: [752, 12, 0.08],
  pitch: [[0, -4], [0.08, 0], [0.4, 0], [0.54, 16], [0.63, 40], [0.72, 36], [0.86, 4], [0.95, -6]] };
const MO_POLE = { length: 900, hold: 0.6, front: 320, back: -252, lift: 80, lean: [[0, 7], [0.3, 13], [0.58, 25], [0.7, 28], [0.84, 19], [0.95, 9]] };
function moPole(u) { // right pole, planted at u = 0: its tip, and the hand on it
  u -= Math.floor(u);
  const tip = moOnSlope(MO_CLIMB.slope, -285, moLift(MO_POLE.hold, u, MO_POLE.lift), moGlide(MO_POLE, u));
  const lean = poseRad(moCurve(MO_POLE.lean, u));
  const along = poseUnit([0.06, Math.cos(lean), Math.sin(lean)]);
  return { tip, along, hand: poseAdd(tip, along.map((x) => x * MO_POLE.length)) };
}
function moClimb(t) {
  const swing = Math.cos(2 * Math.PI * t);
  const poles = [moPole(t + 0.5), moPole(t)];
  // the wrist is behind and above the middle of the fist, where the pole goes through
  const arm = ({ hand }) => ({ at: poseAdd(hand, [-26, 22, -64]), bend: [-0.45, -0.35, -1], palm: [[0.1, -0.25, 1], [1, 0, 0]], fist: 75 });
  const body = poseBody({ hips: moGaitHips(MO_CLIMB, t), tilt: 17, turn: 4 * swing, back: [2, -3 * swing], chest: [3, -5 * swing], neck: [-16, 4 * swing],
    leg: moGaitLeg(MO_CLIMB, t), legL: moGaitLeg(MO_CLIMB, t + 0.5), arm: arm(poles[0]), armL: arm(poles[1]) });
  const mirror = (v, left) => (left ? [-v[0], v[1], v[2]] : v);
  return { body, things: [...moRoad(t, (MO_CLIMB.front - MO_CLIMB.back) / MO_CLIMB.hold, MO_CLIMB.slope), ...poles.flatMap(({ tip, along, hand }, i) => {
    const at = (k) => mirror(poseAdd(hand, along.map((x) => x * k)), i === 1);
    return [[thingRod(mirror(tip, i === 1), at(-70), 7), "steel"], [thingRod(at(-70), at(75), 14), "band"]];
  })] };
}

// Running down a slope of 20 %: short contact, bent knee that brakes, arms out for the balance
const MO_DOWN = { slope: -11, hold: 0.34, front: 250, back: -350, lift: 330, early: 0.72, hips: [754, 26, 0.13],
  pitch: [[0, -6], [0.06, 0], [0.2, 0], [0.33, 38], [0.45, 78], [0.6, 92], [0.76, 46], [0.92, 0]] };
function moDown(t) {
  const swing = Math.cos(2 * Math.PI * (t - 0.02));
  const arm = (k) => ({ shoulder: [4 + 26 * k, 34, 0], elbow: 84 + 8 * k, twist: 60, fist: 50 });
  const body = poseBody({ hips: moGaitHips(MO_DOWN, t), tilt: 5, turn: 6 * swing, back: [2, -5 * swing], chest: [3, -8 * swing], neck: [2, 6 * swing],
    leg: moGaitLeg(MO_DOWN, t), legL: moGaitLeg(MO_DOWN, t + 0.5), arm: arm(-swing), armL: arm(swing) });
  return { body, things: moRoad(t, (MO_DOWN.front - MO_DOWN.back) / MO_DOWN.hold, MO_DOWN.slope) };
}

// Cycling: t = 0 with the right pedal at the top
const MO_BIKE = { axle: [0, 270, 150], crank: 172, hips: [0, 948, -62], bar: [-205, 1010, 640], back: -430, front: 690 };
function moBike(t) {
  const { axle, crank } = MO_BIKE;
  const pedal = (u) => [0, axle[1] + crank * Math.cos(2 * Math.PI * u), axle[2] + crank * Math.sin(2 * Math.PI * u)];
  const leg = (u) => {
    const [, y, z] = pedal(u);
    const slope = 16 + 9 * moSin(u, 0.42);
    return { ...moTip(88, z, slope, y + 22), toes: 0 };
  };
  const body = poseBody({ hips: MO_BIKE.hips, tilt: 34, back: 10, chest: 6, neck: -34, leg: leg(t), legL: leg(t + 0.5), arm: { at: MO_BIKE.bar, bend: [-0.5, -1, -0.2], palm: [[0.1, -0.45, 1], [1, 0, 0]], fist: 60 } });
  const wheel = 338;
  const hub = (z) => [0, BODY_GROUND + wheel, z];
  const saddle = [0, 866, -88];
  const head = [0, 850, 520];
  const [r, l] = [pedal(t), pedal(t + 0.5)];
  const spokes = (z) => Array.from({ length: 8 }, (_, i) => { const a = (i / 8) * 2 * Math.PI - t * 2 * Math.PI * 2.6; return thingRod(hub(z), [0, hub(z)[1] + (wheel - 14) * Math.cos(a), z - (wheel - 14) * Math.sin(-a)], 2.5, 4); }).flat();
  const frame = [[axle, saddle], [axle, [0, 800, 505]], [[0, 780, -55], head], [axle, hub(MO_BIKE.back)], [[0, 780, -55], hub(MO_BIKE.back)], [head, hub(MO_BIKE.front)]];
  return { body, things: [...frame.map(([a, b]) => [thingRod(a, b, 15), "band"]), [thingBox([0, 872, -100], [120, 24, 250]), "steel"],
    ...[MO_BIKE.back, MO_BIKE.front].flatMap((z) => [[thingWheel(hub(z), wheel, 12), "steel"], [spokes(z), "steel"]]),
    [thingRod(head, [0, 945, 545], 14), "steel"], [thingPath([[-190, 955, 660], [-185, 950, 550], [185, 950, 550], [190, 955, 660]], 14), "steel"],
    [thingRod([-46, axle[1], axle[2]], [-46, r[1], r[2]], 11), "steel"], [thingRod([46, axle[1], axle[2]], [46, l[1], l[2]], 11), "steel"], [thingRod([-46, axle[1], axle[2]], [46, axle[1], axle[2]], 14), "steel"],
    [thingWheel([-40, axle[1], axle[2]], 92, 7), "steel"], [thingBox([-92, r[1], r[2]], [92, 16, 70]), "steel"], [thingBox([92, l[1], l[2]], [92, 16, 70]), "steel"], [thingBox([0, BODY_GROUND - 12, 130], [560, 20, 1900]), "ground"]] };
}

// Front crawl: t = 0 at the entry of the right hand; places of the wrist on the standing body, carried by the chest
const MO_CRAWL = {
  hand: [[0, [-150, 1800, 150]], [0.12, [-165, 1838, 130]], [0.24, [-200, 1690, 330]], [0.36, [-175, 1400, 470]], [0.48, [-120, 1130, 380]], [0.6, [-205, 850, 110]], [0.7, [-320, 1020, -50]], [0.8, [-370, 1340, -70]], [0.9, [-265, 1660, 10]]],
  bend: [[0, [-1, 0, -0.5]], [0.24, [-1, 0.5, -0.5]], [0.4, [-1, 0.2, -0.4]], [0.6, [-0.7, 0, -1]], [0.75, [-0.3, 0.1, -1]], [0.9, [-0.5, 0, -1]]],
};
function moCrawl(t) {
  const roll = 34 * moSin(t, -0.06); // right shoulder down while the right hand reaches and pulls
  const kick = (u) => ({ hip: [4 + 13 * moSin(3 * u), 1], knee: 14 - 13 * moSin(3 * u, 0.2), foot: 52 });
  const arm = (u) => ({ on: 2, at: moCurve(MO_CRAWL.hand, u), bend: moCurve(MO_CRAWL.bend, u), twist: 70, fist: 6 });
  const breathe = poseStep(0.55, 0.68, t % 1) * (1 - poseStep(0.84, 0.95, t % 1));
  const long = poseMul(poseX(90), poseY(-roll)); // turned around the length of the body, face down
  const body = poseBody({ hips: [0, 700, 0], long, back: [2, roll * 0.25], chest: [-2, roll * 0.25], neck: [-14, -roll * 1.2 - 34 * breathe], leg: kick(t), legL: kick(t + 0.5), arm: arm(t % 1), armL: arm((t + 0.5) % 1) });
  return { body, things: [[thingBox([0, 762, 60], [1300, 3, 2500]), "water"]] };
}

// speed: seconds of a real cycle; phases: [name, from, to] of the right side
const MO_SPORTS = {
  run: { label: "Running", seconds: 0.7, view: [-68, 4], frame: moRun, phases: [["Landing", 0, 0.16], ["Push", 0.16, 0.36], ["Early swing", 0.36, 0.68], ["Late swing", 0.68, 1]] },
  walk: { label: "Walking", seconds: 1.05, view: [-70, 4], frame: moWalk, phases: [["Landing", 0, 0.12], ["Support", 0.12, 0.4], ["Push", 0.4, 0.62], ["Swing", 0.62, 1]] },
  climb: { label: "Uphill with poles", seconds: 1.25, view: [-62, 6], frame: moClimb, phases: [["Landing", 0, 0.12], ["Step up", 0.12, 0.4], ["Leg push", 0.4, 0.64], ["Pole push", 0.64, 1]] },
  down: { label: "Trail downhill", seconds: 0.68, view: [-66, 4], frame: moDown, phases: [["Landing", 0, 0.1], ["Braking", 0.1, 0.22], ["Push", 0.22, 0.34], ["Swing", 0.34, 1]] },
  ride: { label: "Cycling", seconds: 0.67, view: [-72, 6], frame: moBike, phases: [["Top", 0.92, 1.08], ["Downstroke", 0.08, 0.42], ["Bottom", 0.42, 0.58], ["Upstroke", 0.58, 0.92]] },
  swim: { label: "Swimming", seconds: 1.6, view: [-34, -16], frame: moCrawl, phases: [["Reach", 0, 0.2], ["Pull", 0.2, 0.45], ["Push", 0.45, 0.62], ["Recovery", 0.62, 1]] },
};
// Part of the cycle where each muscle works most: [from, to], simplified. Running: phases of the cards (catalogue).
// Cycling: vasti and hamstrings after da Silva 2016, tibialis after Hug 2013. Front crawl: shoulder after Pink 1991.
// Uphill: extensors of the hip, the knee and the ankle work longer than on the flat, downhill those of the knee (Franz 2012, walking);
// poles add the arms and the back, the legs work as much (Pellegrini 2015). The rest: usual descriptions of the movement, not
// measured here. Arm on the poles: the right one pushes with the left foot
const MO_WORK = {
  walk: {
    gluteus_maximus: [[-0.06, 0.15]], gluteus_medius: [[-0.04, 0.38]], gluteus_minimus: [[0, 0.42]], vastus_lateralis: [[-0.07, 0.17]], vastus_medialis: [[-0.07, 0.17]], vastus_intermedius: [[-0.07, 0.17]],
    rectus_femoris: [[-0.04, 0.12], [0.55, 0.68]], biceps_femoris: [[0.82, 1.08]], semitendinosus: [[0.82, 1.08]], semimembranosus: [[0.82, 1.08]], gastrocnemius: [[0.15, 0.52]], soleus: [[0.1, 0.55]],
    tibialis_posterior: [[0.06, 0.5]], fibularis_longus: [[0.15, 0.52]], tibialis_anterior: [[0.6, 1.1]], psoas_major: [[0.5, 0.75]], iliacus: [[0.5, 0.75]], adductor_longus: [[0.54, 0.7]],
  },
  climb: {
    gluteus_maximus: [[-0.05, 0.34]], gluteus_medius: [[-0.03, 0.42]], vastus_lateralis: [[-0.06, 0.32]], vastus_medialis: [[-0.06, 0.32]], vastus_intermedius: [[-0.06, 0.32]], rectus_femoris: [[0, 0.24], [0.6, 0.76]],
    biceps_femoris: [[-0.1, 0.32]], semitendinosus: [[-0.1, 0.32]], semimembranosus: [[-0.1, 0.32]], gastrocnemius: [[0.2, 0.62]], soleus: [[0.1, 0.62]], tibialis_anterior: [[0.64, 1.04]], psoas_major: [[0.6, 0.9]], iliacus: [[0.6, 0.9]],
    triceps_brachii: [[0.58, 0.5 + MO_POLE.hold]], latissimus_dorsi: [[0.5, 0.88]], teres_major: [[0.5, 0.88]], deltoid: [[0.04, 0.46]], flexor_digitorum_superficialis: [[0.46, 1.02]], rectus_abdominis: [[-0.04, 0.2], [0.46, 0.7]],
  },
  down: {
    vastus_lateralis: [[-0.06, 0.28]], vastus_medialis: [[-0.06, 0.28]], vastus_intermedius: [[-0.06, 0.28]], rectus_femoris: [[-0.04, 0.26], [0.4, 0.6]], gluteus_maximus: [[-0.1, 0.18]], gluteus_medius: [[-0.06, 0.24]],
    biceps_femoris: [[-0.16, 0.1]], semitendinosus: [[-0.16, 0.1]], semimembranosus: [[-0.16, 0.1]], gastrocnemius: [[-0.05, 0.3]], soleus: [[0, 0.32]], tibialis_posterior: [[0, 0.28]], fibularis_longus: [[-0.05, 0.28]],
    tibialis_anterior: [[0.56, 1.06]], psoas_major: [[0.36, 0.62]], iliacus: [[0.36, 0.62]],
  },
  ride: {
    gluteus_maximus: [[0, 0.36]], vastus_lateralis: [[-0.08, 0.28]], vastus_medialis: [[-0.08, 0.28]], vastus_intermedius: [[-0.08, 0.28]], rectus_femoris: [[-0.22, 0.2]],
    biceps_femoris: [[0.14, 0.56]], semitendinosus: [[0.14, 0.56]], semimembranosus: [[0.14, 0.56]], gastrocnemius: [[0.12, 0.62]], soleus: [[0.02, 0.45]],
    tibialis_anterior: [[0.72, 1.1]], psoas_major: [[0.56, 0.94]], iliacus: [[0.56, 0.94]],
  },
  swim: {
    latissimus_dorsi: [[0.17, 0.6]], teres_major: [[0.2, 0.6]], pectoralis_major: [[0.16, 0.48]], subscapularis: [[0, 1]], serratus_anterior: [[0, 1]], biceps_brachii: [[0.2, 0.44]], brachialis: [[0.2, 0.44]],
    triceps_brachii: [[0.42, 0.66]], flexor_carpi_radialis: [[0.16, 0.6]], flexor_carpi_ulnaris: [[0.16, 0.6]], deltoid: [[0.6, 1.04]], supraspinatus: [[0.62, 1.02]], trapezius: [[0.6, 1.06]], rhomboids: [[0.6, 0.92]],
    external_oblique: [[0.12, 0.6]], rectus_abdominis: [[0, 1]], rectus_femoris: [[0.92, 1.1], [0.25, 0.43], [0.59, 0.77]], gluteus_maximus: [[0.09, 0.26], [0.42, 0.59], [0.76, 0.93]],
  },
};
function moWork(sport, muscles) {
  if (sport !== "run") return MO_WORK[sport];
  const keys = ["landing", "push", "early_swing", "late_swing"];
  const joined = (stride) => stride.map((k) => keys.indexOf(k)).sort().reduce((parts, i) => { // phases that follow each other
    const [, a, b] = MO_SPORTS.run.phases[i];
    const last = parts[parts.length - 1];
    if (last && last[1] === a) last[1] = b; else parts.push([a, b]);
    return parts;
  }, []);
  return Object.fromEntries(muscles.filter((m) => m.stride.length).map((m) => [m.key, joined(m.stride)]));
}
// Share of its work a muscle does at t: 1 in its part of the cycle, 0 outside, short slopes
function moLevel(windows, t) {
  const edge = 0.035;
  return Math.max(0, ...windows.flatMap(([a, b]) => (b - a >= 1 ? [0.7] : [-1, 0, 1].map((k) => { const u = (t % 1) + k; return poseStep(a - edge, a + edge, u) * (1 - poseStep(b - edge, b + edge, u)); }))));
}
