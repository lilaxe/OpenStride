// 3D view of the anatomy window (anatomy.js): body drawn in WebGL 2, without library, loaded with the window.
//
// - Shapes: anatomy/body.bin + body.json (scripts/make_anatomy.py): right side and midline; the left side is the
//   same data mirrored. Everything is drawn in one call per side: the look of each part (colours, opacity, glow) is
//   in a small texture read by the shader, so that changing 700 parts costs nothing.
// - Each pass draws only the parts it shows (`lists`): hidden, they would cost as much as the others.
// - Solid parts first, then the veiled ones (one translucent layer, the nearest), so that a deep muscle stays
//   visible through the body; the skin, a veil around all the others, comes last and hides none of them.
// - Fibres: noise stretched along the direction stored at each point; tendons: share stored at each point.
// - Postures (body_pose.js): each point turns around the joints it depends on, by its share of each; the objects of an
//   exercise (bench, bar, bike) are plain solids drawn with it.
// - Drawn only when something changes. Lengths in mm, y up, z to the front, x to the left of the body.
//
// new AnatomyView(canvas, header, buffer, { onHover, onPick, onFrame }); throws if WebGL 2 is missing.

const ANATOMY_KIND = { bone: 0, muscle: 1, tendon: 2, skin: 3, nerve: 4 };
const ANATOMY_FOV = 0.42; // rad: long lens, shapes barely distorted, as in an atlas

const ANATOMY_VERTEX = `#version 300 es
precision highp float;
precision highp int;
layout(location = 0) in uvec4 aPlace; // x, y, z on 16 bits, part
layout(location = 1) in vec4 aTurn;   // normal and fibre, octahedral
layout(location = 2) in vec4 aShade;  // light, tendon, place from origin to insertion, kind
layout(location = 3) in vec4 aLimb;   // share of the joints 1 to 4 of the limb
layout(location = 4) in vec4 aTrunk;  // wrist, fingers, lumbar, chest
layout(location = 5) in vec4 aRest;   // neck, limb (1 arm, 2 leg), left side
uniform bool uPosed;
uniform vec3 uTurns[24], uJoints[14], uShift; // rotation vectors, centres of the right side (body_pose.js)
uniform mat4 uView, uProj;
uniform vec3 uLow;
uniform float uSize, uSide;
uniform int uPass; // 0 solid, 1 depth of the veils, 2 veils, 3 pick
uniform highp sampler2D uLooks;
out vec3 vPlace, vEye, vNormal, vFibre;
out vec4 vShade;
flat out vec4 vA, vB;
flat out int vId;
vec3 unfold(vec2 p) {
  vec3 n = vec3(p, 1.0 - abs(p.x) - abs(p.y));
  if (n.z < 0.0) n.xy = (1.0 - abs(n.yx)) * vec2(n.x >= 0.0 ? 1.0 : -1.0, n.y >= 0.0 ? 1.0 : -1.0);
  return n;
}
void bend(inout vec3 p, inout vec3 n, vec3 turn, vec3 centre, float share) {
  float a = length(turn) * share;
  if (a < 0.0005) return;
  vec3 k = normalize(turn);
  float c = cos(a), s = sin(a);
  vec3 r = p - centre;
  p = centre + r * c + cross(k, r) * s + k * dot(k, r) * (1.0 - c);
  n = n * c + cross(k, n) * s + k * dot(k, n) * (1.0 - c);
}
void pose(inout vec3 p, inout vec3 n) {
  int limb = int(aRest.y * 255.0 + 0.5);
  bool left = uSide < 0.0 || aRest.z > 0.0;
  vec3 mirror = vec3(left ? -1.0 : 1.0, 1.0, 1.0);
  if (limb > 0) {
    int first = limb == 1 ? 4 : 10;
    int turn = first + (left ? 10 : 0);
    if (limb == 1) {
      bend(p, n, uTurns[turn + 5], uJoints[9] * mirror, aTrunk.y);
      bend(p, n, uTurns[turn + 4], uJoints[8] * mirror, aTrunk.x);
    }
    for (int j = 3; j >= 0; j--) bend(p, n, uTurns[turn + j], uJoints[first + j] * mirror, aLimb[j]);
  }
  bend(p, n, uTurns[3], uJoints[3], aRest.x);
  bend(p, n, uTurns[2], uJoints[2], aTrunk.w);
  bend(p, n, uTurns[1], uJoints[1], aTrunk.z);
  bend(p, n, uTurns[0], uJoints[0], 1.0);
  p += uShift;
}
void main() {
  int part = int(aPlace.w);
  int row = uSide > 0.0 ? 0 : 2;
  vA = texelFetch(uLooks, ivec2(part, row), 0);
  vB = texelFetch(uLooks, ivec2(part, row + 1), 0);
  bool solid = vA.a > 0.99; // same limits as partLists()
  bool drawn = uPass == 0 ? solid : uPass == 3 ? vA.a > 0.05 : vA.a > 0.005 && !solid;
  if (!drawn) { gl_Position = vec4(2.0, 2.0, 2.0, 1.0); return; }
  vec3 side = vec3(uSide, 1.0, 1.0);
  vPlace = uLow + vec3(aPlace.xyz) / 65535.0 * uSize;
  vec3 place = vPlace * side, normal = unfold(aTurn.xy) * side;
  if (uPosed) pose(place, normal);
  vec4 eye = uView * vec4(place, 1.0);
  vEye = eye.xyz;
  vNormal = mat3(uView) * normal;
  vFibre = unfold(aTurn.zw);
  vShade = aShade;
  vId = part * 2 + (uSide > 0.0 ? 1 : 2);
  gl_Position = uProj * eye;
}`;

