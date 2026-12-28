// Tuning tab: table of the parameters of the plan generation (/api/tuning): what it is, effect of a higher /
// lower value, default and value, then the table of workout categories per phase. A change is saved after
// a short pause; the values equal to the default are not kept. A saved plan keeps the tuning it was
// created with. Server text always via textContent. `el()` is defined in performance.js (loaded before).

const TN_GOAL_LABELS = { "5k": "5 km", "10k": "10 km", half: "Half", marathon: "Marathon" };
// trail categories (V2-3.10): "trail-l" -> "Trail L"; all of them together -> "Trail"
const TN_TRAIL_GOALS = ["trail-xxs", "trail-xs", "trail-s", "trail-m", "trail-l", "trail-xl", "trail-xxl"];
TN_TRAIL_GOALS.forEach((g) => { TN_GOAL_LABELS[g] = `Trail ${g.slice(6).toUpperCase()}`; });
const TN_PHASE_LABELS = { base: "Base", build: "Build", specific: "Specific", taper: "Taper" };
const TN_CATEGORIES_TITLE = "Quality workouts";
const TN_CATEGORIES_WORDS = "workout categories per phase types maintenance threshold mas hills fartlek speed race pace";
const TN_MAINTENANCE = "maintenance"; // pill of the table: plan without a race, its workout types in turn
const TN_ZONES_TITLE = "Pace zones";
const TN_SAVE_DELAY_MS = 600;
const TN_TERRAIN_WORDS = "terrain stairs treadmill stair machine climb hills trails means";

// Icon of each section: before its title and on its shortcuts (toolbar, plan form)
const TN_ICONS = {
  "Macro phases": "phases", "Week budget": "budget", "Week training needs": "needs", Advanced: "settings",
  [TN_CATEGORIES_TITLE]: "quality", "Double threshold (on demand)": "double_quality", "Long efforts": "route",
  "D+ and descent": "up_down", Terrain: "trail", "Heart rate and weight": "heart", [TN_ZONES_TITLE]: "stopwatch", "Bike alternatives": "ride",
};

const tnSlug = (title) => title.toLowerCase().replace(/[^a-z0-9]+/g, "-");
// icon of the section an anchor of the page points to (links of the plan form)
const tnAnchorIcon = (anchor) => TN_ICONS[Object.keys(TN_ICONS).find((t) => anchor.endsWith(`-${tnSlug(t)}`)) || "Terrain"];

let tnState = null; // { groups, goals, params: [...], matrix, outside_advised }
let tnTimer = null;
let tnHeld = false; // a change waits for a refused field to be corrected
let tnLoaded = false;
let tnGoal = "marathon"; // goal shown in the table of categories
let tnPendingAnchor = null; // card to scroll to once rendered (openTab from another tab)

function tnFormat(value) {
  return Number.isInteger(value) ? String(value) : String(Math.round(value * 1000) / 1000);
}

function tnValues(param) {
  return param.goals.length ? param.goals.map((g) => [g, param.value[g], param.default[g]]) : [[null, param.value, param.default]];
}

function tnIsModified(param) {
  return tnValues(param).some(([, value, def]) => value !== def);
}

function tnOutsideAdvised(param) {
  return tnValues(param).some(([, value]) => value < param.advised[0] || value > param.advised[1]);
}

function tnSameCell(a, b) {
  return a.length === b.length && a.every((c) => b.includes(c));
}

function tnCellModified(goal, phase) {
  const m = tnState.matrix;
  return m.value[goal][phase].some((cats, i) => !tnSameCell(cats, m.default[goal][phase][i]));
}

function tnMatrixModified() {
  const m = tnState.matrix;
  return m.goals.some((g) => m.phases.some((p) => tnCellModified(g, p)));
}

function tnTypesModified() {
  return !tnSameCell(tnState.maintenance.value, tnState.maintenance.default);
}

function tnOverrides() {
  const out = {};
  tnState.params.forEach((p) => {
    if (!tnIsModified(p)) return;
    if (p.goals.length) {
      out[p.key] = {};
      p.goals.forEach((g) => { if (p.value[g] !== p.default[g]) out[p.key][g] = p.value[g]; });
    } else {
      out[p.key] = p.value;
    }
  });
  tnState.zones.zones.forEach((zone) => {
    if (!tnZoneModified(zone)) return;
    // a pace set by hand is kept as a pace (fixed); otherwise the range in % of MAS
    const key = zone.pace ? "pace_fixed" : tnState.zones.key;
    out[key] = out[key] || {};
    out[key][zone.key] = zone.pace || zone.value;
  });
  const m = tnState.matrix;
  m.goals.forEach((g) => m.phases.forEach((p) => {
    if (!tnCellModified(g, p)) return;
    out[m.key] = out[m.key] || {};
    out[m.key][g] = out[m.key][g] || {};
    out[m.key][g][p] = m.value[g][p];
  }));
  if (tnTypesModified()) out[tnState.maintenance.key] = tnState.maintenance.value;
  return out;
}

// only errors are written (saving is automatic: "Saving…", "Saved" would be noise)
function tnSetStatus(text, error) {
  const node = document.getElementById("tn-status");
  node.textContent = error ? text : "";
  node.classList.toggle("tn-error", Boolean(error));
}

function tnRefreshRow(param) {
  const body = document.querySelector(`tbody[data-tn-key="${param.key}"]`);
  if (!body) return;
  body.querySelectorAll("tr[data-tn-goal]").forEach((row) => {
    const goal = row.dataset.tnGoal || null;
    const value = goal ? param.value[goal] : param.value;
    const def = goal ? param.default[goal] : param.default;
    row.classList.toggle("tn-changed", value !== def);
    row.classList.toggle("tn-outside", value < param.advised[0] || value > param.advised[1]);
    row.querySelector(".tn-reset").hidden = value === def;
    const mark = row.querySelector(".tn-mark");
    if (mark) {
      mark.style.left = `${tnPos(value, param.min, param.max)}%`;
      mark.classList.toggle("tn-mark-out", value < param.advised[0] || value > param.advised[1]);
    }
  });
}

