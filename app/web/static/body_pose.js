// Body of the 3D anatomy put in a posture (anatomy_gl.js): joints, share of each joint in each point, and solver.
// Millimetres; x: left of the body, y: up, z: front. Angles in degrees. The right side is described, the left is its mirror.

// Centres of the joints of the standing body, right side, measured on its bones. Limb joints: right 4 to 13, left 14 to 23
const BODY_JOINTS = [
  [0, 818, 92], [0, 985, 45], [0, 1180, 38], [0, 1405, 62], // hips (root), lumbar, chest, neck
  [-24, 1335, 118], [-165, 1325, 75], [-211, 1054, 62], [-232, 935, 86], [-252, 818, 116], [-263, 752, 138], // shoulder blade, shoulder, elbow, forearm twist, wrist, fingers
  [-80, 818, 92], [-75, 423, 64], [-77, 55, 68], [-90, 2, 160], // hip, knee, ankle, toes
];
const BODY_GROUND = -14;

// --- rotations: matrices of 9, rows ---
const poseRad = (d) => (d * Math.PI) / 180;
const poseMul = (a, b) => [0, 1, 2].flatMap((r) => [0, 1, 2].map((c) => a[r * 3] * b[c] + a[r * 3 + 1] * b[c + 3] + a[r * 3 + 2] * b[c + 6]));
const poseFlip = (m) => [m[0], m[3], m[6], m[1], m[4], m[7], m[2], m[5], m[8]];
const poseApply = (m, v) => [0, 1, 2].map((r) => m[r * 3] * v[0] + m[r * 3 + 1] * v[1] + m[r * 3 + 2] * v[2]);
const poseAdd = (a, b) => a.map((x, i) => x + b[i]);
const poseSub = (a, b) => a.map((x, i) => x - b[i]);
const poseDot = (a, b) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
const poseCross = (a, b) => [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]];
const poseUnit = (a) => { const l = Math.hypot(...a) || 1; return a.map((x) => x / l); };
const poseMix = (a, b, k) => a + (b - a) * k;
const poseStep = (from, to, x) => { const t = Math.min(1, Math.max(0, (x - from) / (to - from))); return t * t * (3 - 2 * t); };

// Rotation vector (axis x angle, rad) -> matrix, and back
function poseTurn(v) {
  const a = Math.hypot(...v);
  if (a < 1e-9) return [1, 0, 0, 0, 1, 0, 0, 0, 1];
  const [x, y, z] = v.map((c) => c / a);
  const c = Math.cos(a);
  const s = Math.sin(a);
  const t = 1 - c;
  return [t * x * x + c, t * x * y - s * z, t * x * z + s * y, t * x * y + s * z, t * y * y + c, t * y * z - s * x,
    t * x * z - s * y, t * y * z + s * x, t * z * z + c];
}

function poseQuat(m) { // w, x, y, z
  const t = m[0] + m[4] + m[8];
  let q;
  if (t > 0) q = [t + 1, m[7] - m[5], m[2] - m[6], m[3] - m[1]];
  else if (m[0] > m[4] && m[0] > m[8]) q = [m[7] - m[5], 1 + m[0] - m[4] - m[8], m[1] + m[3], m[2] + m[6]];
  else if (m[4] > m[8]) q = [m[2] - m[6], m[1] + m[3], 1 + m[4] - m[0] - m[8], m[5] + m[7]];
  else q = [m[3] - m[1], m[2] + m[6], m[5] + m[7], 1 + m[8] - m[0] - m[4]];
  const l = Math.hypot(...q) * (q[0] < 0 ? -1 : 1);
  return q.map((x) => x / l);
}

function poseVector(m) {
  const [w, ...v] = poseQuat(m);
  const s = Math.hypot(...v);
  return s < 1e-9 ? [0, 0, 0] : v.map((x) => (x / s) * 2 * Math.atan2(s, w));
}

const poseX = (d) => poseTurn([poseRad(d), 0, 0]);
const poseY = (d) => poseTurn([0, poseRad(d), 0]);
const poseZ = (d) => poseTurn([0, 0, poseRad(d)]);

// Rotation that takes the frame (a, b) to the frame (c, d): a on c, b as close to d as it can be
function poseFrame(a, b, c, d) {
  const frame = (p, q) => {
    const e1 = poseUnit(p);
    const k = poseDot(q, e1);
    const e2 = poseUnit(q.map((x, i) => x - k * e1[i]));
    const e3 = poseCross(e1, e2);
    return [e1[0], e2[0], e3[0], e1[1], e2[1], e3[1], e1[2], e2[2], e3[2]];
  };
  return poseMul(frame(c, d), poseFlip(frame(a, b)));
}

