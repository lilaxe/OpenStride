// Workouts tab: pace calculation basis, filterable library, workout editor.
// Paces are always computed server-side (/api/workouts) for the chosen VO2.
// Any text coming from the server or the user goes through textContent (never innerHTML).
// `el()` is defined in performance.js (loaded before).

const WK_BASIS_KEY = "wk-basis";
const WK_UNITS_EFFORT = [["m", "m"], ["km", "km"], ["s", "s"], ["min", "min"]];
const WK_UNITS_RECOVERY = [["s", "s"], ["min", "min"], ["m", "m"]];
const WK_RECOVERY_KINDS = [["jog", "jog"], ["walk", "walk"], ["static", "standing"]];
// Bases entered by hand: same ranges as the server (service.py)
const WK_MANUAL_LIMITS = {
  manual: { label: "VO2", min: 25, max: 90, step: 0.5 },
  mas: { label: "MAS (km/h)", min: 9, max: 25, step: 0.1 },
};

let wkState = null;
let wkBasis = wkLoadBasis(); // { kind: "records" | "vo2max" | "manual" | "mas", value?: number }
// Multiple-choice filters: a workout must match one of the values of each group
const wkCategories = new Set();
const wkGoals = new Set();
const wkLevels = new Set();
let wkPreviewTimer = null;

function wkLoadBasis() {
  try {
    const basis = JSON.parse(localStorage.getItem(WK_BASIS_KEY)) || { kind: "records" };
    if (basis.kind === "vma") basis.kind = "mas"; // value stored before the rename
    return basis;
  } catch {
    return { kind: "records" };
  }
}

function wkSaveBasis() {
  try {
    localStorage.setItem(WK_BASIS_KEY, JSON.stringify(wkBasis));
  } catch {
    /* storage unavailable: choice not remembered */
  }
}

function wkPace(s) {
  const r = Math.round(s);
  return `${Math.floor(r / 60)}:${String(r % 60).padStart(2, "0")}`;
}

// URL parameter of the chosen basis; "" = server default value (race-time MAS)
function wkOverrideQuery() {
  if (wkBasis.kind === "manual") return `?vo2=${encodeURIComponent(wkBasis.value)}`;
  if (wkBasis.kind === "mas") return `?mas=${encodeURIComponent(wkBasis.value)}`;
  const estimated = wkState && wkState.reference.estimated_vo2max;
  return wkBasis.kind === "vo2max" && estimated != null ? `?vo2=${encodeURIComponent(estimated)}` : "";
}

// Export of a workout for the watch: .fit "workout" file (POST /api/workouts/fit), to copy
// onto the Garmin watch via USB (GARMIN/NewFiles). Shared with the Plan tab (workout of a day).
async function downloadWorkoutFit(name, blocks, date = null) {
  const res = await fetch("/api/workouts/fit", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ name, blocks, date }),
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({}));
    appAlert(`Export not possible: ${err.detail ?? res.status}`);
    return;
  }
  const disposition = res.headers.get("Content-Disposition") || "";
  const filename = (disposition.match(/filename="([^"]+)"/) || [])[1] || "workout.fit";
  const url = URL.createObjectURL(await res.blob());
  const a = el("a");
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

// "Export (.fit)" button of a workout
function fitExportButton(name, blocks, date = null) {
  const b = el("button", "wk-secondary wk-fit-btn", "Export (.fit)");
  b.type = "button";
  b.title = ".fit file to copy onto the Garmin watch (USB, GARMIN/NewFiles folder): steps, repetitions and target paces.";
  b.addEventListener("click", (e) => {
    e.preventDefault();
    e.stopPropagation();
    downloadWorkoutFit(name, blocks, date);
  });
  return b;
}

function wkCurrentVo2() {
  return wkState && wkState.reference ? wkState.reference.value : null;
}

async function loadWorkouts() {
  const override = wkOverrideQuery();
  const res = await fetch(`/api/workouts${override}`);
  if (!res.ok) return;
  const first = wkState === null;
  wkState = await res.json();
  if (first) wkInitStatic();
  // 1st load with the "estimated VO2max" basis remembered: the value was not yet known
  if (!override && wkOverrideQuery()) return loadWorkouts();
  wkRenderBasis();
  wkRenderIntensities();
  wkRenderList();
  wkSchedulePreview();
}

