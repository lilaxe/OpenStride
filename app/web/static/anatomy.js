// 3D anatomy (Strength tab): window with the body, the list of its structures, one card for each.
// Loaded at the first opening (strength.js), with anatomy_gl.js (drawing), anatomy_motion.js (In motion, pictures of the
// exercises) and anatomy.css.
//
// - Cards: /api/strength/anatomy (app/strength/anatomy/). Shapes: /static/anatomy/ (scripts/make_anatomy.py).
// - Side panel: Atlas (structures by region), Movements (muscles of a movement); a selected structure
//   replaces the list by its card. The panel works without the 3D view (no WebGL 2).
// - Colours: data colours of the theme, one per group, shaded from muscle to muscle; or natural colours.
// Server text always via textContent. `el()`: performance.js. `sportIcon()`: icons.js.

const AN_NATURAL = { // fixed: colours of the tissues, the same in every theme
  from: [201, 92, 78], to: [142, 44, 40], bone: [228, 216, 192], tendon: [238, 232, 218], dot: "rgb(184, 72, 62)",
};
const AN_STRETCHED = [[92, 146, 232], [40, 88, 196]]; // fixed: blue means stretched, whatever the theme (its own blue may be green)
const AN_NERVE = [236, 186, 44]; // fixed: yellow of the nerves in every atlas
const AN_OPPOSITE = {
  hip_flexion: "hip_extension", hip_abduction: "hip_adduction", hip_medial_rotation: "hip_lateral_rotation",
  knee_flexion: "knee_extension", ankle_plantar_flexion: "ankle_dorsiflexion", foot_inversion: "foot_eversion",
  toe_flexion: "toe_extension", trunk_flexion: "trunk_extension", breathing_in: "breathing_out",
  scapula_elevation: "scapula_depression", scapula_retraction: "scapula_protraction", shoulder_flexion: "shoulder_extension",
  shoulder_abduction: "shoulder_adduction", shoulder_medial_rotation: "shoulder_lateral_rotation",
  elbow_flexion: "elbow_extension", forearm_pronation: "forearm_supination", wrist_flexion: "wrist_extension",
  finger_flexion: "finger_extension", neck_flexion: "neck_extension", jaw_closing: "jaw_opening",
};
Object.entries(AN_OPPOSITE).forEach(([a, b]) => { AN_OPPOSITE[b] = a; });
const AN_LAYERS = { 1: "superficial", 2: "middle", 3: "deep" };

const an = {
  data: null, // answer of the API
  cards: new Map(), // key -> card (muscles, tendons, bones, nerves), with its parts of the 3D view
  view: null, // AnatomyView, null without WebGL 2
  tab: "atlas",
  selected: null, // card shown
  left: false, // side of the selected structure
  move: null, // movement shown
  lit: null, // keys lit together: movement or muscles chosen in the Strength tab
  hover: null,
  depth: 1,
  show: { muscle: true, tendon: true, bone: true, skin: false, nerve: false },
  natural: false,
  alone: false, // selected structure without the rest of the body
  palette: new Map(),
};
const anId = (id) => document.getElementById(id);

// --- search: English, Latin and French, whatever the accents, hyphens, plurals and small words ---
const AN_SMALL_WORDS = new Set(["l", "d", "de", "du", "des", "la", "le", "les", "un", "une", "et", "au", "aux", "the", "of", "and", "musculus"]);
const anWords = (text) => text.toLowerCase().normalize("NFD").replace(/[\u0300-\u036f]/g, "").replace(/\u0153/g, "oe").replace(/\u00e6/g, "ae")
  .split(/[^a-z0-9]+/).filter((w) => w && !AN_SMALL_WORDS.has(w))
  .map((w) => (w.length > 5 && w.endsWith("aux") ? `${w.slice(0, -3)}al` : w.length > 4 ? w.replace(/[sx]$/, "") : w));

// Cards ({ words: anWords of all their names }) that have every word typed, whole or begun; the words typed next to
// each other in a name ("flexion du genou"): these cards only
function anFind(cards, text) {
  const typed = anWords(text);
  const has = (c, w) => c.words.some((x) => (w.length < 3 ? x === w : x.startsWith(w))) || (w.length > 4 && c.words.join("").includes(w));
  const found = typed.length ? cards.filter((c) => typed.every((w) => has(c, w))) : [];
  const together = found.filter((c) => ` ${c.words.join(" ")}`.includes(` ${typed.join(" ")}`));
  return together.length && typed.length > 1 ? together : found;
}
// --- end of the search ---

// --- colours ---------------------------------------------------------------------------------------------------------