// --- posture ---------------------------------------------------------------------------------------------------------

// Bend of the middle joint (knee, elbow) that puts the end of the limb at a distance from its root
function poseBend(root, middle, end, sign, distance) {
  const lower = poseSub(end, middle);
  const reach = (deg) => Math.hypot(...poseSub(poseAdd(middle, poseApply(poseX(sign * deg), lower)), root));
  let low = sign > 0 ? 5 : -12; // straight limb
  let high = 158;
  if (distance >= reach(low)) return low;
  for (let i = 0; i < 26; i++) {
    const half = (low + high) / 2;
    if (reach(half) > distance) low = half; else high = half;
  }
  return low;
}

// Puts a joint after another one. body.links: joint -> { m: rotation of what follows it, c: its place, rest: its place
// on the standing body }; body.turns: rotation of each joint
function poseLink(body, from, joint, matrix, centre = BODY_JOINTS[joint]) {
  const parent = body.links[from];
  const c = poseAdd(parent.c, poseApply(parent.m, poseSub(centre, parent.rest)));
  body.links[joint] = { m: poseMul(parent.m, matrix), c, rest: centre };
  body.turns[joint] = poseVector(matrix);
}

// One side of the body: the right one is described, the left is its mirror
function poseSide(body, left) {
  const side = left ? 10 : 0;
  const mirror = (v) => (left ? [-v[0], v[1], v[2]] : v);
  const mirrorTurn = (m) => { const v = poseVector(m); return left ? poseTurn([v[0], -v[1], -v[2]]) : m; };
  const rest = (j) => mirror(BODY_JOINTS[j]);
  const put = (from, joint, matrix) => poseLink(body, from, joint + side, matrix, rest(joint));
  return { links: body.links, left, side, mirror, mirrorTurn, rest, put };
}

// Settings of a limb on a side: the left one may differ, and leave the place given for the right one
function poseLimb(limb, other, left, angles) {
  const own = { ...limb, ...(left ? other : {}) };
  if (left && other && !other.at && other[angles]) delete own.at;
  return own;
}

// Place given on the standing body, carried by one of its joints (0 hips, 2 chest)
function poseHeld(links, limb, place) {
  return limb.on === undefined ? place : poseAdd(links[limb.on].c, poseApply(links[limb.on].m, poseSub(place, links[limb.on].rest)));
}

// Two segments towards a place: rotations of the first and the middle joint
function poseReach(s, parent, first, sign, limb, pole) {
  const base = s.links[parent];
  const origin = poseAdd(base.c, poseApply(base.m, poseSub(s.rest(first), base.rest)));
  const target = poseHeld(s.links, limb, s.mirror(limb.at));
  const wanted = poseApply(poseFlip(base.m), poseSub(target, origin));
  const [a, b, c] = [s.rest(first), s.rest(first + 1), s.rest(first + (first === 5 ? 3 : 2))];
  const angle = poseBend(a, b, c, sign, Math.hypot(...wanted));
  const end = poseSub(poseAdd(b, poseApply(poseX(sign * angle), poseSub(c, b))), a);
  const pull = s.mirror(limb.bend || pole);
  const facing = poseApply(poseFlip(base.m), limb.on === undefined ? pull : poseApply(s.links[limb.on].m, pull));
  return [poseFrame(end, [0, 0, sign], wanted, facing), poseX(sign * angle)];
}

// Rotation of a hip or a shoulder given by its angles: forward, outward, around the limb
function poseFree(s, angles) {
  const [flex, out, spin] = [0, 1, 2].map((i) => angles?.[i] || 0);
  return s.mirrorTurn(poseMul(poseMul(poseX(-flex), poseZ(-out)), poseY(-spin)));
}

function poseLeg(s, leg) {
  const [upper, lower] = leg.at ? poseReach(s, 0, 10, 1, leg, [0, 0, 1]) : [poseFree(s, leg.hip), poseX(leg.knee || 0)];
  s.put(0, 10, upper);
  s.put(10 + s.side, 11, lower);
  const flat = leg.at && leg.loose === undefined; // sole turned as asked on the ground, whatever the leg does
  s.put(11 + s.side, 12, flat
    ? poseMul(poseFlip(s.links[11 + s.side].m), poseMul(s.mirrorTurn(poseY(-(leg.out || 0))), poseX(leg.foot || 0)))
    : poseX(leg.loose ?? leg.foot ?? 0));
  s.put(12 + s.side, 13, poseX(-(leg.toes || 0)));
}