function tnRefreshCount() {
  const n = tnState.params.filter(tnIsModified).length + (tnMatrixModified() ? 1 : 0) + (tnTypesModified() ? 1 : 0)
    + tnState.zones.zones.filter(tnZoneModified).length;
  const count = document.getElementById("tn-count");
  count.textContent = n ? `${n} modified` : "Defaults";
  count.classList.toggle("tn-count-on", n > 0);
  document.getElementById("tn-reset-all").hidden = n === 0;
}

async function tnSave() {
  tnSetStatus("Saving…");
  try {
    const res = await fetch(`/api/tuning${tnQuery()}`, {
      method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ overrides: tnOverrides() }),
    });
    const data = await res.json();
    if (!res.ok) {
      tnSetStatus(typeof data.detail === "string" ? data.detail : "Value refused", true);
      return;
    }
    tnSetStatus("Saved");
  } catch (err) {
    tnSetStatus("Not saved (server unreachable)", true);
  }
}

function tnChanged() {
  tnState.params.forEach(tnRefreshRow);
  tnRefreshCount();
  clearTimeout(tnTimer);
  tnSetStatus("Not saved yet…");
  tnTimer = setTimeout(() => {
    tnTimer = null;
    tnHeld = document.querySelector("input.tn-invalid") !== null; // saved once that field is valid, or left
    if (!tnHeld) tnSave();
  }, TN_SAVE_DELAY_MS);
}

// A field left with a refused value shows the one in use again (not while its pair, in the same row, is being typed)
document.addEventListener("focusout", (e) => {
  const input = e.target;
  if (!input.tnInUse || !input.classList.contains("tn-invalid")) return;
  const row = input.closest("tr");
  if (row.querySelector("[data-tn-pair]") && row.contains(e.relatedTarget)) return;
  row.querySelectorAll("input").forEach((i) => {
    if (!i.tnInUse) return;
    i.value = i.tnInUse();
    i.classList.remove("tn-invalid");
  });
  if (tnHeld || tnTimer) tnChanged();
  else tnSetStatus("Refused value: back to the one in use");
});

// --- scalar parameters ------------------------------------------------------------------------

function tnInput(param, goal, value) {
  const input = el("input");
  input.type = "number";
  input.min = param.min;
  input.max = param.max;
  input.step = param.kind === "int" ? 1 : (param.max <= 3 ? 0.01 : 1);
  input.value = tnFormat(value);
  input.setAttribute("aria-label", goal ? `${param.label}, ${TN_GOAL_LABELS[goal] || goal}` : param.label);
  input.tnInUse = () => tnFormat(goal ? param.value[goal] : param.value);
  input.addEventListener("input", () => {
    const n = Number(input.value);
    const valid = input.value !== "" && Number.isFinite(n) && n >= param.min && n <= param.max
      && (param.kind !== "int" || Number.isInteger(n));
    input.classList.toggle("tn-invalid", !valid);
    if (!valid) { tnSetStatus(`Allowed: ${tnFormat(param.min)} to ${tnFormat(param.max)}`, true); return; }
    if (goal) param.value[goal] = n; else param.value = n;
    tnChanged();
  });
  return input;
}

function tnPos(value, min, max) {
  return Math.max(0, Math.min(100, ((value - min) / (max - min)) * 100));
}

// "Limits" cell: bar of the allowed range, amber band = advised range, scale below (allowed min, advised, allowed max)
function tnGauge(min, max, advised, fmt) {
  const box = el("div", "tn-gauge");
  const track = el("div", "tn-track");
  const band = el("span", "tn-band");
  band.style.left = `${tnPos(advised[0], min, max)}%`;
  band.style.width = `${tnPos(advised[1], min, max) - tnPos(advised[0], min, max)}%`;
  track.append(band);
  const scale = el("div", "tn-scale");
  scale.append(el("span", null, fmt(min)), el("span", "tn-scale-adv", `${fmt(advised[0])} – ${fmt(advised[1])}`), el("span", null, fmt(max)));
  box.append(track, scale);
  box.title = `Allowed ${fmt(min)} to ${fmt(max)}; advised ${fmt(advised[0])} to ${fmt(advised[1])}`;
  return { box, track };
}

function tnRaces(goals) {
  if (goals.length && TN_TRAIL_GOALS.every((g) => goals.includes(g)) && goals.length === TN_TRAIL_GOALS.length) return "Trail";
  return goals.length ? goals.map((g) => TN_GOAL_LABELS[g] || g).join(", ") : "All";
}

// Triangle of a gauge: drag it (or click the bar) to set the value; the number follows
function tnSnap(value, step, min, max) {
  const decimals = (String(step).split(".")[1] || "").length;
  return Math.min(max, Math.max(min, Number((Math.round(value / step) * step).toFixed(decimals))));
}

function tnValueAt(track, event, min, max, step) {
  const rect = track.getBoundingClientRect();
  return tnSnap(min + ((event.clientX - rect.left) / rect.width) * (max - min), step, min, max);
}

function tnDraggable(track, mark, min, max, step, onValue) {
  mark.addEventListener("pointerdown", (e) => {
    e.preventDefault();
    e.stopPropagation();
    mark.setPointerCapture(e.pointerId);
    mark.classList.add("tn-mark-drag");
  });
  mark.addEventListener("pointermove", (e) => {
    if (mark.hasPointerCapture(e.pointerId)) onValue(tnValueAt(track, e, min, max, step));
  });
  ["pointerup", "pointercancel"].forEach((type) => mark.addEventListener(type, () => mark.classList.remove("tn-mark-drag")));
}

