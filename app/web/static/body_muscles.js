// Relative muscle lengths while the 3D body moves (anatomy_motion.js). Sport activity windows are separate.
// Path of a muscle: its origin, held by the bone it starts from, five places of its belly, its insertion on the other bone.
// Every point turns with the joints as the drawn body does (bodyShares, body_pose.js). A length on screen, not a force.

const MUSCLE_PLACES = 5; // places of the belly
const MUSCLE_STEPS = 32; // moments measured in a movement

// header, data: body read by AnatomyView (anatomy_gl.js); cards: muscles of the catalogue -> Map(part -> points of its path)
function musclePaths(header, data, shares, cards) {
  const bones = new Map();
  header.parts.forEach((p) => { if (p.kind === "bone") bones.set(p.key, [...(bones.get(p.key) || []), p]); });
  const place = (i) => [0, 1, 2].map((c) => (data.place[i * 4 + c] / 65535) * header.size + header.low[c]);
  const share = (i) => Array.from(shares.subarray(i * 12, i * 12 + 9), (v) => v / 255);
  const held = (point, keys) => { // nearest point of the bones of the card: the tendon goes straight to it
    const k = header.size / 65535;
    const [x, y, z] = point.map((v, c) => (v - header.low[c]) / k);
    let [best, near] = [-1, Infinity];
    keys.flatMap((key) => bones.get(key) || []).forEach((p) => {
      for (let i = p.v[0]; i < p.v[0] + p.v[1]; i++) {
        const d = (data.place[i * 4] - x) ** 2 + (data.place[i * 4 + 1] - y) ** 2 + (data.place[i * 4 + 2] - z) ** 2;
        if (d < near) { best = i; near = d; }
      }
    });
    return best < 0 ? null : { at: place(best), share: share(best), limb: shares[best * 12 + 9] };
  };
  const belly = (p) => {
    const bins = Array.from({ length: MUSCLE_PLACES }, () => ({ n: 0, at: [0, 0, 0], share: Array(9).fill(0), limbs: [0, 0, 0] }));
    for (let i = p.v[0]; i < p.v[0] + p.v[1]; i++) {
      const along = data.surface[i * 8 + 6] / 255;
      if (along < 0.1 || along > 0.9) continue; // the ends are those of the bones
      const b = bins[Math.min(MUSCLE_PLACES - 1, Math.floor(((along - 0.1) / 0.8) * MUSCLE_PLACES))];
      b.n += 1;
      place(i).forEach((v, c) => { b.at[c] += v; });
      share(i).forEach((v, c) => { b.share[c] += v; });
      b.limbs[shares[i * 12 + 9]] += 1;
    }
    return bins.filter((b) => b.n).map((b) => ({ at: b.at.map((v) => v / b.n), share: b.share.map((v) => v / b.n), limb: b.limbs.indexOf(Math.max(...b.limbs)) }));
  };
  const paths = new Map();
  cards.forEach((card) => header.parts.filter((p) => p.key === card.key && p.from).forEach((p) => {
    const knee = card.to_bones.includes("patella") ? bones.get("patella")[0] : null; // the quadriceps goes over it
    paths.set(p, [held(p.from, card.from_bones), ...belly(p), knee && held(knee.centre, ["patella"]), held(p.to, card.to_bones)].filter(Boolean));
  }));
  return paths;
}

// Point of the standing body in a posture; spins: [axis, angle] of the 24 joints. Same order as the shader
function musclePoint({ at, share, limb }, spins, shift, left) {
  let p = left ? [-at[0], at[1], at[2]] : at;
  const bend = (turn, joint, part) => {
    const [k, angle] = spins[turn];
    const a = angle * part;
    if (a < 0.0005) return;
    const c = left ? [-BODY_JOINTS[joint][0], BODY_JOINTS[joint][1], BODY_JOINTS[joint][2]] : BODY_JOINTS[joint];
    const [x, y, z] = [p[0] - c[0], p[1] - c[1], p[2] - c[2]];
    const [cos, sin] = [Math.cos(a), Math.sin(a)];
    const d = (k[0] * x + k[1] * y + k[2] * z) * (1 - cos);
    p = [c[0] + x * cos + (k[1] * z - k[2] * y) * sin + k[0] * d, c[1] + y * cos + (k[2] * x - k[0] * z) * sin + k[1] * d,
      c[2] + z * cos + (k[0] * y - k[1] * x) * sin + k[2] * d];
  };
  if (limb) {
    const first = limb === 1 ? 4 : 10;
    const side = left ? 10 : 0;
    if (limb === 1) { bend(9 + side, 9, share[5]); bend(8 + side, 8, share[4]); }
    for (let j = 3; j >= 0; j--) bend(first + j + side, first + j, share[j]);
  }
  bend(3, 3, share[8]);
  bend(2, 2, share[7]);
  bend(1, 1, share[6]);
  bend(0, 0, 1);
  return [p[0] + shift[0], p[1] + shift[1], p[2] + shift[2]];
}

function muscleLength(path, spins, shift, left) {
  let [sum, last] = [0, null];
  path.forEach((point) => {
    const p = musclePoint(point, spins, shift, left);
    if (last) sum += Math.hypot(p[0] - last[0], p[1] - last[1], p[2] - last[2]);
    last = p;
  });
  return sum;
}

// Lengths of the muscles through a movement. frame(t) -> body (poseBody); parts: those followed
// -> Map(part -> [right, left]), each { tones: at every moment, 1 at its shortest, -1 at its longest; moves: 0 its length holds, 1 it changes }
function muscleStretch(paths, parts, frame) {
  const lengths = new Map(parts.filter((p) => paths.has(p)).map((p) => [p, [[], []]]));
  for (let i = 0; i < MUSCLE_STEPS; i++) {
    const { turns, shift } = frame(i / MUSCLE_STEPS);
    const spins = turns.map((v) => { const a = Math.hypot(...v); return [a ? v.map((x) => x / a) : v, a]; });
    lengths.forEach((sides, p) => sides.forEach((list, left) => { if (!left || p.mirror) list.push(muscleLength(paths.get(p), spins, shift, Boolean(left))); }));
  }
  lengths.forEach((sides, p) => lengths.set(p, sides.map((list) => {
    const [low, high] = [Math.min(...list), Math.max(...list)];
    return { tones: list.map((l) => (high > low ? 1 - (2 * (l - low)) / (high - low) : 0)), moves: list.length ? poseStep(0.015, 0.06, (high - low) / high) : 0 };
  })));
  return lengths;
}

// Tone at any time of the cycle, between two moments measured
function muscleTone(tones, t) {
  const at = (t - Math.floor(t)) * tones.length;
  const i = Math.floor(at);
  return poseMix(tones[i % tones.length], tones[(i + 1) % tones.length], at - i);
}