// --- Calculation basis ----------------------------------------------------------------

function wkRenderBasis() {
  const ref = wkState.reference;
  const box = document.getElementById("wk-basis");
  box.replaceChildren();
  const options = [];
  // default basis ("records" key kept for stored preferences): today's level,
  // the same as the plan, the prediction and the Analysis tab
  if (ref.level || ref.records_vdot) {
    options.push({ kind: "records", label: `Auto MAS (${(ref.level || ref.records_vdot).mas} km/h)` });
  }
  if (ref.estimated_vo2max != null) options.push({ kind: "vo2max", label: `Auto VO2max (${ref.estimated_vo2max})` });
  options.push({ kind: "manual", label: "Adjusted VO2max" }); // value in the field beside, not repeated
  options.push({ kind: "mas", label: "Adjusted MAS" });

  // remembered basis no longer available (e.g. not enough recent runs) -> first available
  if (!options.some((o) => o.kind === wkBasis.kind)) wkBasis = { kind: options[0].kind };

  options.forEach((o) => {
    const btn = el("button", "mode-btn" + (o.kind === wkBasis.kind ? " active" : ""), o.label);
    btn.type = "button";
    btn.setAttribute("role", "radio");
    btn.setAttribute("aria-checked", o.kind === wkBasis.kind);
    btn.addEventListener("click", () => wkSelectBasis(o.kind));
    box.appendChild(btn);
  });

  const limits = WK_MANUAL_LIMITS[wkBasis.kind];
  // space always reserved to the right of the buttons: the entry field appears without shifting the page
  document.getElementById("wk-manual-row").classList.toggle("is-off", !limits);
  if (limits) {
    const input = document.getElementById("wk-manual");
    input.min = limits.min;
    input.max = limits.max;
    input.step = limits.step;
    // no rewrite while typing: the reload follows each entered value
    if (document.activeElement !== input) input.value = wkBasis.value;
    document.getElementById("wk-manual-label").textContent = limits.label;
    input.title = `Between ${limits.min} and ${limits.max}, applied live`;
  }

  const note = document.getElementById("wk-basis-note");
  if (ref.value == null) {
    note.textContent = "No reference available: sync runs with HR, or enter a manual value.";
  } else if (wkBasis.kind === "records" && ref.level) {
    const cal = ref.level.calibration_pct ? `, calibration ${ref.level.calibration_pct > 0 ? "+" : ""}${String(ref.level.calibration_pct)} % from the Analysis tab` : "";
    note.textContent = `Paces computed for your MAS of the day, ${ref.mas} km/h (reference race time discounted and corrected by your recent runs${cal}): the same level as the plan and the prediction.`;
  } else if (wkBasis.kind === "records" && ref.records_vdot) {
    note.textContent = `Paces computed for a MAS of ${ref.mas} km/h, derived from "${ref.records_vdot.activity}" (${ref.records_vdot.distance_km} km, ${new Date(ref.records_vdot.date).toLocaleDateString("en-GB")}).`;
  } else if (wkBasis.kind === "manual") {
    note.textContent = `Paces simulated for a VO2 of ${ref.value} (MAS ${ref.mas} km/h).`;
  } else if (wkBasis.kind === "mas") {
    note.textContent = `Paces simulated for a MAS of ${wkBasis.value} km/h (VO2 ${ref.value}).`;
  } else {
    note.textContent = `Paces computed for your current estimated VO2max (${ref.value}, MAS ${ref.mas} km/h, median of the last 28 days).`;
  }
}

function wkSelectBasis(kind) {
  if (kind === "manual") {
    wkBasis = { kind, value: wkCurrentVo2() ?? 50 };
  } else if (kind === "mas") {
    wkBasis = { kind, value: wkState.reference.mas ?? 16 };
  } else {
    wkBasis = { kind };
  }
  wkSaveBasis();
  loadWorkouts();
}