// One <tbody> per parameter: the description cells span one row per value (one per race, or a single one)
function tnBody(param) {
  const body = el("tbody", "tn-param");
  body.dataset.tnKey = param.key;
  const values = tnValues(param);
  const span = values.length;
  const spanned = (cell) => { cell.rowSpan = span; return cell; };
  const name = spanned(el("td", "tn-name"));
  const label = el("strong", null, param.label);
  label.title = `Source: ${param.source}`;
  const chips = el("span", "tn-chips");
  chips.append(el("span", "tn-chip", param.unit));
  name.append(label, chips);
  values.forEach(([goal, value, def], i) => {
    const tr = el("tr");
    tr.dataset.tnGoal = goal || "";
    if (i === 0) {
      tr.append(name, spanned(el("td", "tn-what", param.definition)), spanned(el("td", "tn-effect", param.higher)),
        spanned(el("td", "tn-effect", param.lower)));
    }
    tr.append(el("td", "tn-race", goal ? (TN_GOAL_LABELS[goal] || goal) : tnRaces(param.applies) + (param.maintenance && param.applies.length ? ", maintenance" : "")));
    const cell = el("td", "tn-value");
    const field = el("span", "tn-field");
    const input = tnInput(param, goal, value);
    const reset = el("button", "tn-reset", "↺");
    reset.type = "button";
    reset.title = "Back to the default value";
    reset.setAttribute("aria-label", `Reset ${param.label}`);
    reset.addEventListener("click", () => {
      if (goal) param.value[goal] = def; else param.value = def;
      input.value = tnFormat(def);
      input.classList.remove("tn-invalid");
      tnChanged();
    });
    field.append(input, reset);
    cell.append(field);
    tr.append(cell, el("td", "tn-default", tnFormat(def)));
    // one slider per row (per race when the parameter has one value per race)
    const gauge = tnGauge(param.min, param.max, param.advised, tnFormat);
    const tick = el("span", "tn-tick");
    tick.style.left = `${tnPos(def, param.min, param.max)}%`;
    gauge.track.append(tick);
    const limits = el("td", "tn-limits");
    limits.append(gauge.box);
    tr.append(limits);
    const mark = el("span", "tn-mark");
    mark.dataset.tnGoal = goal || "";
    gauge.track.append(mark);
    const setValue = (v) => {
      if (goal) param.value[goal] = v; else param.value = v;
      input.value = tnFormat(v);
      input.classList.remove("tn-invalid");
      tnChanged();
    };
    const step = param.kind === "int" ? 1 : (param.max <= 3 ? 0.01 : 1);
    tnDraggable(gauge.track, mark, param.min, param.max, step, setValue);
    gauge.track.classList.add("tn-track-click");
    gauge.track.addEventListener("pointerdown", (e) => setValue(tnValueAt(gauge.track, e, param.min, param.max, step)));
    body.append(tr);
  });
  return body;
}

function tnTable(params) {
  const table = el("table", "info-table tn-table");
  const head = el("thead");
  const hr = el("tr");
  [["Parameter", ""], ["Definition", ""], ["Impact if higher", ""], ["Impact if lower", ""], ["Race", ""],
    ["Your value", "tn-center"], ["Default", "tn-center"], ["Limits", "tn-center"]]
    .forEach(([h, cls]) => hr.append(el("th", cls, h)));
  head.append(hr);
  table.append(head);
  params.forEach((p) => table.append(tnBody(p)));
  return table;
}

// --- table of workout categories per phase --------------------------------------------------------

function tnChip(goal, phase, slot, category) {
  const m = tnState.matrix;
  const cats = m.value[goal][phase][slot];
  const chip = el("button", "tn-cat", category);
  chip.type = "button";
  chip.setAttribute("aria-pressed", cats.includes(category) ? "true" : "false");
  chip.classList.toggle("tn-cat-default", m.default[goal][phase][slot].includes(category));
  chip.addEventListener("click", () => {
    const on = !cats.includes(category);
    if (!on && slot === 0 && cats.length === 1) { tnSetStatus("The 1st quality workout needs a category", true); return; }
    m.value[goal][phase][slot] = on ? [...cats, category] : cats.filter((c) => c !== category);
    tnRenderMatrixRows(goal);
    tnChanged();
  });
  return chip;
}

function tnMatrixRow(goal, phase) {
  const m = tnState.matrix;
  const tr = el("tr");
  tr.classList.toggle("tn-modified", tnCellModified(goal, phase));
  tr.append(el("td", "tn-name", TN_PHASE_LABELS[phase] || phase));
  [0, 1].forEach((slot) => {
    const cell = el("td");
    const chips = el("div", "tn-cats");
    m.categories.forEach((c) => chips.append(tnChip(goal, phase, slot, c)));
    if (slot === 1 && !m.value[goal][phase][1].length) chips.append(el("span", "tn-none", "none: one quality workout"));
    cell.append(chips);
    tr.append(cell);
  });
  const act = el("td", "tn-value");
  // same round ↺ button as the other Tuning rows
  const reset = el("button", "tn-reset", "↺");
  reset.type = "button";
  reset.title = "Back to the default workouts";
  reset.setAttribute("aria-label", `Reset ${TN_PHASE_LABELS[phase] || phase} workouts`);
  reset.hidden = !tnCellModified(goal, phase);
  reset.addEventListener("click", () => {
    m.value[goal][phase] = m.default[goal][phase].map((c) => [...c]);
    tnRenderMatrixRows(goal);
    tnChanged();
  });
  act.append(reset);
  tr.append(act);
  return tr;
}