const ANATOMY_FRAGMENT = `#version 300 es
precision highp float;
precision highp int;
precision highp sampler3D;
in vec3 vPlace, vEye, vNormal, vFibre;
in vec4 vShade;
flat in vec4 vA, vB;
flat in int vId;
uniform int uPass;
uniform sampler3D uGrain;
uniform vec3 uTendon, uVeil, uRim, uSky, uGround;
uniform float uPulse;
out vec4 color;
vec3 linear(vec3 c) { return pow(c, vec3(2.2)); }
float fibres(vec3 p, vec3 t, float mm) { // mm per pixel
  // from afar, a step of two grains is still under two pixels: half the readings for the same drawing
  float s = 0.0;
  if (mm > 1.0) {
    for (int i = -3; i <= 3; i++) s += (4.0 - abs(float(i))) * texture(uGrain, (p + t * float(i) * 2.1) / 58.0).r;
    return s / 16.0;
  }
  for (int i = -7; i <= 7; i++) s += (8.0 - abs(float(i))) * texture(uGrain, (p + t * float(i) * 1.05) / 58.0).r;
  return s / 64.0; // step close to a grain and fading ends: longer steps would draw beads
}
void main() {
  if (uPass == 1) { color = vec4(0.0); return; }
  if (uPass == 3) { color = vec4(float(vId & 255) / 255.0, float(vId >> 8) / 255.0, 0.0, 1.0); return; }
  vec3 n = normalize(gl_FrontFacing ? vNormal : -vNormal);
  vec3 eye = normalize(-vEye);
  int kind = int(vShade.w * 255.0 + 0.5);
  if (uPass == 2) {
    float edge = 1.0 - abs(dot(n, eye));
    float own = smoothstep(0.3, 0.6, vA.a); // light veil: grey, seen by its edges; strong one: coloured glass
    float a = kind == 3 ? pow(edge, 2.2) : mix(0.22 + 0.78 * pow(edge, 1.6), 0.7 + 0.3 * edge, own);
    vec3 tint = mix(linear(uVeil), linear(mix(vA.rgb, vB.rgb, vShade.z * own)), kind == 3 ? 0.0 : mix(0.35, 0.95, own));
    float lit = 0.72 + 0.28 * dot(n, normalize(vec3(-0.35, 0.6, 0.7)));
    color = vec4(pow(tint * lit, vec3(1.0 / 2.2)), a * vA.a);
    return;
  }
  float f = 0.5;
  float tendon = 0.0;
  if (kind == 1 || kind == 2) {
    float mm = length(dFdx(vPlace)) + length(dFdy(vPlace));
    f = clamp((fibres(vPlace, normalize(vFibre), mm) - 0.5) * 2.6 + 0.5, 0.0, 1.0);
    // relief of the fibres
    vec3 px = dFdx(vEye), py = dFdy(vEye);
    vec3 r1 = cross(py, n), r2 = cross(n, px);
    float det = dot(px, r1);
    vec3 grad = sign(det) * (dFdx(f) * r1 + dFdy(f) * r2);
    float close = 1.0 - smoothstep(0.12, 0.55, mm);
    n = normalize(abs(det) * n - 0.42 * close * grad);
    tendon = kind == 2 ? 1.0 : smoothstep(0.28, 0.72, vShade.y + (f - 0.5) * 0.8);
  }
  vec3 flesh = mix(linear(vA.rgb), linear(vB.rgb), vShade.z);
  vec3 white = kind == 2 ? mix(linear(uTendon), linear(vA.rgb), 0.12) : linear(uTendon);
  vec3 base = mix(flesh * (0.80 + 0.40 * f), white * (0.86 + 0.2 * f), tendon);
  if (kind == 0) base = flesh * (0.97 + 0.06 * texture(uGrain, vPlace / 90.0).r);

  if (kind == 4) base = flesh;

  float light = vShade.x;
  vec3 key = normalize(vec3(-0.42, 0.55, 0.72)), fill = normalize(vec3(0.75, 0.05, 0.45));
  float d1 = max((dot(n, key) + 0.18) / 1.18, 0.0), d2 = max(dot(n, fill), 0.0);
  float up = 0.5 + 0.5 * n.y;
  float open = light * light * 0.55 + light * 0.45;
  vec3 sum = mix(uGround, uSky, up) * open + vec3(1.0, 0.97, 0.92) * d1 * mix(0.35, 1.0, open) * 1.15 + uSky * d2 * open * 0.35;
  // light scattered in the flesh: shadows keep the colour instead of turning grey
  vec3 deep = base * base * 1.6;
  vec3 c = mix(deep, base, clamp(sum.g * 1.1, 0.0, 1.0)) * sum;
  vec3 h = normalize(key + eye);
  float gloss = mix(kind == 0 ? 0.05 : 0.10, 0.34, tendon);
  c += gloss * pow(max(dot(n, h), 0.0), mix(18.0, 42.0, tendon)) * open * (0.7 + 0.6 * f);
  float rim = pow(1.0 - max(dot(n, eye), 0.0), 3.0);
  c += linear(uRim) * rim * 0.22 * open;
  float glow = vB.a;
  if (glow > 0.0) {
    float wave = uPulse < 0.0 ? 0.0 : exp(-pow((vShade.z - uPulse) * 8.0, 2.0));
    c = c * (1.0 + 0.16 * glow) + base * wave * 0.9 * glow + linear(uRim) * rim * 0.5 * glow;
  }
  c = c / (1.0 + 0.18 * c);
  color = vec4(pow(c, vec3(1.0 / 2.2)), 1.0);
}`;

