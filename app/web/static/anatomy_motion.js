// 3D body in movement (anatomy.js, loaded with it): pictures of the strength exercises, and the In motion part of the
// window: sports and exercises, one menu whether it is opened from the window or from an exercise of the Strength tab.
// Postures: body_motions.js. The skin is transparent, the working muscles solid. `el()`: performance.js.

// --- look: skin and bones quiet, working muscles in colour, the stronger the more they work -----------------------------

const anBlend = (a, b, k) => a.map((x, i) => x + (b[i] - x) * k);

// level(part, left) -> 1 working or short (red) to -1 stretched (blue), 0 quiet; undefined: muscle not shown
function anMotionLook(level) {
  const quiet = anBlend(an.tones.veil, an.bone, 0.55);
  const [red, blue] = [anWorkColors(), AN_STRETCHED];
  return (part, left) => {
    if (part.kind === "skin") return { show: 0.5, from: an.tones.veil };
    if (part.kind === "bone") return { show: 1, from: an.bone };
    if (part.kind === "tendon" || part.kind === "nerve") return { show: 0 };
    const k = level(part, left);
    if (k === undefined) return { show: 0 };
    const [from, to] = k < 0 ? blue : red;
    const strong = Math.abs(k);
    return { show: 1, from: anBlend(quiet, from, strong), to: anBlend(quiet, to, strong), glow: 0.6 * strong };
  };
}

// One hue of the theme, or the natural one: light at the origin, deep at the insertion
function anWorkColors() {
  if (an.natural) return [AN_NATURAL.from, AN_NATURAL.to];
  const [L, C, H] = anToLch(anThemeRgb("--data-red"));
  const l = Math.min(0.68, Math.max(0.56, L));
  return [anFromLch(l + 0.05, Math.max(0.15, C), H + 0.12), anFromLch(l - 0.07, Math.max(0.15, C), H - 0.06)];
}

const AN_THING_TONES = () => {
  const dark = getComputedStyle(document.documentElement).colorScheme === "dark";
  const accent = anThemeRgb("--accent");
  const grey = (l) => anFromLch(l, 0.012, anToLch(accent)[2]);
  const tones = { wood: grey(dark ? 0.6 : 0.8), steel: grey(dark ? 0.7 : 0.52), wall: grey(dark ? 0.36 : 0.9), ground: grey(dark ? 0.36 : 0.88), mark: grey(dark ? 0.5 : 0.76), band: accent };
  return { ...Object.fromEntries(Object.entries(tones).map(([k, v]) => [k, [...v.map((x) => x / 255), 1]])), water: [...anThemeRgb("--data-blue").map((x) => x / 255), 0.28] };
};
const anThings = (things, tones) => things.map(([mesh, tone]) => ({ mesh, tint: tones[tone] }));

// Work of the muscles of an exercise: 1 main, 0.45 helper; on the working side only for the one-sided ones
function anExerciseLevel(ex) {
  const side = MO_EXERCISES[ex.id].side;
  return (part, left) => {
    const picker = an.cards.get(part.key).picker;
    const k = ex.primary.includes(picker) ? 1 : ex.secondary.includes(picker) ? 0.45 : undefined;
    const limb = part.centre[1] < 900 || Math.abs(part.centre[0]) > 120;
    return k !== undefined && side && limb && (side === "left") !== left ? undefined : k;
  };
}

const anDegrees = ([yaw, pitch]) => [(yaw * Math.PI) / 180, (pitch * Math.PI) / 180];

// --- pictures of the exercises ----------------------------------------------------------------------------------------

const AN_PICTURE = 340; // height drawn, px: twice the one shown
let anStudio = null; // view out of the page: one body for all the pictures
const anPictures = new Map(); // canvases on the page -> exercise

async function anDraw(ex, canvases) {
  const [header, buffer] = await anShapes();
  if (!anStudio) {
    anStudio = new AnatomyView(document.createElement("canvas"), header, buffer);
    anStudio.fixed = true;
    anStudio.stopped = true; // drawn on request only
  }
  anPaint();
  anStudio.colors = an.tones;
  const pictures = moExercise(ex.id);
  const tones = AN_THING_TONES();
  anStudio.setLooks(anMotionLook(anExerciseLevel(ex)), false);
  const places = pictures.flatMap((p) => [...poseEnds(p.body), ...p.things.filter(([, tone]) => tone === "steel" || tone === "wood").flatMap(([mesh]) => anSpots(mesh))]);
  const view = anDegrees(MO_EXERCISES[ex.id].view);
  const [w, h] = anStudio.fitPlaces(places, ...view, 70).size; // pictures cut to the exercise, all at the same height
  const wide = Math.round(AN_PICTURE * Math.min(1.75, Math.max(0.62, w / h)));
  [anStudio.canvas.width, anStudio.canvas.height] = [wide, AN_PICTURE];
  anStudio.camera = anStudio.fitPlaces(places, ...view, 70);
  pictures.forEach((p, i) => {
    [canvases[i].width, canvases[i].height] = [wide, AN_PICTURE];
    anStudio.setPose(p.body, anThings(p.things, tones));
    anStudio.picture(canvases[i]);
  });
}