// sRGB <-> OKLCH: lightness, chroma and hue as the eye sees them, to shade a colour of the theme
function anToLch(rgb) {
  const [r, g, b] = rgb.map((c) => { const x = c / 255; return x <= 0.04045 ? x / 12.92 : ((x + 0.055) / 1.055) ** 2.4; });
  const l = Math.cbrt(0.4122214708 * r + 0.5363325363 * g + 0.0514459929 * b);
  const m = Math.cbrt(0.2119034982 * r + 0.6806995451 * g + 0.1073969566 * b);
  const s = Math.cbrt(0.0883024619 * r + 0.2817188376 * g + 0.6299787005 * b);
  const A = 1.9779984951 * l - 2.428592205 * m + 0.4505937099 * s;
  const B = 0.0259040371 * l + 0.7827717662 * m - 0.808675766 * s;
  return [0.2104542553 * l + 0.793617785 * m - 0.0040720468 * s, Math.hypot(A, B), Math.atan2(B, A)];
}

function anFromLch(L, C, H) {
  const at = (c) => {
    const A = c * Math.cos(H);
    const B = c * Math.sin(H);
    const l = (L + 0.3963377774 * A + 0.2158037573 * B) ** 3;
    const m = (L - 0.1055613458 * A - 0.0638541728 * B) ** 3;
    const s = (L - 0.0894841775 * A - 1.291485548 * B) ** 3;
    return [4.0767416621 * l - 3.3077115913 * m + 0.2309699292 * s, -1.2684380046 * l + 2.6097574011 * m - 0.3413193965 * s,
      -0.0041960863 * l - 0.7034186147 * m + 1.707614701 * s];
  };
  let c = C;
  let rgb = at(c);
  while (c > 0.005 && rgb.some((x) => x < -0.002 || x > 1.002)) { c *= 0.92; rgb = at(c); } // back inside the screen colours
  return rgb.map((x) => { const y = Math.min(1, Math.max(0, x)); return 255 * (y <= 0.0031308 ? 12.92 * y : 1.055 * y ** (1 / 2.4) - 0.055); });
}

const anThemeRgb = (name) => {
  const v = getComputedStyle(document.documentElement).getPropertyValue(name).trim();
  return [1, 3, 5].map((i) => parseInt(v.slice(i, i + 2), 16) || 0);
};
const anCss = (rgb) => `rgb(${rgb.map(Math.round).join(", ")})`;

// Two colours for each muscle (origin, insertion), shaded within its group so that neighbours differ
function anPaint() {
  an.palette.clear();
  const members = new Map();
  an.data.muscles.forEach((m) => members.set(m.group, [...(members.get(m.group) || []), m]));
  an.data.groups.forEach((g) => {
    let [L, C, H] = anToLch(anThemeRgb(`--data-${g.color}`));
    L = Math.min(0.74, Math.max(0.5, L));
    C = Math.max(0.075, C);
    g.css = an.natural ? AN_NATURAL.dot : anCss(anFromLch(L, C, H)); // same colour in the list as on the body
    const list = members.get(g.key) || [];
    list.forEach((m, i) => {
      const t = list.length > 1 ? (i % 4) / 3 - 0.5 : 0;
      an.palette.set(m.key, an.natural
        ? { from: AN_NATURAL.from.map((c) => c * (1 + t * 0.12)), to: AN_NATURAL.to.map((c) => c * (1 + t * 0.12)) }
        : { from: anFromLch(L + 0.075 + t * 0.1, C * 0.92, H + 0.16 + t * 0.4), to: anFromLch(L - 0.105 + t * 0.1, C * 1.08, H - 0.16 + t * 0.4) });
    });
  });
  const dark = getComputedStyle(document.documentElement).colorScheme === "dark";
  const [, , accentHue] = anToLch(anThemeRgb("--accent"));
  an.bone = an.natural ? AN_NATURAL.bone : anFromLch(dark ? 0.8 : 0.87, 0.018, accentHue);
  an.veil = dark ? 1.3 : 1.5; // same presence on a dark and on a light background
  an.tones = {
    tendon: an.natural ? AN_NATURAL.tendon : anFromLch(0.94, 0.012, accentHue),
    veil: anFromLch(dark ? 0.8 : 0.52, 0.012, accentHue),
    rim: dark ? anThemeRgb("--accent") : [255, 255, 255],
    sky: dark ? [0.5, 0.52, 0.56] : [0.62, 0.63, 0.66],
    ground: dark ? [0.17, 0.17, 0.19] : [0.27, 0.26, 0.27],
  };
  if (an.view) an.view.colors = an.tones;
  an.tints = null; // objects of the exercises: anatomy_motion.js
  Object.entries({ "--an-short": an.natural ? AN_NATURAL.dot : "var(--data-red)", "--an-long": anCss(AN_STRETCHED[0]) })
    .forEach(([name, colour]) => anId("anatomy").style.setProperty(name, colour)); // bars of In motion
}

// --- what is shown ---------------------------------------------------------------------------------------------------

