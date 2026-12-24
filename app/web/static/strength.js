// Strength tab: clickable body chart (front / back), equipment, suggestions (every level: the level is
// shown on each workout, not used as a filter)
// computed server-side (/api/strength/suggest). Server text always via textContent.
// `el()` is defined in performance.js (loaded before).

const ST_PREFS_KEY = "strength-prefs";
const SVG_NS = "http://www.w3.org/2000/svg";

// Silhouette (viewBox 0 0 200 450). The "side" shapes are drawn on the left side and
// mirrored; the "center" shapes are drawn only once.
const ST_BODY = {
  center: [
    "M100 9 a17 21 0 1 0 0.01 0 Z",
    "M92 48 L108 48 L110 62 L90 62 Z",
    "M66 64 Q100 56 134 64 Q150 68 152 90 L146 128 Q138 160 136 196 Q140 216 138 236 L62 236 Q60 216 64 196 Q62 160 54 128 L48 90 Q50 68 66 64 Z",
  ],
  side: [
    "M50 72 Q38 80 36 106 Q34 136 38 160 Q34 196 36 232 Q36 248 44 250 Q52 250 52 236 Q54 200 54 168 Q60 136 58 100 Z",
    "M62 232 Q58 290 66 328 Q64 376 70 418 Q66 430 70 436 L90 436 Q92 428 88 418 Q94 376 92 330 Q100 290 99 240 Z",
  ],
};

const ST_SHAPES = {
  front: [
    ["shoulders", "side", "M58 68 Q44 72 42 92 Q44 104 50 110 Q58 100 64 92 Q66 76 58 68 Z"],
    ["chest", "side", "M68 76 Q84 70 98 76 L98 108 Q84 116 70 110 Q62 96 68 76 Z"],
    ["biceps", "side", "M42 112 Q38 132 42 154 Q48 160 54 154 Q58 132 54 112 Q48 106 42 112 Z"],
    ["abs", "center", "M86 116 L114 116 Q116 160 114 198 Q100 206 86 198 Q84 160 86 116 Z"],
    ["obliques", "side", "M70 116 Q78 118 84 122 Q82 160 84 196 Q74 192 68 182 Q64 150 70 116 Z"],
    ["hip_flexors", "side", "M72 204 Q82 202 90 210 Q94 222 96 232 Q86 230 78 222 Q72 214 72 204 Z"],
    ["quads", "side", "M64 240 Q78 234 92 242 Q96 280 92 318 Q84 326 74 320 Q62 290 64 240 Z"],
    ["adductors", "side", "M93 244 Q98 244 99 250 L98 292 Q95 298 92 294 Q95 270 93 244 Z"],
    ["tibialis", "side", "M70 340 Q78 334 86 340 Q88 378 84 410 Q79 414 76 410 Q68 376 70 340 Z"],
  ],
  back: [
    ["upper_back", "center", "M100 52 L124 66 Q120 92 110 116 L100 124 L90 116 Q80 92 76 66 Z"],
    ["shoulders", "side", "M58 68 Q44 72 42 92 Q44 104 50 110 Q58 100 64 92 Q66 76 58 68 Z"],
    ["lats", "side", "M68 92 Q82 100 92 124 L94 170 Q82 172 74 162 Q64 130 68 92 Z"],
    ["triceps", "side", "M42 110 Q38 132 42 154 Q48 160 54 154 Q58 132 54 110 Q48 104 42 110 Z"],
    ["lower_back", "center", "M88 168 L112 168 Q114 186 114 202 Q100 210 86 202 Q86 186 88 168 Z"],
    ["glute_med", "side", "M64 196 Q72 190 82 198 Q78 210 70 218 Q64 210 64 196 Z"],
    ["glutes", "side", "M68 214 Q84 204 99 212 L99 254 Q84 262 70 252 Q62 234 68 214 Z"],
    ["hamstrings", "side", "M66 262 Q80 256 96 264 Q98 292 94 320 Q84 326 76 320 Q64 296 66 262 Z"],
    ["calves", "side", "M70 336 Q80 328 90 336 Q94 362 88 388 Q80 392 76 386 Q66 362 70 336 Z"],
  ],
};

const MIRROR = "matrix(-1 0 0 1 200 0)";

