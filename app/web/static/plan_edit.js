// Plan tab, saved plan: update on request (preview then confirmation), drag and drop
// of workouts (always active: move, swap or add to the target day) and "Organise" mode
// (workout type, extra workouts on a day, template layout).
// Versions: plan_versions.js.
// The server validates and applies the changes (app/plan/overrides.py): after each action,
// the returned plan is redisplayed as is. Server text always via textContent.
// Uses el(), planDate(), planSavedId(), planRender(), planLastData from plan.js (loaded before),
// planRun() / planPanelLoading() from plan_loading.js.

const PLAN_EDIT_KINDS = [
  ["E", "Easy"],
  ["Q", "Quality"],
  ["L", "Long"],
  ["T", "Test race"],
  ["V", "Bike"],
  ["S", "Strength only"],
  ["rest", "Rest"],
];
// extra workouts on a day (app/plan/overrides.py EXTRA_KINDS)
const PLAN_EXTRA_KINDS = [
  ["E", "Easy"],
  ["Q", "Quality"],
  ["L", "Long"],
  ["V", "Bike"],
  ["S", "Strength"],
  ["O", "Other sport"], // plan_sports.js
];
const PLAN_MAX_EXTRA = 3;
const PLAN_KIND_SHORT = { E: "easy", Q: "quality", L: "long", T: "test", V: "bike", S: "strength", O: "other sport", rest: "rest" };
const PLAN_DAY_SHORT = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];

let planEditing = false;
let planDrag = null; // dragged workout: { date, type: main | strength | extra, index }
let planEditReady = false;
let planPanelsPlanId = null; // plan for which the preview / versions panels are open
let planPanelSeq = 0; // most recent panel: an older response is not displayed in it
const planLibraryCache = {};

function planEditInit() {
  if (planEditReady) return;
  planEditReady = true;
  document.getElementById("plan-refresh-btn").addEventListener("click", () => planUpdateMenu());
  PLAN_VERSIONS_BTN.addEventListener("click", planToggleVersions);
  document.getElementById("plan-undo-btn").addEventListener("click", () => planSend("POST", "/undo"));
  document.addEventListener("keydown", (e) => {
    const btn = document.getElementById("plan-undo-btn");
    if (!(e.ctrlKey || e.metaKey) || e.shiftKey || e.key.toLowerCase() !== "z" || !btn.getClientRects().length) return;
    if (e.target.closest("input, textarea, select") || document.querySelector("dialog[open]")) return; // their own undo
    e.preventDefault();
    btn.click();
  });
  document.querySelectorAll(".plan-edit-toggle").forEach((b) => b.addEventListener("click", () => planSetEditing(!planEditing)));
}

// Back to the computed plan for the upcoming days (schedule changes removed).
async function planResetOverrides() {
  if (await appConfirm("All upcoming days go back to the computed plan: moves, added or deleted workouts and template layout are removed. Past days remain.",
    { title: "Reset the plan", ok: "Reset", danger: true })) {
    planSend("DELETE", "/overrides");
  }
}

// Edit mode: entering / leaving it; when entering, the edit bar comes into view.
function planSetEditing(on) {
  planEditing = on;
  if (planLastData) planRender(planLastData);
  if (on) document.getElementById("plan-edit-bar").scrollIntoView({ behavior: "smooth", block: "start" });
}

// New panel content: token to compare when the request returns (plan and panel unchanged).
function planPanelToken() {
  const seq = ++planPanelSeq;
  const planId = planSavedId();
  return () => seq === planPanelSeq && planId === planSavedId();
}

// Call to the API of the displayed saved plan; error with the server message.
async function planApi(method, suffix = "", body = undefined) {
  const res = await fetch(`/api/plan/saved/${planSavedId()}${suffix}`, {
    method,
    headers: body ? { "Content-Type": "application/json" } : undefined,
    body: body ? JSON.stringify(body) : undefined,
  });
  let data = null;
  try {
    data = await res.json();
  } catch {
    /* response without JSON */
  }
  if (!res.ok) {
    const detail = data && data.detail;
    const err = new Error(typeof detail === "string" ? detail : `request refused (${res.status})`);
    err.status = res.status;
    throw err;
  }
  return data;
}

function planShortDate(iso) {
  return planDate(iso.slice(0, 10), { day: "2-digit", month: "2-digit" });
}

// --- Banner, notes, edit bar --------------------------------------------------------------------

// Called by planRender: elements specific to the saved plan.
function planRenderSavedExtras(data) {
  const saved = data.saved;
  if (!saved) {
    planEditing = false;
    ["plan-update-panel", "plan-versions-panel", "plan-edit-bar", "plan-override-notes", "plan-edit-btn2", "plan-undo-btn"].forEach(
      (id) => (document.getElementById(id).hidden = true),
    );
    return;
  }
  if (planPanelsPlanId !== saved.id) {
    planPanelsPlanId = saved.id;
    planPanelSeq++; // pending responses for the old plan ignored
    document.getElementById("plan-update-panel").hidden = true;
    document.getElementById("plan-versions-panel").hidden = true;
  }
  ["plan-edit-btn2"].forEach((id) => {
    const btn = document.getElementById(id);
    btn.hidden = false;
    btn.textContent = planEditing ? "✓ Finish editing" : "Edit";
    btn.classList.toggle("plan-btn-active", planEditing);
  });
  document.getElementById("plan-undo-btn").hidden = !saved.undo;
  // number of versions in brackets
  PLAN_VERSIONS_BTN.textContent = `Versions (${saved.versions_count || 1})`;

  const notes = document.getElementById("plan-override-notes");
  notes.replaceChildren(...(data.override_notes || []).map((t) => el("li", null, t)));
  notes.hidden = !(data.override_notes || []).length;
  planRenderEditBar(data);
}

function planHasOverrides(data) {
  const o = data.overrides || {};
  return Object.keys(o.days || {}).length > 0 || Boolean(o.pattern) || Object.keys(o.extra || {}).length > 0 ||
    Object.keys(o.removed || {}).length > 0;
}

function planRenderEditBar(data) {
  const bar = document.getElementById("plan-edit-bar");
  bar.hidden = !planEditing;
  if (!planEditing) return;
  bar.replaceChildren();
  const head = el("div", "plan-edit-head");
  head.appendChild(el("strong", "plan-edit-title", "Editing the plan"));
  head.appendChild(el("span", "plan-edit-sub", "each change is saved immediately"));
  bar.appendChild(head);
  bar.appendChild(el("p", "plan-edit-help",
    "Drag a workout to another day · \"✎\" type, distance or rest · \"+\" add a workout (\"×\" removes it). " +
    "Past days and race day are locked; your changes are kept on updates."));
  const actions = el("div", "plan-edit-actions");
  const pattern = (data.overrides || {}).pattern;
  if (pattern) {
    const days = Object.entries(pattern.days).sort().map(([i, k]) => `${PLAN_DAY_SHORT[+i]} ${PLAN_KIND_SHORT[k] || k}`).join(", ");
    actions.appendChild(el("span", "plan-edit-pattern", `Template layout from ${planShortDate(pattern.from)}: ${days}`));
    const drop = el("button", "wk-secondary", "Remove the template layout");
    drop.type = "button";
    drop.addEventListener("click", () => planSend("DELETE", "/pattern"));
    actions.appendChild(drop);
  }
  if (planHasOverrides(data)) {
    const reset = el("button", "wk-secondary wk-danger", "Cancel all upcoming changes");
    reset.type = "button";
    reset.addEventListener("click", planResetOverrides);
    actions.appendChild(reset);
  }
  actions.appendChild(el("span", "plan-edit-msg"));
  bar.appendChild(actions);
}