// Selected card: its other side faded, or hidden when the card is isolated
const anLookChosen = (part, left, paint) => ({ show: left !== an.left && part.mirror ? (an.alone ? 0 : 0.3) : 1, ...paint, glow: 1 });

// Bone next to a selected card: full when the card is attached to it
function anLookBone(part, left, paint, glow) {
  const s = an.selected;
  const allowed = an.show.bone;
  if (s.kind === "nerve") return { show: allowed && !an.alone ? 1 : 0, ...paint, glow };
  const near = s.boneKeys.has(part.key) && (!part.mirror || s.midline || left === an.left);
  return { show: near ? 1 : an.alone || !allowed ? 0 : s.kind === "bone" ? 0.3 : 0.42, ...paint, glow };
}

// Part next to a selected card
function anLookBeside(part, left, paint, glow, card, visible) {
  if (part.kind === "bone") return anLookBone(part, left, paint, glow);
  if (an.alone || card.sheet) return { show: 0, ...paint };
  if (an.selected.kind === "nerve" && an.selected.muscles.includes(part.key)) return { show: visible ? 0.45 : 0, ...paint, glow };
  return { show: visible ? 0.15 * an.veil : 0, ...paint, glow };
}

// Muscle or tendon while the muscles of a movement are lit
function anLookLit(part, paint, glow, card, visible) {
  if (part.kind === "tendon") return { show: visible ? 0.15 * an.veil : 0, ...paint };
  if (an.lit.has(part.key)) return { show: 1, ...paint, glow };
  return { show: visible && !card.sheet ? 0.12 * an.veil : 0, ...paint };
}

// Look of one part of the body, from the state of the window (AnatomyView.setLooks)
function anLook(part, left) {
  const { kind, key } = part;
  if (kind === "skin") return { show: an.show.skin ? 0.5 : 0, from: an.tones.veil };
  const paint = kind === "muscle" ? an.palette.get(key) : { from: { bone: an.bone, nerve: AN_NERVE }[kind] || an.tones.tendon };
  const hovered = an.hover && an.hover.key === key && (an.hover.left === left || !part.mirror);
  const glow = hovered ? 0.55 : 0;
  if (an.selected?.key === key) return anLookChosen(part, left, paint);
  const allowed = an.show[kind];
  if (kind === "nerve") return { show: allowed && !an.alone ? 1 : 0, ...paint, glow };
  const card = an.cards.get(key);
  const visible = allowed && (kind === "bone" || card.layer >= an.depth);
  if (an.selected) return anLookBeside(part, left, paint, glow, card, visible);
  if (an.lit && kind !== "bone") return anLookLit(part, paint, glow, card, visible);
  if (an.show.nerve && kind !== "bone") return { show: visible && !card.sheet ? 0.78 : 0, ...paint, glow }; // coloured glass: the nerves run under them
  return { show: visible ? (card.sheet ? 0.3 : 1) : 0, ...paint, glow };
}

function anRefresh() {
  if (!an.view) return;
  if (anMoving()) { anMotionFrame(); return; } // anatomy_motion.js
  if (an.view.pose) an.view.setPose(null);
  an.view.setLooks(anLook);
}

// Ball around some cards, on one side of the body or both, and the side they are best seen from
function anFrame(cards, left) {
  const balls = [];
  const face = [0, 0, 0];
  cards.forEach((c) => c.parts3d.forEach((p) => {
    const sides = !p.mirror ? [1] : left === null ? [1, -1] : [left ? -1 : 1];
    sides.forEach((s) => {
      balls.push({ centre: [p.centre[0] * s, p.centre[1], p.centre[2]], radius: p.radius });
      face[0] += p.face[0] * s * p.radius;
      face[1] += p.face[1] * p.radius;
      face[2] += p.face[2] * p.radius;
    });
  }));
  if (!balls.length) return null;
  const low = [0, 1, 2].map((i) => Math.min(...balls.map((b) => b.centre[i] - b.radius * 0.9)));
  const high = [0, 1, 2].map((i) => Math.max(...balls.map((b) => b.centre[i] + b.radius * 0.9)));
  const centre = low.map((x, i) => (x + high[i]) / 2);
  const radius = Math.max(45, balls.length === 1 ? balls[0].radius : Math.hypot(...high.map((x, i) => x - low[i])) / 2);
  return { centre, radius, face };
}

function anFlyTo(cards, left, wide = 1.25) {
  if (!an.view) return;
  const f = anFrame(cards, left);
  if (!f) return;
  const flat = Math.hypot(f.face[0], f.face[2]);
  const size = Math.hypot(...f.face);
  const yaw = flat > 0.25 * size ? Math.atan2(f.face[0], f.face[2]) : an.view.camera.yaw;
  const pitch = cards.length === 1 && size ? Math.max(-0.6, Math.min(0.6, Math.asin(f.face[1] / size))) : 0;
  const body = an.view.fitBody();
  const goal = an.view.fit(f.centre, f.radius * wide, yaw, pitch);
  if (goal.distance > body.distance) an.view.flyTo(an.view.fitBody(yaw));
  else an.view.flyTo(goal);
}