function wkApplyManual() {
  const limits = WK_MANUAL_LIMITS[wkBasis.kind];
  const v = parseFloat(document.getElementById("wk-manual").value);
  if (!limits || !(v >= limits.min && v <= limits.max) || v === wkBasis.value) return;
  wkBasis = { kind: wkBasis.kind, value: v };
  wkSaveBasis();
  loadWorkouts();
}

// Only intensities shown in the pace grid, in this order; the others remain
// usable in the workouts and the builder.
const WK_SHOWN_INTENSITIES = ["recovery", "easy", "marathon", "half", "10k", "5k", "mas"];

function wkRenderIntensities() {
  const grid = document.getElementById("wk-intensities");
  grid.replaceChildren();
  WK_SHOWN_INTENSITIES.map((key) => wkState.intensities.find((i) => i.key === key)).filter(Boolean).forEach((i) => {
    const card = el("div", "stat-card");
    card.appendChild(el("span", "stat-value", `${wkPace(i.pace_fast_s)}-${wkPace(i.pace_slow_s)}`));
    card.appendChild(el("span", "stat-unit", "/km"));
    card.appendChild(el("span", "stat-label", i.label));
    grid.appendChild(card);
  });
}

// --- Library --------------------------------------------------------------------------

function wkRefreshFilter(boxId, selected) {
  const box = document.getElementById(boxId);
  box.querySelectorAll(".mode-btn").forEach((b) => {
    b.classList.toggle("active", b.dataset.value ? selected.has(b.dataset.value) : selected.size === 0);
  });
  // collapsed filter: current choice recalled in the title ("Threshold, VO2max" or "3 chosen")
  const current = box.closest("details")?.querySelector(".wk-filter-current");
  if (current) {
    const labels = [...box.querySelectorAll(".mode-btn.active")].filter((b) => b.dataset.value).map((b) => b.textContent);
    current.textContent = !labels.length ? "" : labels.length <= 2 ? `· ${labels.join(", ")}` : `· ${labels.length} chosen`;
  }
}

function wkToggleFilter(boxId, selected, value) {
  if (!value) selected.clear();
  else if (!selected.delete(value)) selected.add(value);
  wkRefreshFilter(boxId, selected);
  wkRenderList();
}

function wkBuildFilter(boxId, selected, allLabel, values, labelOf) {
  const box = document.getElementById(boxId);
  ["", ...values].forEach((value) => {
    const btn = el("button", "mode-btn", value ? labelOf(value) : allLabel);
    btn.type = "button";
    btn.dataset.value = value;
    btn.addEventListener("click", () => wkToggleFilter(boxId, selected, value));
    box.appendChild(btn);
  });
  wkRefreshFilter(boxId, selected);
}

function wkInitStatic() {
  const catSel = document.getElementById("wk-category");
  wkState.categories.forEach((c) => catSel.appendChild(new Option(c, c)));

  wkBuildFilter("wk-categories", wkCategories, "All", wkState.categories, (c) => c);
  wkBuildFilter("wk-goals", wkGoals, "All", wkState.goals, (g) => (WK_GOAL_TAGS[g] ? WK_GOAL_TAGS[g].label : g));
  wkBuildFilter("wk-levels", wkLevels, "All", wkState.levels, (l) => l.charAt(0).toUpperCase() + l.slice(1));

  if (!document.querySelector("#wk-blocks .wk-block")) wkAddBlock({ intensity: "threshold", reps: 1, duration_s: 600 });
}

function wkNormalize(s) {
  return (s || "").toLowerCase().normalize("NFD").replace(/[̀-ͯ]/g, "");
}

function wkFiltered() {
  const q = wkNormalize(document.getElementById("wk-search").value.trim());
  return wkState.workouts.filter((w) => {
    if (wkCategories.size && !wkCategories.has(w.category)) return false;
    if (wkGoals.size && !w.custom && !w.goals.some((g) => wkGoals.has(g))) return false;
    if (wkLevels.size && !w.custom && !wkLevels.has(w.level)) return false;
    if (!q) return true;
    const hay = wkNormalize(
      [w.name, w.category, w.description, w.when, w.source, ...(w.benefits || []), ...w.blocks.map((b) => b.text)].join(" ")
    );
    return q.split(/\s+/).every((t) => hay.includes(t));
  });
}