function planEditMessage(text) {
  const msg = document.querySelector("#plan-edit-bar .plan-edit-msg");
  if (msg) msg.textContent = text;
  else if (text) appAlert(text);
}

async function planSend(method, suffix, body) {
  try {
    await planRun("Saving the change…", () => planApi(method, suffix, body));
  } catch (e) {
    planEditMessage(`Refused: ${e.message}`);
  }
}

// --- Update: preview then confirmation ---------------------------------------------------------

function planPanelClose(panel) {
  const close = el("button", "wk-secondary", "Close");
  close.type = "button";
  close.addEventListener("click", () => (panel.hidden = true));
  return close;
}

function planFmtDelta(before, after, unit = "") {
  if (before == null && after == null) return null;
  if (before === after) return `${after}${unit}`;
  return `${before ?? "—"} → ${after ?? "—"}${unit}`;
}

// "Update" panel: three kinds of update side by side; the chosen one shows its details / options below
// (app/plan/saved.py). Each update is previewed before anything is saved; past weeks never change.
const PLAN_QUALITY_CHOICES = [["-2", "0"], ["-1", "1"], ["0", "2"], ["1", "3"]];
let planUpdateKind = null; // kind shown last (kept while the panel is reopened)

function planUpdateButton(label, onClick) {
  const b = el("button", "plan-action-btn", label);
  b.type = "button";
  b.addEventListener("click", onClick);
  return b;
}

function planUpdateLines(lines) {
  const dl = el("dl", "pu-lines");
  lines.forEach(([k, v]) => dl.append(el("dt", null, k), el("dd", null, v)));
  return dl;
}

function planUpdateMenu(kind = null) {
  const panel = document.getElementById("plan-update-panel");
  if (!kind && !panel.hidden && panel.dataset.view === "menu") {
    panel.hidden = true;
    return;
  }
  document.getElementById("plan-versions-panel").hidden = true;
  planPanelToken(); // a pending preview is no longer displayed
  const data = planLastData;
  const state = data.update_state || {};
  const advice = planUpdateAdvice(data.saved, data.calibration); // plan_status.js
  const tn = state.tuning || { changed: false, changes: [] };
  const opts = state.options || { quality_delta: 0, max_week_km: null, runs: 4, max_runs: 6, other_races: true, strength: true };
  const kinds = [
    { key: "runs", title: "Update from your runs", attention: advice.worth, detail: () => planUpdateRunsDetail() },
    { key: "options", title: "Update options", detail: () => planUpdateOptionsDetail(opts) },
    { key: "tuning", title: "Update tuning", attention: tn.changed, detail: () => planUpdateTuningDetail(tn) },
  ];
  planUpdateKind = kind || planUpdateKind || (kinds.find((k) => k.attention) || kinds[0]).key;
  panel.dataset.view = "menu";
  panel.hidden = false;

  // the three details share one grid cell: the panel keeps the size of the largest whatever the tab
  const bar = el("div", "pu-tabs");
  const stack = el("div", "pu-details");
  const tabs = [];
  const details = [];
  const show = (key) => {
    planUpdateKind = key;
    kinds.forEach((k, i) => {
      tabs[i].setAttribute("aria-pressed", String(k.key === key));
      details[i].classList.toggle("is-shown", k.key === key);
      details[i].inert = k.key !== key;
    });
  };
  kinds.forEach((k) => {
    const tab = el("button", k.attention ? "pu-tab is-action" : "pu-tab", k.title);
    tab.type = "button";
    if (k.attention) tab.title = k.key === "runs" ? advice.reason : "Tuning values changed since the plan was generated";
    tab.addEventListener("click", () => show(k.key));
    bar.appendChild(tab);
    tabs.push(tab);
    const detail = k.detail();
    detail.classList.add("pu-detail");
    detail.querySelector(".plan-panel-actions").appendChild(planPanelClose(panel));
    stack.appendChild(detail);
    details.push(detail);
  });
  panel.replaceChildren(bar, stack);
  show(planUpdateKind);
}

const planRunsUpdate = () => ({
  kind: "runs", title: "Performed workouts", load: () => planApi("GET", "/update"),
  apply: (base, keep) => planApi("POST", "/update", { base_version: base, keep }),
});

// From another tab (terrain.js): the Plan tab opens on this saved plan, with the preview of its update
let planPreviewAsked = false;

function planOpenPreview(id) {
  planPreviewAsked = true;
  planSetSavedId(String(id));
  document.getElementById("plan-saved").value = String(id); // empty before the first visit: filled from the saved id
  openTab("plan"); // tabs.js, then loadPlan
}

function planShowAskedPreview() {
  if (!planPreviewAsked || !planLastData?.saved) return;
  planPreviewAsked = false;
  planUpdatePreview({ ...planRunsUpdate(), title: "Terrain" });
  document.getElementById("plan-update-panel").scrollIntoView({ block: "center" });
}

function planUpdateRunsDetail() {
  const box = el("div");
  box.appendChild(planUpdateLines([
    ["Changes", "paces, long runs and volume if you ran less than 75 % over two weeks"],
    ["Uses", "completed runs, effort ratings and current fitness"],
    ["Keeps", "past weeks, completed workouts, edits, options and tuning"],
    ["Automatic", planLastData.saved.params.auto_paused ? "Paused for this plan. Your runs still count as done." : "On for this plan, even when another plan is open."],
  ]));
  const { actions } = planUpdateActions(planRunsUpdate);
  const resume = Boolean(planLastData.saved.params.auto_paused);
  const toggle = planUpdateButton(resume ? "Resume auto-updates" : "Pause auto-updates", async () => {
    const active = planPanelToken();
    try {
      const data = await planRun("Saving the change…", async () => {
        await planApi("PUT", `/auto-update?enabled=${resume}`);
        return active() ? planApi("GET") : null;
      });
      if (data && active()) planUpdateMenu("runs");
    } catch (e) {
      if (active()) planStatusMessage(`Update failed: ${e.message}`);
    }
  });
  toggle.classList.add("wk-secondary");
  toggle.title = resume ? "Apply pending changes now and follow future runs" : "Keep manual updates and tracking for this plan";
  actions.appendChild(toggle);
  box.appendChild(actions);
  return box;
}