let stCatalog = null;
let stSelected = new Set();
let stPrefs = stLoadPrefs(); // { equipment: [...], level }
let stRequestId = 0;

function stLoadPrefs() {
  try {
    return JSON.parse(localStorage.getItem(ST_PREFS_KEY)) || { equipment: [], level: "intermediate" };
  } catch {
    return { equipment: [], level: "intermediate" };
  }
}

function stSavePrefs() {
  try {
    localStorage.setItem(ST_PREFS_KEY, JSON.stringify(stPrefs));
  } catch {
    /* storage unavailable: preferences not remembered */
  }
}

function svgEl(tag, attrs = {}) {
  const node = document.createElementNS(SVG_NS, tag);
  Object.entries(attrs).forEach(([k, v]) => node.setAttribute(k, v));
  return node;
}

// Zone icons (app/strength/library.py, ZONES): fixed paths, no server content
const ST_ZONE_ICONS = {
  legs: '<path d="M7 3h10l-.5 18h-3.5L12 10l-1 11H7.5z"/>',
  hips: '<path d="M5 7h14M5 7c1 6 4 11 7 11s6-5 7-11M8 7c0 2 1.5 4 4 4s4-2 4-4M12 11v7"/>',
  feet: '<path d="M10 3v9c0 2-3 4-3 6 0 1.5 1 3 3 3h7c1.5 0 1.5-2 0-2.5l-4-1.5V3"/>',
  core: '<rect x="8" y="4" width="8" height="16" rx="3"/><path d="M12 4v16M8 9.5h8M8 14.5h8"/>',
  upper: '<path d="M8 4L4 7l2 3 2-1v11h8V9l2 1 2-3-4-3c-1 1.5-2.5 2-4 2S9 5.5 8 4z"/>',
  plyo: '<path d="M12 13V4M8 8l4-4 4 4M5 20h14M9 17l3-3 3 3"/>',
  full: '<circle cx="12" cy="4.5" r="2"/><path d="M12 7v6M6 9.5l6 1.5 6-1.5M9 21l3-8 3 8"/>',
};

function stZoneIcon(zone, label) {
  const svg = svgEl("svg", { viewBox: "0 0 24 24", class: "st-zone-ico", role: "img", "aria-label": label || "" });
  svg.innerHTML = ST_ZONE_ICONS[zone] || ST_ZONE_ICONS.full; // constant paths above
  const title = svgEl("title");
  title.textContent = label || "";
  svg.appendChild(title);
  return svg;
}

function stAddPath(parent, d, mode, className) {
  parent.appendChild(svgEl("path", { d, class: className }));
  if (mode === "side") parent.appendChild(svgEl("path", { d, class: className, transform: MIRROR }));
}

function stBuildFigure(view, labels) {
  const svg = svgEl("svg", { viewBox: "0 0 200 450", class: "st-figure", role: "group", "aria-label": view === "front" ? "Front view" : "Back view" });
  const body = svgEl("g", { class: "st-body" });
  ST_BODY.center.forEach((d) => stAddPath(body, d, "center", "st-silhouette"));
  ST_BODY.side.forEach((d) => stAddPath(body, d, "side", "st-silhouette"));
  svg.appendChild(body);

  ST_SHAPES[view].forEach(([key, mode, d]) => {
    const g = svgEl("g", { class: "st-muscle", "data-muscle": key, tabindex: "0", role: "button", "aria-label": labels[key] });
    const title = svgEl("title");
    title.textContent = labels[key];
    g.appendChild(title);
    stAddPath(g, d, mode, "st-muscle-shape");
    g.addEventListener("click", () => stToggle(key));
    g.addEventListener("keydown", (e) => {
      if (e.key === "Enter" || e.key === " ") {
        e.preventDefault();
        stToggle(key);
      }
    });
    svg.appendChild(g);
  });
  return svg;
}

function stRenderDiagram() {
  const labels = Object.fromEntries(stCatalog.muscles.map((m) => [m.key, m.label]));
  const box = document.getElementById("st-diagram");
  box.replaceChildren();
  [["front", "Front"], ["back", "Back"]].forEach(([view, caption]) => {
    const fig = el("figure", "st-figure-box");
    fig.appendChild(stBuildFigure(view, labels));
    fig.appendChild(el("figcaption", null, caption));
    box.appendChild(fig);
  });
  stRefreshSelection();
}