const anSpots = (mesh) => Array.from({ length: mesh.length / 6 }, (_, i) => mesh.slice(i * 6, i * 6 + 3));

// Pictures of an exercise with their names, drawn as soon as the body is read
function anExercisePictures(ex) {
  const box = el("div", "an-pictures");
  const canvases = moExercise(ex.id).map((p) => {
    const figure = el("figure");
    const canvas = el("canvas");
    canvas.setAttribute("role", "img");
    canvas.setAttribute("aria-label", `${ex.name}${p.name ? `: ${p.name.toLowerCase()}` : ""}`);
    figure.append(canvas, el("figcaption", null, p.name));
    box.appendChild(figure);
    return canvas;
  });
  anPictures.set(canvases, ex);
  return anDraw(ex, canvases).then(() => {
    const names = el("p", "an-picture-key");
    [["main muscles", ex.primary], ["helpers", ex.secondary]].forEach(([text, keys], i) => { if (keys.length) names.append(anDot(anWorkCss(i)), text); });
    return [box, names];
  });
}

// Theme or colours changed: pictures on the page drawn again
const anRedraw = () => anPictures.forEach((ex, canvases) => {
  if (canvases[0].isConnected) anDraw(ex, canvases);
  else anPictures.delete(canvases);
});
new MutationObserver(anRedraw).observe(document.documentElement, { attributes: true, attributeFilter: ["data-theme", "data-accent"] });

// --- Motion part of the window ----------------------------------------------------------------------------------------

// an.motion: { sport } or { ex }, t (0 to 1), playing, still (position held: nothing moves), work of the muscles of a sport
const anMoving = () => an.tab === "motion" && !an.selected && Boolean(an.view);
const anMotionName = () => (an.motion.ex ? an.motion.ex.name : MO_SPORTS[an.motion.sport].label);
const AN_SLOW = 4; // sports are shown this many times slower than they are

// The only way in: tab, menu, exercise of the Strength tab. The movement starts from its beginning and plays; its panel is built
// before its first posture, so that the marks of the panel (anMotionMark) are always those of the movement drawn.
function anShowMotion({ sport, ex } = an.motion || { sport: "run" }) {
  const still = Boolean(ex) && MO_EXERCISES[ex.id].poses.length === 1;
  const quiet = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  an.motion = { sport, ex, t: 0, still, playing: !quiet && !still, work: sport && moWork(sport, an.data.muscles) };
  an.lastMotion = { ...an.lastMotion, [ex ? "ex" : "sport"]: ex || sport };
  Object.assign(an, { tab: "motion", selected: null, move: null, lit: null, choose: null });
  const focused = document.activeElement?.id;
  anRender();
  anId("an-panel").scrollTop = 0;
  if (focused?.startsWith("an-pick")) anId(focused)?.focus(); // the menu was built again: the keyboard goes on from there
  anRefresh();
  if (an.view) anMotionCamera();
}

// Lengths of the muscles shown, through the movement (body_muscles.js); measured once for each movement
function anStretch() {
  const m = an.motion;
  const key = m.ex ? m.ex.id : `sport ${m.sport}`;
  an.stretches ??= new Map();
  if (!an.stretches.has(key)) {
    const { header, data, shares, parts } = an.view;
    an.paths ??= musclePaths(header, data, shares ?? bodyShares(header, data.place, data.surface), an.data.muscles);
    const used = m.ex ? [...m.ex.primary, ...m.ex.secondary] : null;
    const shown = parts.filter((p) => p.kind === "muscle" && (used ? used.includes(an.cards.get(p.key).picker) : m.work[p.key]));
    an.stretches.set(key, muscleStretch(an.paths, shown, (t) => (m.ex ? moRepetition(m.ex.id, t) : MO_SPORTS[m.sport].frame(t)).body));
  }
  return an.stretches.get(key);
}