function anTurn(yaw) {
  if (!an.view) return;
  if (anMoving()) { anMotionCamera(yaw); return; }
  an.view.flyTo(an.selected ? { ...an.view.camera, yaw, pitch: 0 } : an.view.fitBody(yaw));
}

// --- names on the drawing --------------------------------------------------------------------------------------------

function anTip(found, x, y) {
  const key = found && found.part.kind !== "skin" ? found.part.key : null;
  const same = an.hover && key === an.hover.key && found.left === an.hover.left;
  if (!same && (key || an.hover)) {
    an.hover = key ? { key, left: found.left } : null;
    anRefresh();
  }
  const tip = anId("an-tip");
  tip.hidden = !key;
  if (tip.hidden) return;
  const card = an.cards.get(key);
  tip.textContent = card.kind === "bone" ? anPartName(found.part) : card.name;
  const stage = anId("an-stage");
  tip.style.transform = `translate(${Math.min(x + 14, stage.clientWidth - tip.offsetWidth - 8)}px, ${Math.max(8, y - 30)}px)`;
}

// "proximal phalanx of right big toe" -> "Proximal phalanx of big toe"
const anPartName = (part) => {
  const name = part.name.replace(/\b(right|left) /g, "").replace(/ bone\b/, "").replace(/ \(drawn\)/, "");
  return name[0].toUpperCase() + name.slice(1);
};

// Origin and insertion of the selected muscle, on the drawing
function anLabels() {
  const box = anId("an-labels");
  const card = an.selected;
  const show = card && card.group && an.view;
  const parts = show ? card.parts3d.filter((p) => p.from).sort((a, b) => b.radius - a.radius) : [];
  const points = [];
  if (parts.length) {
    const heads = parts.length <= 3 ? parts : parts.slice(0, 1);
    heads.forEach((p) => points.push(["Origin", p.from]));
    points.push(["Insertion", parts[0].to]);
  }
  while (box.children.length > points.length) box.lastChild.remove();
  while (box.children.length < points.length) box.appendChild(el("span", "an-label"));
  const placed = [];
  points.forEach(([text, p], i) => {
    const node = box.children[i];
    const s = an.left && parts[0].mirror ? -1 : 1;
    const at = an.view.project([p[0] * s, p[1], p[2]]);
    const wide = anId("an-stage").clientWidth;
    const right = at.x < 70 || (at.x >= wide / 2 && at.x < wide - 80); // name on the outer side, inside the drawing
    let y = at.y;
    while (placed.some((q) => q.right === right && Math.abs(q.y - y) < 24)) y += 24;
    placed.push({ right, y });
    node.textContent = text;
    node.classList.toggle("is-left", !right);
    node.style.transform = `translate(${at.x}px, ${y}px)`;
  });
}

// --- side panel ------------------------------------------------------------------------------------------------------

const anGroup = (key) => an.data.groups.find((g) => g.key === key);
const anMove = (key) => an.data.moves.find((m) => m.key === key);
const anMoveName = (m) => (["Foot", "Breathing", "Wrist and hand", "Head"].includes(m.joint) || ["swallowing", "abdominal_pressure", "pelvic_support"].includes(m.key)
  ? m.label : `${m.joint} ${m.label[0].toLowerCase()}${m.label.slice(1)}`);

function anButton(cls, text, onClick) {
  const b = el("button", cls, text);
  b.type = "button";
  b.addEventListener("click", onClick);
  return b;
}

const anDot = (css) => { const d = el("span", "an-dot"); d.style.background = css; return d; };

// Name of a structure in a list: lights it on the drawing when pointed at
function anRow(card, note) {
  const row = anButton("an-row", "", () => anSelect(card.key));
  row.append(el("span", "an-row-name", card.name), el("span", "an-row-note", note));
  const light = (on) => { an.hover = on ? { key: card.key, left: false } : null; anRefresh(); };
  row.addEventListener("pointerenter", () => light(true));
  row.addEventListener("pointerleave", () => light(false));
  return row;
}

const anNote = (c) => (c.group ? AN_LAYERS[c.layer] : c.kind);