function stRefreshSelection() {
  document.querySelectorAll("#st-diagram .st-muscle").forEach((g) => {
    const on = stSelected.has(g.dataset.muscle);
    g.classList.toggle("selected", on);
    g.setAttribute("aria-pressed", on ? "true" : "false");
  });
  const chips = document.getElementById("st-chips");
  chips.replaceChildren();
  // only the selected muscles (selection is made on the body chart); a click removes one
  stCatalog.muscles.filter((m) => stSelected.has(m.key)).forEach((m) => {
    const chip = el("button", "st-chip active", `${m.label} ×`);
    chip.type = "button";
    chip.title = "Remove from the selection";
    chip.addEventListener("click", () => stToggle(m.key));
    chips.appendChild(chip);
  });
  if (stSelected.size) {
    const none = el("button", "st-chip st-chip-none", "Deselect all");
    none.type = "button";
    none.addEventListener("click", stDeselectAll);
    chips.appendChild(none);
  }
}

function stToggle(key) {
  if (stSelected.has(key)) stSelected.delete(key);
  else stSelected.add(key);
  stRefreshSelection();
  stLoadSuggestions();
}

function stRenderFilters() {
  const gear = document.getElementById("st-equipment");
  gear.replaceChildren();
  stCatalog.equipment.filter((g) => g.key !== "none").forEach((g) => {
    const label = el("label", "st-check");
    const input = el("input");
    input.type = "checkbox";
    input.checked = stPrefs.equipment.includes(g.key);
    input.addEventListener("change", () => {
      stPrefs.equipment = input.checked
        ? [...stPrefs.equipment, g.key]
        : stPrefs.equipment.filter((k) => k !== g.key);
      stSavePrefs();
      stLoadSuggestions();
    });
    label.appendChild(input);
    label.appendChild(document.createTextNode(g.label));
    gear.appendChild(label);
  });

}

// One line per exercise or workout, opened with a click: name and dose, then one quiet line; the content below it
function stRow(zone, zoneLabel, name, amount, sub) {
  const row = el("details", "st-row");
  const summary = el("summary", "st-row-head");
  const text = el("span", "st-row-text");
  const line = el("span", "st-row-sub");
  line.append(...[sub].flat());
  text.append(el("strong", null, name), line);
  summary.append(stZoneIcon(zone, zoneLabel), text, el("span", "st-row-amount", amount));
  row.appendChild(summary);
  return row;
}

function stFact(label, text) {
  const p = el("p", "st-fact");
  p.append(el("strong", null, label), el("span", null, text)); // one block: a term may become a link to the Help
  return p;
}

const ST_GEAR_SHORT = { none: "body weight", band: "band", weights: "weights", bench: "bench or step", pullup_bar: "pull-up bar" };
const stGear = (keys) => keys.map((k) => ST_GEAR_SHORT[k] || k).join(" or ");

// How to do it, what it brings, what else it works
function stExerciseFacts(ex) {
  const facts = [stFact("How", ex.cues), stFact("For running", ex.running)];
  const also = [...ex.primary_labels.slice(1), ...ex.secondary_labels];
  if (also.length) facts.push(stFact("Also works", also.join(", ")));
  if (ex.equiv_m) facts.push(stFact("D+", `this dose is worth about ${ex.equiv_m} m`));
  return facts;
}

// Pictures of the exercise on a transparent body (anatomy_motion.js), drawn when its row opens; opened in 3D by a click on
// them or a double click on the row
async function stOpenMotion(ex) {
  await stLoadAnatomy();
  await anOpen(ex);
}

function stWithPictures(row, head, body, ex) {
  const open3d = () => {
    row.open = true;
    return stOpenMotion(ex);
  };
  head.addEventListener("dblclick", () => open3d().catch(() => {}));
  row.addEventListener("toggle", async () => {
    if (!row.open || body.querySelector(".st-pictures")) return;
    const box = el("button", "st-pictures", "Loading the pictures…");
    box.type = "button";
    box.title = "Open in 3D";
    box.addEventListener("click", () => open3d().catch(() => {}));
    body.prepend(box);
    try {
      await stLoadAnatomy();
      box.replaceChildren(...await anExercisePictures(ex));
    } catch { // no WebGL 2: the text remains
      box.hidden = true;
    }
  });
}