function wkRenderList() {
  const list = document.getElementById("wk-list");
  // expanded cards kept when the paces are recomputed (VO2 change)
  const open = new Set([...list.querySelectorAll("details[open]")].map((d) => d.dataset.id));
  list.replaceChildren();
  const items = wkFiltered();
  document.getElementById("wk-count").textContent = `(${items.length} / ${wkState.workouts.length})`;
  if (!items.length) {
    list.appendChild(el("p", "load-note", "No workout matches these filters."));
    return;
  }
  items.forEach((w) => {
    const card = wkCard(w);
    card.open = open.has(card.dataset.id);
    list.appendChild(card);
  });
}

// Paces of the workout, one per intensity in the order of the steps: visible without expanding
// the card, they follow the VO2 chosen at the top of the tab.
function wkPaceChips(w) {
  const labels = Object.fromEntries(wkState.intensities.map((i) => [i.key, i.label]));
  const seen = new Set();
  const box = el("div", "wk-paces");
  w.blocks.forEach((b) => {
    if (b.pace_fast_s == null || seen.has(b.intensity)) return;
    seen.add(b.intensity);
    const chip = el("span", "wk-pace");
    chip.appendChild(el("span", "wk-pace-label", labels[b.intensity] || b.intensity));
    chip.appendChild(document.createTextNode(` ${wkPace(b.pace_fast_s)}-${wkPace(b.pace_slow_s)}`));
    box.appendChild(chip);
  });
  return box;
}

// Race goals: short label + colour, from the shortest to the longest distance
const WK_GOAL_TAGS = {
  "5k": { label: "5K", cls: "wk-goal-5k" },
  "10k": { label: "10K", cls: "wk-goal-10k" },
  half: { label: "21K", cls: "wk-goal-21k" },
  marathon: { label: "42K", cls: "wk-goal-42k" },
  trail: { label: "Trail", cls: "wk-goal-trail" },
};

function wkCard(w) {
  const card = el("details", "wk-card" + (w.custom ? " wk-custom" : ""));
  card.dataset.id = w.custom ? `custom-${w.db_id}` : w.id;
  const summary = el("summary", "wk-card-summary");
  const title = el("div", "wk-card-title");
  title.appendChild(el("strong", null, w.name));
  title.appendChild(el("span", "wk-total", w.total_text));
  summary.appendChild(title);

  // a single line: category, level, then the goals as short coloured chips
  const tags = el("div", "wk-tags");
  tags.appendChild(el("span", "wk-tag", w.category));
  if (w.custom) tags.appendChild(el("span", "wk-tag wk-tag-custom", "Custom"));
  if (w.level) tags.appendChild(el("span", "wk-tag wk-tag-muted", w.level));
  (w.goals || []).forEach((g) => {
    const goal = WK_GOAL_TAGS[g];
    const chip = el("span", `wk-goal ${goal ? goal.cls : ""}`, goal ? goal.label : g);
    chip.title = `Filter on the ${goal ? goal.label : g} goal`;
    // click on a chip = filter on this goal (without expanding the card)
    chip.addEventListener("click", (e) => {
      e.preventDefault();
      e.stopPropagation();
      wkToggleFilter("wk-goals", wkGoals, g);
    });
    tags.appendChild(chip);
  });
  summary.appendChild(tags);
  summary.appendChild(wkPaceChips(w));
  card.appendChild(summary);

  if (w.description) card.appendChild(el("p", "wk-desc", w.description));
  if (w.benefits && w.benefits.length) {
    const box = el("div", "wk-benefits");
    box.appendChild(el("span", "wk-sub", "What it brings"));
    const ul = el("ul");
    w.benefits.forEach((t) => ul.appendChild(el("li", null, t)));
    box.appendChild(ul);
    card.appendChild(box);
  }
  if (w.when) {
    const p = el("p", "wk-when");
    p.appendChild(el("span", "wk-sub", "When to place it: "));
    p.appendChild(document.createTextNode(w.when));
    card.appendChild(p);
  }
  card.appendChild(el("span", "wk-sub", "Steps"));
  // same drawing as a Plan workout (plan_session.js psdWorkoutSteps): pace chart + flow of the steps,
  // at the paces of the chosen basis; built when the card is first opened (112 cards)
  const steps = el("div", "wk-flow");
  card.appendChild(steps);
  card.addEventListener("toggle", () => {
    if (!card.open || steps.childElementCount) return;
    steps.appendChild(psdWorkoutSteps({ fit: w.blocks.map((b) => ({ ...b })) }));
    const notes = w.blocks.filter((b) => b.note);
    if (notes.length) {
      const ul = el("ul", "wk-step-notes");
      notes.forEach((b) => ul.appendChild(el("li", null, `${b.label || "Step"}: ${b.note}`)));
      steps.appendChild(ul);
    }
  });

  const foot = el("div", "wk-card-foot");
  foot.appendChild(el("span", "wk-source", `Source: ${w.source}`));
  const actions = el("div", "wk-card-actions");
  const copy = el("button", "wk-secondary", "Edit a copy");
  copy.type = "button";
  copy.addEventListener("click", () => wkLoadIntoEditor(w));
  actions.appendChild(copy);
  actions.appendChild(fitExportButton(w.name, w.blocks));
  if (w.custom) {
    const del = el("button", "wk-secondary wk-danger", "Delete");
    del.type = "button";
    del.addEventListener("click", async () => {
      if (!(await appConfirm(`Delete "${w.name}"?`, { title: "Delete the workout", ok: "Delete", danger: true }))) return;
      const res = await fetch(`/api/workouts/custom/${w.db_id}`, { method: "DELETE" });
      if (res.ok) loadWorkouts();
    });
    actions.appendChild(del);
  }
  foot.appendChild(actions);
  card.appendChild(foot);
  return card;
}