function anAtlas(body) {
  const query = anId("an-search").value.trim();
  if (query) {
    const typed = anWords(query).join(" ");
    const rank = (c) => (c.names.some((n) => n === typed) ? 0 : c.names.some((n) => n.startsWith(typed)) ? 1 : 2);
    const found = anFind([...an.cards.values()], query).sort((a, b) => rank(a) - rank(b));
    if (!found.length) body.appendChild(el("p", "load-note", "No structure with this name. Latin and French names work too."));
    found.forEach((c) => body.appendChild(anRow(c, c.group ? anGroup(c.group).label : c.kind)));
    return;
  }
  const fold = (label, css, cards) => {
    const d = el("details", "an-fold");
    const s = el("summary");
    s.append(...(css ? [anDot(css)] : []), el("span", "an-fold-name", label), el("span", "an-row-note", String(cards.length)));
    d.append(s, ...cards.map((c) => anRow(c, anNote(c))));
    d.open = an.openFolds?.has(label);
    d.addEventListener("toggle", () => { an.openFolds = an.openFolds || new Set(); an.openFolds[d.open ? "add" : "delete"](label); });
    body.appendChild(d);
  };
  if (an.lit && !an.move) {
    const p = el("p", "an-from-tab", "Lit: muscles selected in the Strength tab. ");
    p.appendChild(anButton("an-link", "Show the whole body", () => { an.lit = null; anRefresh(); anRender(); }));
    body.appendChild(p);
  }
  [...new Set(an.data.groups.map((g) => g.region))].forEach((region) => {
    body.appendChild(el("h4", "an-region", region));
    an.data.groups.filter((g) => g.region === region)
      .forEach((g) => fold(g.label, g.css, an.data.muscles.filter((m) => m.group === g.key).map((m) => an.cards.get(m.key))));
  });
  body.appendChild(el("h4", "an-region", "Other structures"));
  fold("Tendons and ligaments", null, an.data.tendons.map((t) => an.cards.get(t.key)));
  fold("Bones", null, an.data.bones.map((b) => an.cards.get(b.key)));
  fold("Nerves", null, an.data.nerves.map((n) => an.cards.get(n.key)));
}

function anMovements(body) {
  if (an.move) {
    const m = anMove(an.move);
    const muscles = an.data.muscles.filter((x) => x.moves.includes(an.move)).map((x) => an.cards.get(x.key));
    body.append(anButton("an-link an-back", "‹ All movements", () => anShowMove(null)), el("h3", "an-name", anMoveName(m)));
    body.appendChild(el("p", "an-text", `${muscles.length} muscle${muscles.length > 1 ? "s" : ""}, lit on the body.`));
    muscles.forEach((c) => {
      const row = anRow(c, AN_LAYERS[c.layer]);
      row.prepend(anDot(anGroup(c.group).css));
      body.appendChild(row);
    });
    const against = AN_OPPOSITE[an.move];
    if (against) body.appendChild(anButton("wk-secondary an-against", `Opposite: ${anMoveName(anMove(against))}`, () => anShowMove(against)));
    return;
  }
  body.appendChild(el("p", "an-text", "Pick a movement: the muscles that produce it light up."));
  [...new Set(an.data.moves.map((m) => m.joint))].forEach((joint) => {
    body.appendChild(el("h4", "an-region", joint));
    const chips = el("div", "an-chips");
    an.data.moves.filter((m) => m.joint === joint).forEach((m) => chips.appendChild(anButton("an-chip", m.label, () => anShowMove(m.key))));
    body.appendChild(chips);
  });
}

function anShowMove(key) {
  an.selected = null;
  an.move = key;
  an.tab = "moves";
  an.lit = key ? new Set(an.data.muscles.filter((m) => m.moves.includes(key)).map((m) => m.key)) : null;
  anRefresh();
  anRender();
  if (key) anFlyTo([...an.lit].map((k) => an.cards.get(k)), null, 1.1);
}

// Links to other cards, in a line of text
function anLinks(cards) {
  const span = el("span", "an-links");
  cards.forEach((c, i) => {
    const word = el("span", "an-word"); // the comma stays with its name
    word.append(anButton("an-link", c.name, () => anSelect(c.key)), i < cards.length - 1 ? "," : "");
    span.append(word, " ");
  });
  return span;
}

function anFact(label, content) {
  const row = el("div", "an-fact");
  row.append(el("dt", null, label), el("dd"));
  row.lastChild.append(content);
  return row;
}

// Muscle group, layer and movements of a card
function anCardGroup(body, c) {
  const g = anGroup(c.group);
  const tag = el("p", "an-tag");
  tag.append(anDot(g.css), `${g.label} · ${AN_LAYERS[c.layer]} layer`);
  body.appendChild(tag);
  const chips = el("div", "an-chips");
  c.moves.forEach((k) => {
    const b = anButton("an-chip", anMoveName(anMove(k)), () => anShowMove(k));
    b.title = "Every muscle of this movement";
    chips.appendChild(b);
  });
  body.appendChild(chips);
}