// Objects of an exercise: solids of one colour, lit from above; water: translucent
const ANATOMY_THINGS_VERTEX = `#version 300 es
precision highp float;
layout(location = 0) in vec3 aSpot;
layout(location = 1) in vec3 aFace;
layout(location = 2) in vec4 aTint;
uniform mat4 uView, uProj;
out vec3 vFace, vEye;
out vec4 vTint;
void main() {
  vec4 eye = uView * vec4(aSpot, 1.0);
  vEye = eye.xyz;
  vFace = mat3(uView) * aFace;
  vTint = aTint;
  gl_Position = uProj * eye;
}`;
const ANATOMY_THINGS_FRAGMENT = `#version 300 es
precision highp float;
in vec3 vFace, vEye;
in vec4 vTint;
out vec4 color;
void main() {
  vec3 n = normalize(gl_FrontFacing ? vFace : -vFace);
  float lit = 0.62 + 0.30 * max(dot(n, normalize(vec3(-0.35, 0.75, 0.55))), 0.0) + 0.12 * abs(n.y);
  color = vec4(vTint.rgb * lit, vTint.a);
}`;

// --- small matrices (column order) ---
const anatomyCross = (a, b) => [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]];
const anatomyDot = (a, b) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
const anatomyUnit = (a) => { const l = Math.hypot(...a) || 1; return a.map((x) => x / l); };

function anatomyPerspective(fov, aspect, near, far) {
  const f = 1 / Math.tan(fov / 2);
  return [f / aspect, 0, 0, 0, 0, f, 0, 0, 0, 0, (far + near) / (near - far), -1, 0, 0, (2 * far * near) / (near - far), 0];
}

const anatomyEase = (t) => (t < 0.5 ? 4 * t * t * t : 1 - (-2 * t + 2) ** 3 / 2);

class AnatomyView {
  constructor(canvas, header, buffer, hooks = {}) {
    this.canvas = canvas;
    this.header = header;
    this.parts = header.parts;
    this.hooks = hooks;
    this.gl = canvas.getContext("webgl2", { alpha: true, antialias: true, premultipliedAlpha: true });
    if (!this.gl) throw new Error("WebGL 2 is not available");
    this.data = AnatomyView.unpack(header, buffer);
    this.colors = { tendon: [236, 230, 216], veil: [150, 155, 165], rim: [255, 255, 255], sky: [0.62, 0.64, 0.68], ground: [0.26, 0.25, 0.27] };
    // look of each part, right then left: colour at the origin + opacity, colour at the insertion + glow
    this.looks = new Float32Array(this.parts.length * 16);
    this.wanted = new Float32Array(this.parts.length * 16);
    this.bytes = new Uint8Array(this.parts.length * 16);
    this.home = this.fit([0, header.low[1] + 830, 0], 860);
    this.camera = { ...this.home, target: [...this.home.target] };
    this.pulse = -1;
    this.moving = null;
    this.waiting = false;
    this.setUp();
    this.listen();
  }

  static unpack(header, buffer) {
    const n = header.vertices;
    let at = 0;
    const take = (Type, count) => {
      const bytes = buffer.slice(at, at + count * Type.BYTES_PER_ELEMENT); // copied: blocks are not aligned
      at += count * Type.BYTES_PER_ELEMENT;
      return new Type(bytes);
    };
    const position = take(Uint16Array, n * 3);
    const normal = take(Int8Array, n * 2);
    const fibre = take(Int8Array, n * 2);
    const shade = take(Uint8Array, n * 4);
    const local = take(Uint16Array, header.indices);
    const place = new Uint16Array(n * 4);
    const surface = new Uint8Array(n * 8);
    const turn = new Int8Array(surface.buffer);
    const triangles = new Uint32Array(header.indices);
    header.parts.forEach((p, k) => {
      const kind = ANATOMY_KIND[p.kind];
      for (let i = p.v[0]; i < p.v[0] + p.v[1]; i++) {
        place.set([position[i * 3], position[i * 3 + 1], position[i * 3 + 2], k], i * 4);
        turn.set([normal[i * 2], normal[i * 2 + 1], fibre[i * 2], fibre[i * 2 + 1]], i * 8);
        surface.set([shade[i * 4], shade[i * 4 + 1], shade[i * 4 + 2], kind], i * 8 + 4);
      }
      for (let i = p.i[0]; i < p.i[0] + p.i[1]; i++) triangles[i] = local[i] + p.v[0];
    });
    return { place, surface, triangles };
  }