// --- Editor ---------------------------------------------------------------------------

function wkSelect(options, value) {
  const sel = document.createElement("select");
  options.forEach(([v, label]) => sel.appendChild(new Option(label, v)));
  if (value !== undefined) sel.value = value;
  return sel;
}

function wkNumber(value, min, max, step, placeholder) {
  const input = document.createElement("input");
  input.type = "number";
  Object.assign(input, { min, max, step, placeholder: placeholder || "" });
  if (value !== undefined && value !== null) input.value = value;
  return input;
}

function wkLabeled(label, control) {
  const wrap = el("label", "wk-field");
  wrap.appendChild(el("span", null, label));
  wrap.appendChild(control);
  return wrap;
}

// server value (m or s) -> [displayed value, unit] the most readable
function wkSplitEffort(b) {
  if (b.distance_m) return b.distance_m >= 1000 && b.distance_m % 1000 === 0 ? [b.distance_m / 1000, "km"] : [b.distance_m, "m"];
  const s = b.duration_s || 0;
  return s >= 60 && s % 60 === 0 ? [s / 60, "min"] : [s, "s"];
}

function wkSplitRecovery(b) {
  if (b.recovery_m) return [b.recovery_m, "m"];
  const s = b.recovery_s || 0;
  if (!s) return ["", "s"];
  return s >= 60 && s % 60 === 0 ? [s / 60, "min"] : [s, "s"];
}