// Phases of the running stride where the muscle works most
function anCardStride(body, c) {
  const strip = el("div", "an-stride");
  strip.setAttribute("role", "img");
  strip.setAttribute("aria-label", `Works most at: ${c.stride.map((k) => an.data.stride.find((s) => s.key === k).label).join(", ")}`);
  an.data.stride.forEach((s) => {
    const cell = el("span", c.stride.includes(s.key) ? "is-on" : null, s.label);
    strip.appendChild(cell);
  });
  body.appendChild(strip);
}

function anFibreFacts(facts, { length_cm: length, area_cm2: area }) {
  facts.append(anFact("Fibres", `${length.toFixed(1)} cm long: ${length >= 12 ? "range and speed" : length <= 6 ? "little shortening" : "medium range"}`),
    anFact("Section", `${area.toFixed(1)} cm²: ${area >= 18 ? "high force" : area <= 6 ? "low force" : "medium force"}`));
}

function anMuscleFacts(facts, c) {
  const nerves = an.data.nerves.filter((n) => n.muscles.includes(c.key)).map((n) => an.cards.get(n.key));
  const nerve = el("span", null, c.nerve);
  if (nerves.length) nerve.append(" · See ", anLinks(nerves));
  facts.append(anFact("Origin", c.origin), anFact("Insertion", c.insertion), anFact("Nerve", nerve));
  if (c.fibres) anFibreFacts(facts, c.fibres);
  const main = c.moves[0];
  const others = (k) => an.data.muscles.filter((m) => m.key !== c.key && m.moves.includes(k)).slice(0, 6).map((m) => an.cards.get(m.key));
  const helpers = others(main);
  const against = AN_OPPOSITE[main] ? others(AN_OPPOSITE[main]) : [];
  const forMove = (k, list) => { const s = anLinks(list); s.prepend(el("span", "an-for", `${anMoveName(anMove(k))}: `)); return s; };
  if (helpers.length) facts.append(anFact("Works with", forMove(main, helpers)));
  if (against.length) facts.append(anFact("Against", forMove(AN_OPPOSITE[main], against)));
}

function anNerveFacts(facts, c) {
  facts.append(anFact("Roots", c.roots));
  if (c.muscles.length) facts.append(anFact("Commands", anLinks(c.muscles.map((k) => an.cards.get(k)))));
  if (c.feels) facts.append(anFact("Feels", c.feels));
}

function anBoneFacts(facts, c) {
  const on = (field) => an.data.muscles.filter((m) => m[field].includes(c.key)).map((m) => an.cards.get(m.key));
  const [from, to] = [on("from_bones"), on("to_bones")];
  if (from.length) facts.append(anFact("Origin of", anLinks(from)));
  if (to.length) facts.append(anFact("Insertion of", anLinks(to)));
}

function anCardActions(c) {
  const actions = el("div", "an-actions");
  if (an.view) {
    const alone = anButton("wk-secondary", an.alone ? "Show the rest" : "Isolate", () => { an.alone = !an.alone; anRefresh(); anRender(); });
    alone.setAttribute("aria-pressed", String(an.alone));
    actions.append(alone, anButton("wk-secondary", an.left ? "Right side" : "Left side", () => anSelect(c.key, !an.left)));
    if (c.parts3d.every((p) => !p.mirror)) actions.lastChild.remove();
  }
  if (c.picker) actions.appendChild(anButton("wk-secondary", "Exercises", () => anExercises(c.picker)));
  return actions;
}

function anCard(body) {
  const c = an.selected;
  const back = an.tab === "motion" ? `‹ ${anMotionName()}` : an.move ? `‹ ${anMoveName(anMove(an.move))}` : "‹ List";
  body.append(anButton("an-link an-back", back, () => anSelect(null)), el("h3", "an-name", c.name));
  const sub = el("p", "an-latin");
  sub.append(el("em", null, c.latin));
  body.appendChild(sub);
  if (c.group) anCardGroup(body, c);
  body.append(el("h4", "an-head-line", c.kind === "nerve" ? "Course and role" : "Biomechanics"), el("p", "an-text", c.mechanics));
  if (c.running) body.append(el("h4", "an-head-line", "In running"), el("p", "an-text", c.running));
  if (c.stride?.length) anCardStride(body, c);
  const facts = el("dl", "an-facts");
  if (c.group) anMuscleFacts(facts, c);
  else if (c.kind === "nerve") anNerveFacts(facts, c);
  else if (c.kind === "bone") anBoneFacts(facts, c);
  else if (c.bones.length) facts.append(anFact("Bones", anLinks(c.bones.map((k) => an.cards.get(k)))));
  if (facts.children.length) body.appendChild(facts);
  const actions = anCardActions(c);
  if (actions.children.length) body.appendChild(actions);
}