// Maintenance plan: one line of workout types, used in turn (app/plan/maintenance.py)
function tnTypesRow() {
  const m = tnState.maintenance;
  const tr = el("tr");
  tr.classList.toggle("tn-modified", tnTypesModified());
  tr.append(el("td", "tn-name", "Every week"));
  const cell = el("td");
  cell.colSpan = 2;
  const chips = el("div", "tn-cats");
  const update = (value) => {
    m.value = value;
    tnRenderMatrixRows(TN_MAINTENANCE);
    tnChanged();
  };
  m.types.forEach((t) => {
    const on = m.value.includes(t.key);
    const chip = el("button", "tn-cat", t.label);
    chip.type = "button";
    chip.title = t.hint;
    chip.setAttribute("aria-pressed", String(on));
    chip.classList.toggle("tn-cat-default", m.default.includes(t.key));
    chip.addEventListener("click", () => {
      if (on && m.value.length === 1) { tnSetStatus("A maintenance plan needs one workout type", true); return; }
      update(m.types.map((x) => x.key).filter((k) => (k === t.key ? !on : m.value.includes(k))));
    });
    chips.append(chip);
  });
  cell.append(chips);
  const act = el("td", "tn-value");
  const reset = el("button", "tn-reset", "↺");
  reset.type = "button";
  reset.title = "Back to the default workout types";
  reset.setAttribute("aria-label", "Reset the workout types");
  reset.hidden = !tnTypesModified();
  reset.addEventListener("click", () => update([...m.default]));
  act.append(reset);
  tr.append(cell, act);
  return tr;
}

function tnRenderMatrixRows(goal) {
  const body = document.getElementById("tn-matrix-body");
  if (!body) return;
  const maintenance = goal === TN_MAINTENANCE;
  document.querySelectorAll(".tn-matrix-table th").forEach((th, i) => {
    th.hidden = maintenance && i === 2;
    if (i === 1) { th.colSpan = maintenance ? 2 : 1; th.textContent = maintenance ? "Workout types, in turn: a steady one, then a fast one" : "1st quality workout (Q1)"; }
  });
  if (maintenance) body.replaceChildren(tnTypesRow());
  else body.replaceChildren(...tnState.matrix.phases.map((p) => tnMatrixRow(goal, p)));
}

function tnMatrix() {
  const m = tnState.matrix;
  const box = el("div", "tn-matrix");
  const pills = el("div", "tn-pills");
  [...m.goals, TN_MAINTENANCE].forEach((g) => {
    const pill = el("button", "tn-pill", g === TN_MAINTENANCE ? "Maintenance" : TN_GOAL_LABELS[g] || g);
    pill.type = "button";
    pill.classList.toggle("is-on", g === tnGoal);
    pill.addEventListener("click", () => {
      tnGoal = g;
      pills.querySelectorAll(".tn-pill").forEach((p) => p.classList.toggle("is-on", p === pill));
      tnRenderMatrixRows(g);
    });
    pills.append(pill);
  });
  box.append(pills);
  const table = el("table", "info-table tn-table tn-matrix-table");
  const head = el("thead");
  const hr = el("tr");
  ["Phase", "1st quality workout (Q1)", "2nd quality workout (Q2)", ""].forEach((h) => hr.append(el("th", null, h)));
  head.append(hr);
  const body = el("tbody");
  body.id = "tn-matrix-body";
  table.append(head, body);
  box.append(table);
  box.append(el("p", "tn-note", "Dotted outline: default. Filled: chosen. A category is also filtered by the phases it suits."));
  return box;
}

// --- pace zones: % of MAS or min/km, two ways to set the same data -------------------------------------
// A % range follows the MAS. A pace typed by hand is fixed (it does not follow the MAS, like any value set by
// hand); the % shown beside it is what it equals at the MAS in use (imposed in the Plan tab, else estimated).

const TN_ZONE_PRECISION = 10000;
const TN_PACE_RE = /^(\d{1,2}):([0-5]\d)$/;

// MAS (km/h) of the % <-> pace link, as the plan: imposed in the Plan tab if there is one
function tnQuery() {
  const prefs = typeof planLoadPrefs === "function" ? planLoadPrefs() : {};
  const mas = parseFloat(prefs.mas);
  return mas >= 8 && mas <= 26 ? `?mas=${mas}` : "";
}

function tnPct(fraction) {
  return tnFormat(Math.round(fraction * 1000) / 10);
}

function tnPaceText(seconds) {
  const total = Math.round(seconds);
  return `${Math.floor(total / 60)}:${String(total % 60).padStart(2, "0")}`;
}

function tnParsePace(text) {
  const m = TN_PACE_RE.exec(text.trim());
  if (!m) return null;
  const s = Number(m[1]) * 60 + Number(m[2]);
  const [lo, hi] = tnState.zones.pace_limits;
  return s >= lo && s <= hi ? s : null;
}

// (fast, slow) paces in s/km of a range in fraction of MAS (upper bound = fast pace)
function tnZonePaces(zone) {
  if (zone.pace) return zone.pace;
  const mas = tnState.zones.mas;
  return mas ? [3600 / (mas * zone.value[1]), 3600 / (mas * zone.value[0])] : null;
}

function tnZoneModified(zone) {
  return Boolean(zone.pace) || zone.value.some((v, i) => Math.round(v * TN_ZONE_PRECISION) !== Math.round(zone.default[i] * TN_ZONE_PRECISION));
}

function tnZoneOutside(zone) {
  return zone.value[0] < zone.advised[0] || zone.value[1] > zone.advised[1];
}

function tnSegment(kind, range) {
  const [min, max] = tnState.zones.limits;
  const seg = el("span", `tn-seg tn-seg-${kind}`);
  seg.style.left = `${tnPos(range[0], min, max)}%`;
  seg.style.width = `${Math.max(tnPos(range[1], min, max) - tnPos(range[0], min, max), 1)}%`;
  return seg;
}

function tnZoneInput(zone, index) {
  const input = el("input");
  input.type = "number";
  input.min = tnState.zones.limits[0] * 100;
  input.max = tnState.zones.limits[1] * 100;
  input.step = 0.5;
  input.value = tnPct(zone.value[index]);
  input.setAttribute("aria-label", `${zone.label}, ${index ? "upper" : "lower"} value (% of MAS)`);
  input.dataset.tnPair = "";
  input.tnInUse = () => tnPct(zone.value[index]);
  input.addEventListener("input", () => {
    const [lo, hi] = tnState.zones.limits;
    const pair = [...input.closest("tr").querySelectorAll(".tn-pct-input")]; // both as shown: the other may wait for this one
    // a field left alone keeps its exact value (the text is rounded)
    const next = pair.map((i, k) => (i.value === tnPct(zone.value[k]) ? zone.value[k] : Number(i.value) / 100));
    const valid = pair.every((i) => i.value !== "") && next.every((n) => n >= lo && n <= hi) && next[0] < next[1];
    pair.forEach((i) => i.classList.toggle("tn-invalid", !valid && i === input));
    if (!valid) { tnSetStatus(`Allowed: ${tnPct(lo)} to ${tnPct(hi)} % of MAS, lower value below upper value`, true); return; }
    zone.value = next;
    zone.pace = null; // set as a %: it follows the MAS again
    tnZoneRefresh(zone);
    tnChanged();
  });
  return input;
}