function stExerciseRow(ex) {
  const row = stRow(ex.zone, ex.zone_label, ex.name, ex.dose, `${ex.level} · ${stGear(ex.equipment)}`);
  const body = el("div", "st-row-body");
  body.append(...stExerciseFacts(ex));
  row.appendChild(body);
  stWithPictures(row, row.firstChild, body, ex);
  return row;
}

function stSessionRow(s) {
  const sub = [`${s.exercises.length} exercises`, s.level];
  if (stSelected.size > 1) sub.push(`works ${s.coverage} of your ${stSelected.size} muscles`);
  const needs = s.missing_keys.map((k) => ST_GEAR_SHORT[k]).join(", "); // equipment not ticked: the row stays, in grey
  const row = stRow(s.zone, s.zone_label, s.name, `${s.duration_min} min`,
    needs ? [`${sub.join(" · ")} · `, el("span", "st-needs", `needs ${needs}`)] : sub.join(" · "));
  row.classList.toggle("is-lacking", Boolean(needs));
  const body = el("div", "st-row-body");
  body.append(el("p", "st-fact", s.description));
  const steps = el("div", "st-steps");
  s.exercises.forEach((ex) => { // opened: how to do it
    const step = el("details", "st-step");
    const head = el("summary", ex.primary.some((m) => stSelected.has(m)) ? "is-target" : null); // works a selected muscle
    head.append(el("span", null, ex.name), el("span", "st-step-dose", ex.dose));
    const how = el("div");
    how.append(...stExerciseFacts(ex));
    step.append(head, how);
    stWithPictures(step, head, how, ex);
    steps.appendChild(step);
  });
  body.append(steps, stFact("Format", s.format), stFact("When", s.when));
  if (s.equiv_m >= 10) body.append(stFact("D+", `worth about ${s.equiv_m} m, apart from the D+ of the runs`));
  row.appendChild(body);
  return row;
}

// Exercises under the selected muscle they work most, then those that only help
function stExerciseGroups(exercises) {
  const groups = stCatalog.muscles.filter((m) => stSelected.has(m.key)).map((m) => ({ title: m.label, rows: [] }));
  const keys = stCatalog.muscles.filter((m) => stSelected.has(m.key)).map((m) => m.key);
  const others = { title: "Work it as a secondary muscle", rows: [] };
  exercises.forEach((ex) => {
    const i = keys.indexOf(ex.primary.find((m) => stSelected.has(m)));
    (i < 0 ? others : groups[i]).rows.push(ex);
  });
  return [...groups, others].filter((g) => g.rows.length);
}

// Exercises or workouts: one list at a time, at full height. Until a button is used: workouts, then the exercises
// once a muscle is selected
let stViewChosen = false;

function stShowView(view) {
  document.querySelectorAll("#st-views button").forEach((b) => {
    b.classList.toggle("active", b.dataset.view === view);
    b.setAttribute("aria-pressed", b.dataset.view === view ? "true" : "false");
  });
  document.getElementById("st-exercises").hidden = view !== "exercises";
  document.getElementById("st-sessions").hidden = view !== "sessions";
}

document.querySelectorAll("#st-views button").forEach((b) => b.addEventListener("click", () => {
  stViewChosen = true;
  stShowView(b.dataset.view);
}));

function stRenderResults(data) {
  if (!stViewChosen) stShowView(stSelected.size ? "exercises" : "sessions");
  const sessions = document.getElementById("st-sessions");
  sessions.replaceChildren(...data.sessions.map(stSessionRow));
  if (!data.sessions.length) sessions.appendChild(el("p", "load-note", "No workout targets these muscles."));
  document.getElementById("st-session-count").textContent = data.sessions.length;

  const list = document.getElementById("st-exercises");
  list.replaceChildren();
  document.getElementById("st-exercise-count").textContent = stSelected.size ? data.exercises.length : "";
  if (!stSelected.size) {
    // nothing selected: what to do, in the fixed-size box (ui_states.js)
    list.appendChild(emptyState({ icon: "dumbbell", title: "No muscle selected", text: "Click areas of the body (front or back) to list the matching exercises." }));
  } else if (!data.exercises.length) {
    list.appendChild(el("p", "load-note", "No exercise with this equipment. Tick some equipment."));
  } else {
    stExerciseGroups(data.exercises).forEach((g) => {
      list.appendChild(el("h4", "st-group", g.title));
      g.rows.forEach((ex) => list.appendChild(stExerciseRow(ex)));
    });
  }
}