// Card of a structure; null: back to the list. The camera only moves towards something.
function anSelect(key, left = false) {
  const before = an.selected;
  an.selected = key ? an.cards.get(key) : null;
  an.left = left;
  if (!key || before?.key !== key) an.alone = false;
  an.hover = null;
  anId("an-tip").hidden = true;
  anRefresh();
  anRender();
  if (anMoving()) anMotionCamera();
  if (!an.selected || !an.view) return;
  anFlyTo([an.selected], left);
  if (an.selected.group) an.view.showPull();
}

// Muscle of the Strength tab that covers the selected one: back to the tab, its exercises listed
function anExercises(picker) {
  stSelected = new Set([picker]);
  stViewChosen = false;
  stRefreshSelection();
  stLoadSuggestions();
  anClose();
}

function anRender() {
  if (!an.ready) return; // still loading
  document.querySelectorAll("#an-tabs button").forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.tab === an.tab)));
  anId("an-search-box").hidden = an.tab !== "atlas" || Boolean(an.selected);
  if (an.tab !== "motion" || an.selected) an.choose = null;
  const body = anId("an-panel");
  const top = body.scrollTop;
  body.classList.toggle("an-choosing", Boolean(an.choose));
  const place = an.selected ? "card" : an.tab;
  document.querySelector(".an-tools").hidden = anMoving();
  body.replaceChildren();
  if (an.selected) anCard(body);
  else if (an.tab === "atlas") anAtlas(body);
  else if (an.tab === "motion") anMotionPanel(body);
  else anMovements(body);
  an.scrolls = an.scrolls || {};
  if (an.place !== undefined) an.scrolls[an.place] = top;
  body.scrollTop = place === "card" ? 0 : an.scrolls[place] || 0;
  an.place = place;
  scrollCueUpdate(body);
  if (an.view) anLabels();
}

function anSetTab(tab) {
  if (tab === "motion") { anShowMotion(); return; } // anatomy_motion.js
  an.tab = tab;
  an.selected = null;
  an.move = null;
  an.lit = null;
  const moved = Boolean(an.view?.pose);
  anRefresh();
  anRender();
  if (moved) an.view.flyTo(an.view.fitBody(0));
}

// --- window ----------------------------------------------------------------------------------------------------------

function anSetDepth(depth) {
  an.depth = depth;
  document.querySelectorAll("#an-depth button").forEach((b) => b.setAttribute("aria-pressed", String(Number(b.dataset.depth) === depth)));
}

function anSyncTools() {
  document.querySelectorAll("#an-kinds input").forEach((i) => { i.checked = an.show[i.value]; });
  document.querySelectorAll("#an-colors button").forEach((b) => b.setAttribute("aria-pressed", String((b.dataset.colors === "natural") === an.natural)));
}

function anListen() {
  anId("an-close").addEventListener("click", anClose);
  anId("an-search").addEventListener("input", () => { an.scrolls = {}; anRender(); });
  anId("an-search").addEventListener("keydown", (e) => { if (e.key === "Enter") anId("an-panel").querySelector(".an-row")?.click(); });
  document.querySelectorAll("#an-tabs button").forEach((b) => b.addEventListener("click", () => anSetTab(b.dataset.tab)));
  document.querySelectorAll("#an-depth button").forEach((b) => b.addEventListener("click", () => { anSetDepth(Number(b.dataset.depth)); anRefresh(); }));
  document.querySelectorAll("#an-kinds input").forEach((i) => i.addEventListener("change", () => { an.show[i.value] = i.checked; anRefresh(); }));
  document.querySelectorAll("#an-colors button").forEach((b) => b.addEventListener("click", () => {
    an.natural = b.dataset.colors === "natural";
    localStorage.setItem("anatomy-colors", b.dataset.colors);
    anSyncTools();
    anPaint();
    anRefresh();
    anRender();
    anRedraw();
  }));
  document.querySelectorAll("#an-views button").forEach((b) => b.addEventListener("click", () => {
    if (b.dataset.yaw) anTurn(Number(b.dataset.yaw) * Math.PI / 180);
    else if (b.dataset.zoom) an.view?.zoom(Number(b.dataset.zoom));
    else if (anMoving()) anMotionCamera();
    else an.view?.flyTo(an.view.fitBody(0));
  }));
  // on the page, before its other shortcuts: the row clicked is replaced by a card, so the focus leaves the window
  document.addEventListener("keydown", anKey, true);
  // theme or colour set changed while the window is open
  new MutationObserver(() => { if (an.data && !anId("anatomy").hidden) { anPaint(); anRefresh(); anRender(); } })
    .observe(document.documentElement, { attributes: true, attributeFilter: ["data-theme", "data-accent"] });
}