// The shoulder blade follows the arm above 50 degrees
function poseBlade(s, arm) {
  let rise;
  if (arm.at) {
    const chest = s.links[2];
    const shoulder = poseAdd(chest.c, poseApply(chest.m, poseSub(s.rest(5), chest.rest)));
    const to = poseUnit(poseApply(poseFlip(chest.m), poseSub(poseHeld(s.links, arm, s.mirror(arm.at)), shoulder)));
    rise = (Math.acos(Math.max(-1, Math.min(1, -to[1]))) * 180) / Math.PI;
  } else rise = Math.max(...(arm.shoulder || [0, 0]).slice(0, 2).map(Math.abs));
  return [0, 0, Math.max(0, rise - 50) * 0.24];
}

// Rotations of the forearm around itself and of the wrist
function poseHand(s, arm) {
  const along = poseUnit(poseSub(s.rest(8), s.rest(6)));
  if (!arm.palm) {
    return [poseTurn(along.map((x) => x * poseRad(-(arm.twist || 0)) * (s.left ? -1 : 1))), poseX(-(arm.wrist || 0))];
  }
  // hand turned as asked: the twist goes in the forearm, the rest in the wrist
  const wanted = poseFrame(poseSub(s.rest(9), s.rest(8)), [0, 0, 1], s.mirror(arm.palm[0]), s.mirror(arm.palm[1]));
  const local = poseMul(poseFlip(s.links[6 + s.side].m), wanted);
  const [w, ...v] = poseQuat(local);
  const k = poseDot(v, along);
  const twist = poseTurn(along.map((x) => x * 2 * Math.atan2(k, w)));
  return [twist, poseMul(poseFlip(twist), local)];
}

function poseArm(s, arm) {
  const blade = arm.blade || poseBlade(s, arm);
  s.put(2, 4, s.mirrorTurn(poseMul(poseMul(poseY(blade[1]), poseZ(-blade[2])), poseX(-blade[0]))));
  const [upper, lower] = arm.at ? poseReach(s, 4 + s.side, 5, -1, arm, [0, 0, -1]) : [poseFree(s, arm.shoulder), poseX(-(arm.elbow || 0))];
  s.put(4 + s.side, 5, upper);
  s.put(5 + s.side, 6, lower);
  const [twist, wrist] = poseHand(s, arm);
  s.put(6 + s.side, 7, twist);
  s.put(7 + s.side, 8, wrist);
  s.put(8 + s.side, 9, poseX(-(arm.fist || 0)));
}

// Posture of the body. spec: hips [x, y, z] of the middle of the hips; tilt (forward), turn, roll, or long (matrix); back, chest, neck
// (forward bend, or [forward, turn, side]); leg, arm, and legL, armL when the left side differs. A limb is given by its
// joints (leg: hip [flexion, abduction, rotation], knee, foot; arm: shoulder, elbow) or by the place of its end
// (at [x, y, z] of the ankle or the wrist, bend: direction of the knee or the elbow; on: joint that carries the place).
// foot: slope of the foot from the floor, toes down (at) or from the leg (joints, or loose); toes: bent up; palm: [direction of the fingers, direction of the palm]; twist, wrist,
// fist: angles. Left limbs are given as on the right, x included.
// -> { turns: 24 rotation vectors, shift, place(joint, left) }
function poseBody(spec) {
  const hips = spec.hips || BODY_JOINTS[0];
  const root = spec.long || poseMul(poseMul(poseY(spec.turn || 0), poseZ(spec.roll || 0)), poseX(spec.tilt || 0));
  const turns = Array.from({ length: 24 }, () => [0, 0, 0]);
  turns[0] = poseVector(root);
  const links = [{ m: root, c: hips, rest: BODY_JOINTS[0] }];
  const body = { turns, links };
  const bend = (v) => { const [f = 0, t = 0, s = 0] = Array.isArray(v) ? v : [v]; return poseMul(poseMul(poseY(t), poseZ(s)), poseX(f)); };
  poseLink(body, 0, 1, bend(spec.back));
  poseLink(body, 1, 2, bend(spec.chest));
  poseLink(body, 2, 3, bend(spec.neck));
  [false, true].forEach((left) => {
    const side = poseSide(body, left);
    poseLeg(side, poseLimb(spec.leg, spec.legL, left, "hip"));
    poseArm(side, poseLimb(spec.arm, spec.armL, left, "shoulder"));
  });

  const linkOf = (joint, left) => links[joint + (left && joint >= 4 ? 10 : 0)];
  const at = (joint, left, offset = [0, 0, 0]) => {
    const l = linkOf(joint, left);
    return poseAdd(l.c, poseApply(l.m, left ? [-offset[0], offset[1], offset[2]] : offset));
  };
  return { turns, shift: poseSub(hips, BODY_JOINTS[0]), place: at, axis: (joint, left, v) => poseApply(linkOf(joint, left).m, left ? [-v[0], v[1], v[2]] : v) };
}