function planUpdateOptionsDetail(opts) {
  const box = el("div");
  box.appendChild(planUpdateLines([
    ["Changes", "upcoming weeks only, from this week"],
    planLastData.plan.maintenance ? ["Km / wk", "volume to hold, reached by 10 % a week from the current week"]
      : ["Cap", "lowers the weeks above it; raised again, the weeks never exceed the planned progression"],
  ]));
  const form = el("div", "pu-form");
  const quality = el("select");
  planFillSelect(quality, PLAN_QUALITY_CHOICES, String(opts.quality_delta));
  const cap = el("input");
  Object.assign(cap, { type: "number", min: 15, max: 250, step: 1, placeholder: "none" });
  cap.value = opts.max_week_km ? String(opts.max_week_km) : "";
  const runs = el("select");
  const runChoices = [];
  for (let n = 2; n <= opts.max_runs; n += 1) runChoices.push([String(n), String(n)]);
  planFillSelect(runs, runChoices, String(opts.runs));
  const capLabel = planLastData.plan.maintenance ? "Km / wk" : `Cap ${planVolumeUnit(planLastData.plan)} / wk`;
  [["Runs / wk", runs], ["Quality / wk", quality], [capLabel, cap]].forEach(([label, input]) => {
    const l = el("label", "pu-field");
    l.append(el("span", null, label), input);
    form.appendChild(l);
  });
  // the races of the Calendar tab in the preparation period: placed by priority, or ignored (the race alone)
  const others = el("input");
  Object.assign(others, { type: "checkbox", checked: opts.other_races !== false });
  others.dataset.option = "others";
  const othersBox = el("label", "pu-field pu-check");
  othersBox.title = "Take the other races of the Calendar tab before the plan's race into account (B / C races placed, an earlier A race prepared first). Off: the plan prepares its race alone.";
  othersBox.append(others, el("span", null, "Other races"));
  form.appendChild(othersBox);
  // strength sessions of the upcoming weeks (past weeks keep theirs); 0: none
  const strengthNow = opts.strength === false ? "0" : String(opts.strength_per_week || 2);
  const strength = el("select");
  planFillSelect(strength, ["0", "1", "2", "3"].map((n) => [n, n]), strengthNow);
  strength.dataset.option = "strength";
  const strengthBox = el("label", "pu-field");
  strengthBox.title = "Strength sessions a week in the upcoming weeks (advised for a marathon or a trail race); drag them in the plan to change their day.";
  strengthBox.append(el("span", null, "Strength / wk"), strength);
  form.appendChild(strengthBox);
  // long run of the upcoming weeks (a trail plan always has it)
  const long = el("input");
  Object.assign(long, { type: "checkbox", checked: opts.long_run !== false });
  long.dataset.option = "long_run";
  const longBox = el("label", "pu-field pu-check");
  longBox.title = "On: a long run each week (maintenance: when the weekly volume leaves room for it). Off: an easy run of 80 min at most takes its place.";
  longBox.append(long, el("span", null, "Long run"));
  longBox.hidden = String(planLastData.plan.goal || "").startsWith("trail-");
  form.appendChild(longBox);
  // target time of a road race (a trail one is estimated from the trail results)
  const race = planLastData.race;
  const target = el("input");
  Object.assign(target, { type: "text", placeholder: "none", value: opts.target_s ? planFmtTime(opts.target_s) : "" });
  target.dataset.option = "target";
  const targetBox = el("label", "pu-field");
  targetBox.title = "Target time of the race, e.g. 1:35:00 or 1h35: the paces of the upcoming weeks follow it";
  targetBox.append(el("span", null, "Target time"), target);
  targetBox.hidden = !race || !race.distance_km || longBox.hidden;
  form.prepend(targetBox);
  const targetS = () => (targetBox.hidden ? opts.target_s || 0 : planParseTime(target.value, race.distance_km) || 0);
  const targetWrong = () => !targetBox.hidden && Number.isNaN(planParseTime(target.value, race.distance_km));
  box.appendChild(form);
  const options = () => ({ quality_delta: Number(quality.value), max_week_km: cap.value ? Number(cap.value) : 0, runs: Number(runs.value),
    other_races: others.checked, strength: strength.value !== "0",
    ...(targetS() !== (opts.target_s || 0) ? { target_s: targetS() } : {}),
    ...(strength.value !== "0" ? { strength_per_week: Number(strength.value) } : {}), long_run: long.checked });
  const { actions, buttons } = planUpdateActions(() => {
    const body = options();
    return {
      kind: "options", title: "New options", load: () => planApi("POST", "/update/options/preview", body),
      apply: (base, keep) => planApi("POST", "/update/options", { ...body, base_version: base, keep }),
    };
  });
  const sync = () => {
    const o = options();
    const same = o.quality_delta === opts.quality_delta && (o.max_week_km || null) === (opts.max_week_km || null) && o.runs === opts.runs
      && o.other_races === (opts.other_races !== false) && strength.value === strengthNow
      && o.long_run === (opts.long_run !== false) && o.target_s === undefined;
    target.classList.toggle("is-wrong", targetWrong());
    buttons.forEach((b) => (b.disabled = same || targetWrong()));
  };
  [quality, cap, runs, others, strength, long].forEach((i) => i.addEventListener("change", sync));
  [cap, target].forEach((i) => i.addEventListener("input", sync));
  sync();
  box.appendChild(actions);
  return box;
}

function planUpdateTuningDetail(tn) {
  const box = el("div");
  box.appendChild(planUpdateLines([
    ["Changes", "upcoming weeks regenerated: volumes and long runs recomputed from this week's volume"],
    ["Status", tn.changed ? "Tuning values differ from those the plan was generated with" : "the plan uses the current Tuning values"],
  ]));
  if (tn.changed) {
    // compact list (scrolls beyond a few rows) so that the panel keeps its size
    const list = el("div", "pu-changes");
    tn.changes.forEach((c) => {
      list.append(el("span", "pu-change-name", c.label), el("span", "pu-change-value", `${c.plan} → ${c.current}`));
    });
    box.appendChild(list);
  }
  box.appendChild(planUpdateActions(() => ({
    kind: "tuning", title: "New tuning", load: () => planApi("GET", "/update/tuning"),
    apply: (base, keep) => planApi("POST", "/update/tuning", { base_version: base, keep }),
  }), tn.changed).actions);
  return box;
}