function wkAddBlock(b = {}) {
  const row = el("div", "wk-block");
  const intensities = wkState.intensity_keys.map((i) => [i.key, i.label]);
  const [effVal, effUnit] = wkSplitEffort(b);
  const [recVal, recUnit] = wkSplitRecovery(b);

  const f = {
    label: Object.assign(document.createElement("input"), { type: "text", maxLength: 40, placeholder: "Label", value: b.label || "" }),
    sets: wkNumber(b.sets || 1, 1, 20, 1),
    reps: wkNumber(b.reps || 1, 1, 60, 1),
    effVal: wkNumber(effVal || "", 0, 60000, "any"),
    effUnit: wkSelect(WK_UNITS_EFFORT, effUnit),
    intensity: wkSelect(intensities, b.intensity || "easy"),
    pctMas: wkNumber(b.pct_mas || 100, 50, 130, 1),
    recVal: wkNumber(recVal, 0, 5000, "any", "—"),
    recUnit: wkSelect(WK_UNITS_RECOVERY, recUnit),
    recKind: wkSelect(WK_RECOVERY_KINDS, b.recovery_kind || "jog"),
    setRec: wkNumber(b.set_recovery_s || "", 0, 1800, 1, "—"),
  };
  row._fields = f;

  const line1 = el("div", "wk-block-line");
  line1.appendChild(wkLabeled("Label", f.label));
  line1.appendChild(wkLabeled("Sets", f.sets));
  line1.appendChild(wkLabeled("Reps", f.reps));
  const eff = el("div", "wk-inline");
  eff.append(f.effVal, f.effUnit);
  line1.appendChild(wkLabeled("Effort", eff));
  line1.appendChild(wkLabeled("Intensity", f.intensity));
  const masField = wkLabeled("% MAS", f.pctMas);
  line1.appendChild(masField);

  const line2 = el("div", "wk-block-line");
  const rec = el("div", "wk-inline");
  rec.append(f.recVal, f.recUnit, f.recKind);
  line2.appendChild(wkLabeled("Recovery between reps", rec));
  const setRecField = wkLabeled("Recovery between sets (s)", f.setRec);
  line2.appendChild(setRecField);

  const tools = el("div", "wk-block-tools");
  [["↑", -1, "Move up"], ["↓", 1, "Move down"]].forEach(([txt, dir, title]) => {
    const b2 = el("button", "wk-icon", txt);
    b2.type = "button";
    b2.title = title;
    b2.addEventListener("click", () => {
      const sibling = dir < 0 ? row.previousElementSibling : row.nextElementSibling;
      if (!sibling) return;
      dir < 0 ? row.parentNode.insertBefore(row, sibling) : row.parentNode.insertBefore(sibling, row);
      wkSchedulePreview();
    });
    tools.appendChild(b2);
  });
  const del = el("button", "wk-icon wk-danger", "×");
  del.type = "button";
  del.title = "Delete the block";
  del.addEventListener("click", () => {
    row.remove();
    wkSchedulePreview();
  });
  tools.appendChild(del);
  line2.appendChild(tools);

  row.append(line1, line2);

  const sync = () => {
    // visibility: the space remains, the neighbouring fields do not move
    masField.style.visibility = f.intensity.value === "mas" ? "" : "hidden";
    setRecField.style.visibility = parseInt(f.sets.value, 10) > 1 ? "" : "hidden";
  };
  sync();
  row.addEventListener("input", () => {
    sync();
    wkSchedulePreview();
  });
  row.addEventListener("change", () => {
    sync();
    wkSchedulePreview();
  });

  document.getElementById("wk-blocks").appendChild(row);
  wkSchedulePreview();
}

function wkReadBlock(row) {
  const f = row._fields;
  const num = (input) => (input.value === "" ? null : parseFloat(input.value));
  const b = {
    sets: num(f.sets) || 1,
    reps: num(f.reps) || 1,
    intensity: f.intensity.value,
    recovery_kind: f.recKind.value,
  };
  if (f.label.value.trim()) b.label = f.label.value.trim();

  const eff = num(f.effVal);
  if (eff) {
    const unit = f.effUnit.value;
    if (unit === "m") b.distance_m = eff;
    if (unit === "km") b.distance_m = eff * 1000;
    if (unit === "s") b.duration_s = eff;
    if (unit === "min") b.duration_s = eff * 60;
  }
  if (b.intensity === "mas") b.pct_mas = num(f.pctMas) || 100;

  const rec = num(f.recVal);
  if (rec) {
    const unit = f.recUnit.value;
    if (unit === "m") b.recovery_m = rec;
    if (unit === "s") b.recovery_s = rec;
    if (unit === "min") b.recovery_s = rec * 60;
  }
  const setRec = num(f.setRec);
  if (setRec && b.sets > 1) b.set_recovery_s = setRec;
  return b;
}