function tnPaceInput(zone, index) {
  const input = el("input", "tn-pace-input");
  input.type = "text";
  input.inputMode = "numeric";
  input.maxLength = 5;
  input.setAttribute("aria-label", `${zone.label}, ${index ? "slow" : "fast"} pace (min:s per km)`);
  input.dataset.tnPair = "";
  input.tnInUse = () => { const paces = tnZonePaces(zone); return paces ? tnPaceText(paces[index]) : ""; };
  input.addEventListener("input", () => {
    const row = input.closest("tr");
    const [fast, slow] = [...row.querySelectorAll(".tn-pace-input")].map((i) => tnParsePace(i.value));
    const valid = fast !== null && slow !== null && fast < slow;
    row.querySelectorAll(".tn-pace-input").forEach((i) => i.classList.toggle("tn-invalid", !valid && i.value !== "" && (tnParsePace(i.value) === null || i === input)));
    if (!valid) { tnSetStatus("Paces as min:s per km (2:00 to 12:00), fast pace below slow pace", true); return; }
    zone.pace = [fast, slow];
    const mas = tnState.zones.mas;
    if (mas) zone.value = [Math.round(3600 / (mas * slow) * 10000) / 10000, Math.round(3600 / (mas * fast) * 10000) / 10000];
    tnZoneRefresh(zone);
    tnChanged();
  });
  return input;
}

function tnZoneRefresh(zone) {
  const row = document.querySelector(`tr[data-tn-zone="${zone.key}"]`);
  if (!row) return;
  // both forms of the range, whichever was edited (a field being typed in is left alone)
  const paces = tnZonePaces(zone);
  row.querySelector(".tn-pace").hidden = !paces;
  row.querySelectorAll(".tn-pace-input").forEach((input, i) => {
    if (paces && document.activeElement !== input && !input.classList.contains("tn-invalid")) input.value = tnPaceText(paces[i]);
  });
  row.querySelectorAll(".tn-pct-input").forEach((input, i) => {
    if (document.activeElement !== input && !input.classList.contains("tn-invalid")) input.value = tnPct(zone.value[i]);
  });
  row.classList.toggle("tn-fixed", Boolean(zone.pace));
  row.querySelector(".tn-pace").title = zone.pace
    ? `Fixed pace: it does not follow the MAS (${tnPct(zone.value[0])}-${tnPct(zone.value[1])} % of MAS at ${tnState.zones.mas} km/h)`
    : `Pace at ${tnState.zones.mas} km/h MAS: type a pace to fix it`;
  row.classList.toggle("tn-changed", tnZoneModified(zone));
  row.classList.toggle("tn-outside", tnZoneOutside(zone));
  row.querySelector(".tn-reset").hidden = !tnZoneModified(zone);
  const [min, max] = tnState.zones.limits;
  row.querySelectorAll(".tn-mark").forEach((mark, i) => {
    mark.style.left = `${tnPos(zone.value[i], min, max)}%`;
    mark.classList.toggle("tn-mark-out", zone.value[i] < zone.advised[0] || zone.value[i] > zone.advised[1]);
  });
}

function tnZoneRow(zone) {
  const tr = el("tr");
  const row = tr;
  tr.dataset.tnZone = zone.key;
  const name = el("td", "tn-name");
  name.append(el("strong", null, zone.label));
  const inputs = el("td", "tn-value");
  const field = el("span", "tn-field tn-pct");
  const lower = tnZoneInput(zone, 0);
  const upper = tnZoneInput(zone, 1);
  lower.classList.add("tn-pct-input");
  upper.classList.add("tn-pct-input");
  const paceField = el("span", "tn-field tn-pace");
  paceField.append(tnPaceInput(zone, 0), el("span", "tn-dash", "–"), tnPaceInput(zone, 1), el("span", "tn-unit", "/km"));
  const reset = el("button", "tn-reset", "↺");
  reset.type = "button";
  reset.title = "Back to the default range";
  reset.setAttribute("aria-label", `Reset ${zone.label}`);
  reset.addEventListener("click", () => {
    zone.value = [...zone.default];
    zone.pace = null;
    lower.value = tnPct(zone.value[0]);
    upper.value = tnPct(zone.value[1]);
    row.querySelectorAll("input").forEach((i) => i.classList.remove("tn-invalid"));
    tnZoneRefresh(zone);
    tnChanged();
  });
  field.append(lower, el("span", "tn-dash", "–"), upper, el("span", "tn-unit", "%"), reset);
  inputs.append(field, paceField);
  const limits = el("td", "tn-limits");
  const gauge = tnGauge(tnState.zones.limits[0], tnState.zones.limits[1], zone.advised, tnPct);
  gauge.track.classList.add("tn-track-zone");
  const marks = [el("span", "tn-mark"), el("span", "tn-mark")];
  gauge.track.append(tnSegment("def", zone.default), ...marks);
  const [min, max] = tnState.zones.limits;
  const inputs2 = [lower, upper];
  const setBound = (index, v) => {
    const next = [...zone.value];
    next[index] = v;
    if (!(next[0] < next[1])) return; // the lower value stays below the upper value
    zone.value = next;
    zone.pace = null;
    inputs2[index].value = tnPct(v);
    inputs2[index].classList.remove("tn-invalid");
    tnZoneRefresh(zone);
    tnChanged();
  };
  marks.forEach((mark, i) => tnDraggable(gauge.track, mark, min, max, 0.005, (v) => setBound(i, v)));
  gauge.track.classList.add("tn-track-click");
  gauge.track.addEventListener("pointerdown", (e) => {
    const v = tnValueAt(gauge.track, e, min, max, 0.005);
    setBound(Math.abs(v - zone.value[0]) <= Math.abs(v - zone.value[1]) ? 0 : 1, v);
  });
  limits.append(gauge.box);
  tr.append(name, inputs, el("td", "tn-default", `${tnPct(zone.default[0])} – ${tnPct(zone.default[1])}`), limits);
  return tr;
}