// Ends of the body used to frame it and to keep it on the floor: [joint, place from the joint]
const BODY_ENDS = [[3, [0, 235, 30]], [3, [0, 120, 130]], [12, [0, -69, -58]], [13, [0, -14, 70]], [9, [0, -86, 30]], [11, [0, 0, 50]], [6, [0, 0, -30]], [10, [-90, 0, 0]], [2, [0, 100, 160]], [2, [0, 100, -85]], [0, [0, 0, -130]]];
const poseEnds = (body) => BODY_ENDS.flatMap(([j, v]) => (j < 4 ? [body.place(j, false, v)] : [body.place(j, false, v), body.place(j, true, v)]));

// --- share of the joints in each point -------------------------------------------------------------------------------

// Muscles fixed to the pelvis at one end: the hip moves them along their fibres, not from the height of the point
const BODY_FROM_PELVIS = new Set(["biceps_femoris", "semitendinosus", "semimembranosus", "adductor_longus", "adductor_brevis", "adductor_magnus", "gracilis", "pectineus",
  "rectus_femoris", "sartorius", "tensor_fasciae_latae", "gluteus_maximus", "gluteus_medius", "gluteus_minimus"]);
const BODY_TRUNK_ONLY = new Set(["rectus_abdominis", "external_oblique", "internal_oblique", "transversus_abdominis", "pyramidalis", "pelvic_floor", "quadratus_lumborum",
  "iliocostalis", "longissimus", "spinalis", "semispinalis", "multifidus", "rotatores", "diaphragm", "external_intercostals", "internal_intercostals", "serratus_posterior",
  "transversus_thoracis", "levatores_costarum", "serratus_anterior", "inguinal_ligament", "linea_alba", "ribs", "sternum", "spine", "sacrum", "hip"]);
// Bones move with one joint: number of joints of their limb above them
const BODY_RIGID = { clavicle: ["arm", 1], scapula: ["arm", 1], humerus: ["arm", 2], ulna: ["arm", 3], femur: ["leg", 1], tibia: ["leg", 2], fibula: ["leg", 2], talus: ["leg", 3],
  calcaneus: ["leg", 3], navicular: ["leg", 3], cuboid: ["leg", 3], cuneiforms: ["leg", 3], metatarsals: ["leg", 3], toes: ["leg", 4] };

// Gap between the arm and the trunk or the thigh, at each height (mm from the middle)
function bodyArmEdge(y) {
  const table = [[1240, 152], [1000, 161], [900, 181], [850, 189], [770, 197], [600, 200]];
  if (y >= table[0][0]) return table[0][1];
  for (let i = 1; i < table.length; i++) {
    if (y >= table[i][0]) return poseMix(table[i][1], table[i - 1][1], (y - table[i][0]) / (table[i - 1][0] - table[i][0]));
  }
  return 200;
}

const bodyThumb = (far, y) => (far > 313 && y > 700) || (far > 304 && y > 728); // lower: the tip of the index finger, as far out

// How the points of a part follow the joints
function bodyPart(p) {
  return {
    key: p.key, skin: p.kind === "skin",
    rigid: BODY_RIGID[p.key],
    hand: p.key === "hand",
    fixed: BODY_TRUNK_ONLY.has(p.key),
    pelvic: BODY_FROM_PELVIS.has(p.key),
    buttock: p.key.startsWith("glut") || p.key.startsWith("tensor"),
    head: ["skull", "mandible", "hyoid"].includes(p.key),
    arm: p.kind !== "skin" && p.centre[1] > 660 && Math.abs(p.centre[0]) > 168,
  };
}