// Relative length on the posed mesh. Fade out small excursions caused by skinning.
function anTone(part, left, t, steady) {
  const s = anStretch().get(part)?.[left && part.mirror ? 1 : 0];
  return s ? muscleTone(s.tones, t) * s.moves + steady * (1 - s.moves) : steady;
}

// A working muscle can still be long. Use the same activity windows on the body and in the bars.
function anSportTone(part, left, t) {
  const works = moLevel(an.motion.work[part.key], t + (left && part.mirror ? 0.5 : 0));
  if (works === 1) return 1;
  const stretch = Math.min(0, anTone(part, left, t, 0));
  return works + (1 - works) * 0.55 * stretch;
}

function anMotionLevel() {
  const m = an.motion;
  if (m.ex) {
    const level = anExerciseLevel(m.ex);
    return (part, left) => { const k = level(part, left); return k && !m.still ? k * anTone(part, left, m.t, 1) : k; };
  }
  return (part, left) => m.work[part.key] ? anSportTone(part, left, m.t) : undefined;
}

// Posture, objects and muscles of the present time
function anMotionFrame() {
  const m = an.motion;
  const { body, things } = m.ex ? moRepetition(m.ex.id, m.t) : MO_SPORTS[m.sport].frame(m.t);
  an.tints ??= AN_THING_TONES();
  an.view.setLooks(anMotionLook(anMotionLevel()), false);
  an.view.setPose(body, anThings(things, an.tints));
  anMotionMark();
}

// Called at each frame drawn: next time of the movement
function anPlay(ms) {
  if (!anMoving() || !an.motion.playing) return false;
  const m = an.motion;
  m.t = (m.t + ms / 1000 / (m.ex ? MO_REP : MO_SPORTS[m.sport].seconds * AN_SLOW)) % 1;
  anMotionFrame();
  return true;
}

function anMotionCamera(yaw = null) {
  const m = an.motion;
  const [turn, height] = anDegrees(m.ex ? MO_EXERCISES[m.ex.id].view : MO_SPORTS[m.sport].view);
  const frames = m.ex ? moExercise(m.ex.id) : [0, 0.25, 0.5, 0.75].map((t) => MO_SPORTS[m.sport].frame(t));
  an.view.resize();
  const goal = an.view.fitPlaces(frames.flatMap((f) => poseEnds(f.body)), yaw ?? turn, yaw === null ? height : 0, 190);
  an.view.flyTo(goal);
}

function anMotionPlay(playing) {
  an.motion.playing = playing;
  const button = anId("an-play");
  button?.replaceChildren(signIcon(playing ? "pause" : "play"));
  ["title", "aria-label"].forEach((name) => button?.setAttribute(name, playing ? "Pause" : "Play"));
  an.view.draw();
}

// Present time on the panel: line on the bars, phase
function anMotionMark() {
  const list = anId("an-work");
  if (!list || !an.motion.sport) return;
  const t = an.motion.t;
  list.style.setProperty("--t", `${(t * 100).toFixed(1)}%`);
  const now = MO_SPORTS[an.motion.sport].phases.findIndex(([, a, b]) => (t >= a && t < b) || t + 1 < b);
  if (String(now) === list.dataset.phase) return;
  list.dataset.phase = now;
  document.querySelectorAll("#an-phases button").forEach((b, i) => b.classList.toggle("is-on", i === now));
}

// Play or pause, on the right of the menu; a position held has nothing to play
function anMotionTools() {
  if (an.motion.still) return "";
  const play = anButton("wk-icon", "", () => anMotionPlay(!an.motion.playing));
  play.id = "an-play";
  return play;
}

// Sports or exercises, then which one
function anMotionMenu() {
  const m = an.motion;
  const kinds = el("div", "pu-tabs an-what");
  kinds.setAttribute("role", "group");
  kinds.setAttribute("aria-label", "What moves");
  [["sports", "Sports", !m.ex, () => ({ sport: an.lastMotion.sport || "run" })], ["exercises", "Exercises", Boolean(m.ex), () => ({ ex: an.lastMotion.ex || an.data.exercises[0] })]].forEach(([key, label, on, next]) => {
    const b = anButton("pu-tab", label, () => anShowMotion(next()));
    b.id = `an-pick-${key}`;
    b.setAttribute("aria-pressed", String(on));
    kinds.appendChild(b);
  });
  return [kinds, m.ex ? anExerciseMenu(m.ex) : anSportMenu(m.sport), an.choose || m.still ? "" : anToneKey()];
}