function tnZoneTable(zones) {
  const table = el("table", "info-table tn-table tn-zones-table");
  const head = el("thead");
  const hr = el("tr");
  [["Zone", ""], ["% of MAS · min/km", "tn-center"], ["Default", "tn-center"], ["Limits", "tn-center"]]
    .forEach(([h, cls]) => hr.append(el("th", cls, h)));
  head.append(hr);
  const body = el("tbody", "tn-param");
  zones.forEach((zone) => body.append(tnZoneRow(zone)));
  table.append(head, body);
  return table;
}

// Two tables side by side on a wide window (one under the other on a narrow one)
function tnZones(zones) {
  const z = tnState.zones;
  const box = el("div", "tn-matrix");
  const grid = el("div", "tn-zones-grid");
  const half = Math.ceil(zones.length / 2);
  [zones.slice(0, half), zones.slice(half)].filter((part) => part.length).forEach((part) => grid.append(tnZoneTable(part)));
  box.append(grid);
  return box;
}

// --- page ------------------------------------------------------------------------------------------

// info: { definition, tips } of the section, given in an ⓘ bubble next to its title; help: its passage of the Help
function tnGroup(title, content, info = null, help = "help-tuning-how") {
  const wrap = el("section", "card tn-card tn-group");
  wrap.dataset.title = title;
  const h = el("h4", "help-sub tn-title");
  h.append(textIcon(TN_ICONS[title]), title);
  if (info) {
    const frag = document.createDocumentFragment();
    frag.append(el("span", "ib-title", title), el("span", "ib-lead", info.definition),
      ...info.tips.map((t) => el("span", "ib-row", t)));
    h.appendChild(helpOn(planInfoBubble(frag), help)); // plan_status.js, help_links.js
  }
  wrap.append(h, content);
  return wrap;
}

// Families of the page: parameters that apply only to road goals, only to trail goals, or to both
const TN_ROAD_GOALS = ["5k", "10k", "half", "marathon"];
const TN_FAMILIES = [
  ["profile", "Profile", "Your heart rate and weight, used by every tab."],
  ["road", "Road", "Parameters of the 5 km to marathon plans only."],
  ["trail", "Trail", "Parameters of the trail plans only (XXS to XXL)."],
  ["general", "General (road and trail)", "Parameters shared by every plan."],
];
const TN_TERRAIN = document.getElementById("terrain-card"); // static card (terrain.js), placed in the Trail family
TN_TERRAIN.querySelector(".tn-title").prepend(textIcon(TN_ICONS.Terrain));
const TN_PROFILE = document.getElementById("profile-card"); // static card (physio.js)
TN_PROFILE.querySelector(".tn-title").prepend(textIcon("heart"));
const TN_PROFILE_WORDS = "profile heart rate max resting rest hr zones weight kg";

function tnFamily(param) {
  const goals = param.applies || [];
  if (goals.length && goals.every((g) => TN_TRAIL_GOALS.includes(g))) return "trail";
  if (goals.length && goals.every((g) => TN_ROAD_GOALS.includes(g))) return "road";
  return "general";
}

// Parameter groups of each family that match the search and the filter
function tnParamSections(sections, { matches, filter }) {
  tnState.groups.forEach((group) => {
    TN_FAMILIES.forEach(([family]) => {
      const params = tnState.params.filter((p) => p.group === group && tnFamily(p) === family
        && matches(`${p.label} ${p.definition} ${p.higher} ${p.lower}`)
        && (filter !== "modified" || tnIsModified(p)) && (filter !== "outside" || tnOutsideAdvised(p)));
      // parameters set per race at the end of their group (one row and one slider per race)
      params.sort((a, b) => (a.goals.length > 1) - (b.goals.length > 1));
      if (params.length) sections[family].push(tnGroup(group, tnTable(params)));
    });
  });
}

// Tables and options of their own: categories, double threshold, HR zones, bike
function tnOwnSections(sections, { matches, filter, search }) {
  const showMatrix = matches(`${TN_CATEGORIES_TITLE} ${TN_CATEGORIES_WORDS}`) && filter !== "outside"
    && (filter !== "modified" || tnMatrixModified() || tnTypesModified());
  if (showMatrix) sections.road.push(tnGroup(TN_CATEGORIES_TITLE, tnMatrix(), tnState.matrix, "pp-stage-3"));
  if ((!search || TN_DOUBLE_TITLE.toLowerCase().includes(search) || "norwegian".includes(search))
      && (filter === "all" || (filter === "modified" && tnDouble.enabled))) sections.road.push(tnGroup(TN_DOUBLE_TITLE, tnDoubleBody(), TN_DOUBLE_INFO, "help-double-threshold"));
  const zones = tnState.zones.zones.filter((z) => matches(`${TN_ZONES_TITLE} ${z.label}`)
    && (filter !== "modified" || tnZoneModified(z)) && (filter !== "outside" || tnZoneOutside(z)));
  if (zones.length) sections.general.push(tnGroup(TN_ZONES_TITLE, tnZones(zones), tnState.zones, "help-workouts-basis"));
  if (matches(`${TN_BIKE_TITLE} cycling`) && (filter === "all" || (filter === "modified" && !tnBike.enabled))) {
    sections.general.push(tnGroup(TN_BIKE_TITLE, tnBikeBody(), TN_BIKE_INFO));
  }
}