function wkDraft() {
  return {
    name: document.getElementById("wk-name").value.trim() || "Draft",
    category: document.getElementById("wk-category").value,
    description: document.getElementById("wk-description").value.trim() || null,
    blocks: [...document.querySelectorAll("#wk-blocks .wk-block")].map(wkReadBlock),
  };
}

function wkSchedulePreview() {
  clearTimeout(wkPreviewTimer);
  wkPreviewTimer = setTimeout(wkPreview, 250);
}

async function wkPreview() {
  if (!wkState) return;
  const box = document.getElementById("wk-preview");
  const draft = wkDraft();
  box.replaceChildren();
  if (!draft.blocks.length) {
    box.appendChild(el("p", "load-note", "Add a block to see the preview."));
    return;
  }
  const incomplete = draft.blocks.findIndex((b) => !b.distance_m && !b.duration_s);
  if (incomplete >= 0) {
    box.appendChild(el("p", "load-note", `Block ${incomplete + 1}: enter an effort distance or duration.`));
    return;
  }
  const vo2 = wkCurrentVo2() ?? 50;
  const res = await fetch(`/api/workouts/preview?vo2=${encodeURIComponent(vo2)}`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(draft),
  });
  if (!res.ok) {
    box.appendChild(el("p", "load-note", "Incomplete workout or values out of bounds."));
    return;
  }
  const w = await res.json();
  box.appendChild(el("p", "wk-total", w.total_text));
  const ol = el("ol", "wk-steps");
  w.blocks.forEach((b) => {
    const li = el("li");
    if (b.label) li.appendChild(el("span", "wk-step-label", `${b.label}: `));
    li.appendChild(document.createTextNode(b.text));
    ol.appendChild(li);
  });
  box.appendChild(ol);
}

function wkClearEditor() {
  document.getElementById("wk-blocks").replaceChildren();
  document.getElementById("wk-name").value = "";
  document.getElementById("wk-description").value = "";
  document.getElementById("wk-form-msg").textContent = "";
}

function wkLoadIntoEditor(w) {
  wkClearEditor();
  document.getElementById("wk-name").value = w.custom ? w.name : `${w.name} (custom)`;
  document.getElementById("wk-category").value = w.category;
  document.getElementById("wk-description").value = w.description || "";
  w.blocks.forEach((b) => wkAddBlock(b));
  document.getElementById("wk-form").scrollIntoView({ behavior: "smooth", block: "start" });
}

document.getElementById("wk-search").addEventListener("input", () => wkState && wkRenderList());
let wkManualTimer = null;
document.getElementById("wk-manual").addEventListener("input", () => {
  clearTimeout(wkManualTimer);
  wkManualTimer = setTimeout(wkApplyManual, 300);
});
document.getElementById("wk-add-block").addEventListener("click", () => wkAddBlock({ intensity: "interval", reps: 6, duration_s: 180, recovery_s: 120 }));
document.getElementById("wk-add-wucd").addEventListener("click", () => {
  const blocks = document.getElementById("wk-blocks");
  wkAddBlock({ label: "Warm-up", intensity: "easy", duration_s: 900 });
  blocks.prepend(blocks.lastElementChild);
  wkAddBlock({ label: "Cool-down", intensity: "easy", duration_s: 600 });
});
document.getElementById("wk-reset").addEventListener("click", () => {
  wkClearEditor();
  wkSchedulePreview();
});
document.getElementById("wk-description").addEventListener("input", wkSchedulePreview);

document.getElementById("wk-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const msg = document.getElementById("wk-form-msg");
  const draft = wkDraft();
  if (!document.getElementById("wk-name").value.trim()) {
    msg.textContent = "Give the workout a name.";
    return;
  }
  if (!draft.blocks.length || draft.blocks.some((b) => !b.distance_m && !b.duration_s)) {
    msg.textContent = "Each block must have a distance or a duration.";
    return;
  }
  const res = await fetch("/api/workouts/custom", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(draft),
  });
  if (!res.ok) {
    msg.textContent = "Save refused: check the block values.";
    return;
  }
  msg.textContent = `"${draft.name}" added to the library (category ${draft.category}).`;
  await loadWorkouts();
});