// Only sports have a timeline of muscle activity.
function anToneKey() {
  const key = el("p", "an-tone-key");
  key.title = an.motion.sport ? "Red during estimated work, blue when long outside that phase"
    : "Relative length in this exercise. Muscles working at a steady length stay red.";
  key.append("longer", el("i"), an.motion.sport ? "at work" : "shorter");
  return key;
}

const anToneCss = (k) => `color-mix(in oklab, var(${k < 0 ? "--an-long" : "--an-short"}) ${Math.round(Math.abs(k) * 100)}%, var(--an-mid))`;
// Colours of a muscle between two moments of the cycle, as a gradient
function anToneGradient(key, from, to) {
  const parts = an.cards.get(key).parts3d;
  const steps = Math.max(2, Math.ceil((to - from) * 64));
  const tone = (t) => parts.reduce((sum, p) => sum + anSportTone(p, false, t), 0) / parts.length;
  return `linear-gradient(90deg, ${Array.from({ length: steps + 1 }, (_, i) => anToneCss(tone(from + ((to - from) * i) / steps))).join(", ")})`;
}

function anSportMenu(sport) {
  const row = el("div", "an-pick");
  const menu = el("select");
  menu.id = "an-pick-sport";
  menu.setAttribute("aria-label", "Sport");
  Object.entries(MO_SPORTS).forEach(([key, s]) => menu.appendChild(new Option(s.label, key, false, key === sport)));
  menu.addEventListener("change", () => anShowMotion({ sport: menu.value }));
  row.append(menu, anMotionTools());
  return row;
}

// The exercise shown: a click on its name opens the list of all of them; the one before, the one after
function anExerciseMenu(ex) {
  const all = an.data.exercises;
  const now = all.findIndex((x) => x.id === ex.id);
  const row = el("div", "an-pick");
  const name = anButton("an-pick-name", "", () => anChoose(!an.choose));
  name.id = "an-pick-exercise";
  name.title = "All the exercises";
  name.setAttribute("aria-expanded", String(Boolean(an.choose)));
  name.append(el("span", null, ex.name), textIcon("chevron"));
  const step = (icon, id, title, by) => {
    const b = anButton("wk-icon", "", () => anShowMotion({ ex: all[(now + by + all.length) % all.length] }));
    b.append(signIcon(icon));
    Object.assign(b, { id, title });
    b.setAttribute("aria-label", title);
    return b;
  };
  row.append(step("before", "an-pick-before", "Previous exercise", -1), name, step("after", "an-pick-after", "Next exercise", 1), anMotionTools());
  return row;
}

// List of the exercises, in place of the text of the one shown: it scrolls inside the panel, the search stays above it
function anChoose(open) {
  an.choose = open ? { query: "" } : null;
  anRender();
  anId(open ? "an-pick-search" : "an-pick-exercise")?.focus({ preventScroll: true });
}

// Exercises whose name has the text typed, then those found by muscle, part of the body, equipment or French word
function anFindExercises(text) {
  an.finds ??= an.data.exercises.map((ex) => ({ ex, name: anWords(ex.name).join(" "),
    words: [...anWords([ex.name, ex.zone_label, ...ex.primary_labels, ...ex.equipment_labels, ex.french].join(" ")),
      ...an.data.muscles.filter((m) => ex.primary.includes(m.picker)).flatMap((m) => an.cards.get(m.key).words)] }));
  const typed = anWords(text).join(" ");
  return [...new Set([...an.finds.filter((x) => typed && x.name.includes(typed)), ...anFind(an.finds, text)])].map((x) => x.ex);
}