  setUp() {
    const gl = this.gl;
    const shader = (type, source) => {
      const s = gl.createShader(type);
      gl.shaderSource(s, source);
      gl.compileShader(s);
      if (!gl.getShaderParameter(s, gl.COMPILE_STATUS) && !gl.isContextLost()) throw new Error(gl.getShaderInfoLog(s));
      return s;
    };
    const build = (vertex, fragment) => {
      const program = gl.createProgram();
      gl.attachShader(program, shader(gl.VERTEX_SHADER, vertex));
      gl.attachShader(program, shader(gl.FRAGMENT_SHADER, fragment));
      gl.linkProgram(program);
      if (!gl.getProgramParameter(program, gl.LINK_STATUS) && !gl.isContextLost()) throw new Error(gl.getProgramInfoLog(program));
      return program;
    };
    const program = build(ANATOMY_VERTEX, ANATOMY_FRAGMENT);
    const things = build(ANATOMY_THINGS_VERTEX, ANATOMY_THINGS_FRAGMENT);
    this.things = { program: things, view: gl.getUniformLocation(things, "uView"), proj: gl.getUniformLocation(things, "uProj"), array: gl.createVertexArray(), buffer: gl.createBuffer(), solid: 0, count: 0 };
    gl.bindVertexArray(this.things.array);
    gl.bindBuffer(gl.ARRAY_BUFFER, this.things.buffer);
    [[0, 3, 0], [1, 3, 12], [2, 4, 24]].forEach(([at, n, from]) => {
      gl.enableVertexAttribArray(at);
      gl.vertexAttribPointer(at, n, gl.FLOAT, false, 40, from);
    });
    this.program = program;
    this.many = gl.getExtension("WEBGL_multi_draw");
    this.lists = this.partLists();
    this.shares = null;
    gl.useProgram(program);
    this.at = {};
    ["uView", "uProj", "uLow", "uSize", "uSide", "uPass", "uLooks", "uGrain", "uTendon", "uVeil", "uRim", "uSky", "uGround", "uPulse",
      "uPosed", "uTurns", "uJoints", "uShift"]
      .forEach((u) => { this.at[u] = gl.getUniformLocation(program, u); });

    this.array = gl.createVertexArray();
    gl.bindVertexArray(this.array);
    const fill = (target, data) => { gl.bindBuffer(target, gl.createBuffer()); gl.bufferData(target, data, gl.STATIC_DRAW); };
    fill(gl.ARRAY_BUFFER, this.data.place);
    gl.enableVertexAttribArray(0);
    gl.vertexAttribIPointer(0, 4, gl.UNSIGNED_SHORT, 8, 0);
    fill(gl.ARRAY_BUFFER, this.data.surface);
    gl.enableVertexAttribArray(1);
    gl.vertexAttribPointer(1, 4, gl.BYTE, true, 8, 0);
    gl.enableVertexAttribArray(2);
    gl.vertexAttribPointer(2, 4, gl.UNSIGNED_BYTE, true, 8, 4);
    fill(gl.ELEMENT_ARRAY_BUFFER, this.data.triangles);

    this.looksTexture = gl.createTexture();
    gl.activeTexture(gl.TEXTURE0);
    gl.bindTexture(gl.TEXTURE_2D, this.looksTexture);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.NEAREST);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, gl.NEAREST);
    gl.activeTexture(gl.TEXTURE1);
    gl.bindTexture(gl.TEXTURE_3D, gl.createTexture());
    const side = 64;
    const grain = new Uint8Array(side ** 3);
    let seed = 20261; // same fibres at each opening
    for (let i = 0; i < grain.length; i++) {
      seed = (Math.imul(seed, 1664525) + 1013904223) >>> 0;
      grain[i] = seed >>> 24;
    }
    gl.pixelStorei(gl.UNPACK_ALIGNMENT, 1);
    gl.texImage3D(gl.TEXTURE_3D, 0, gl.R8, side, side, side, 0, gl.RED, gl.UNSIGNED_BYTE, grain);
    gl.generateMipmap(gl.TEXTURE_3D);
    gl.texParameteri(gl.TEXTURE_3D, gl.TEXTURE_MIN_FILTER, gl.LINEAR_MIPMAP_LINEAR);

    this.pickBuffer = gl.createFramebuffer();
    this.pickColor = gl.createRenderbuffer();
    this.pickDepth = gl.createRenderbuffer();
    this.pickSize = [0, 0];
    this.pickRead = gl.createBuffer();
    Object.assign(this, { picked: null, asking: null, asked: 0, pointer: null, shape: 0 });
    gl.uniform1i(this.at.uLooks, 0);
    gl.uniform1i(this.at.uGrain, 1);
    gl.uniform3fv(this.at.uLow, this.header.low);
    gl.uniform1f(this.at.uSize, this.header.size);
    gl.enable(gl.DEPTH_TEST);
    gl.depthFunc(gl.LEQUAL);
    gl.blendFuncSeparate(gl.SRC_ALPHA, gl.ONE_MINUS_SRC_ALPHA, gl.ONE, gl.ONE_MINUS_SRC_ALPHA);
  }

  // --- postures ----------------------------------------------------------------------------------------------------

  // Posture (poseBody) and objects ([{ mesh, tint: [r, g, b, a] }], body_things.js); null: standing body, alone
  setPose(body, things = []) {
    const gl = this.gl;
    this.pose = body;
    if (body && !this.shares) {
      this.shares = bodyShares(this.header, this.data.place, this.data.surface); // also read by musclePaths
      gl.bindVertexArray(this.array);
      gl.bindBuffer(gl.ARRAY_BUFFER, gl.createBuffer());
      gl.bufferData(gl.ARRAY_BUFFER, this.shares, gl.STATIC_DRAW);
      [3, 4, 5].forEach((at, i) => {
        gl.enableVertexAttribArray(at);
        gl.vertexAttribPointer(at, 4, gl.UNSIGNED_BYTE, true, 12, i * 4);
      });
    }
    const sorted = [...things].sort((a, b) => b.tint[3] - a.tint[3]); // translucent ones last
    const data = [];
    let solid = 0;
    sorted.forEach(({ mesh, tint }) => {
      for (let i = 0; i < mesh.length; i += 6) data.push(mesh[i], mesh[i + 1], mesh[i + 2], mesh[i + 3], mesh[i + 4], mesh[i + 5], ...tint);
      if (tint[3] >= 1) solid = data.length / 10;
    });
    Object.assign(this.things, { solid, count: data.length / 10 });
    gl.bindBuffer(gl.ARRAY_BUFFER, this.things.buffer);
    gl.bufferData(gl.ARRAY_BUFFER, new Float32Array(data), gl.DYNAMIC_DRAW);
    this.shape += 1;
    this.draw();
  }

  drawThings(from, to) {
    if (to <= from) return;
    const gl = this.gl;
    const { view, proj } = this.matrices();
    gl.useProgram(this.things.program);
    gl.uniformMatrix4fv(this.things.view, false, view);
    gl.uniformMatrix4fv(this.things.proj, false, proj);
    gl.bindVertexArray(this.things.array);
    gl.frontFace(gl.CW); // faces in the shade: the objects stand out on a light background
    gl.drawArrays(gl.TRIANGLES, from, to - from);
  }

  // --- looks -------------------------------------------------------------------------------------------------------

  // look(part, left) -> { show: 0 hidden, 1 solid, between: veiled; from, to: [r, g, b]; glow }
  setLooks(look, animate = true) {
    this.parts.forEach((p, k) => {
      [false, true].forEach((left) => {
        const l = left && !p.mirror ? { show: 0 } : look(p, left);
        const from = l.from || [200, 200, 200];
        this.wanted.set([...from, l.show * 255, ...(l.to || from), (l.glow || 0) * 255], k * 16 + (left ? 8 : 0));
      });
    });
    if (!animate) this.looks.set(this.wanted);
    this.changing = true;
    this.draw();
  }

  // One frame closer to the looks wanted; false once they are reached
  fade(ms) {
    const k = 1 - Math.exp(-ms / 70);
    let left = false;
    for (let i = 0; i < this.looks.length; i++) {
      const d = this.wanted[i] - this.looks[i];
      if (Math.abs(d) < 1.2) this.looks[i] = this.wanted[i];
      else { this.looks[i] += d * k; left = true; }
    }
    return left;
  }

  sendLooks() {
    const gl = this.gl;
    const n = this.parts.length;
    for (let k = 0; k < n; k++) {
      for (let row = 0; row < 4; row++) {
        for (let c = 0; c < 4; c++) this.bytes[(row * n + k) * 4 + c] = this.looks[k * 16 + row * 4 + c];
      }
    }
    gl.activeTexture(gl.TEXTURE0);
    gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA8, n, 4, 0, gl.RGBA, gl.UNSIGNED_BYTE, this.bytes);
    const before = this.lists.pick;
    this.lists = this.partLists();
    if (this.lists.pick.some(({ counts, offsets }, k) => String(counts) !== String(before[k].counts) || String(offsets) !== String(before[k].offsets))) this.shape += 1;
  }

  // Pieces of the triangles to draw, right side then left: solid parts, veiled ones, those that can be picked. Neighbours in the
  // file make one piece
  partLists() {
    const n = this.parts.length;
    const skin = (k) => this.parts[k].kind === "skin";
    const list = (shown) => [0, 2].map((row) => {
      const counts = [], offsets = [];
      let end = -1;
      this.parts.forEach(({ i: [from, count] }, k) => {
        if (!shown(this.bytes[(row * n + k) * 4 + 3] / 255, k)) return;
        if (from === end) counts[counts.length - 1] += count;
        else { counts.push(count); offsets.push(from * 4); }
        end = from + count;
      });
      return { counts: new Int32Array(counts), offsets: new Int32Array(offsets) };
    });
    const veiled = (a) => a > 0.005 && a <= 0.99;
    return { solid: list((a) => a > 0.99), veil: list((a, k) => veiled(a) && !skin(k)), skin: list((a, k) => veiled(a) && skin(k)), pick: list((a) => a > 0.05) };
  }

  // --- camera ------------------------------------------------------------------------------------------------------

  // Camera that shows a ball; yaw 0 = front of the body
  fit(target, radius, yaw = 0, pitch = 0) {
    const aspect = (this.canvas.clientWidth || 1) / (this.canvas.clientHeight || 1);
    const half = Math.tan(ANATOMY_FOV / 2) * Math.min(1, aspect);
    return { target, distance: (radius * 1.12) / half, yaw, pitch };
  }

  // Whole body: tall and narrow, so its height decides; room kept under the feet for the buttons of the views
  fitBody(yaw = 0) {
    const w = this.canvas.clientWidth || 1;
    const h = this.canvas.clientHeight || 1;
    const half = Math.tan(ANATOMY_FOV / 2);
    const tall = 1700; // body and margin above the head, mm
    const below = (tall * 64) / (h - 64);
    const distance = Math.max((tall + below) / 2 / half, 390 / (half * (w / h)));
    return { target: [0, this.header.low[1] + (tall - below) / 2, 0], distance, yaw, pitch: 0 };
  }

  // Camera that shows places of a posture; room: flesh around them, mm
  fitPlaces(places, yaw, pitch, room = 95) {
    const back = [Math.sin(yaw) * Math.cos(pitch), Math.sin(pitch), Math.cos(yaw) * Math.cos(pitch)];
    const right = anatomyUnit(anatomyCross([0, 1, 0], back));
    const axes = [right, anatomyCross(back, right), back];
    const [w, h, d] = axes.map((a) => { const k = places.map((p) => anatomyDot(p, a)); return [Math.min(...k), Math.max(...k)]; });
    const half = Math.tan(ANATOMY_FOV / 2);
    const aspect = this.canvas.width / this.canvas.height;
    const size = [w[1] - w[0] + 2 * room, h[1] - h[0] + 2 * room];
    const distance = Math.max(size[1], size[0] / aspect) / 2 / half + (d[1] - d[0]) / 2;
    const middle = [w, h, d].map(([a, b]) => (a + b) / 2);
    return { target: [0, 1, 2].map((i) => axes.reduce((sum, a, k) => sum + a[i] * middle[k], 0)), distance, yaw, pitch, size };
  }

  flyTo(goal, ms = 650) {
    const from = { ...this.camera, target: [...this.camera.target] };
    const turn = ((goal.yaw - from.yaw + Math.PI) % (2 * Math.PI) + 2 * Math.PI) % (2 * Math.PI) - Math.PI; // shortest way round
    const quiet = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    this.moving = { from, goal: { ...goal, yaw: from.yaw + turn }, start: performance.now(), ms: quiet ? 1 : ms };
    this.draw();
  }

  move(now) {
    const m = this.moving;
    const t = Math.min(1, (now - m.start) / m.ms);
    const k = anatomyEase(t);
    const mix = (a, b) => a + (b - a) * k;
    this.camera = {
      target: m.from.target.map((x, i) => mix(x, m.goal.target[i])),
      distance: Math.exp(mix(Math.log(m.from.distance), Math.log(m.goal.distance))),
      yaw: mix(m.from.yaw, m.goal.yaw),
      pitch: mix(m.from.pitch, m.goal.pitch),
    };
    if (t >= 1) this.moving = null;
  }

  // Light running once or twice along the fibres of the glowing parts, from the insertion to the origin
  showPull() {
    if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    this.pullStart = performance.now() + 500;
    this.draw();
  }

  axes() {
    const { yaw, pitch, target, distance } = this.camera;
    const back = [Math.sin(yaw) * Math.cos(pitch), Math.sin(pitch), Math.cos(yaw) * Math.cos(pitch)];
    const right = anatomyUnit(anatomyCross([0, 1, 0], back));
    const up = anatomyCross(back, right);
    const eye = target.map((x, i) => x + back[i] * distance);
    return { right, up, back, eye };
  }

  matrices() {
    const { right, up, back, eye } = this.axes();
    const view = [right[0], up[0], back[0], 0, right[1], up[1], back[1], 0, right[2], up[2], back[2], 0,
      -anatomyDot(right, eye), -anatomyDot(up, eye), -anatomyDot(back, eye), 1];
    const d = this.camera.distance;
    const proj = anatomyPerspective(ANATOMY_FOV, this.canvas.width / this.canvas.height, Math.max(d - 1300, d * 0.04), d + 1500);
    return { view, proj };
  }

  // Position in the canvas (CSS pixels) of a point of the body
  project(p) {
    const { right, up, back, eye } = this.axes();
    const r = p.map((x, i) => x - eye[i]);
    const depth = -anatomyDot(r, back);
    const h = this.canvas.clientHeight / 2 / Math.tan(ANATOMY_FOV / 2);
    return { x: this.canvas.clientWidth / 2 + (anatomyDot(r, right) / depth) * h, y: this.canvas.clientHeight / 2 - (anatomyDot(r, up) / depth) * h, depth };
  }

  rotate(dx, dy) {
    this.moving = null;
    this.camera.yaw -= dx;
    this.camera.pitch = Math.max(-1.45, Math.min(1.45, this.camera.pitch + dy));
    this.draw();
  }

  pan(dx, dy) { // CSS pixels
    this.moving = null;
    const { right, up } = this.axes();
    const k = (2 * Math.tan(ANATOMY_FOV / 2) * this.camera.distance) / this.canvas.clientHeight;
    this.camera.target = this.camera.target.map((x, i) => x - right[i] * dx * k + up[i] * dy * k);
    this.camera.target[1] = Math.max(this.header.low[1], Math.min(this.header.low[1] + 1660, this.camera.target[1]));
    this.draw();
  }

  // Zoom towards a point of the canvas (its centre by default)
  zoom(factor, x = this.canvas.clientWidth / 2, y = this.canvas.clientHeight / 2) {
    const before = this.camera.distance;
    const after = Math.max(130, Math.min(this.fitBody().distance * 1.25, before * factor));
    const k = (2 * Math.tan(ANATOMY_FOV / 2) * (before - after)) / this.canvas.clientHeight;
    const { right, up } = this.axes();
    const dx = (x - this.canvas.clientWidth / 2) * k;
    const dy = (y - this.canvas.clientHeight / 2) * k;
    this.moving = null;
    this.camera.target = this.camera.target.map((v, i) => v + right[i] * dx - up[i] * dy);
    this.camera.distance = after;
    this.draw();
  }

  // --- drawing -----------------------------------------------------------------------------------------------------

  draw() {
    if (this.waiting || this.stopped) return;
    this.waiting = true;
    requestAnimationFrame((now) => {
      this.waiting = false;
      if (!this.stopped) this.frame(now);
    });
  }

  frame(now) {
    const ms = Math.min(60, now - (this.last || now - 16));
    this.last = now;
    if (this.moving) this.move(now);
    if (this.changing) {
      this.changing = this.fade(ms);
      this.sendLooks();
    }
    const playing = this.playing = Boolean(this.hooks.onTick?.(ms, now)); // animation: next posture, true while it plays
    let pulling = false;
    this.pulse = -1;
    if (this.pullStart) {
      const t = (now - this.pullStart) / 1500;
      pulling = t < 2;
      if (pulling && t >= 0) this.pulse = 1.15 - (t % 1) * 1.3;
      if (!pulling) this.pullStart = 0;
    }
    this.render();
    this.hooks.onFrame?.(this);
    if (this.moving || this.changing || pulling || playing) this.draw();
    else this.last = 0;
  }

  // Picture of the present state, at once, on the 2D canvas given
  picture(target) {
    this.looks.set(this.wanted);
    this.changing = false;
    this.sendLooks();
    this.pulse = -1;
    this.render();
    const pen = target.getContext("2d");
    pen.clearRect(0, 0, target.width, target.height);
    pen.drawImage(this.canvas, 0, 0, target.width, target.height);
  }

  resize() {
    if (this.fixed) return; // size set by hand: pictures
    const k = Math.min(2, window.devicePixelRatio || 1);
    const w = Math.max(1, Math.round(this.canvas.clientWidth * k));
    const h = Math.max(1, Math.round(this.canvas.clientHeight * k));
    if (this.canvas.width !== w || this.canvas.height !== h) {
      this.canvas.width = w;
      this.canvas.height = h;
    }
  }

  both(pass, lists) {
    const gl = this.gl;
    gl.uniform1i(this.at.uPass, pass);
    [1, -1].forEach((side, k) => {
      const { counts, offsets } = lists[k];
      if (!counts.length) return;
      gl.uniform1f(this.at.uSide, side);
      gl.frontFace(side > 0 ? gl.CCW : gl.CW);
      if (this.many) this.many.multiDrawElementsWEBGL(gl.TRIANGLES, counts, 0, gl.UNSIGNED_INT, offsets, 0, counts.length);
      else counts.forEach((count, i) => gl.drawElements(gl.TRIANGLES, count, gl.UNSIGNED_INT, offsets[i]));
    });
  }

  camera3d() {
    const gl = this.gl;
    gl.useProgram(this.program);
    gl.bindVertexArray(this.array);
    gl.uniform1i(this.at.uPosed, this.pose ? 1 : 0);
    if (this.pose) {
      gl.uniform3fv(this.at.uTurns, this.pose.turns.flat());
      gl.uniform3fv(this.at.uJoints, BODY_JOINTS.flat());
      gl.uniform3fv(this.at.uShift, this.pose.shift);
    }
    const { view, proj } = this.matrices();
    gl.uniformMatrix4fv(this.at.uView, false, view);
    gl.uniformMatrix4fv(this.at.uProj, false, proj);
  }

  render() {
    const gl = this.gl;
    this.resize();
    gl.bindFramebuffer(gl.FRAMEBUFFER, null);
    gl.viewport(0, 0, this.canvas.width, this.canvas.height);
    gl.clearColor(0, 0, 0, 0);
    gl.clear(gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT);
    this.drawThings(0, this.things.solid);
    this.camera3d();
    const c = this.colors;
    const rgb = (x) => x.map((v) => v / 255);
    gl.uniform3fv(this.at.uTendon, rgb(c.tendon));
    gl.uniform3fv(this.at.uVeil, rgb(c.veil));
    gl.uniform3fv(this.at.uRim, rgb(c.rim));
    gl.uniform3fv(this.at.uSky, c.sky);
    gl.uniform3fv(this.at.uGround, c.ground);
    gl.uniform1f(this.at.uPulse, this.pulse);
    this.both(0, this.lists.solid);
    gl.enable(gl.BLEND);
    [this.lists.veil, this.lists.skin].forEach((layer) => { // nearest veil only: its depth first, then its colour
      gl.colorMask(false, false, false, false);
      this.both(1, layer);
      gl.colorMask(true, true, true, true);
      this.both(2, layer);
    });
    this.drawThings(this.things.solid, this.things.count);
    gl.disable(gl.BLEND);
  }

  // --- part under a point ------------------------------------------------------------------------------------------

  // The numbers of the parts are drawn off screen at half size; solid parts win over the veils in front of them. The picture is
  // good as long as the view, the posture and the parts shown are the same (pickKey), whatever their colours.
  pickKey() {
    const { yaw, pitch, distance, target } = this.camera;
    return [yaw, pitch, distance, ...target, this.canvas.clientWidth, this.canvas.clientHeight, this.shape].join();
  }

  drawPick() {
    const gl = this.gl;
    const w = Math.max(1, Math.round(this.canvas.clientWidth / 2));
    const h = Math.max(1, Math.round(this.canvas.clientHeight / 2));
    gl.bindFramebuffer(gl.FRAMEBUFFER, this.pickBuffer);
    if (this.pickSize[0] !== w || this.pickSize[1] !== h) {
      gl.bindRenderbuffer(gl.RENDERBUFFER, this.pickColor);
      gl.renderbufferStorage(gl.RENDERBUFFER, gl.RGBA8, w, h);
      gl.framebufferRenderbuffer(gl.FRAMEBUFFER, gl.COLOR_ATTACHMENT0, gl.RENDERBUFFER, this.pickColor);
      gl.bindRenderbuffer(gl.RENDERBUFFER, this.pickDepth);
      gl.renderbufferStorage(gl.RENDERBUFFER, gl.DEPTH_COMPONENT24, w, h);
      gl.framebufferRenderbuffer(gl.FRAMEBUFFER, gl.DEPTH_ATTACHMENT, gl.RENDERBUFFER, this.pickDepth);
      this.pickSize = [w, h];
      this.pixels = new Uint8Array(w * h * 4);
    }
    gl.viewport(0, 0, w, h);
    gl.clearColor(0, 0, 0, 0);
    gl.clear(gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT);
    this.camera3d();
    this.both(3, this.lists.pick);
    return [w, h];
  }

  partAt(x, y) {
    const [w, h] = this.pickSize;
    const i = Math.floor(x / 2);
    const j = h - 1 - Math.floor(y / 2);
    if (i < 0 || j < 0 || i >= w || j >= h) return null;
    const id = this.pixels[(j * w + i) * 4] + this.pixels[(j * w + i) * 4 + 1] * 256;
    return id ? { part: this.parts[(id - 1) >> 1], left: id % 2 === 0 } : null;
  }

  // Part under a point of the canvas, at once: { part, left } or null
  pick(x, y) {
    const key = this.pickKey();
    if (this.picked !== key) {
      const gl = this.gl;
      const [w, h] = this.drawPick();
      gl.readPixels(0, 0, w, h, gl.RGBA, gl.UNSIGNED_BYTE, this.pixels);
      gl.bindFramebuffer(gl.FRAMEBUFFER, null);
      this.picked = key;
    }
    return this.partAt(x, y);
  }

  // Part under the mouse that goes by: the hook onHover is called a frame or two later, so that no frame waits for the
  // graphics card; during an animation, eight times a second
  hover(x, y) {
    this.pointer = [x, y];
    const key = this.pickKey();
    if (this.picked === key) { this.hooks.onHover?.(this.partAt(x, y), x, y); return; }
    const now = performance.now();
    if (this.asking || (this.playing && now - this.asked < 125)) return;
    this.asked = now;
    const gl = this.gl;
    const [w, h] = this.drawPick();
    gl.bindBuffer(gl.PIXEL_PACK_BUFFER, this.pickRead);
    gl.bufferData(gl.PIXEL_PACK_BUFFER, w * h * 4, gl.STREAM_READ);
    gl.readPixels(0, 0, w, h, gl.RGBA, gl.UNSIGNED_BYTE, 0);
    gl.bindBuffer(gl.PIXEL_PACK_BUFFER, null);
    gl.bindFramebuffer(gl.FRAMEBUFFER, null);
    const ready = this.asking = gl.fenceSync(gl.SYNC_GPU_COMMANDS_COMPLETE, 0);
    gl.flush();
    const look = () => {
      if (this.asking !== ready || gl.isContextLost()) return;
      if (gl.clientWaitSync(ready, 0, 0) === gl.TIMEOUT_EXPIRED) { requestAnimationFrame(look); return; }
      gl.deleteSync(ready);
      this.asking = null;
      if (this.pickSize[0] !== w || this.pickSize[1] !== h) return; // resized meanwhile
      gl.bindBuffer(gl.PIXEL_PACK_BUFFER, this.pickRead);
      gl.getBufferSubData(gl.PIXEL_PACK_BUFFER, 0, this.pixels);
      gl.bindBuffer(gl.PIXEL_PACK_BUFFER, null);
      this.picked = key;
      if (this.pointer) this.hooks.onHover?.(this.partAt(...this.pointer), ...this.pointer);
    };
    requestAnimationFrame(look);
  }

  // --- mouse, touch ------------------------------------------------------------------------------------------------

  listen() {
    const c = this.canvas;
    const held = new Map();
    let path = 0;
    let apart = 0;
    const place = (e) => { const b = c.getBoundingClientRect(); return [e.clientX - b.left, e.clientY - b.top]; };
    c.addEventListener("contextmenu", (e) => e.preventDefault());
    c.addEventListener("pointerdown", (e) => {
      c.setPointerCapture(e.pointerId);
      held.set(e.pointerId, place(e));
      if (held.size === 1) path = 0;
      apart = 0;
      this.pointer = null;
      this.hooks.onHover?.(null);
    });
    c.addEventListener("pointermove", (e) => {
      const p = place(e);
      if (!held.has(e.pointerId)) {
        if (e.pointerType === "mouse") this.hover(...p);
        return;
      }
      const [x, y] = held.get(e.pointerId);
      const dx = p[0] - x;
      const dy = p[1] - y;
      held.set(e.pointerId, p);
      path += Math.abs(dx) + Math.abs(dy);
      if (held.size > 1) { // two fingers: move and zoom
        const [a, b] = [...held.values()];
        const gap = Math.hypot(a[0] - b[0], a[1] - b[1]);
        if (apart) this.zoom(apart / gap, (a[0] + b[0]) / 2, (a[1] + b[1]) / 2);
        apart = gap;
        this.pan(dx / 2, dy / 2);
      } else if (path > 4) {
        c.classList.add("is-dragging");
        if (e.buttons & 6 || e.shiftKey) this.pan(dx, dy);
        else this.rotate(dx * 0.0085, dy * 0.0085);
      }
    });
    const end = (e) => {
      if (!held.has(e.pointerId)) return;
      held.delete(e.pointerId);
      c.classList.remove("is-dragging");
      if (e.type === "pointerup" && path <= 4 && e.button === 0) this.hooks.onPick?.(this.pick(...place(e)));
    };
    c.addEventListener("pointerup", end);
    c.addEventListener("pointercancel", end);
    c.addEventListener("pointerleave", () => { this.pointer = null; this.hooks.onHover?.(null); });
    c.addEventListener("wheel", (e) => {
      e.preventDefault();
      this.zoom(Math.exp(Math.max(-60, Math.min(60, e.deltaY * (e.deltaMode ? 16 : 1))) * 0.0032), ...place(e));
    }, { passive: false });
    c.addEventListener("webglcontextlost", (e) => { e.preventDefault(); this.stopped = true; });
    c.addEventListener("webglcontextrestored", () => {
      this.stopped = false;
      this.setUp();
      this.changing = true;
      this.draw();
    });
    this.watch = new ResizeObserver(() => this.draw());
    this.watch.observe(c);
  }
}