// Shares of the joints of the arm in a point, written in w; returns [moved by the arm, share of the arm]
function bodyArmShares(w, part, far, y) {
  const edge = bodyArmEdge(y);
  const upper = y > 1235 ? (part.skin ? poseStep(140, 192, far) : poseStep(112, 186, far)) : poseStep(edge - 7, edge + 7, far);
  let arm = part.arm && y < 1235 ? 1 : part.skin || y > 1180 ? upper : 0;
  if (y < 1100 && !part.arm && !part.skin) arm = 0;
  const blade = Math.max(arm, poseStep(25, 110, far) * poseStep(1170, 1290, y) * (1 - 0.6 * poseStep(1370, 1430, y)));
  if (blade <= 0.004) return [false, arm];
  w[0] = blade;
  w[1] = arm;
  if (arm > 0.5) {
    w[2] = poseStep(1092, 1018, y);
    w[3] = Math.min(1, Math.max(0, (1035 - y) / 200));
    w[4] = poseStep(838, 798, y);
    w[5] = poseStep(764, 690, y) * (bodyThumb(far, y) ? 0.35 : 1); // the thumb closes less
  }
  return [true, arm];
}

// Shares of the joints of the leg; t: place along the muscle, from its origin to its insertion
function bodyLegShares(w, part, far, y, z, t) {
  let hip = poseStep(-60, 48, 818 - y + 0.5 * (far - 80));
  if (!part.pelvic) hip *= y > 740 ? poseStep(0, 32, far) : 1;
  else if (y < 700) hip = 1;
  else hip = part.buttock ? poseStep(0.15, 0.85, t) : Math.min(hip, poseStep(0.02, 0.3, t));
  w[0] = hip;
  w[1] = poseStep(470, 378, y);
  w[2] = poseStep(92, 34, y);
  w[3] = y < 70 ? poseStep(146, 176, z) : 0;
}

// Hand and radius: they turn with the forearm
function bodyHandShares(w, part, far, y) {
  w[0] = w[1] = w[2] = 1;
  w[3] = part.hand ? 1 : Math.min(1, Math.max(0, (1035 - y) / 200));
  w[4] = part.hand ? 1 : 0;
  w[5] = part.hand ? poseStep(762, 690, y) * (bodyThumb(far, y) ? 0.35 : 1) : 0;
}

// [shares of the 6 joints of the limb, limb (0 none, 1 arm, 2 leg), share of the arm] of a point
function bodyLimbShares(part, far, y, z, t) {
  const w = [0, 0, 0, 0, 0, 0];
  let limb = 0;
  let arm = 0;
  if (part.rigid) {
    limb = part.rigid[0] === "arm" ? 1 : 2;
    for (let j = 0; j < part.rigid[1]; j++) w[j] = 1;
  } else if (!part.fixed && !part.head) {
    let moved;
    [moved, arm] = bodyArmShares(w, part, far, y);
    if (moved) limb = 1;
    else if (y < 900) {
      limb = 2;
      bodyLegShares(w, part, far, y, z, t);
    }
  }
  if (part.hand || part.key === "radius") {
    limb = arm = 1;
    bodyHandShares(w, part, far, y);
  }
  if (part.key === "patella") { limb = 2; w[0] = 1; w[1] = 0.5; }
  if (part.rigid && limb === 1) arm = 1;
  return [w, limb, arm];
}

// 12 bytes per point: limb joints 1 to 4; wrist, fingers, lumbar, chest; neck, limb (1 arm, 2 leg), left side, 0
function bodyShares(header, place, surface) {
  const out = new Uint8Array(header.vertices * 12);
  const { low, size } = header;
  header.parts.forEach((p) => {
    const part = bodyPart(p);
    for (let i = p.v[0]; i < p.v[0] + p.v[1]; i++) {
      const [x, y, z] = [0, 1, 2].map((k) => place[i * 4 + k] / 65535 * size + low[k]);
      const far = Math.abs(x);
      const [w, limb, arm] = bodyLimbShares(part, far, y, z, surface[i * 8 + 6] / 255);
      const trunk = limb === 2 && (part.rigid || y < 760) ? [0, 0] : [Math.max(arm, poseStep(905, 1070, y)), Math.max(arm, poseStep(1085, 1285, y))];
      const neck = part.head ? 1 : poseStep(1365, 1470, y) * (1 - poseStep(60, 115, far));
      out.set([...w, ...trunk, neck].map((v) => Math.round(v * 255)), i * 12);
      out[i * 12 + 9] = limb;
      out[i * 12 + 10] = !p.mirror && x > 0 ? 1 : 0;
    }
  });
  return out;
}