async function stLoadSuggestions() {
  const params = new URLSearchParams();
  stSelected.forEach((m) => params.append("muscles", m));
  stPrefs.equipment.forEach((g) => params.append("equipment", g));
  params.set("level", stCatalog.levels[stCatalog.levels.length - 1]); // highest level: no filtering
  const id = ++stRequestId;
  try {
    const res = await fetch(`/api/strength/suggest?${params}`);
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    const data = await res.json();
    if (id === stRequestId) stRenderResults(data);
  } catch (e) {
    document.getElementById("st-exercises").replaceChildren(el("p", "load-note", `Suggestions unavailable (${e.message}).`));
  }
}

// D+ converter: energy of the strength exercises against that of a climb (values from app/strength/vertical.py)
let stProfileWeight = null;

async function stLoadWeight() {
  const input = document.getElementById("st-climb-weight");
  try {
    const res = await fetch("/api/fitness/physio-settings");
    stProfileWeight = res.ok ? (await res.json()).weight_kg : null;
  } catch {
    stProfileWeight = null;
  }
  if (document.activeElement !== input) input.value = stProfileWeight ?? "";
  stRenderClimb();
}

// Weight typed here: saved in the profile (physio.js), used by the energy of the workouts too
async function stSaveWeight() {
  const input = document.getElementById("st-climb-weight");
  if (!input.validity.valid) return;
  try {
    await physioPut({ weight_kg: input.valueAsNumber || null });
    stProfileWeight = physioSettings.weight_kg;
  } catch {
    input.value = stProfileWeight ?? "";
  }
  stRenderClimb();
}

const stClimbReps = {}; // reps typed under "My session", by exercise

function stClimbInput(id, min, max) {
  return Math.min(max, Math.max(min, Number(document.getElementById(id).value) || 0));
}

const stMetres = (v) => (v >= 10 || Number.isInteger(v) ? String(Math.round(v)) : v.toFixed(1));

// Body weight (kg); null when unknown or out of bounds
function stWeight() {
  const input = document.getElementById("st-climb-weight");
  return input.validity.valid ? input.valueAsNumber || null : null;
}

// Added load as a share of the body weight; 0 without a known weight
const stLoadShare = () => (stWeight() ? stClimbInput("st-climb-load", 0, 150) / stWeight() : 0);

// D+ equivalent of one rep (m), with the box and the load of the form
function stEquiv(x) {
  const { step_base_m: base, step_per_box_m: perM } = stCatalog.climbing;
  return (x.box ? base + (perM * stClimbInput("st-climb-box", 10, 60)) / 100 : x.equiv_m) * (1 + stLoadShare());
}