// Preview of an update (`cfg`: title, load() -> preview, apply(base_version, keep) -> {update, plan}), then confirmation;
// `keep`: Mondays of the weeks unticked, left as they are by this update and the next ones (undefined: those already kept).
async function planUpdatePreview(cfg) {
  const panel = document.getElementById("plan-update-panel");
  document.getElementById("plan-versions-panel").hidden = true;
  panel.hidden = false;
  panel.dataset.view = "preview";
  const current = planPanelToken();
  const back = () => {
    const b = el("button", "wk-secondary", "Back");
    b.type = "button";
    b.addEventListener("click", () => planUpdateMenu(cfg.kind));
    return b;
  };
  planPanelLoading(panel, "Computing the preview (nothing is saved yet)…");
  let pr;
  try {
    pr = await cfg.load();
  } catch (e) {
    if (current()) panel.replaceChildren(el("p", "load-note", `Preview failed: ${e.message}`), back());
    return;
  }
  if (!current()) return; // another plan or another panel opened in the meantime
  panel.replaceChildren(el("h4", "plan-panel-title", `Update · ${cfg.title}: preview`));
  if (pr.label) panel.appendChild(el("p", "load-note", pr.label));
  if (!pr.possible) {
    panel.append(el("p", null, pr.summary), back());
    return;
  }
  if (pr.interruption) panel.appendChild(planInterruptionDecision(pr.interruption)); // plan_interruption.js
  const summary = el("p", "plan-panel-summary", "No workout changes: confirming saves the settings and the computation date, without a new version.");
  panel.appendChild(summary);
  // figures that change; what the list below says is left out of the sentence
  const changed = (b, a) => b != null && a != null && b !== a;
  const dplus = pr.dplus_week || {};
  const facts = [
    changed(dplus.before, dplus.after) && ["D+ in an average week, every week applied", planFmtDelta(fmtElevation(dplus.before), fmtElevation(dplus.after))],
    changed(pr.peak_km.before, pr.peak_km.after) && ["Biggest week", planFmtDelta(pr.peak_km.before, pr.peak_km.after, ` ${pr.unit || "km"}`)],
    pr.race_pace_km
      ? changed(pr.race_pace_km.before, pr.race_pace_km.after) && [`km ${pr.race_pace_km.label || "race pace"} (specific block)`, planFmtDelta(pr.race_pace_km.before, pr.race_pace_km.after, " km")]
      : changed(pr.mp_km_last10w.before, pr.mp_km_last10w.after) && ["Marathon pace over 10 weeks", planFmtDelta(pr.mp_km_last10w.before, pr.mp_km_last10w.after, " km")],
  ].filter(Boolean);
  const also = pr.changed ? pr.summary.split("; ").filter((p) => !/ volume [+−]|other weeks? adjusted$|workouts? changed$/.test(p)) : [];
  [...facts.map(([k, v]) => `${k}: ${v}`), ...also].forEach((text) => panel.appendChild(el("p", "plan-panel-fact", text)));
  const picks = pr.weeks.map((w) => planWeekPick(w, () => sync()));
  const all = el("input");
  Object.assign(all, { type: "checkbox", title: "Apply every week, or none" });
  all.setAttribute("aria-label", all.title);
  all.addEventListener("change", () => {
    picks.forEach((p) => { if (!p.disabled) p.checked = all.checked; });
    sync();
  });
  if (pr.weeks.length) {
    const wrap = el("div", "plan-diff-wrap plan-pv-wrap");
    const table = el("table", "plan-diff plan-pv");
    const head = el("tr");
    const unit = pr.unit || "km";
    const applyHead = el("th", "plan-diff-pick");
    applyHead.appendChild(all);
    head.append(applyHead, el("th", null, "Week"), planDiffHead("Volume", unit), el("th", null, "What changes")); // plan_versions.js
    table.appendChild(head);
    pr.weeks.forEach((w, i) => {
      const tr = el("tr");
      const pick = tr.appendChild(el("td", "plan-diff-pick"));
      pick.appendChild(picks[i]);
      const name = tr.appendChild(el("td", "plan-pv-week", `W${w.index}`));
      name.appendChild(el("small", null, `${planDate(w.monday, { day: "numeric", month: "short" })}, ${w.phase}`));
      tr.append(planPreviewVolume(w), planPreviewChanges(w));
      table.appendChild(tr);
      planDiffRowToggle(tr, w, 4); // plan_versions.js: workouts before / after
    });
    wrap.appendChild(table);
    panel.appendChild(wrap);
  }
  if (pr.notes.length) {
    const ul = el("ul", "plan-override-notes");
    pr.notes.forEach((n) => ul.appendChild(el("li", null, n)));
    panel.appendChild(ul);
  }
  if (pr.overrides_kept) {
    panel.appendChild(el("p", "load-note", `${pr.overrides_kept} of your edits kept (day and workout type).`));
  }
  const actions = el("div", "plan-panel-actions");
  const confirmBtn = el("button", "plan-action-btn", "Confirm (no workout change)");
  confirmBtn.type = "button";
  confirmBtn.addEventListener("click", () => planUpdateApply(cfg, pr.base_version, pr.weeks.filter((w, i) => !picks[i].checked).map((w) => w.monday)));
  actions.append(confirmBtn, back());
  panel.appendChild(actions);

  // what the ticks change: rows left as they are, text of the button; no week ticked, nothing to confirm
  function sync() {
    const applied = picks.filter((p) => p.checked).length;
    const partial = applied < picks.length;
    picks.forEach((p) => p.closest("tr").classList.toggle("is-ignored", !p.checked));
    Object.assign(all, { checked: applied > 0, indeterminate: partial && applied > 0, disabled: picks.every((p) => p.disabled) });
    if (!pr.changed) return;
    const weeks = pr.weeks.filter((w, i) => picks[i].checked);
    const n = weeks.reduce((sum, w) => sum + w.sessions_changed, 0);
    if (pr.weeks.length) summary.textContent = `${planCount(n, "workout")} would change over ${planCount(applied, "week")}${partial ? `; ${picks.length - applied} left as planned` : ""}.`;
    else summary.textContent = `Changes: ${pr.summary}.`;
    confirmBtn.textContent = partial ? `Confirm ${applied} of ${picks.length} weeks` : "Confirm";
    confirmBtn.disabled = picks.length > 0 && !applied;
  }
  sync();
}

// Volume of a changed week: one figure when it stays, else before → after
function planPreviewVolume(w) {
  const { before_km: before, after_km: after } = w;
  const td = el("td", "plan-pv-volume");
  if (before === after) td.append(el("span", "is-same", String(after)));
  else if (before == null || after == null) td.append(el("span", null, before == null ? `new: ${after}` : "removed"));
  else td.append(`${before} → `, el("span", after < before ? "plan-diff-down" : "plan-diff-up", String(after)));
  return td;
}

// First changes of a week, in words; the row opens on the others
const PLAN_PV_LINES = 2;
function planPreviewChanges(w) {
  const td = el("td", "plan-pv-changes");
  const lines = (w.days || []).filter((d) => d.changed).map((d) => [planDiffDay(d.date), planDiffWords(d)]);
  if (!lines.length) td.appendChild(el("span", "is-same", w.before_km === w.after_km ? "Details of the workouts" : "Volume only"));
  const shown = lines.length === PLAN_PV_LINES + 1 ? lines.length : PLAN_PV_LINES;
  lines.slice(0, shown).forEach(([day, text]) => {
    const line = td.appendChild(el("div"));
    line.append(el("b", null, day), text);
  });
  if (lines.length > shown) td.appendChild(el("div", "is-same", `and ${planCount(lines.length - shown, "other day")}`));
  return td;
}

// Tick of a changed week in the preview: ticked, its changes are applied
function planWeekPick(w, onChange) {
  const box = el("input");
  Object.assign(box, { type: "checkbox", checked: !w.kept, disabled: !w.keepable,
    title: w.keepable ? "Unticked: this week stays as planned, at the next updates too" : "Always applied: race, trip or interruption changed" });
  box.setAttribute("aria-label", `Apply week ${w.index}`);
  box.addEventListener("change", onChange);
  ["click", "keydown"].forEach((type) => box.addEventListener(type, (e) => e.stopPropagation())); // the row opens on a click
  return box;
}

// Applies an update (`cfg.apply`), from its preview or directly from the menu; `base`: version seen
// (refused by the server if the plan changed since). The result replaces the panel content.
async function planUpdateApply(cfg, base, keep) {
  const panel = document.getElementById("plan-update-panel");
  const done = planPanelToken();
  const back = el("button", "wk-secondary", "Back");
  back.type = "button";
  back.addEventListener("click", () => planUpdateMenu(cfg.kind));
  let u = null;
  try {
    const shown = await planRun("Saving the update…", async () => {
      const res = await cfg.apply(base, keep);
      u = res.update;
      return res.plan;
    });
    if (!shown || !done()) return;
    panel.hidden = false;
    panel.dataset.view = "";
    const actions = el("div", "plan-panel-actions");
    actions.appendChild(planPanelClose(panel));
    panel.replaceChildren(
      el("p", "plan-panel-summary", u.changed ? `Version ${u.version} saved: ${u.summary}.` : "No workout change: settings and computation date saved."),
      actions,
    );
  } catch (e) {
    if (done()) {
      panel.hidden = false;
      panel.replaceChildren(el("p", "load-note", e.status === 409 ? `${e.message}.` : `Failed: ${e.message}`), back);
    }
  }
}

