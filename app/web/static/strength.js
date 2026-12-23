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
  document.getElementById("st-clear").style.visibility = stSelected.size ? "" : "hidden"; // space kept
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

// Exercise card: name, dose and main muscles; technique, benefit for running, secondary muscles,
// level and equipment on hover (rich tooltip, tooltip.js)
function stExerciseCard(ex) {
  const card = el("div", "wk-card st-exercise");
  const title = el("div", "wk-card-title");
  title.appendChild(stZoneIcon(ex.zone, ex.zone_label));
  title.appendChild(el("strong", null, ex.name));
  title.appendChild(el("span", "wk-total", ex.dose));
  card.appendChild(title);
  const tags = el("div", "wk-tags");
  ex.primary_labels.forEach((t) => tags.appendChild(el("span", "wk-tag", t)));
  card.appendChild(tags);
  tipSetRich(card, () => {
    const frag = document.createDocumentFragment();
    frag.append(el("span", "ib-title", ex.name),
      el("span", "ib-sec", "Technique"), el("span", "ib-row", ex.cues),
      el("span", "ib-sec", "For running"), el("span", "ib-row", ex.running));
    const more = [ex.secondary_labels.length ? `Also: ${ex.secondary_labels.join(", ")}` : null,
      `${ex.level} · ${ex.equipment_labels.join(" / ")}`].filter(Boolean);
    more.forEach((t) => frag.append(el("span", "ib-note", t)));
    return frag;
  });
  return card;
}

function stStepList(exercises) {
  const ol = el("ol", "wk-steps");
  exercises.forEach((ex) => {
    const li = el("li", "st-step");
    li.appendChild(stZoneIcon(ex.zone, ex.zone_label));
    li.appendChild(el("strong", null, ex.name));
    li.appendChild(document.createTextNode(` : ${ex.dose}`));
    li.appendChild(el("span", "wk-step-note", ` (${ex.primary_labels.join(", ")})`));
    li.title = ex.cues;
    ol.appendChild(li);
  });
  return ol;
}

function stSessionCard(s) {
  const card = el("details", "wk-card");
  const summary = el("summary", "wk-card-summary");
  const title = el("div", "wk-card-title");
  title.appendChild(stZoneIcon(s.zone, s.zone_label));
  title.appendChild(el("strong", null, s.name));
  title.appendChild(el("span", "wk-total", `~${s.duration_min} min`));
  summary.appendChild(title);
  const tags = el("div", "wk-tags");
  s.covered.forEach((t) => tags.appendChild(el("span", "wk-tag", t)));
  tags.appendChild(el("span", "wk-tag wk-tag-muted", s.level));
  // neutral tags: a mismatch is information, not an alert
  if (s.missing_gear.length) {
    // one line, shortened in a narrow card; the full list on hover
    const miss = el("span", "wk-tag wk-tag-muted st-missing", `missing: ${s.missing_gear.join(", ")}`);
    miss.title = `Missing equipment: ${s.missing_gear.join(", ")}`;
    tags.appendChild(miss);
  }
  summary.appendChild(tags);
  card.appendChild(summary);
  card.appendChild(el("p", "wk-desc", s.description));
  const when = el("p", "wk-when");
  when.appendChild(el("span", "wk-sub", "When to place it: "));
  when.appendChild(document.createTextNode(s.when));
  card.appendChild(when);
  card.appendChild(el("p", "wk-when", s.format));
  card.appendChild(stStepList(s.exercises));
  return card;
}

function stRenderResults(data) {

  const sessions = document.getElementById("st-sessions");
  sessions.replaceChildren();
  document.getElementById("st-sessions-title").textContent = stSelected.size ? "Template workouts targeting your selection" : "Template workouts";
  if (!data.sessions.length) sessions.appendChild(el("p", "load-note", "No template workout targets these muscles."));
  data.sessions.forEach((s) => sessions.appendChild(stSessionCard(s)));

  const list = document.getElementById("st-exercises");
  list.replaceChildren();
  document.getElementById("st-exercise-count").textContent = stSelected.size ? `(${data.exercises.length})` : "";
  if (!stSelected.size) {
    // nothing selected: what to do, in the fixed-size box (ui_states.js)
    list.appendChild(emptyState({ icon: "dumbbell", title: "No muscle selected", text: "Click areas of the body (front or back) to list the matching exercises." }));
  } else if (!data.exercises.length) {
    list.appendChild(el("p", "load-note", "No exercise with this equipment. Tick some equipment."));
  }
  data.exercises.forEach((ex) => list.appendChild(stExerciseCard(ex)));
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

// D+ converter: climbing time on the means of the terrain profile, then strength for the same climbing work
// (values from app/strength/vertical.py and app/plan/urban.py)
let stClimbMeans = [];

async function stLoadClimbMeans() {
  try {
    const res = await fetch("/api/terrain");
    if (!res.ok) return;
    stClimbMeans = (await res.json()).climb_means || [];
  } catch {
    stClimbMeans = [];
  }
  stRenderClimb();
}

function stRenderClimb() {
  const c = stCatalog.climbing;
  const metres = Math.min(3000, Math.max(0, Number(document.getElementById("st-climb-m").value) || 0));
  const load = Math.min(30, Math.max(0, Number(document.getElementById("st-climb-load").value) || 0)) / 100;
  const n = (v) => Math.ceil(v - 1e-9).toLocaleString("en-US");
  const row = (cells) => {
    const tr = el("tr");
    cells.forEach((t) => tr.appendChild(el("td", null, t)));
    return tr;
  };
  const how = {
    stairs: `easy climb, walk down (time included); ${n(metres / c.stair_m)} steps`,
    stair_machine: "60 steps a minute, no hands", treadmill: "walk at 5 km/h, no hands",
  };
  document.getElementById("st-climb-rows").replaceChildren(
    ...stClimbMeans.map((m) => row([m.label[0].toUpperCase() + m.label.slice(1), fmtDuration((metres / m.rate_m_h) * 3600), "Yes", how[m.means]])),
    ...c.exercises.map((x) => row([x.label, `${n(metres / (x.rise_m * (1 + load)))} reps`, "No", "inside the climbing circuit"])));
  const [low, high] = c.circuit_m;
  document.getElementById("st-climb-note").textContent = `Strength is dosed in workouts: one climbing circuit a week (${low} to ${high} m of `
    + "climbing work), not the reps of a whole hill." + (stClimbMeans.length ? "" : " No stairs, stair machine or treadmill in Tuning › Terrain.");
}

async function loadStrength() {
  if (!stCatalog) {
    const res = await fetch("/api/strength");
    stCatalog = await res.json();
    stRenderDiagram();
    stRenderFilters();
    stRenderClimb();
    ["st-climb-m", "st-climb-load"].forEach((id) => document.getElementById(id).addEventListener("input", stRenderClimb));
  }
  stLoadClimbMeans(); // the terrain may have changed since the last visit
  stLoadSuggestions();
}

document.getElementById("st-clear").addEventListener("click", () => {
  stSelected.clear();
  stRefreshSelection();
  stLoadSuggestions();
});