function stRenderClimb() {
  const c = stCatalog.climbing;
  const metres = stClimbInput("st-climb-m", 0, 3000);
  const weightInput = document.getElementById("st-climb-weight");
  const kg = stWeight();
  const load = stClimbInput("st-climb-load", 0, 150);
  document.getElementById("st-climb-share").textContent = !load ? "" : kg ? `= ${Math.round(stLoadShare() * 100)}% of body weight` : "enter your weight to count it";
  document.getElementById("strength-dplus").classList.toggle("is-loaded", stLoadShare() > 0); // figures it changes: in colour
  const energy = (m) => {
    const perKg = c.kcal_kg_100m * m / 100;
    return kg ? `${stMetres(perKg * kg)} kcal` : `${perKg.toFixed(2)} kcal/kg`;
  };
  document.getElementById("st-energy-ref").textContent = `≈ ${c.kcal_kg_100m.toFixed(2)} kcal/kg`;
  document.getElementById("st-energy-distance").textContent =
    `${metres} m D+ · ${kg ? `at ${kg} kg` : weightInput.validity.valid ? "per kg" : "enter 30–200 kg"}`;
  document.getElementById("st-energy-target").textContent = `≈ ${energy(metres)}`;
  const n = (v) => Math.ceil(v - 1e-9).toLocaleString("en-US");
  const row = (cells) => {
    const tr = el("tr");
    cells.forEach((t) => tr.appendChild(t instanceof Node ? t : el("td", null, t)));
    return tr;
  };
  // the inputs of "My session" are kept while the other cells change
  const body = document.getElementById("st-climb-exercises");
  if (!body.children.length) {
    c.exercises.forEach((x) => {
      const input = el("input");
      Object.assign(input, { type: "number", min: 0, max: 99999, step: 1, placeholder: "0", ariaLabel: `${x.label}: my reps` });
      input.addEventListener("input", () => {
        stClimbReps[x.id] = Math.min(99999, Math.max(0, Math.floor(Number(input.value) || 0)));
        stRenderClimb();
      });
      const cell = el("td");
      cell.append(input, el("span", "st-climb-got st-load-dep"));
      const name = el("td");
      const open = el("button", "st-open");
      Object.assign(open, { type: "button", title: "See the movement in 3D" });
      open.append(textIcon("play"), x.label + (x.measured ? "" : " *"));
      open.addEventListener("click", () => stOpenMotion(x).catch(() => {}));
      name.appendChild(open);
      body.appendChild(row([name, "", "", cell]));
    });
  }
  let total = 0;
  c.exercises.forEach((x, k) => {
    const equiv = stEquiv(x);
    const mine = (stClimbReps[x.id] || 0) * equiv;
    total += mine;
    const cells = body.children[k].children;
    const set = x.set_reps * equiv;
    cells[1].replaceChildren(`${x.set_text} · `, el("span", "st-load-dep", `≈ ${energy(set)} (${stMetres(set)} m)`));
    cells[2].replaceChildren(el("span", "st-load-dep", `${n(metres / equiv)} reps`));
    cells[3].querySelector(".st-climb-got").textContent = `${energy(mine)} · ${stMetres(mine)} m`;
  });
  const about = total ? "≈ " : "";
  document.getElementById("st-energy-session").textContent = about + energy(total);
  document.getElementById("st-dplus-session").textContent = `${about}${stMetres(total)} m`;
  document.getElementById("st-climb-total").textContent = total
    ? `Your reps use about as much energy as climbing ${stMetres(total)} m${metres ? ` (${Math.round(total / metres * 100)}% of target energy)` : ""}.`
    : "Enter total reps for both legs and all sets. The comparison is not a workout prescription.";
}

async function loadStrength() {
  if (!stCatalog) {
    const res = await fetch("/api/strength");
    stCatalog = await res.json();
    stRenderDiagram();
    stRenderFilters();
    stRenderClimb();
    ["st-climb-m", "st-climb-weight", "st-climb-load", "st-climb-box"].forEach((id) => document.getElementById(id).addEventListener("input", stRenderClimb));
    document.getElementById("st-climb-weight").addEventListener("change", stSaveWeight);
  }
  stLoadWeight();
  stLoadSuggestions();
}

function stDeselectAll() {
  stSelected.clear();
  stRefreshSelection();
  stLoadSuggestions();
}

// 3D anatomy: script, drawing and styles loaded at the first opening (anatomy.js)
let stAnatomyReady = null;

function stLoadAnatomy() {
  const add = (tag, attrs) => new Promise((resolve, reject) => {
    const node = Object.assign(document.createElement(tag), attrs);
    node.onload = resolve;
    node.onerror = () => reject(new Error("file not found"));
    document.head.appendChild(node);
  });
  stAnatomyReady ??= Promise.all([
    add("link", { rel: "stylesheet", href: "/static/anatomy.css" }),
    ["anatomy_gl", "body_pose", "body_things", "body_motions", "body_muscles", "anatomy", "anatomy_motion"] // in this order
      .reduce((before, name) => before.then(() => add("script", { src: `/static/${name}.js` })), Promise.resolve()),
  ]).catch((e) => { stAnatomyReady = null; throw e; });
  return stAnatomyReady;
}

document.getElementById("st-anatomy").addEventListener("click", async (e) => {
  const button = e.currentTarget;
  button.disabled = true;
  try {
    await stLoadAnatomy();
    button.disabled = false;
    await anOpen();
  } catch (error) {
    button.disabled = false;
    button.title = `3D anatomy unavailable (${error.message})`;
  }
});