// "Confirm" (applies at once) and "Preview" (shows the changes, then confirm) of one kind of update
function planUpdateActions(cfg, enabled = true) {
  const actions = el("div", "plan-panel-actions");
  const confirmBtn = planUpdateButton("Confirm", () => {
    const c = cfg();
    planUpdateApply(c, planLastData.saved.version ? planLastData.saved.version.number : null);
  });
  confirmBtn.title = "Applies the update now (a new version is created: it can be restored)";
  const preview = planUpdateButton("Preview", () => planUpdatePreview(cfg()));
  preview.classList.add("wk-secondary");
  preview.title = "Shows the changes week by week, then confirm";
  [confirmBtn, preview].forEach((b) => (b.disabled = !enabled));
  actions.append(confirmBtn, preview);
  return { actions, buttons: [confirmBtn, preview] };
}

// --- Organise mode: days, drag and drop, editor ------------------------------------------------

function planMainIndex(day) {
  return day.sessions.findIndex(
    (s) => ["E", "Q", "L", "T", "X"].includes(s.kind) || (s.kind === "V" && String(s.id || "").startsWith("bike-")),
  );
}

function planDayEditable(day, data) {
  if (!data.saved || !day.edit || day.date < data.today) return false;
  return !data.race || day.date < data.race.event_date;
}

// Monday (ISO) of the week of an ISO date.
function planMondayOf(iso) {
  const d = new Date(`${iso}T00:00:00`);
  d.setDate(d.getDate() - ((d.getDay() + 6) % 7));
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
}

// Past day (of the current or of a past week): its workouts can be reorganised within the same week
// (drag onto another day, to match what was actually done) and, in the current week, postponed to an
// upcoming day; the day itself is not edited otherwise.
function planDayMovableFrom(day, data) {
  return Boolean(data.saved && day.edit && day.date < data.today);
}

// Reorganisation of a week already started or past: both days in the same week, the target in the past.
function planIsReorganise(fromDate, toDate) {
  return toDate < planLastData.today && planMondayOf(fromDate) === planMondayOf(toDate);
}

function planDayByDate(date) {
  for (const w of planLastData.plan.weeks) {
    const d = w.days.find((x) => x.date === date);
    if (d) return d;
  }
  return null;
}

function planHasSettings(value) {
  return Boolean(value && (value.workout_id || value.km || value.minutes || value.long_variant)); // as has_settings (server)
}

// Day emptied by a move: no run, its strength stays (server: is_moved_away)
const PLAN_FREED = { kind: "rest", moved: true };

// Value to set on another day to put the workout displayed on this day there; its settings follow. `from` frees its
// original day (without it the planned workout comes back there); `like`: content of a workout added by hand,
// which stays the same in another week.
function planMoveValue(day) {
  const { override, kind, origin } = day.edit;
  const value = override && override.kind === kind ? { ...override } : { kind };
  delete value.from;
  if (origin) value.from = origin;
  else if (!value.like) value.like = day.date;
  return value;
}

// Extra workouts saved for a day (raw values; `extra` of a workout = index here).
function planExtras(date) {
  return [...(((planLastData && planLastData.overrides) || {}).extra || {})[date] || []];
}

function planSendExtras(date, values, set = undefined) {
  planSend("POST", "/overrides", { ...(set ? { set } : {}), extra: { [date]: values } });
}

// Workout types of the plan deleted from a day (strength, other sport).
function planRemoved(date) {
  return [...(((planLastData && planLastData.overrides) || {}).removed || {})[date] || []];
}

// Deletion of a workout: extra workout removed from the list (moved strength: also deleted from
// its original day, otherwise it would come back); plan strength deleted from the day.
function planDeleteSession(day, s) {
  if (s.extra != null) {
    const values = planExtras(day.date);
    const value = values[s.extra] || {};
    const body = { extra: { [day.date]: values.filter((_, k) => k !== s.extra) } };
    if (value.kind === "S" && value.from && value.from !== day.date) {
      body.removed = { [value.from]: [...new Set([...planRemoved(value.from), "S"])] };
    }
    planSend("POST", "/overrides", body);
    return;
  }
  planSend("POST", "/overrides", { removed: { [day.date]: [...new Set([...planRemoved(day.date), s.kind])] } });
}

// "Moved" chip on the type line of a workout taken from another day (drag and drop):
// its bubble gives the original and the new date.
function planMovedTag(day, sessionEls) {
  // explicit move only (the weekly template also re-orders workouts: not a move)
  const origin = day.edit && day.edit.override && day.edit.override.from && day.edit.origin;
  const i = planMainIndex(day);
  const row = i >= 0 && sessionEls[i] && sessionEls[i].querySelector(".plan-session-kind-row");
  if (!origin || origin === day.date || !row) return;
  const fmt = (d) => planDate(d, { weekday: "short", day: "2-digit", month: "2-digit" });
  const chip = el("span", "plan-moved", "Moved");
  chip.title = `Moved from ${fmt(origin)} to ${fmt(day.date)}`;
  row.appendChild(chip);
}

// Buttons of a day in Organise mode: change, add, double
function planDayTools(cell, day, data) {
  cell.classList.add("plan-day-editable");
  const head = cell.querySelector(".plan-day-head");
  const tools = el("span", "plan-day-tools");
  const pen = el("button", "wk-icon plan-day-pen");
  pen.appendChild(signIcon("pencil"));
  pen.type = "button";
  pen.title = "Change the main workout of this day";
  pen.addEventListener("click", () => planOpenEditor(cell, day, data));
  tools.appendChild(pen);
  if (planExtras(day.date).length < PLAN_MAX_EXTRA) {
    const add = el("button", "wk-icon plan-day-pen");
    add.appendChild(signIcon("plus"));
    add.type = "button";
    add.title = "Add a workout to this day (double, strength, bike, other sport)";
    add.addEventListener("click", () => planOpenEditor(cell, day, data, { add: true }));
    tools.appendChild(add);
  }
  const dbl = planDoubleButton(day, data);
  if (dbl) tools.appendChild(dbl);
  head.appendChild(tools);
}

// "×": always on strength and other sports; on the other extra workouts, in Organise mode
function planDeleteButtons(day, sessionEls) {
  day.sessions.forEach((s, i) => {
    if (!sessionEls[i] || !(["S", "O"].includes(s.kind) || (planEditing && s.extra != null))) return;
    const del = el("button", "wk-icon plan-extra-del");
    del.appendChild(signIcon("trash"));
    del.type = "button";
    del.title = s.kind === "S" ? "Delete this strength workout" : s.kind === "O" ? "Remove this sport from this day" : "Remove this extra workout";
    del.addEventListener("click", (e) => {
      e.preventDefault();
      e.stopPropagation();
      planDeleteSession(day, s);
    });
    const target = sessionEls[i].querySelector(".plan-session-head") || sessionEls[i];
    target.appendChild(del);
  });
}

// What a workout moves as: extra, main, strength or other sport; null when it stays (X: cross-training of an interruption)
function planDragType(sess, isMain) {
  if (sess.extra != null) return { type: "extra", index: sess.extra };
  if (isMain && sess.kind !== "X") return { type: "main" };
  if (sess.kind === "S") return { type: "strength" };
  return sess.kind === "O" ? { type: "sport" } : null;
}

// Drag and drop: always possible on a saved plan (without going through "Organise");
// main workout, strength and extra workouts each move on their own
function planDragSessions(day, sessionEls) {
  const main = planMainIndex(day);
  day.sessions.forEach((sess, i) => {
    const box = sessionEls[i];
    if (!box) return;
    const what = planDragType(sess, i === main);
    if (!what) return;
    box.draggable = true;
    box.classList.add("plan-draggable");
    if (!box.title) box.title = "Drag the workout onto another day to move it";
    box.addEventListener("dragstart", (e) => {
      e.stopPropagation();
      planDrag = { ...what, date: day.date };
      e.dataTransfer.effectAllowed = "move";
      e.dataTransfer.setData("text/plain", day.date);
      box.classList.add("plan-dragging");
    });
    box.addEventListener("dragend", () => {
      planDrag = null; // drag cancelled: another drag (text, file) must not move this workout
      box.classList.remove("plan-dragging");
      document.querySelectorAll(".plan-drop").forEach((x) => x.classList.remove("plan-drop"));
    });
  });
}

