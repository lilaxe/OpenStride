// Objects drawn with a posture of the 3D body (anatomy_gl.js): meshes of triangles, 6 numbers per point (place, normal).
// Millimetres, same axes as the body.

function thingFace(out, a, b, c, d) { // quadrilateral
  const n = poseUnit(poseCross(poseSub(b, a), poseSub(d, a)));
  [a, b, c, a, c, d].forEach((p) => out.push(...p, ...n));
}

// Box: centre, size, turn (matrix)
function thingBox(centre, [w, h, d], turn = null) {
  const out = [];
  const at = (x, y, z) => { const v = [x * w / 2, y * h / 2, z * d / 2]; return poseAdd(centre, turn ? poseApply(turn, v) : v); };
  [[[1, -1, -1], [1, 1, -1], [1, 1, 1], [1, -1, 1]], [[-1, -1, 1], [-1, 1, 1], [-1, 1, -1], [-1, -1, -1]],
    [[-1, 1, -1], [-1, 1, 1], [1, 1, 1], [1, 1, -1]], [[-1, -1, 1], [-1, -1, -1], [1, -1, -1], [1, -1, 1]],
    [[-1, -1, 1], [1, -1, 1], [1, 1, 1], [-1, 1, 1]], [[1, -1, -1], [-1, -1, -1], [-1, 1, -1], [1, 1, -1]]]
    .forEach((f) => thingFace(out, ...f.map((p) => at(...p))));
  return out;
}

// Rod between two places
function thingRod(a, b, radius, sides = 10) {
  const out = [];
  const along = poseUnit(poseSub(b, a));
  const side = poseUnit(poseCross(along, Math.abs(along[1]) < 0.9 ? [0, 1, 0] : [1, 0, 0]));
  const other = poseCross(along, side);
  const ring = (centre, i) => {
    const t = (2 * Math.PI * i) / sides;
    const n = side.map((x, k) => x * Math.cos(t) + other[k] * Math.sin(t));
    return [centre.map((x, k) => x + n[k] * radius), n];
  };
  for (let i = 0; i < sides; i++) {
    const [p, n1] = ring(a, i);
    const [q, n2] = ring(a, i + 1);
    const [r] = ring(b, i + 1);
    const [s] = ring(b, i);
    [[p, n1], [q, n2], [r, n2], [p, n1], [r, n2], [s, n1]].forEach(([v, n]) => out.push(...v, ...n));
    [[a, p, q, along.map((x) => -x)], [b, r, s, along]].forEach(([c, u, v, n]) => [c, u, v].forEach((w) => out.push(...w, ...n)));
  }
  return out;
}

// Path of rods
const thingPath = (points, radius, sides = 8) => points.slice(1).flatMap((p, i) => thingRod(points[i], p, radius, sides));

// Circle in the plane of the front and the top (wheel)
const thingWheel = (centre, size, radius) => thingPath(Array.from({ length: 41 }, (_, i) => {
  const t = (2 * Math.PI * i) / 40;
  return [centre[0], centre[1] + size * Math.cos(t), centre[2] + size * Math.sin(t)];
}), radius, 6);

// Dumbbell held in a hand: bar along the axis given, a weight at each end
function thingDumbbell(centre, axis, half = 105, radius = 46) {
  const at = (k) => centre.map((x, i) => x + axis[i] * k);
  return [...thingRod(at(-half), at(half), 14), ...thingRod(at(-half), at(-half + 62), radius, 14), ...thingRod(at(half - 62), at(half), radius, 14)];
}