// Static cards, first (Profile) and last (Trail: Terrain, terrain.js): shown by the search on their name, hidden by the filters
function tnCardSections(sections, { filter, search, only }) {
  const hidden = (words) => filter !== "all" || (search !== "" && !words.includes(search));
  TN_TERRAIN.hidden = hidden(TN_TERRAIN_WORDS) || Boolean(only && only !== "trail");
  if (!TN_TERRAIN.hidden) sections.trail.push(TN_TERRAIN);
  TN_PROFILE.hidden = hidden(TN_PROFILE_WORDS) || Boolean(only);
  if (!TN_PROFILE.hidden) sections.profile.push(TN_PROFILE);
}

function tnRender() {
  const search = document.getElementById("tn-search").value.trim().toLowerCase();
  const filter = document.getElementById("tn-filter").value;
  const only = document.getElementById("tn-family").value; // "", road, trail, general
  const host = document.getElementById("tn-groups");
  host.after(TN_PROFILE, TN_TERRAIN); // static cards: always in the page, their scripts look for their fields
  host.replaceChildren();
  const matches = (text) => !search || text.toLowerCase().includes(search);
  // sections of each family, in order: parameter groups, then the family's own tables and options
  const sections = { profile: [], road: [], trail: [], general: [] };
  const asked = { matches, filter, search, only };
  tnParamSections(sections, asked);
  tnOwnSections(sections, asked);
  tnCardSections(sections, asked);
  TN_FAMILIES.forEach(([family, title, lead]) => {
    if ((only && only !== family) || !sections[family].length) return;
    const head = el("div", `tn-family tn-family-${family}`);
    head.dataset.family = family;
    head.append(el("h2", "section-label tn-family-title", title), el("span", "tn-family-lead", lead));
    host.append(head, ...sections[family].map((s) => {
      s.dataset.family = family;
      if (!s.id) s.id = `tn-${family}-${tnSlug(s.dataset.title)}`;
      return s;
    }));
  });
  if (!host.children.length) host.append(el("p", "help-text", "No parameter matches."));
  tnRenderNav(host);
  tnRenderMatrixRows(tnGoal);
  tnState.params.forEach(tnRefreshRow);
  tnState.zones.zones.forEach(tnZoneRefresh);
  tnRefreshCount();
  if (tnPendingAnchor) {
    tnMeasureBar(); // its links have just been written: the card stops below them
    document.getElementById(tnPendingAnchor)?.scrollIntoView({ block: "start" });
    tnPendingAnchor = null;
  }
}

// Shows a card of the tab (search and filters cleared) and scrolls to it, now or after the first loading; `goal`: row
// of the quality workouts to show
function tnReveal(anchorId, goal = null) {
  if (goal) tnGoal = goal;
  document.getElementById("tn-search").value = "";
  document.getElementById("tn-filter").value = "all";
  document.getElementById("tn-family").value = "";
  tnPendingAnchor = anchorId;
  if (tnLoaded) tnRender();
}

// Section links under the toolbar (sticky), one row per family so that the road and trail sections of the same
// kind (macro phases, week budget...) sit one above the other; a click scrolls to the section
function tnRenderNav(host) {
  const nav = document.getElementById("tn-nav");
  nav.replaceChildren();
  TN_FAMILIES.forEach(([family, title]) => {
    const groups = [...host.querySelectorAll(`:scope > .tn-group[data-family="${family}"], :scope > #terrain-card, :scope > #profile-card`)]
      .filter((g) => g.dataset.family === family && !g.hidden);
    if (!groups.length) return;
    const row = el("div", `tn-nav-row tn-nav-${family}`);
    const links = el("div", "tn-nav-links");
    row.append(el("span", "tn-nav-family", title.replace(/ \(.*\)$/, "")), links);
    groups.forEach((g) => {
      const b = el("button", "tn-nav-link");
      b.type = "button";
      b.append(textIcon(TN_ICONS[g.dataset.title]), g.dataset.title);
      b.addEventListener("click", () => g.scrollIntoView({ behavior: "smooth", block: "start" }));
      links.appendChild(b);
    });
    nav.appendChild(row);
  });
}

// Blocks passing behind the floating toolbar fade out (style.css .tn-under-bar); only those that reach it are masked
const TN_BAR = document.querySelector(".tn-toolbar");
const TN_CLEAR = 10; // px left empty under the toolbar
const TN_FADE = 44; // px under the toolbar where the blocks are fully visible again
let tnFadeFrame = 0;

function tnFadeUnderBar() {
  tnFadeFrame = 0;
  if (!TN_BAR.offsetParent) return; // tab not shown
  const bottom = TN_BAR.getBoundingClientRect().bottom;
  const groups = document.getElementById("tn-groups");
  // grows over the first pixels scrolled: at the top of the page the first card keeps its place, whole
  const slid = bottom + parseFloat(getComputedStyle(TN_BAR).marginBottom) - groups.getBoundingClientRect().top;
  const fade = Math.round(Math.max(0, Math.min(slid, TN_FADE)));
  groups.style.setProperty("--tn-fade", `${fade}px`);
  groups.style.setProperty("--tn-clear", `${Math.round((fade * TN_CLEAR) / TN_FADE)}px`);
  const blocks = [...groups.children].map((node) => [node, node.getBoundingClientRect()]);
  blocks.forEach(([node, box]) => {
    const cut = Math.round(Math.min(bottom - box.top, box.height + TN_FADE)); // its shadow is gone too
    const under = fade > 0 && cut > -fade;
    node.classList.toggle("tn-under-bar", under);
    if (under) node.style.setProperty("--tn-cut", `${cut}px`);
  });
}

function tnFadeSoon() {
  if (!tnFadeFrame) tnFadeFrame = requestAnimationFrame(tnFadeUnderBar);
}

window.addEventListener("scroll", tnFadeSoon, { passive: true });