function planDropTarget(cell, day) {
  cell.addEventListener("dragover", (e) => {
    if (!planDrag || planDrag.date === day.date) return;
    e.preventDefault();
    e.dataTransfer.dropEffect = "move";
    cell.classList.add("plan-drop");
  });
  cell.addEventListener("dragleave", (e) => {
    if (!cell.contains(e.relatedTarget)) cell.classList.remove("plan-drop");
  });
  cell.addEventListener("drop", (e) => {
    e.preventDefault();
    cell.classList.remove("plan-drop");
    const drag = planDrag;
    planDrag = null;
    if (!drag || drag.date === day.date) return;
    if (drag.type === "main") planDrop(drag.date, day.date, cell, drag.past);
    else planDropAside(drag, day.date);
  });
}

// Called by planRenderWeeks for each day; `sessionEls`: workout elements, in order.
function planEditDecorateDay(cell, day, data, sessionEls) {
  const edit = day.edit;
  if (!edit) return;
  if (edit.override) cell.classList.add("plan-day-edited");
  if (edit.pattern) cell.classList.add("plan-day-pattern");
  if (edit.override || edit.pattern) {
    cell.title = edit.override ? "Modified by you: day and type kept on updates" : "Template layout";
  }
  planDoubleMark(cell, day, data);
  planMovedTag(day, sessionEls);
  if (!planDayEditable(day, data)) {
    if (planDayMovableFrom(day, data)) planDecorateMovableDay(day, sessionEls, cell);
    return;
  }
  if (planEditing) planDayTools(cell, day, data);
  planDeleteButtons(day, sessionEls);
  planDragSessions(day, sessionEls);
  planDropTarget(cell, day);
}

// Past day of the current week: main workout and strength draggable to an upcoming day
// (postponing a workout not done), without dropping onto this day.
function planDecorateMovableDay(day, sessionEls, cell) {
  const main = planMainIndex(day);
  // drop target: another workout of the same week (what was done on another day than planned)
  const accepts = () => planDrag && planDrag.type === "main" && planDrag.date !== day.date
    && planMondayOf(planDrag.date) === planMondayOf(day.date);
  cell.addEventListener("dragover", (e) => {
    if (!accepts()) return;
    e.preventDefault();
    e.dataTransfer.dropEffect = "move";
    cell.classList.add("plan-drop");
  });
  cell.addEventListener("dragleave", (e) => {
    if (!cell.contains(e.relatedTarget)) cell.classList.remove("plan-drop");
  });
  cell.addEventListener("drop", (e) => {
    if (!accepts()) return;
    e.preventDefault();
    cell.classList.remove("plan-drop");
    const drag = planDrag;
    planDrag = null;
    planDrop(drag.date, day.date, cell, drag.past);
  });
  day.sessions.forEach((sess, i) => {
    const box = sessionEls[i];
    if (!box || sess.extra != null || (i !== main && sess.kind !== "S")) return;
    const what = i === main ? { type: "main" } : { type: "strength" };
    box.draggable = true;
    box.classList.add("plan-draggable");
    box.title = "Done on another day? Drag it onto that day of the week to swap them. Not done? Drag it onto an upcoming day to postpone it";
    box.addEventListener("dragstart", (e) => {
      e.stopPropagation();
      planDrag = { ...what, date: day.date, past: true };
      e.dataTransfer.effectAllowed = "move";
      e.dataTransfer.setData("text/plain", day.date);
      box.classList.add("plan-dragging");
    });
    box.addEventListener("dragend", () => {
      planDrag = null;
      box.classList.remove("plan-dragging");
      document.querySelectorAll(".plan-drop").forEach((x) => x.classList.remove("plan-drop"));
    });
  });
}

// Drop of a strength workout, an other sport or an extra workout: it joins the extra workouts of the target day; an extra run dropped on a
// day without a run becomes the workout of that day.
function planDropAside(drag, toDate) {
  const target = planExtras(toDate);
  if (target.length >= PLAN_MAX_EXTRA) {
    planEditMessage(`Already ${PLAN_MAX_EXTRA} extra workouts on that day.`);
    return;
  }
  if (drag.type === "strength") {
    planSendExtras(toDate, [...target, { kind: "S", from: drag.date }]);
    return;
  }
  if (drag.type === "sport") { // sport of every week: moved for this week only
    const s = planDayByDate(drag.date).sessions.find((x) => x.kind === "O" && x.extra == null);
    planSend("POST", "/overrides", {
      extra: { [toDate]: [...target, { kind: "O", sport: s.sport, minutes: Math.round(s.total_s / 60) }] },
      removed: { [drag.date]: [...new Set([...planRemoved(drag.date), "O"])] },
    });
    return;
  }
  const source = planExtras(drag.date);
  const raw = source[drag.index];
  if (!raw) return;
  const value = raw.from || raw.like || raw.kind === "O" ? raw : { ...raw, like: drag.date }; // same workout in another week
  const left = source.filter((_, k) => k !== drag.index);
  const dst = planDayByDate(toDate);
  if (!["S", "O"].includes(value.kind) && dst && planMainIndex(dst) < 0) {
    planSendExtras(drag.date, left, { [toDate]: value });
    return;
  }
  if (value.from === toDate && value.kind === "S") { // the planned strength returns alone to its original day
    planSendExtras(drag.date, left);
    return;
  }
  planSend("POST", "/overrides", {
    extra: { [drag.date]: left, [toDate]: [...target, value] },
  });
}

// Drop: free day -> the workout is moved there; occupied day -> choice between swapping the two
// workouts and adding this one to the day (two workouts that day, the original day is freed).
// Workout of a past day (`past`) moved to an upcoming day: no swap (the past day is frozen), it
// replaces the workout of the target day or is added to it. Within a week already started (target in
// the past, same week): swap, to match what was actually done.
function planDrop(fromDate, toDate, cell, past = false) {
  if (!fromDate || fromDate === toDate) return;
  const src = planDayByDate(fromDate);
  const dst = planDayByDate(toDate);
  if (!src || !dst || planMainIndex(src) < 0) return;
  const there = dst.sessions[planMainIndex(dst)];
  const free = !there || there.kind === "X"; // the cross-training of an interruption stays on its day, beside the workout dropped
  const value = planMoveValue(src);
  const reorganise = planIsReorganise(fromDate, toDate);
  if (past && !reorganise) {
    // original day already modified (custom workout...): it is not freed by itself,
    // it is marked "postponed" (only change allowed on a past day)
    const freed = src.edit.override ? { [fromDate]: PLAN_FREED } : {};
    const replace = () => planSend("POST", "/overrides", { set: { [toDate]: value, ...freed } });
    const canAddPast = PLAN_EXTRA_KINDS.some(([k]) => k === value.kind) && planExtras(toDate).length < PLAN_MAX_EXTRA;
    if (free || !canAddPast) {
      replace();
      return;
    }
    planDropMenu(cell, [
      ["Add to this day", "Two workouts that day", null,
        () => planSendExtras(toDate, [...planExtras(toDate), value], Object.keys(freed).length ? freed : undefined)],
      ["Replace", "The postponed workout takes the place of the one planned that day", "wk-secondary", replace],
      ["Cancel", "Change nothing", "wk-secondary", () => {}],
    ]);
    return;
  }
  const swap = () => {
    const changes = { [toDate]: value };
    changes[fromDate] = free ? PLAN_FREED : planMoveValue(dst);
    planSend("POST", "/overrides", { set: changes });
  };
  const canAdd = !reorganise && PLAN_EXTRA_KINDS.some(([k]) => k === value.kind) && planExtras(toDate).length < PLAN_MAX_EXTRA;
  if (free || !canAdd) {
    swap();
    return;
  }
  planDropMenu(cell, [
    ["Add to this day", "Two workouts that day; the original day is freed", null,
      () => planSendExtras(toDate, [...planExtras(toDate), value], { [fromDate]: PLAN_FREED })],
    ["Swap", "Each workout takes the other's day", "wk-secondary", swap],
    ["Cancel", "Change nothing", "wk-secondary", () => {}],
  ]);
}