function anKey(e) {
  if (anId("anatomy").hidden || document.querySelector("dialog[open]")) return;
  if (e.key === "Escape") {
    if (document.querySelector(".ib-pinned")) return; // the bubble closes first (tooltip.js)
    e.stopPropagation();
    if (an.selected) anSelect(null);
    else if (an.move) anShowMove(null);
    else if (an.choose) anChoose(false);
    else anClose();
    return;
  }
  if (e.target.matches("input, select")) return;
  if (e.target !== anId("an-canvas") || !an.view) return;
  const act = {
    ArrowLeft: () => an.view.rotate(-0.16, 0), ArrowRight: () => an.view.rotate(0.16, 0), ArrowUp: () => an.view.rotate(0, 0.12),
    ArrowDown: () => an.view.rotate(0, -0.12), "+": () => an.view.zoom(0.85), "-": () => an.view.zoom(1.18), Home: () => an.view.flyTo(an.view.fitBody(0)),
  }[e.key];
  if (act) { e.preventDefault(); act(); }
}

// Cards and shapes, read once: window, and pictures of the exercises (anatomy_motion.js)
async function anRead() {
  const get = async (url, as) => {
    const r = await fetch(url);
    if (!r.ok) throw new Error(`HTTP ${r.status}`);
    return r[as]();
  };
  const [data, header, buffer] = await Promise.all([get("/api/strength/anatomy", "json"), get("/static/anatomy/body.json", "json"),
    get("/static/anatomy/body.bin", "arrayBuffer")]);
  an.data = data;
  [...data.muscles, ...data.tendons, ...data.bones, ...data.nerves].forEach((c) => {
    const extra = c.group ? `${anGroup(c.group).label} ${c.moves.map((k) => anMoveName(anMove(k))).join(" ")}` : c.kind;
    an.cards.set(c.key, {
      ...c,
      words: anWords(`${c.name} ${c.latin} ${c.french} ${extra}`),
      names: [c.name, c.latin, ...c.french.split(",")].map((n) => anWords(n).join(" ")), // best answers first
      parts3d: header.parts.filter((p) => p.key === c.key),
      boneKeys: new Set(c.group ? [...c.from_bones, ...c.to_bones] : c.bones),
    });
  });
  return [header, buffer];
}

let anReading = null; // shared by the readers that come before its end
function anShapes() {
  anReading ??= anRead().catch((e) => { anReading = null; throw e; });
  return anReading;
}

async function anLoad() {
  const [header, buffer] = await anShapes();
  an.ready = true;
  try {
    an.view = new AnatomyView(anId("an-canvas"), header, buffer, {
      onHover: anTip,
      onTick: anPlay,
      onPick: (found) => {
        const key = found && found.part.kind !== "skin" ? found.part.key : null;
        if (key || an.selected) anSelect(key, Boolean(found?.left && found.part.mirror));
      },
      onFrame: anLabels,
    });
  } catch (e) {
    anId("an-no3d").hidden = false;
    anId("an-no3d").textContent = `3D view unavailable (${e.message}). The cards remain usable.`;
  }
}

function anClose() {
  anId("anatomy").hidden = true;
  if (an.view) an.view.stopped = true;
  an.opener?.focus();
}

let anLoading = null; // first load, shared by the openings that come before its end
let anListening = false;

// Opened from the Strength tab: the muscles selected there are lit, or the exercise given moves
async function anOpen(exercise = null) {
  const box = anId("anatomy");
  an.opener = document.activeElement;
  box.hidden = false;
  if (!anListening) {
    anListening = true;
    box.querySelector(".an-tools").open = anId("an-stage").clientWidth > 560; // would cover the body
    an.natural = localStorage.getItem("anatomy-colors") === "natural";
    anListen();
    anSyncTools();
  }
  if (!an.ready) { // the cards may be read already, for the pictures of the exercises
    anId("an-panel").replaceChildren(el("p", "load-note", "Loading the body…"));
    anLoading ??= anLoad();
    try {
      await anLoading;
    } catch (e) {
      anLoading = null; // asked again at the next opening
      anId("an-panel").replaceChildren(el("p", "load-note", `3D anatomy unavailable (${e.message}).`));
      return;
    }
    if (box.hidden) { // closed meanwhile
      if (an.view) an.view.stopped = true;
      return;
    }
    if (an.view) { an.view.camera = an.view.fitBody(0.35); }
  }
  if (an.view) an.view.stopped = false;
  an.tab = "atlas";
  an.selected = null;
  an.move = null;
  const chosen = an.data.muscles.filter((m) => m.picker && stSelected.has(m.picker)).map((m) => m.key);
  an.lit = chosen.length ? new Set(chosen) : null;
  anPaint();
  if (exercise && an.view) {
    anShowMotion({ ex: an.data.exercises.find((x) => x.id === exercise.id) });
    return;
  }
  anRefresh();
  anRender();
  if (an.view) {
    if (an.lit) anFlyTo(chosen.map((k) => an.cards.get(k)), null, 1.15);
    else an.view.flyTo(an.view.fitBody(0));
  }
  anId("an-search").focus({ preventScroll: true });
}