// Height of the floating toolbar (its rows wrap with the width): sections reached by a link stop below it
const tnMeasureBar = () => document.getElementById("tab-tuning").style.setProperty("--tn-bar-h", `${Math.round(TN_BAR.offsetHeight)}px`);
const tnBarResize = new ResizeObserver(() => {
  tnMeasureBar();
  tnFadeSoon();
});
tnBarResize.observe(TN_BAR);
tnBarResize.observe(document.getElementById("tn-groups"));

// Presets (Cautious / Default / Ambitious): the whole tuning replaced, after confirmation
function tnFillPresets() {
  const select = document.getElementById("tn-preset");
  select.replaceChildren(new Option("Preset…", ""), ...(tnState.presets || []).map((p) => {
    const o = new Option(p.label, p.key);
    o.title = p.hint;
    return o;
  }));
}

document.getElementById("tn-preset").addEventListener("change", async (e) => {
  const preset = (tnState.presets || []).find((p) => p.key === e.target.value);
  e.target.value = "";
  if (!preset) return;
  const ok = await appConfirm(`Replace the whole tuning with the ${preset.label} preset (${preset.hint})?`,
    { title: `${preset.label} preset`, ok: "Apply" });
  if (!ok) return;
  clearTimeout(tnTimer);
  tnTimer = null;
  tnHeld = false;
  const res = await fetch(`/api/tuning/preset/${preset.key}${tnQuery()}`, { method: "PUT" });
  if (!res.ok) {
    tnSetStatus("Preset not applied", true);
    return;
  }
  tnState = await res.json();
  tnRender();
  tnFillPresets();
});

// On-demand double threshold (app/plan/double_threshold.py): not a generation parameter, an option
// that unlocks the "2×T" action on the days of a saved plan (Plan tab › Edit)
const TN_DOUBLE_TITLE = "Double threshold (on demand)";
const TN_DOUBLE_INFO = {
  definition: "Two sub-threshold workouts the same day, 6-8 h apart (Norwegian method, Bakken).",
  tips: ["For experienced runners, already used to two quality workouts a week", "Placed on a day you pick: Plan tab › Edit, then the 2×T button of an upcoming day",
    "Next day's hard workout becomes an easy run; the later quality workouts of the week too",
    "Refused the day after a hard workout, in the last 10 days before the race and during the taper",
    "One per week at most"],
};
let tnDouble = { enabled: false };

function tnDoubleBody() {
  const label = el("label", "tn-double");
  const box = el("input");
  box.type = "checkbox";
  box.checked = tnDouble.enabled;
  label.append(box, document.createTextNode(" Allow placing a double threshold day in a saved plan"));
  box.addEventListener("change", async () => {
    box.disabled = true;
    try {
      const res = await fetch("/api/plan/double-threshold", {
        method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ enabled: box.checked }),
      });
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      tnDouble = await res.json();
      tnSetStatus(tnDouble.enabled ? "Double threshold on" : "Double threshold off");
    } catch (e) {
      box.checked = tnDouble.enabled;
      tnSetStatus(`Not saved (${e.message})`, true);
    } finally {
      box.disabled = false;
    }
  });
  return label;
}

// Bike alternatives (app/plan/plan_settings.py): display setting, the workouts of a plan do not change
const TN_BIKE_TITLE = "Bike alternatives";
const TN_BIKE_INFO = {
  definition: "Road bike version of each running workout, offered in the workout detail (Plan tab).",
  tips: ["Easy and long runs: 1.5 times the duration. Workouts: same structure and durations, intensity in cycling zones (% FTP, HR zone, perceived effort)",
    "Display only: the plan and its workouts stay the same",
    "Easy runs done by bike (plan option) keep their running version"],
};
let tnBike = { enabled: true };

function tnBikeBody() {
  const label = el("label", "tn-double");
  const box = el("input");
  box.type = "checkbox";
  box.checked = tnBike.enabled;
  label.append(box, document.createTextNode(" Offer the bike alternative of running workouts"));
  box.addEventListener("change", async () => {
    box.disabled = true;
    try {
      const res = await fetch("/api/plan/bike-alternatives", {
        method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ enabled: box.checked }),
      });
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      tnBike = await res.json();
      psdBikeAlternatives = tnBike.enabled; // plan_session.js
      tnSetStatus(tnBike.enabled ? "Bike alternatives shown" : "Bike alternatives hidden");
    } catch (e) {
      box.checked = tnBike.enabled;
      tnSetStatus(`Not saved (${e.message})`, true);
    } finally {
      box.disabled = false;
    }
  });
  return label;
}

async function loadTuning() {
  if (tnTimer || tnHeld) return; // unsaved change pending: keep what is on screen
  try {
    tnDouble = await (await fetch("/api/plan/double-threshold")).json();
    tnBike = await (await fetch("/api/plan/bike-alternatives")).json();
  } catch {
    /* option read again at the next opening */
  }
  const res = await fetch(`/api/tuning${tnQuery()}`);
  tnState = await res.json();
  tnLoaded = true;
  tnRender();
  tnFillPresets();
  tnSetStatus("");
  if (typeof loadTerrain === "function") loadTerrain(); // terrain.js
  loadProfile(); // physio.js
}

document.getElementById("tn-search").addEventListener("input", () => { if (tnLoaded) tnRender(); });
document.getElementById("tn-filter").addEventListener("change", () => { if (tnLoaded) tnRender(); });
document.getElementById("tn-family").addEventListener("change", () => { if (tnLoaded) tnRender(); });
const tnConfirm = document.getElementById("tn-confirm");
document.getElementById("tn-reset-all").addEventListener("click", () => tnConfirm.showModal());
tnConfirm.addEventListener("close", async () => {
  if (tnConfirm.returnValue !== "ok") return;
  clearTimeout(tnTimer);
  tnTimer = null;
  tnHeld = false;
  const res = await fetch(`/api/tuning${tnQuery()}`, { method: "DELETE" });
  tnState = await res.json();
  tnRender();
  tnSetStatus("Back to the defaults");
});