// Small choice menu placed on the target day; `choices`: [label, tooltip, class, action].
function planDropMenu(cell, choices) {
  document.querySelectorAll(".plan-drop-menu").forEach((m) => m.remove());
  const menu = el("div", "plan-drop-menu");
  menu.appendChild(el("span", "plan-drop-menu-title", "This day already has a workout:"));
  choices.forEach(([label, title, cls, fn]) => {
    const b = el("button", cls, label);
    b.type = "button";
    b.title = title;
    b.addEventListener("click", () => {
      menu.remove();
      fn();
    });
    menu.appendChild(b);
  });
  cell.appendChild(menu);
  menu.querySelector("button").focus();
}

// "Edit this week" menu (Edit mode, current or upcoming week), over the whole
// width of the week: intensity, recovery week, workouts per week from it,
// layout applied to the following weeks. Open / closed kept between two renders.
const planWeekEditOpen = new Set();

function planEditDecorateWeek(weekEl, w, data) {
  if (!planEditing || !data.saved || w.race_week || w.days[6].date < data.today) return;
  const menu = el("details", "plan-week-edit");
  menu.open = planWeekEditOpen.has(w.monday);
  menu.addEventListener("toggle", () => (menu.open ? planWeekEditOpen.add(w.monday) : planWeekEditOpen.delete(w.monday)));
  menu.appendChild(el("summary", null, "Edit this week"));
  const grid = el("div", "plan-week-edit-grid");
  menu.appendChild(grid);
  weekEl.appendChild(menu);
  planWeekSettingsControl(grid, w, data);
  planRunsControl(grid, w, data);
  planPatternButton(grid, w, data);
}

// Layout of the week (type per day) applied to the following weeks.
function planPatternButton(weekEl, w, data) {
  const last = data.plan.weeks[data.plan.weeks.length - 1];
  const next = new Date(`${w.monday}T00:00:00`);
  next.setDate(next.getDate() + 7);
  const nextIso = `${next.getFullYear()}-${String(next.getMonth() + 1).padStart(2, "0")}-${String(next.getDate()).padStart(2, "0")}`;
  if (nextIso > last.monday || w.days[6].date < data.today) return;
  const btn = el("button", "wk-secondary plan-pattern-btn", "Apply this layout to the following weeks");
  btn.type = "button";
  btn.addEventListener("click", async () => {
    const days = {};
    w.days.forEach((d, i) => (days[String(i)] = d.edit && d.edit.kind !== "S" ? d.edit.kind : "rest"));
    const text = Object.entries(days).map(([i, k]) => `${PLAN_DAY_SHORT[+i]} ${PLAN_KIND_SHORT[k]}`).join(", ");
    if (!(await appConfirm(`W${w.index} layout (${text}) for all the following weeks? The workouts of each week are spread over these days; ` +
      "their day changes are replaced; the last 2 weeks before the race keep their layout.",
      { title: "Apply the layout", ok: "Apply" }))) return;
    planSend("PUT", "/pattern", { from: nextIso, days });
  });
  weekEl.appendChild(btn);
}

// Settings of a current or upcoming week: own intensity (instead of the plan's) and
// recovery week imposed or removed (scheduling constraints, even outside the plan structure).
function planWeekSettingsControl(weekEl, w, data) {
  if (w.race_week || w.days[6].date < data.today) return;
  const plan = data.plan;
  const own = (plan.week_adjust || {})[w.monday];
  const forced = (plan.recovery_weeks || {})[w.monday];
  const box = weekEl; // rows placed directly in the menu grid

  const adj = el("label", "plan-runs-from");
  adj.appendChild(el("span", null, "Week intensity"));
  const adjSelect = el("select");
  const planLevel = plan.adjust || 0;
  const sign = (v) => `${v > 0 ? "+" : ""}${v}`;
  planFillSelect(adjSelect, [["", `The plan's (${sign(planLevel)})`],
    ...[-2, -1, 0, 1, 2].map((v) => [String(v), `${sign(v)} ${(PLAN_ADJUST_LEVELS.find(([l]) => l === v) || [0, ""])[1]}`])],
  own === undefined ? "" : String(own));
  adjSelect.addEventListener("change", () =>
    planSend("PUT", "/week", { monday: w.monday, adjust: adjSelect.value === "" ? null : Number(adjSelect.value) }));
  adj.appendChild(adjSelect);
  box.appendChild(adj);

  // test race, taper: structure kept (no recovery week setting)
  if (!w.test && !(w.phase === "taper")) {
    const rec = el("label", "plan-runs-from");
    rec.appendChild(el("span", null, "Recovery week"));
    const recSelect = el("select");
    const auto = forced === undefined ? (w.recovery_week ? "yes" : "no") : "according to the structure";
    planFillSelect(recSelect, [["", `Auto (${auto})`], ["1", "Yes (−20 %)"], ["0", "No"]],
      forced === undefined ? "" : forced ? "1" : "0");
    recSelect.title = "Moves the recovery weeks according to your constraints: volume −20 %, shorter long run and lighter workouts, or a normal load week (volume, long run and workouts of a load week).";
    recSelect.addEventListener("change", () =>
      planSend("PUT", "/week", { monday: w.monday, recovery: recSelect.value === "" ? null : recSelect.value === "1" }));
    rec.appendChild(recSelect);
    box.appendChild(rec);
  }
}

// Number of workouts per week from this week (current or upcoming week, excluding
// race week): the rest of the plan is recomputed with this template.
function planRunsControl(weekEl, w, data) {
  if (w.race_week || w.days[6].date < data.today) return;
  const plan = data.plan;
  const current = w.runs || plan.runs_per_week;
  const row = el("label", "plan-runs-from");
  row.appendChild(el("span", null, "Running workouts per week from this week"));
  const select = el("select");
  const max = plan.goal === "marathon" ? 6 : 7;
  planFillSelect(select, Array.from({ length: max - 1 }, (_, i) => [String(i + 2), String(i + 2)]), String(current));
  select.addEventListener("change", async () => {
    const n = Number(select.value);
    if (!(await appConfirm(`The rest of the plan is recomputed (planned volume kept, within what ${n} runs can carry); ` +
      "changes already made to the following weeks are replaced.",
      { title: `${n} runs per week from W${w.index}`, ok: "Apply" }))) {
      select.value = String(current);
      return;
    }
    planSend("PUT", "/runs", { from: w.monday, runs: n });
  });
  row.appendChild(select);
  weekEl.appendChild(row);
}