function anExerciseList(shown) {
  const search = el("input", "an-pick-search");
  Object.assign(search, { type: "search", id: "an-pick-search", placeholder: "Search: name, muscle, equipment", value: an.choose.query, autocomplete: "off" });
  search.setAttribute("aria-label", "Search an exercise");
  const list = el("div", "an-pick-list scroll-cue");
  const row = (ex, note) => {
    const b = anButton("an-row", "", () => { anShowMotion({ ex }); anId("an-pick-exercise").focus({ preventScroll: true }); });
    b.append(el("span", "an-row-name", ex.name), el("span", "an-row-note", note));
    if (ex.id === shown.id) b.setAttribute("aria-current", "true");
    return b;
  };
  const fill = () => {
    an.choose.query = search.value.trim();
    const all = an.data.exercises;
    const found = an.choose.query ? anFindExercises(an.choose.query) : null;
    list.replaceChildren(...(found ? found.map((ex) => row(ex, ex.zone_label))
      : [...new Set(all.map((x) => x.zone_label))].flatMap((zone) => [el("h4", "an-region", zone), ...all.filter((x) => x.zone_label === zone).map((ex) => row(ex, ""))])));
    if (found && !found.length) list.append(el("p", "load-note", "No exercise found. A muscle or French names work too."));
    list.scrollTop = 0;
    scrollCueUpdate(list);
  };
  search.addEventListener("input", fill);
  list.addEventListener("scroll", () => scrollCueUpdate(list), { passive: true });
  // Enter: the first one; arrows: from the search to the rows, one after the other
  search.addEventListener("keydown", (e) => { if (e.key === "Enter") list.querySelector(".an-row")?.click(); });
  [search, list].forEach((x) => x.addEventListener("keydown", (e) => {
    const by = { ArrowDown: 1, ArrowUp: -1 }[e.key];
    if (!by) return;
    e.preventDefault();
    const stops = [search, ...list.querySelectorAll(".an-row")];
    stops[stops.indexOf(document.activeElement) + by]?.focus();
  }));
  fill();
  requestAnimationFrame(() => { // once in the page: the exercise shown in the middle of the list
    const now = list.querySelector("[aria-current]");
    if (now && !an.choose?.query) list.scrollTop = now.offsetTop - list.offsetTop - list.clientHeight / 2;
    scrollCueUpdate(list);
  });
  return [search, list];
}

// A work interval can start before 0 or end after 1. Show both pieces on the right-side timeline.
function anWorkSegments(windows) {
  return windows.flatMap(([a, b]) => [-1, 0, 1].map((offset) => [Math.max(0, a + offset), Math.min(1, b + offset)]))
    .filter(([x, y]) => y > x);
}

function anSportPanel(body) {
  const m = an.motion;
  body.append(...anMotionMenu());
  const phases = el("div", "an-stride an-phases");
  phases.id = "an-phases";
  MO_SPORTS[m.sport].phases.forEach(([name, a, b]) => {
    const button = anButton(null, name, () => { m.t = ((a + b) / 2) % 1; anMotionPlay(false); anMotionFrame(); });
    button.title = "Stop at this moment";
    phases.appendChild(button);
  });
  body.append(phases, el("p", "an-text an-note", `${AN_SLOW} times slower than real. Right side; left: half a cycle later. Thick bar: at work.`));
  const list = el("div", "an-work");
  list.id = "an-work";
  const first = (key) => m.work[key][0][0];
  Object.keys(m.work).sort((a, b) => first(a) - first(b)).forEach((key) => {
    const row = anRow(an.cards.get(key), "");
    const bar = el("span", "an-bar");
    bar.style.backgroundImage = anToneGradient(key, 0, 1);
    anWorkSegments(m.work[key]).forEach(([x, y]) => {
      const part = el("i");
      part.style.left = `${x * 100}%`;
      part.style.width = `${(y - x) * 100}%`;
      part.style.backgroundImage = anToneGradient(key, x, y);
      bar.appendChild(part);
    });
    row.appendChild(bar);
    list.appendChild(row);
  });
  body.appendChild(list);
}

function anExercisePanel(body) {
  const { ex } = an.motion;
  if (an.choose) { body.append(...anMotionMenu(), ...anExerciseList(ex)); return; }
  body.append(...anMotionMenu(), an.motion.still ? el("p", "an-text an-note", "Position to hold: nothing moves.") : "", el("h4", "an-head-line", "Dose"), el("p", "an-text", ex.dose), el("h4", "an-head-line", "How"), el("p", "an-text", ex.cues), el("h4", "an-head-line", "For running"), el("p", "an-text", ex.running));
  [["Main muscles", ex.primary], ["Helpers (paler)", ex.secondary]].forEach(([title, keys]) => {
    const cards = an.data.muscles.filter((m) => keys.includes(m.picker)).map((m) => an.cards.get(m.key));
    if (!cards.length) return;
    body.append(el("h4", "an-head-line", title), anLinks(cards));
  });
}

function anMotionPanel(body) {
  if (!an.view) { body.appendChild(el("p", "an-text", "Needs the 3D view.")); return; }
  if (an.motion.ex) anExercisePanel(body);
  else anSportPanel(body);
  if (anId("an-play")) anMotionPlay(an.motion.playing);
  anMotionMark();
}

// Colours of the main (0) and helping (1) muscles, for the captions
const anWorkCss = (i) => anCss(i ? anBlend(anBlend(an.tones.veil, an.bone, 0.55), anWorkColors()[0], 0.45) : anWorkColors()[0]);
new MutationObserver(() => { an.tints = null; }).observe(document.documentElement, { attributes: true, attributeFilter: ["data-theme", "data-accent"] });