async function planLibrary(goal) {
  if (!planLibraryCache[goal]) {
    const res = await fetch(`/api/plan/library?goal=${encodeURIComponent(goal)}`);
    planLibraryCache[goal] = res.ok ? await res.json() : [];
  }
  return planLibraryCache[goal];
}

// Buttons that give the day back what the plan schedules
function planRestoreButtons(form, day) {
  [["S", "Restore the strength workout", "The strength workout planned by the plan comes back to this day"],
    ["O", "Restore the weekly sport", "The sport of every week comes back to this day"]].forEach(([removed, label, title]) => {
    if (!planRemoved(day.date).includes(removed)) return;
    const back = el("button", "wk-secondary", label);
    back.type = "button";
    back.title = title;
    back.addEventListener("click", () => planSend("POST", "/overrides", {
      removed: { [day.date]: planRemoved(day.date).filter((k) => k !== removed) },
    }));
    form.appendChild(back);
  });
  if (day.edit.override) {
    const restore = el("button", "wk-secondary", "Restore the plan");
    restore.type = "button";
    restore.title = "Removes your change: the day takes back what the plan schedules";
    restore.addEventListener("click", () => planSend("POST", "/overrides", { restore: [day.date] }));
    form.appendChild(restore);
  }
}

// Workout typed in the editor; null when the duration of the sport is not valid
function planEditorValue({ kind, workout, km, minutes, sport, sportMinutes }) {
  const value = { kind: kind.value };
  if (kind.value === "Q" && workout.value) value.workout_id = workout.value;
  if (["E", "L"].includes(kind.value) && km.value) value.km = parseFloat(km.value);
  if (kind.value === "V" && minutes.value) value.minutes = parseInt(minutes.value, 10);
  if (kind.value === "O") {
    if (sportMinutes() === null) return null;
    Object.assign(value, { sport: sport.value, minutes: sportMinutes() });
  }
  return value;
}

// Day editor: main workout (type, settings, rest) or, with `add`, extra workout.
async function planOpenEditor(cell, day, data, { add = false } = {}) {
  document.querySelectorAll(".plan-editor").forEach((f) => f.remove());
  const edit = day.edit;
  const current = add ? {} : edit.override || {};
  const form = el("form", "plan-editor");
  if (add) form.appendChild(el("span", "plan-editor-title", "Extra workout on this day"));
  const kind = el("select");
  kind.setAttribute("aria-label", "Workout type");
  planFillSelect(kind, add ? PLAN_EXTRA_KINDS : PLAN_EDIT_KINDS, add ? "E" : edit.kind);
  const workout = el("select");
  workout.setAttribute("aria-label", "Quality workout");
  const km = el("input");
  Object.assign(km, { type: "number", min: 3, max: 45, step: 0.5, placeholder: "km auto", value: current.km || "" });
  km.setAttribute("aria-label", "Distance (km)");
  const minutes = el("input");
  Object.assign(minutes, { type: "number", min: 20, max: 300, step: 5, placeholder: "60 min", value: current.minutes || "" });
  minutes.setAttribute("aria-label", "Bike duration (min)");
  const { sport, hours, minutes: sportMinutes } = planSportFields(); // plan_sports.js
  const library = await planLibrary(data.plan.goal);
  planFillSelect(workout, [["", "Auto"], ...library.map((w) => [w.id, `${w.category} · ${w.name}`])],
    current.workout_id || "");
  const opened = () => [kind.value, workout.value, km.value, minutes.value].join("|");
  const untouched = opened();
  const sync = () => {
    workout.hidden = kind.value !== "Q";
    km.hidden = !["E", "L"].includes(kind.value);
    minutes.hidden = kind.value !== "V";
    sport.hidden = hours.hidden = kind.value !== "O";
  };
  kind.addEventListener("change", sync);
  sync();
  const apply = el("button", null, add ? "Add" : "Apply");
  apply.type = "submit";
  const cancel = el("button", "wk-secondary", "Cancel");
  cancel.type = "button";
  cancel.addEventListener("click", () => form.remove());
  form.append(kind, workout, km, minutes, sport, hours, apply);
  if (!add) planRestoreButtons(form, day);
  form.appendChild(cancel);
  form.addEventListener("submit", (e) => {
    e.preventDefault();
    const value = planEditorValue({ kind, workout, km, minutes, sport, sportMinutes });
    if (!value) return;
    if (add) {
      planSendExtras(day.date, [...planExtras(day.date), value]);
      return;
    }
    if (opened() === untouched) { // nothing changed: the displayed workout stays as it is
      form.remove();
      return;
    }
    if (kind.value === "L" && edit.kind === "L" && current.long_variant) value.long_variant = current.long_variant; // new distance, same format
    // same type without settings: the displayed workout is kept (and its original place)
    if (!planHasSettings(value) && kind.value === edit.kind && edit.origin) value.from = edit.origin;
    planSend("POST", "/overrides", { set: { [day.date]: value } });
  });
  cell.appendChild(form);
  kind.focus();
}

// --- Double threshold on demand (app/plan/double_threshold.py) ---------------------------------
// Option turned on in the Tuning tab, advanced level only: "2×T" in the tools of an upcoming day
// (Organise mode only) places a morning + evening sub-threshold workout; the next days are adapted
// (hard workout the next day -> easy run, quality budget of the week). The day carries a
// "Double threshold" tag whose "×" gives the adapted days back to the plan.
function planDoubleState(data) {
  return data.double_threshold || { enabled: false, level_ok: false, doubles: [], eligible: [] };
}

function planDoubleButton(day, data) {
  const st = planDoubleState(data);
  // offered only on the days where the server accepts it (not after a hard day, not near the race...)
  if (!(st.eligible || []).includes(day.date)) return null;
  const b = el("button", "wk-icon plan-day-pen plan-double-btn", "2×T");
  b.type = "button";
  b.title = "Double threshold this day: morning long reps + evening short reps at sub-threshold; the next days are adapted";
  b.addEventListener("click", async () => {
    const ok = await appConfirm("Morning: long reps (2000 m or 6 min) at sub-threshold. Evening, 6-8 h later: short reps " +
      "(1000 m or 400 m) at threshold, controlled. A hard workout the next day becomes an easy run, and the week's " +
      "remaining quality is reduced if needed.", { title: `Double threshold · ${planShortDate(day.date)}`, ok: "Place it" });
    if (!ok) return;
    try {
      const res = await planRun("Placing the double threshold…", () => planApi("PUT", "/double-threshold", { day: day.date, on: true }));
      if (res && (res.double_notes || []).length) appAlert(res.double_notes.join(" "));
    } catch (e) {
      appAlert(`Double threshold not placed: ${e.message}.`);
    }
  });
  return b;
}

function planDoubleMark(cell, day, data) {
  if (!planDoubleState(data).doubles.includes(day.date)) return;
  cell.classList.add("plan-day-double");
  const tag = el("span", "wk-tag plan-double-tag", "2× threshold");
  tag.title = "Morning + evening sub-threshold (Norwegian method). The adapted days go back to the plan when it is removed.";
  if (day.date >= data.today) {
    const del = el("button", "wk-icon plan-extra-del");
    del.appendChild(signIcon("close"));
    del.type = "button";
    del.title = "Remove the double threshold: this day and the adapted days go back to the plan";
    del.addEventListener("click", (e) => {
      e.stopPropagation();
      planSend("PUT", "/double-threshold", { day: day.date, on: false });
    });
    tag.appendChild(del);
  }
  cell.querySelector(".plan-day-head").appendChild(tag);
}
