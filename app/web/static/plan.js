// Plan tab: week-by-week plan towards a race, computed server-side
// (/api/plan) from actual recent volume. Server text always via textContent.
// `el()` is defined in performance.js (loaded before).

const PLAN_PREFS_KEY = "plan-prefs";
const PLAN_SAVED_KEY = "plan-saved-id"; // displayed saved plan ("" = new plan)
const PLAN_MANUAL = "manual"; // race entered by hand (date + distance)
const PLAN_MAINTENANCE = "maintenance"; // fitness maintenance plan, without a race
const PLAN_DEFAULT_KM = "21.1";
// icon: type pictogram, to tell running, cycling and strength apart at a glance on the same day
// Function of an easy run (app/plan/easy_runs.py ROLE_LABELS)
// full names (label tooltip)
const PLAN_EASY_ROLE_NAMES = {
  recovery: "recovery", assimilation: "assimilation", development: "aerobic development", strides: "stride maintenance",
};

const PLAN_KIND = {
  Q: { label: "Quality", cls: "plan-q", get color() { return THEME.amber; }, icon: "⚡" },
  L: { label: "Long", cls: "plan-l", get color() { return THEME.blue; }, icon: "\u{1F3C3}" },
  E: { label: "Easy", cls: "plan-e", get color() { return THEME.green; }, icon: "\u{1F3C3}" },
  V: { label: "Bike", cls: "plan-v", get color() { return THEME.teal; }, icon: "\u{1F6B4}" },
  X: { label: "Cross-training", cls: "plan-v", get color() { return THEME.teal; }, icon: "\u{1F6B6}" },
  S: { label: "Strength", cls: "plan-s", get color() { return THEME.violet; }, icon: "\u{1F3CB}" },
  R: { label: "Race", cls: "plan-r", get color() { return THEME.white; }, icon: "\u{1F3C1}" },
  T: { label: "Test race", cls: "plan-r", get color() { return THEME.white; }, icon: "\u{1F3C1}" },
};
// hex: suffixed with an opacity for recovery weeks; re-read at each render (theme)
const planBarColor = () => THEME.blue;
const PLAN_PHASE_HINTS = {
  base: "easy volume",
  build: "threshold and VO2max",
  specific: "race pace",
  taper: "freshness",
};
const PLAN_MAINTENANCE_HINT = "maintenance (stable volume, quality workouts in turn)";
const PLAN_GOAL_LABELS = { "5k": "5 km", "10k": "10 km", half: "Half marathon", marathon: "Marathon" };
// race distance of each plan type ("Distance" choice of the form)
const PLAN_GOAL_KM = { "5k": 5, "10k": 10, half: 21.0975, marathon: 42.195 };
const PLAN_GOAL_OPTION = { "5k": "5 km", "10k": "10 km", half: "Half marathon (21.1 km)", marathon: "Marathon (42.2 km)" };

let planChart = null;
let planControlsReady = false;
let planLastData = null;
let planSavedReady = false;
let planSavedListLoaded = false;
let planSavedCount = 0;
// weeks expanded by the user, kept from one render to the next (changes, update)
let planOpenWeeks = null;
let planOpenWeeksKey = null;

function planSavedId() {
  try {
    return localStorage.getItem(PLAN_SAVED_KEY) || "";
  } catch {
    return "";
  }
}

function planSetSavedId(id) {
  try {
    localStorage.setItem(PLAN_SAVED_KEY, id);
  } catch {
    /* storage unavailable: back to the new plan at the next launch */
  }
}

function planDateTime(iso) {
  return new Date(iso).toLocaleString("en-GB", { day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit" });
}

// List of saved plans in the menu above the settings.
async function planLoadSavedList() {
  const res = await fetch("/api/plan/saved");
  if (!res.ok) return;
  const plans = await res.json();
  planSavedCount = plans.length;
  document.getElementById("plan-delete-all-btn").hidden = !plans.length;
  const current = planSavedId();
  planFillSelect(
    document.getElementById("plan-saved"),
    [["", "New plan (not saved)"], ...plans.map((p) => [String(p.id), `${p.name} — ${p.race_date ? planDate(p.race_date) : "maintenance"}`])],
    current,
  );
  if (document.getElementById("plan-saved").value !== current) planSetSavedId("");
}

function planInitSaved() {
  if (planSavedReady) return;
  planSavedReady = true;
  const picker = document.getElementById("plan-saved");
  if (!picker.querySelector(":scope > button")) {
    const button = document.createElement("button");
    button.appendChild(document.createElement("selectedcontent"));
    picker.prepend(button);
  }
  document.getElementById("plan-saved").addEventListener("change", (e) => {
    planSetSavedId(e.target.value);
    // without waiting for the computation: the buttons and the state of the old plan do not stay displayed
    document.getElementById("plan-saved-box").classList.add("is-pending"); // space kept (no jump)
    document.getElementById("plan-status").classList.add("is-pending"); // hidden, height kept
    loadPlan();
  });
  document.getElementById("plan-save-btn").addEventListener("click", planSave);
  planEditInit(); // update, versions, Organise mode (plan_edit.js)
  document.getElementById("plan-delete-btn").addEventListener("click", planDelete);
  document.getElementById("plan-delete-all-btn").addEventListener("click", planDeleteAll);
}

async function planDeleteAll() {
  const n = planSavedCount;
  if (!(await appConfirm(`Delete the ${n} saved plan${n > 1 ? "s" : ""} and all their versions? This cannot be undone.`,
    { title: "Delete all plans", ok: "Delete all", danger: true }))) return;
  try {
    await planRun("Deleting plans…", async () => {
      const res = await fetch("/api/plan/saved", { method: "DELETE" });
      if (!res.ok) throw new Error(`deletion refused (${res.status})`);
      planSetSavedId("");
      await planLoadSavedList();
      return planFetchCurrent();
    });
  } catch (e) {
    planStatusMessage(`Failed: ${e.message}`);
  }
}

async function planDelete() {
  const name = document.getElementById("plan-saved").selectedOptions[0]?.text || "this plan";
  if (!(await appConfirm(`Delete "${name}" and all its versions? This cannot be undone.`,
    { title: "Delete the plan", ok: "Delete", danger: true }))) return;
  const id = planSavedId();
  try {
    await planRun("Deleting the plan…", async () => {
      const res = await fetch(`/api/plan/saved/${id}`, { method: "DELETE" });
      if (!res.ok && res.status !== 404) throw new Error(`deletion refused (${res.status})`);
      planSetSavedId("");
      await planLoadSavedList();
      return planFetchCurrent();
    });
  } catch (e) {
    planStatusMessage(`Failed: ${e.message}`);
  }
}

async function planSave() {
  if (!planLastData || !planLastData.plan) return;
  const input = document.getElementById("plan-save-name");
  const name = input.value.trim() || (planLastData.race ? planLastData.race.name : "Fitness maintenance");
  const params = Object.fromEntries(new URLSearchParams(planQuery()));
  try {
    await planRun("Saving the plan…", async () => {
      const res = await fetch("/api/plan/saved", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ name, params }),
      });
      if (!res.ok) throw new Error(`save refused (${res.status})`);
      const saved = await res.json();
      input.value = "";
      planSetSavedId(String(saved.id));
      await planLoadSavedList();
      return planFetchCurrent();
    });
  } catch (e) {
    planStatusMessage(`Save failed: ${e.message}`);
  }
}

// Plan bar: save (new plan) or update / deletion (saved plan);
// the plan state (version, computation, new runs) is in the status line (planRenderStatus).
function planRenderSavedBar(data) {
  const saved = data.saved;
  document.getElementById("plan-save-box").hidden = Boolean(saved);
  document.getElementById("plan-saved-box").hidden = !saved;
  document.getElementById("plan-saved-box").classList.remove("is-pending");
  const saveBtn = document.getElementById("plan-save-btn");
  saveBtn.disabled = !data.plan;
  document.getElementById("plan-setup").hidden = Boolean(saved); // settings: new plan only
  document.querySelector(".plan-manage").classList.toggle("is-new", !saved); // card reduced to the selector
  planRenderStatus(data); // plan_status.js
}

function planLoadPrefs() {
  try {
    return JSON.parse(localStorage.getItem(PLAN_PREFS_KEY)) || {};
  } catch {
    return {};
  }
}

function planSavePrefs() {
  const old = planLoadPrefs();
  const event = document.getElementById("plan-event").value;
  const prefs = {
    event,
    goal: document.getElementById("plan-goal").value,
    runs: document.getElementById("plan-runs").value,
    maintWeeks: document.getElementById("plan-maint-weeks").value,
    quality: document.getElementById("plan-quality").value,
    date: document.getElementById("plan-date").value,
    start: document.getElementById("plan-start").value,
    km: document.getElementById("plan-km").value,
    mas: document.getElementById("plan-mas").value,
    maxKm: document.getElementById("plan-max-km").value,
    strengthN: document.getElementById("plan-strength").value,
    longRun: document.getElementById("plan-long").checked,
    bike: document.getElementById("plan-bike").checked,
    tests: document.getElementById("plan-tests").checked,
    kind: document.getElementById("plan-kind").value,
    gain: document.getElementById("plan-gain").value,
    loss: document.getElementById("plan-loss").value,
    priority: document.getElementById("plan-priority").value,
    others: document.getElementById("plan-others").checked,
    ...planLayoutPrefs(), // plan_layout.js
    // target time and set endurance remembered per race
    targets: { ...(old.targets || {}), [event]: document.getElementById("plan-target").value.trim() },
    endurance: { ...(old.endurance || {}), [event]: planEnduranceValue() },
    racePct: { ...(old.racePct || {}), [event]: document.getElementById("plan-race-pct").value },
  };
  try {
    localStorage.setItem(PLAN_PREFS_KEY, JSON.stringify(prefs));
  } catch {
    /* storage unavailable: preferences not remembered */
  }
}

// "1:20:00", "1h20", "1h20:30", "45:00", "38" (minutes). `h:mm` beyond 15 km, otherwise `mm:ss`.
function planParseTime(text, distanceKm) {
  const t = (text || "").trim().toLowerCase().replace(/\s/g, "");
  if (!t) return null;
  let m = t.match(/^(\d{1,2})h(\d{1,2})?(?::(\d{2}))?$/);
  if (m) return +m[1] * 3600 + +(m[2] || 0) * 60 + +(m[3] || 0);
  m = t.match(/^(\d{1,2}):(\d{2}):(\d{2})$/);
  if (m) return +m[1] * 3600 + +m[2] * 60 + +m[3];
  m = t.match(/^(\d{1,3}):(\d{2})$/);
  if (m) return (distanceKm || 0) >= 15 && +m[1] <= 9 ? +m[1] * 3600 + +m[2] * 60 : +m[1] * 60 + +m[2];
  m = t.match(/^(\d{1,3})$/);
  if (m) return +m[1] * 60;
  return NaN;
}

function planFmtTime(s) {
  return fmtClock(s); // format.js
}

// 0.825 -> "82.5 %"; 13.6 -> "13.6"
function planPct(x) {
  return `${planNum(Math.round(x * 1000) / 10)} %`;
}

function planNum(x) {
  return String(x);
}

function planFillSelect(select, options, value) {
  // a stylable list keeps its <button><selectedcontent> (plan selector: fade of a long name, style.css)
  select.replaceChildren(...select.querySelectorAll(":scope > button"));
  options.forEach(([v, label]) => {
    const opt = el("option", null, label);
    opt.value = v;
    select.appendChild(opt);
  });
  if (value !== undefined && options.some(([v]) => v === value)) select.value = value;
}

// Season option of the picker: the race (priority) and the B / C races of Calendar placed before it
let planSeasonEvents = [];
function planSeasonBefore(e, events) {
  return events.filter((o) => o.id !== e.id && ["B", "C"].includes(o.priority) && o.event_date < e.event_date
    && o.days_left >= 0);
}

// hover of the Target picker: the B / C races of the chosen season
function planSeasonTitle() {
  const select = document.getElementById("plan-event");
  const e = planSeasonEvents.find((o) => String(o.id) === select.value);
  const before = e ? planSeasonBefore(e, planSeasonEvents) : [];
  select.title = before.length ? `Placed in the plan: ${before.map((o) => `${o.name} (${o.priority}, ${planDate(o.event_date)})`).join(", ")}` : "";
}

function planSeasonOption(e, events) {
  const before = planSeasonBefore(e, events);
  const extra = before.length ? ` · +${before.length} B/C race${before.length > 1 ? "s" : ""}` : "";
  return `${e.name}${e.priority ? ` (${e.priority})` : ""} — ${planDate(e.event_date)}${extra}`;
}

function planInitControls(data) {
  const prefs = planLoadPrefs();
  planSeasonEvents = data.events;
  planFillSelect(
    document.getElementById("plan-event"),
    [
      [PLAN_MAINTENANCE, "Fitness maintenance (no race)"],
      ...data.events.map((e) => [String(e.id), planSeasonOption(e, data.events)]),
      [PLAN_MANUAL, "Custom date…"],
    ],
    // default: the next A race (a B / C race is placed inside its season), else the next race
    prefs.event ?? (data.events.length ? String((data.events.find((e) => e.priority === "A") || data.events[0]).id) : PLAN_MAINTENANCE),
  );
  planSeasonTitle();
  const dateInput = document.getElementById("plan-date");
  dateInput.min = planIsoDate(1);
  dateInput.value = prefs.date || "";
  document.getElementById("plan-km").value = prefs.km || PLAN_DEFAULT_KM;
  document.getElementById("plan-kind").value = prefs.kind || "road";
  document.getElementById("plan-gain").value = prefs.gain || "";
  document.getElementById("plan-loss").value = prefs.loss || "";
  document.getElementById("plan-priority").value = prefs.priority || "A";
  document.getElementById("plan-others").checked = prefs.others ?? true;
  const startInput = document.getElementById("plan-start");
  // start possible in a past week (12 at most, like the server): past weeks
  // compared with completed runs
  startInput.min = planIsoDate(-7 * 12);
  startInput.value = prefs.start && prefs.start >= startInput.min ? prefs.start : "";
  planFillSelect(document.getElementById("plan-goal"),
    [["", "Auto (from the race)"], ...data.goals.map((g) => [g, PLAN_GOAL_OPTION[g] || PLAN_GOAL_LABELS[g] || g])], prefs.goal ?? "");
  planToggleManual();
  planFillSelect(document.getElementById("plan-runs"),
    [["", data.recent.runs_per_week ? `Auto (${data.recent.runs_per_week})` : "Auto"], ...[2, 3, 4, 5, 6].map((n) => [String(n), String(n)]),
      ["7", "7 (5 km to half marathon; 6 at most otherwise)"]],
    prefs.runs ?? "");
  document.getElementById("plan-quality").value = prefs.quality || "0";
  document.getElementById("plan-maint-weeks").value = prefs.maintWeeks || "4";
  document.getElementById("plan-strength").value = planStrengthPref(prefs);
  document.getElementById("plan-long").checked = prefs.longRun ?? true;
  document.getElementById("plan-bike").checked = prefs.bike ?? false;
  document.getElementById("plan-tests").checked = prefs.tests ?? true;
  document.getElementById("plan-mas").value = prefs.mas || "";
  document.getElementById("plan-max-km").value = prefs.maxKm || "";
  planLayoutInit(prefs); // plan_layout.js
  const eventId = document.getElementById("plan-event").value;
  document.getElementById("plan-target").value = (prefs.targets || {})[eventId] || "";
  document.getElementById("plan-race-pct").value = (prefs.racePct || {})[eventId] || "";
  if (!planControlsReady) planEnduranceSet((prefs.endurance || {})[eventId] || "");

  if (!planControlsReady) {
    ["plan-date", "plan-start", "plan-km", "plan-goal", "plan-runs", "plan-quality", "plan-maint-weeks", "plan-strength", "plan-long", "plan-bike", "plan-tests", "plan-kind", "plan-gain", "plan-loss", "plan-priority", "plan-others", "plan-target", "plan-mas", "plan-max-km", "plan-race-pct", ...PLAN_LAYOUT_INPUTS].forEach((id) =>
      document.getElementById(id).addEventListener("change", () => {
        planToggleManual();
        planSavePrefs();
        loadPlan();
      }),
    );
    // target-time pace updated while typing
    ["plan-target", "plan-km"].forEach((id) => document.getElementById(id).addEventListener("input", planShowTargetPace));
    // changing race reloads the target time remembered for it
    document.getElementById("plan-event").addEventListener("change", (e) => {
      planSeasonTitle();
      const prefs = planLoadPrefs();
      document.getElementById("plan-target").value = (prefs.targets || {})[e.target.value] || "";
      document.getElementById("plan-race-pct").value = (prefs.racePct || {})[e.target.value] || "";
      planEnduranceSet((prefs.endurance || {})[e.target.value] || "");
      planToggleManual();
      planSavePrefs();
      loadPlan();
    });
    planEnduranceBind(); // plan_endurance.js
    planControlsReady = true;
  }
}

function planIsoDate(daysAhead = 0) {
  const d = new Date();
  d.setDate(d.getDate() + daysAhead);
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
}

function planToggleManual() {
  const event = document.getElementById("plan-event").value;
  const manual = event === PLAN_MANUAL;
  const goal = document.getElementById("plan-goal");
  document.getElementById("plan-manual").hidden = !manual;
  // "Auto": race distance; custom date: free distance in km ("Other")
  // a race of the Calendar tab: distance, kind, D+ and D− are read from it, not chosen here
  const fromRace = !manual && event !== PLAN_MAINTENANCE;
  goal.options[0].textContent = manual ? "Other…" : (fromRace && planRaceSummary()) || goal.dataset.autoLabel || "Auto (from the race)";
  // a trail entered by hand: its distance is typed (the category follows from it and the D+), no road distance list
  const trailEntry = manual && document.getElementById("plan-kind").value === "trail";
  if (trailEntry || fromRace) goal.value = "";
  goal.disabled = trailEntry || fromRace;
  document.getElementById("plan-km-box").hidden = !(manual && !goal.value);
  // no race in maintenance: no distance, no target time, no estimate
  ["plan-goal", "plan-target", "plan-start", "plan-race-pct"].forEach((id) => {
    document.getElementById(id).closest("label").hidden = event === PLAN_MAINTENANCE;
  });
  document.getElementById("plan-maint-weeks-box").hidden = event !== PLAN_MAINTENANCE;
  document.getElementById("plan-others-box").hidden = event === PLAN_MAINTENANCE;
  document.getElementById("plan-tests-box").hidden = event === PLAN_MAINTENANCE;
  // maintenance: the weekly volume to hold; a race: the cap of its biggest week
  document.querySelector("#plan-max-km-box .pf-title").textContent = event === PLAN_MAINTENANCE ? "Km / wk" : "Max km / wk";
  const maxBox = document.getElementById("plan-max-km-box");
  maxBox.dataset.raceTitle ??= maxBox.title;
  maxBox.title = event === PLAN_MAINTENANCE
    ? "Weekly volume to hold. Reached by 10 % a week from your recent volume. Empty: your recent volume, raised if it is too low for the number of runs."
    : maxBox.dataset.raceTitle;
  const trail = document.getElementById("plan-kind").value === "trail";
  document.getElementById("plan-gain-box").hidden = !trail;
  document.getElementById("plan-loss-box").hidden = !trail;
  planShowTargetPace();
}

// "Trail S · 45 km · 2,300 m D+ / 2,300 m D−": the race of the Target picker as the Calendar tab defines it
function planRaceSummary() {
  const id = document.getElementById("plan-event").value;
  const e = planSeasonEvents.find((o) => String(o.id) === id);
  if (!e || !e.distance_km) return "";
  const goal = planLastData && planLastData.race_goal; // goal of the race itself (the plan may start with an earlier one)
  const kind = goal && goal.startsWith("trail-") ? `Trail ${goal.slice(6).toUpperCase()}` : ""; // a road distance says it all
  const parts = [kind, `${String(e.distance_km)} km`];
  if (e.elevation_gain_m != null) {
    parts.push(`${fmtElevation(e.elevation_gain_m)} D+`);
    parts.push(`${fmtElevation(e.elevation_loss_m ?? e.elevation_gain_m)} D−`);
  }
  return parts.filter(Boolean).join(" · ");
}

// Distance of the chosen race (km): race, distance choice, or free distance.
function planRaceKm() {
  const event = document.getElementById("plan-event").value;
  const goal = document.getElementById("plan-goal").value;
  if (event === PLAN_MANUAL) return goal ? PLAN_GOAL_KM[goal] : parseFloat(document.getElementById("plan-km").value) || null;
  const race = planSelectedRace();
  return (race && race.distance_km) || PLAN_GOAL_KM[goal] || null;
}

// Pace matching the target time (or that of the race), next to the field.
function planShowTargetPace() {
  const box = document.getElementById("plan-target-pace");
  const input = document.getElementById("plan-target");
  const km = planRaceKm();
  let seconds = planParseTime(input.value, km);
  let suffix = "";
  if (!input.value.trim() && planLastData && planLastData.target && planLastData.target.source === "race") {
    seconds = planLastData.target.seconds;
    suffix = " (race)";
  }
  // pace with margin (rounded down to the second): 3 h for the marathon -> 4:15, not 4:16 (= 3:00:01)
  box.textContent = seconds && km ? `≤ ${planFmtTime(Math.floor(seconds / km))}/km${suffix}` : "";
}

function planSelectedRace() {
  if (!planLastData) return null;
  if (planLastData.race) return planLastData.race;
  const id = document.getElementById("plan-event").value;
  return planLastData.events.find((e) => String(e.id) === id) || planLastData.events[0];
}

// Strength sessions a week ("0": none); preferences saved before the number had an on / off box
function planStrengthPref(prefs) {
  return prefs.strengthN || (prefs.strength === false ? "0" : "2");
}

function planQuery() {
  const params = new URLSearchParams();
  const prefs = planLoadPrefs();
  const get = (id, pref) => (planControlsReady ? document.getElementById(id).value : pref) || "";
  const event = get("plan-event", prefs.event);
  const goal = get("plan-goal", prefs.goal);
  const runs = get("plan-runs", prefs.runs);
  const manual = event === PLAN_MANUAL;
  let distanceKm = null;
  if (event === PLAN_MAINTENANCE) {
    params.set("maintenance", true);
    params.set("maintenance_weeks", get("plan-maint-weeks", prefs.maintWeeks) || "4");
  } else if (manual) {
    const raceDate = get("plan-date", prefs.date);
    // chosen distance (5 km… marathon), otherwise free distance ("Other")
    distanceKm = PLAN_GOAL_KM[goal] || parseFloat(get("plan-km", prefs.km) || PLAN_DEFAULT_KM) || null;
    if (raceDate) params.set("race_date", raceDate);
    if (distanceKm) params.set("race_km", distanceKm);
    const kind = get("plan-kind", prefs.kind) || "road";
    params.set("race_kind", kind);
    if (kind === "trail") {
      params.set("race_gain_m", parseFloat(get("plan-gain", prefs.gain)) || 0);
      const loss = parseFloat(get("plan-loss", prefs.loss));
      if (loss >= 0) params.set("race_loss_m", loss);
    }
    params.set("race_priority", get("plan-priority", prefs.priority) || "A");
  } else if (event) params.set("event_id", event);
  const start = get("plan-start", prefs.start);
  if (start && event !== PLAN_MAINTENANCE) params.set("start_date", start);
  if (goal) params.set("goal", goal);
  if (runs) params.set("runs_per_week", runs);
  const quality = get("plan-quality", prefs.quality);
  if (quality && quality !== "0") params.set("quality_delta", quality);
  const mas = parseFloat(get("plan-mas", prefs.mas));
  if (mas >= 8 && mas <= 26) params.set("mas", mas);
  const maxKm = parseFloat(get("plan-max-km", prefs.maxKm));
  if (maxKm >= 15 && maxKm <= 250) params.set("max_week_km", maxKm);
  const checked = (id, pref) => (planControlsReady ? document.getElementById(id).checked : pref);
  const strengthN = planControlsReady ? document.getElementById("plan-strength").value : planStrengthPref(prefs);
  params.set("strength", strengthN !== "0");
  if (strengthN !== "0" && strengthN !== "2") params.set("strength_per_week", strengthN);
  if (!checked("plan-long", prefs.longRun ?? true)) params.set("long_run", false);
  params.set("bike_easy", checked("plan-bike", prefs.bike ?? false));
  params.set("test_races", checked("plan-tests", prefs.tests ?? true));
  if (!checked("plan-others", prefs.others ?? true)) params.set("other_races", false);
  planLayoutParams(params, prefs); // plan_layout.js

  const input = document.getElementById("plan-target");
  const text = planControlsReady ? input.value : (prefs.targets || {})[event] || "";
  const race = manual ? null : planSelectedRace();
  const seconds = planParseTime(text, manual ? distanceKm : race && race.distance_km);
  input.classList.toggle("plan-invalid", Number.isNaN(seconds));
  if (seconds) params.set("target_s", seconds);
  const endurance = planControlsReady ? planEnduranceValue() : (prefs.endurance || {})[event];
  if (endurance && event !== PLAN_MAINTENANCE) params.set("endurance_pct", endurance);
  const racePct = parseFloat(planControlsReady ? document.getElementById("plan-race-pct").value : (prefs.racePct || {})[event]);
  if (racePct >= 60 && racePct <= 100 && event !== PLAN_MAINTENANCE) params.set("race_pct", racePct);
  return params.toString();
}

function planDate(iso, opts = { day: "2-digit", month: "2-digit", year: "numeric" }) {
  return new Date(`${iso}T00:00:00`).toLocaleDateString("en-GB", opts);
}

// Displayed plan: the chosen saved plan, otherwise the plan computed with the settings.
async function planFetchCurrent() {
  const savedId = planSavedId();
  let res = await fetch(savedId ? `/api/plan/saved/${savedId}` : `/api/plan?${planQuery()}`);
  if (savedId && res.status === 404) {
    // plan deleted elsewhere: back to the new plan
    planSetSavedId("");
    await planLoadSavedList();
    res = await fetch(`/api/plan?${planQuery()}`);
  }
  if (!res.ok) throw new Error(`the server responded ${res.status}`);
  return res.json();
}

async function loadPlan() {
  planInitSaved();
  const label = planSavedId() ? "Loading the plan…" : "Computing the plan…";
  try {
    await planRun(label, async () => {
      if (!planSavedListLoaded) {
        await planLoadSavedList();
        planSavedListLoaded = true;
      }
      return planFetchCurrent();
    });
  } catch (e) {
    planStatusMessage(`Plan loading failed: ${e.message}`);
  }
}

function planRender(data) {
  planLastData = data;

  const empty = document.getElementById("plan-empty");
  const hasPlan = Boolean(data.plan);
  empty.hidden = hasPlan;
  if (!hasPlan) {
    document.getElementById("plan-coverage").hidden = true;
    document.getElementById("plan-advice").hidden = true;
    document.getElementById("plan-shock").hidden = true;
    document.getElementById("plan-chain").hidden = true;
  }
  ["plan-summary", "plan-note", "plan-phase-legend", "plan-export-btn"].forEach(
    (i) => (document.getElementById(i).hidden = !hasPlan),
  );
  document.querySelector(".plan-chart-box").hidden = !hasPlan;
  if (!hasPlan) document.getElementById("plan-vertical-box").hidden = true;
  planRenderSavedBar(data);
  planRenderSavedExtras(data);

  if (!data.saved) {
    planInitControls(data);
    planShowAutoGoal(data);
    planRenderEndurance(data); // plan_endurance.js
    planRenderMas(data); // plan_mas.js
  }
  planRenderTuningLinks(data);
  if (!hasPlan) {
    empty.textContent = {
      past_date: "The race date must be in the future.",
      other: "Triathlon and other sports are not prepared: choose a running race, or a type (marathon, half marathon…) to prepare for it anyway.",
      limit: data.reason_text,
    }[data.reason] || "Reference VO2 unavailable: runs with heart rate or a race time in the Calendar tab are needed.";
    document.getElementById("plan-estimate").hidden = true;
    document.getElementById("plan-weeks").replaceChildren();
    document.getElementById("plan-explain").replaceChildren();
    document.getElementById("plan-explain").hidden = true;
    document.getElementById("plan-intensity").hidden = true;
    document.getElementById("plan-adjust-box").hidden = true;
    return;
  }
  if (!data.saved) planRenderLayout(data.plan); // plan_layout.js
  planRenderSummary(data);
  planRenderIntensity(data.plan); // plan_intensity.js
  if (data.plan.maintenance) document.getElementById("plan-estimate").hidden = true;
  else planRenderEstimate(data);
  planRenderCoverage(data.plan);
  planRenderSeason(data.plan.season_plan);
  planRenderAdvice(data);
  planRenderShockSuggestions(data.plan.shock_suggestions, planDplusShort(data.plan) ? 1 : 0);
  planRenderChart(data.plan);
  planRenderVerticalChart(data.plan);
  planRenderLegends(data.plan);
  planRenderExplain(data); // plan_explain.js
  planRenderFeedback(data); // plan_feedback.js
  planRenderInterruption(data); // plan_interruption.js
  planRenderWeeks(data);
}

// Trail plan whose weeks lack D+ (app/plan/urban.py): what the race asks for, what fits in the weeks, what the plan
// added for it and what is left to the runner. Enough D+: a single line.
const PLAN_DPLUS_OK = 0.8;

function planDplusShort(plan) {
  const g = plan.urban && plan.urban.gauges;
  return Boolean(g && g.climb != null && g.climb < PLAN_DPLUS_OK);
}

// One load: name and state, bar, what the plan does about it
function planLoad(name, share, value, note) {
  const ok = share >= PLAN_DPLUS_OK;
  const item = el("div", `plan-load${ok ? "" : " is-short"}`);
  const top = el("div", "plan-load-top");
  top.append(el("span", null, name), el("strong", null, value));
  const bar = el("div", "plan-load-bar");
  const fill = el("span");
  fill.style.width = `${Math.min(Math.round(share * 100), 100)}%`;
  bar.appendChild(fill);
  item.append(top, bar, el("p", "plan-load-note", note));
  return item;
}

function planRenderCoverage(plan) {
  const box = document.getElementById("plan-coverage");
  const g = plan.urban && plan.urban.gauges;
  box.hidden = !g || g.climb == null;
  box.replaceChildren();
  if (box.hidden) return;
  const { circuits, climbs, estimated } = plan.urban;
  const short = planDplusShort(plan);
  const n = (k, what) => `${k} ${what}${k === 1 ? "" : "s"}`;
  box.classList.toggle("is-short", short);

  const head = el("div", "plan-dplus-head");
  const title = el("h4", null, short ? "This plan lacks D+" : "Enough D+ for this race");
  title.appendChild(helpOn(planInfoBubble("Build and specific weeks, recovery weeks left out. D+: what the workouts really climb with "
    + "what each day gives access to (Tuning › Terrain), climbing sessions included. Leg strength: weeks with a trail "
    + "strength workout or the climbing circuit. Descents: share of the D− asked. 80 % or more is enough."), "help-strength-dplus"));
  head.appendChild(title);
  const missing = Math.max(g.asked_m_week - g.placed_m_week, 0);
  if (g.asked_m_week != null) {
    const p = el("p", "plan-dplus-lead");
    if (short) {
      p.append(el("strong", null, `${fmtElevation(missing)} missing a week: `),
        document.createTextNode(`the race asks for ${fmtElevation(g.asked_m_week)}, ${estimated
          ? "your recent runs climb" : "your terrain allows"} ${fmtElevation(g.placed_m_week)}. `),
        helpLink("What the plan adds and why", "help-strength-dplus"));
    } else p.textContent = `${fmtElevation(g.placed_m_week)} a week for ${fmtElevation(g.asked_m_week)} asked.`;
    head.appendChild(p);
  }
  box.appendChild(head);

  const pct = (x) => `${Math.round(x * 100)} %`;
  const row = el("div", "plan-loads");
  row.appendChild(planLoad("Climbing", g.climb, pct(g.climb),
    climbs ? `${n(climbs, "easy run")} turned into climbing (stairs, treadmill)` : short ? "No stairs or treadmill in your week" : "Covered by your runs"));
  row.appendChild(planLoad("Leg strength", g.strength.weeks / g.strength.of, `${g.strength.weeks} / ${g.strength.of} weeks`,
    circuits ? `${n(circuits, "climbing circuit")} added to the strength sessions` : "Trail strength once a week"));
  if (g.descent != null) {
    row.appendChild(planLoad("Descents", g.descent, pct(g.descent),
      g.descent < PLAN_DPLUS_OK ? (circuits ? "Step-downs of the circuit protect, only real descents count here" : "Only real descents count here") : "Covered by your runs"));
  }
  box.appendChild(row);
  if (!short) return;

  const todo = el("div", "plan-dplus-todo");
  todo.appendChild(el("h5", null, "What you can do"));
  const step = (text, note, button) => {
    const line = el("div", "plan-dplus-step");
    const body = el("div");
    body.append(el("strong", null, text), el("span", null, note));
    line.append(body, button);
    todo.appendChild(line);
  };
  const free = (plan.shock_suggestions || [])[0];
  if (free) {
    const add = el("button", "wk-secondary", "Add to Calendar");
    add.type = "button";
    add.addEventListener("click", async () => {
      add.disabled = true;
      if (await planAddShockWeekend(free)) loadPlan();
      else add.disabled = false;
    });
    step(`Hill weekend on ${planDate(free.start, { day: "numeric", month: "short" })}: +${fmtElevation(free.gain_m)}`,
      `${free.days} days, ${free.weeks_before} weeks before the race. The most effective, climbs and descents.`, add);
  }
  const terrain = el("button", "wk-secondary", "Open Terrain");
  terrain.type = "button";
  terrain.addEventListener("click", () => openTab("tuning", "terrain-card"));
  step(estimated ? "Describe your terrain" : "More days with stairs or a treadmill",
    estimated ? "Stairs, treadmill, hills by weekday: the plan then turns easy runs into climbing sessions."
      : "Tick them by weekday: 30 min of climbing is 200 to 360 m of D+.", terrain);
  const help = el("button", "wk-secondary", "See the table");
  help.type = "button";
  help.addEventListener("click", () => openTab("strength", "strength-dplus"));
  step("Replace 100 m of D+", "8 min on a stair machine or a 15 % treadmill, 15 min of stairs. Strength adds leg endurance, no metres.", help);
  box.appendChild(todo);
}

// Two macrocycles in one plan (app/plan/chain.py): the earlier A race, the transition (races too close: Warnings)
// Season plan (app/plan/chain.py): each race with its own preparation, the transitions between them.
function planRenderSeason(season) {
  const box = document.getElementById("plan-chain");
  box.replaceChildren();
  box.hidden = !season;
  if (!season) return;
  const day = (iso) => planDate(iso, { day: "numeric", month: "short" });
  const span = (w) => (w[0] === w[1] ? `W${w[0]}` : `W${w[0]}-W${w[1]}`);
  box.appendChild(el("p", "plan-coverage-head", `Season plan: ${season.races.length} races, each with its own preparation`));
  const list = el("ul", "plan-season-list");
  season.races.forEach((r, i) => {
    const what = r.finish_only ? "no preparation (run for the finish, inside the recovery)"
      : `preparation ${span(r.weeks)} (${r.kind === "trail" ? "trail" : "road"})`;
    const item = el("li", r.main ? "plan-season-main" : null, `${r.priority} · ${r.name} (${day(r.date)}): ${what}`);
    // the recovery after the race on the same line (muted), wrapped below only when the card is too narrow
    const t = season.transitions.find((x) => x.after === r.name);
    if (t && i < season.races.length - 1) {
      item.appendChild(el("span", "plan-season-transition",
        ` · then recovery ${span(t.weeks)}: easy running, ${t.shares.map((s) => Math.round(s * 100)).join(" → ")} % of the peak`));
    }
    list.appendChild(item);
  });
  box.appendChild(list);
}

// A plan option named by a warning (strength...): Update › new options of a saved plan, else the plan form box
function planShowOption(option) {
  if (planLastData && planLastData.saved) {
    planUpdateMenu("options"); // plan_edit.js
    document.querySelector(`#plan-update-panel [data-option="${option}"]`)?.focus();
    return;
  }
  const input = document.getElementById(option === "long_run" ? "plan-long" : `plan-${option}`);
  input?.scrollIntoView({ block: "center" });
  input?.focus();
}

function planWarningsSorted(items) {
  const rank = Object.keys(ADVICE_LEVELS); // ui_states.js
  return items.sort((a, b) => rank.indexOf(a.level) - rank.indexOf(b.level));
}

// Every warning of the plan in one list, most urgent first; nothing is applied. Sources: the choices behind the plan
// (app/plan/season_advice.py), the trail safety gates (app/season/safety.py) and, for a plan saved before the
// vertical had its own advice, the coverage alert (app/plan/terrain.py).
function planWarnings(data) {
  const plan = data.plan;
  const items = [...(plan.advice || [])];
  (data.safety ? data.safety.gates : []).forEach((g) => items.push({
    level: "alert", title: g.kind === "experience" ? "Race experience missing" : "Too many very long A races",
    text: [g.message, g.suggestion].filter(Boolean).join(" "),
  }));
  if (planDplusShort(plan)) { // said by the D+ panel, with the free weekend it proposes
    return planWarningsSorted(items.filter((a) => a.topic !== "vertical" && !(a.topic === "shock" && a.title === "Shock weekend missing")));
  }
  const cov = plan.vertical_coverage;
  if (cov && cov.alert && !items.some((a) => a.topic === "vertical")) {
    items.push({ level: "warn", title: "Not enough D+ on your terrain", text: cov.alert, options: cov.substitutes });
  }
  return planWarningsSorted(items);
}

function planAdviceAction(action) {
  const btn = el("button", "wk-secondary advice-action", action.label);
  btn.type = "button";
  btn.addEventListener("click", () => {
    if (action.tab) openTab(action.tab, action.anchor);
    else planShowOption(action.option);
  });
  return btn;
}

function planRenderAdvice(data) {
  const box = document.getElementById("plan-advice");
  box.replaceChildren();
  const items = planWarnings(data);
  box.hidden = !items.length;
  if (box.hidden) return;
  const count = (level, text) => {
    const n = items.filter((a) => a.level === level).length;
    return n ? `${n} ${text}${level === "info" && n > 1 ? "s" : ""}` : null;
  };
  const head = el("h4", "plan-advice-head", "Warnings");
  head.append(el("span", "plan-advice-count",
    [count("alert", "to act on"), count("warn", "to check"), count("info", "note")].filter(Boolean).join(" · ")), helpLink("Help", "pp-stage-7"));
  const list = el("div", "advice-list");
  items.forEach((a) => list.appendChild(adviceRow({ ...a, action: a.action ? planAdviceAction(a.action) : null })));
  box.append(head, list, el("p", "plan-safety-note", "Advice only: the plan is built anyway and the decision is yours."));
}

// Trail plan: free weekends proposed as shock weekends (app/plan/terrain.py). Nothing is added without a click;
// an accepted one becomes a dated trip of the Calendar tab, which the plan then places.
function planRenderShockSuggestions(all, skipped = 0) { // skipped: already proposed by the D+ panel
  const suggestions = (all || []).slice(skipped);
  const box = document.getElementById("plan-shock");
  box.replaceChildren();
  box.hidden = !(suggestions && suggestions.length);
  if (box.hidden) return;
  // same form as the Warnings below: a heading, one row per weekend, its action at the right
  const head = el("h4", "plan-advice-head", skipped ? "Other free weekends for hills" : "Suggested shock weekends");
  head.append(el("span", "plan-advice-count", `${suggestions.length} free weekend${suggestions.length === 1 ? "" : "s"}, added only on request`), helpLink("Help", "help-plan-terrain-title"));
  box.appendChild(head);
  const list = el("div", "advice-list");
  box.appendChild(list);
  suggestions.forEach((s) => {
    const add = el("button", "wk-secondary advice-action", "Add to Calendar");
    add.type = "button";
    add.title = "Adds it to Calendar › Shock weekends and mountain trips; the plan places it (saved plan: Update)";
    add.addEventListener("click", async () => {
      add.disabled = true;
      if (await planAddShockWeekend(s)) loadPlan();
      else add.disabled = false;
    });
    const row = adviceRow({
      level: "info", action: add,
      title: `${planDate(s.start, { day: "numeric", month: "short" })} · ${s.days} days`,
      text: `≈ ${s.hours} h` + (s.gain_m ? ` · D+ ${fmtElevation(s.gain_m)}` : "") + ` · ${s.weeks_before} weeks before ${s.race || "the race"}`,
    });
    const mark = row.querySelector(".advice-mark");
    mark.textContent = "⛰";
    mark.title = "Free weekend";
    mark.setAttribute("aria-label", "Free weekend");
    row.classList.add("advice-idea");
    list.appendChild(row);
  });
}

async function planAddShockWeekend(s) {
  const current = await fetch("/api/terrain");
  if (!current.ok) return false;
  const { profile } = await current.json();
  const trip = { start: s.start, days: s.days, place: "Shock weekend", gain_m: s.gain_m };
  const res = await fetch("/api/terrain", {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ profile: { ...profile, trips: [...profile.trips, trip] } }),
  });
  if (res.ok) markCoachStale();
  return res.ok;
}

// Race week of a trail plan: mandatory-gear checklist and, for XL-XXL, the medical-clearance prompt
function planRaceWeekChecklist(safety) {
  const rw = safety && safety.race_week;
  const box = el("div", "plan-race-week-check");
  if (!rw) return box;
  box.appendChild(el("p", "plan-race-week-head", "Mandatory gear (generic trail list)"));
  const ul = el("ul", "plan-race-week-list");
  rw.gear.forEach((t) => ul.appendChild(el("li", null, t)));
  box.appendChild(ul);
  box.appendChild(el("p", "plan-safety-note", rw.gear_note));
  if (rw.medical) {
    const m = el("p", "plan-coverage-alert", rw.medical.text);
    m.title = "Heat illness, exercise-associated hyponatremia and acute kidney injury are the usual medical risks of long trail efforts.";
    box.appendChild(m);
  }
  return box;
}

// Export of the upcoming workouts (.zip: .fit per running workout, plan.ics, plan.txt), app/plan/export.py
function planExportUrl() {
  const savedId = planSavedId();
  return savedId ? `/api/plan/saved/${savedId}/export` : `/api/plan/export?${planQuery()}`;
}

document.getElementById("plan-export-btn").addEventListener("click", () => {
  const a = el("a");
  a.href = planExportUrl();
  a.download = ""; // name given by the server
  document.body.appendChild(a);
  a.click();
  a.remove();
});

// Goal "Auto": shows the goal kept for the distance (e.g. "Auto → Half marathon").
function planShowAutoGoal(data) {
  const select = document.getElementById("plan-goal");
  const goal = data.plan && data.plan.goal;
  const race = data.race;
  select.dataset.autoLabel = goal && !data.plan.maintenance
    ? `Auto (${PLAN_GOAL_LABELS[goal] || (goal.startsWith("trail-") ? `Trail ${goal.slice(6).toUpperCase()}` : goal)})`
    : "Auto (from the race)";
  // race distance in the hover (the option shows the plan type only)
  const baseTitle = (select.dataset.baseTitle ??= select.title);
  select.title = race && race.distance_km ? `Race distance: ${String(race.distance_km)} km. ${baseTitle}` : baseTitle;
  // empty weekly cap: peak week of the computed plan, as an example
  const weeks = (data.plan && data.plan.weeks) || [];
  const peak = Math.round(Math.max(0, ...weeks.map((w) => w.planned_km || 0)));
  document.getElementById("plan-max-km").placeholder = peak ? `auto (${peak})` : "auto";
  planToggleManual();
}

function planStat(value, unit, label, title = "") {
  const card = el("div", "stat-card");
  if (title) card.title = title;
  card.appendChild(el("span", "stat-value", String(value)));
  card.appendChild(el("span", "stat-unit", unit));
  card.appendChild(el("span", "stat-label", label));
  return card;
}

// Running km planned over the whole plan (past weeks of a saved plan included).
function planTotalKm(plan) {
  return Math.round(plan.weeks.reduce((sum, w) => sum + (w.planned_km || 0), 0));
}

function planTotalLabel(plan) {
  const done = plan.weeks.reduce((sum, w) => sum + (w.days.some((d) => d.past) ? w.done_km || 0 : 0), 0);
  const what = plan.maintenance ? "over the cycle" : "in total";
  return done > 0 ? `${what} · ${Math.round(done)} run` : what;
}

// Maintenance: what is missing in the last weeks and what the cycle does about it
// (app/plan/maintenance_focus.py).
function planFocusText(focus) {
  if (!focus) return "";
  if (!focus.available) return " What is missing could not be analysed (heart rate zones or runs with HR missing): usual alternation.";
  const ago = (d, what) => (d == null ? `no ${what} workout for 16 weeks` : `last ${what} workout ${d} d ago`);
  const facts = `Your last ${focus.weeks} weeks: ${focus.easy_pct} % of the time easy (Z1-Z2), ${focus.moderate_pct} % in Z3; ` +
    `${ago(focus.threshold_days, "threshold")}, ${ago(focus.interval_days, "speed")}.`;
  const acts = [];
  if (focus.single_quality) {
    acts.push(focus.verdict === "grey_zone_excess"
      ? "too many runs at moderate pace: a single quality workout per week, the other runs as true easy runs"
      : "easy volume is missing: a single quality workout per week, the rest as easy runs");
  }
  if (focus.first === "threshold") acts.push("threshold is missing: the cycle starts with a threshold workout");
  if (focus.first === "interval") acts.push("speed is missing: the cycle starts with a MAS workout");
  const verdict = acts.length ? `So ${acts.join("; ")}.` : "Nothing is missing: usual threshold / speed alternation.";
  return ` ${facts} ${verdict}`;
}

// Tile of the level that sets the paces: MAS, with VDOT and equivalent VO2max (Léger) in the tooltip.
// Pace (s/km) -> "4:16".
function planPaceText(sPerKm) {
  const s = Math.round(sPerKm);
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
}

// Level tile: target pace (goal time ÷ distance); without a target time, the reference
// MAS. Pace level (VDOT, MAS, Léger, confidence) on hover.
function planLevelStat(level, reference, target, race) {
  const levelTitle = level ? planLevelTitle(level) : "";
  if (target && target.seconds && race && race.distance_km) {
    return planStat(planPaceText(Math.floor(target.seconds / race.distance_km)), "/km",
      `target pace (${planFmtTime(target.seconds)})`,
      [`Goal pace: ${planFmtTime(target.seconds)} over ${race.distance_km} km.`, levelTitle].filter(Boolean).join("\n\n"));
  }
  if (!level) return planStat(reference.mas ?? "—", "km/h", "Reference MAS");
  return planStat(level.mas, "km/h", `MAS · VDOT ${level.vdot}${level.source === "entered MAS" ? " (entered)" : ""}`, levelTitle);
}

function planLevelTitle(level) {
  return [
    `VDOT ${level.vdot} (${level.source}${level.race_label ? `; ${level.race_label}` : ""})` +
      (level.calibration_pct ? `, calibration ${level.calibration_pct > 0 ? "+" : ""}${String(level.calibration_pct)} %` : ""),
    `MAS ${level.mas} km/h · Léger VO2max ${level.vo2max_leger}`,
  ].join("\n");
}

function planRenderSummary(data) {
  const { race, plan, reference } = data;
  document.getElementById("plan-summary").replaceChildren(
    ...(plan.maintenance
      ? [planStat(plan.weeks.length, "weeks", "maintenance cycle (recovery week every 4 weeks)")]
      : [planSuccessStat(data) || planTrailStat(data) || planStat(race.days_left, "days", `before ${race.name}`),
        planStat(plan.weeks.length, "weeks", `of preparation · D‑${race.days_left}`, `Preparation of ${plan.weeks.length} weeks, ${race.days_left} days before ${race.name}`)]),
    planStat(planTotalKm(plan), "km", planTotalLabel(plan), plan.maintenance ? "" : "Race not counted"),
    ...(plan.meta && plan.meta.mp_target_km
      ? [planStat(plan.meta.mp_km_last10w, "km", `at marathon pace · last 10 wk`,
        `Km at marathon pace over the last 10 weeks; published plans scaled to your peak: ${plan.meta.mp_target_km}-${plan.meta.mp_max_km} km`)]
      : []),
    ...(plan.meta && plan.meta.race_pace_target_km
      ? [planStat(plan.meta.race_pace_km, "km", `at ${plan.meta.race_pace_label}`,
        `Km at ${plan.meta.race_pace_label} over the specific block and the taper (the race itself not counted); indicative guide ${plan.meta.race_pace_target_km}-${plan.meta.race_pace_max_km} km`)]
      : []),
    planLevelStat(data.level, reference, plan.maintenance ? null : data.target, race),
  );
  planRenderPoints(plan);
}

// Quality workout types of a maintenance plan (app/plan/maintenance.py), chosen in the Tuning tab
const PLAN_TYPE_LABELS = {
  threshold: "Threshold", race_pace: "10 km pace", mas_short: "Short MAS", mas_long: "Long MAS",
  hills: "Hills", fartlek: "Fartlek", speed: "Speed",
};
const planTypeLabels = (types) => (types || []).map((t) => PLAN_TYPE_LABELS[t] || t).join(", ");

function planMaintenanceVolume(plan) {
  const v = plan.maintenance_volume;
  const km = (x) => `${Math.round(x)} km`;
  const what = v && v.target - v.start >= 1 ? `Volume from ${km(v.start)} up to ${km(v.target)} a week, then held` : `Volume held at ${km(v ? v.target : plan.start_km)} a week`;
  return `${what}, one lighter week in 4.`;
}

// Key points: what the plan does, in a few lines. Figures already
// shown (tiles, estimate) are not repeated; the detail and sources are in
// "How this plan is computed" (plan_explain.js).
function planPoints(plan) {
  const goal = PLAN_GOAL_LABELS[plan.goal] || plan.goal;
  const meta = plan.meta || {};
  if (plan.maintenance) {
    return [
      `Fitness maintenance, ${plan.runs_per_week} runs per week.`,
      planMaintenanceVolume(plan),
      `Quality workouts in turn: ${planTypeLabels(plan.maintenance_types)}. Two a week from about 45 km, one below.`,
      plan.weeks.some((w) => w.days.some((d) => d.sessions.some((s) => s.kind === "L")))
        ? "Long run in the weeks whose volume leaves room for it, an easy run in the others."
        : "No long run: easy runs of 80 min at most.",
      "The cycle moves on by itself: reopen the tab to see the next 4 weeks.",
      planFocusText(plan.maintenance_focus).trim() || null,
    ];
  }
  const points = [`${goal} goal, ${plan.runs_per_week} runs per week.`];
  const prep = meta.prep_weeks;
  if (prep && prep.short) points.push(`Short preparation: ${prep.default} weeks recommended (${prep.min} at least), shortened specific block.`);
  else if (prep && prep.long) points.push(`Long preparation (${prep.default} weeks recommended): the extra weeks go to the base, the specific block does not lengthen.`);
  if (plan.target_mas) {
    points.push("Quality workouts: paces rising from your current MAS towards the target MAS (target time run at " +
      `${planPct(plan.endurance_end || 0.85)} of MAS), reached at the start of the specific block.`);
    if (plan.endurance_now != null) {
      points.push(`Race pace: starts from ${planPct(plan.endurance_now)} of your current MAS, rises up to the target pace at the start of the specific block.`);
    }
    points.push("Easy runs and long runs: at your reference MAS.");
  } else {
    points.push("Paces of all workouts: your reference MAS (add a target time to aim higher).");
  }
  if (plan.bike_easy) points.push("Easy runs replaced by cycling.");
  if (plan.hours_per_week) points.push(`Free days completed with endurance rides up to ${plan.hours_per_week} h per week (less in recovery weeks and during the taper).`);
  if (meta.test_races && meta.test_races.length) {
    points.push(`Test races: ${meta.test_races.map((t) => `${t.name} (W${t.week})`).join(", ")}, to read in the workout.`);
  }
  return points;
}

// Under the chart for a maintenance cycle only; a race plan shows them at the top of
// "How is this plan computed?" (plan_explain.js), to keep the page short.
function planRenderPoints(plan) {
  const ul = document.getElementById("plan-note");
  ul.hidden = !plan.maintenance;
  ul.replaceChildren(...(plan.maintenance ? planPointItems(plan) : []));
}

const planPointItems = (plan) => planPoints(plan).filter(Boolean).map((t) => el("li", null, t));

function planPointsList(plan) {
  const ul = el("ul", "plan-points");
  ul.replaceChildren(...planPointItems(plan));
  return ul;
}

// The estimate box only carries the messages (no target time, estimate unavailable): the probability
// itself is the first tile of the summary (planSuccessStat)
function planRenderEstimate(data) {
  const box = document.getElementById("plan-estimate");
  box.replaceChildren();
  const est = data.estimate;
  if (data.trail_estimate && data.trail_estimate.available) { // shown in the first summary tile (planTrailStat)
    box.hidden = true;
    return;
  }
  box.hidden = Boolean(est && est.available);
  if (!box.hidden) planRenderEstimateBody(box, data);
  else planEstimatePlaceholder(data);
}

// Summary tile of a trail race (app/fitness/trail_estimate.py), in the place of the road chance of success: the
// most likely time, its range under it, the edge coloured by the cut-off margin; how it is read in the bubble.
// "Finish" when the history holds no trail result.
function planTrailStat(data) {
  const est = data.trail_estimate;
  if (!est || !est.available) return null;
  const c = est.cutoff || null;
  const frag = document.createDocumentFragment();
  frag.append(el("span", "ib-title", `${est.category} trail · ${planNum(est.km_effort)} km-effort`));
  let card;
  if (est.kind === "finish") {
    card = planStat("Finish", "", "goal: finish the race");
    frag.append(el("span", "ib-row", est.reason));
    if (est.cutoff_h) frag.append(el("span", "ib-row", `Cut-off ${fmtDuration(est.cutoff_h * 3600)}: pace to finish with a margin of at least 15 %`));
  } else {
    card = planStat(fmtDuration(est.mid_s), "", `estimated time · ${fmtDuration(est.low_s)} – ${fmtDuration(est.high_s)}`);
    frag.append(el("span", "ib-row", est.method === "category"
      ? `From your km-effort per hour in ${est.results} past ${est.category} ${est.basis === "races" ? "race" : "outing"}(s)`
      : `Riegel-type extrapolation of ${est.results} ${est.basis === "races" ? "race" : "outing"}(s), exponent `
        + `${planNum(est.exponent.value)} (${est.exponent.source === "calibrated" ? "calibrated on your results" : "default, fewer than two results"})`));
    if (c) {
      frag.append(el("span", "ib-row", `Cut-off ${fmtDuration(c.cutoff_h * 3600)}: ${fmtDuration(Math.abs(c.margin_slow_s))} `
        + `${c.margin_slow_s >= 0 ? "to spare" : "over"} at the slow end (${c.margin_slow_pct} %) · `
        + `${{ comfortable: "comfortable", tight: "tight", at_risk: "at risk" }[c.level]}`));
    }
  }
  card.classList.add("plan-success", "plan-trail-time",
    `plan-success-${!c ? "none" : c.level === "comfortable" ? "good" : c.level === "tight" ? "mid" : "low"}`);
  frag.append(planTrailEstimateInfo());
  card.querySelector(".stat-label").appendChild(helpOn(planInfoBubble(frag), "help-plan-trail-estimate")); // plan_status.js
  return card;
}

function planTrailEstimateInfo() {
  const frag = document.createDocumentFragment();
  frag.append(
    el("span", "ib-sec", "How it is computed"),
    el("span", "ib-row", "Same category: race km-effort ÷ your km-effort per hour in past results of that category, recent ones weighing more"),
    el("span", "ib-row", "Other category: time × (km-effort ratio) ^ exponent, exponent from your own results (1.15 until two exist)"),
    el("span", "ib-row", "Range: ± the spread of your results and of the exponent; a cut-off is read at the slow end"),
    el("span", "ib-note", "Order of magnitude, not a prediction: weather, night and terrain move a trail time."),
  );
  return frag;
}

function planEstimatePlaceholder(data) {
  const input = document.getElementById("plan-target");
  input.placeholder = data.target && data.target.source === "race" ? `auto (${planFmtTime(data.target.seconds)})` : "h:mm:ss";
}

// Summary tile: probability of success, coloured edge by level; the reading of the target (target MAS,
// current MAS, prediction of the day), the factors and the method go into its info bubble
function planSuccessStat(data) {
  const est = data.estimate;
  if (!est || !est.available) return null;
  const level = est.probability_pct >= 70 ? "good" : est.probability_pct >= 40 ? "mid" : "low";
  const card = planStat(est.probability_pct, "%", `chance of success · ${est.verdict}`);
  card.classList.add("plan-success", `plan-success-${level}`);
  const src = data.target.source === "race" ? " (read from the race)" : "";
  const gain = est.mas_gain_needed > 0 ? `+${planNum(est.mas_gain_needed)} km/h to gain` : "already reached";
  const frag = document.createDocumentFragment();
  frag.append(
    el("span", "ib-title", `Target ${planFmtTime(data.target.seconds)}${src}`),
    el("span", "ib-row", `Target MAS ${planNum(est.target_mas)} km/h (${planPct(est.fraction_end)} held)`),
    el("span", "ib-row", `Current MAS ${planNum(est.current_mas)} km/h, ${gain}`),
    el("span", "ib-row", `Today ≈ ${planFmtTime(est.predicted_now_s)} (${planPct(est.fraction_now)} held)`),
    ...est.factors.map((f) => el("span", "ib-row", f)),
    ...(est.intensity_note ? [el("span", "ib-row", est.intensity_note)] : []),
    planEstimateInfo(),
  );
  card.querySelector(".stat-label").appendChild(helpOn(planInfoBubble(frag), "pp-stage-7")); // plan_status.js
  return card;
}

// Gauge bubble: how the probability is computed (detail in Help › Plan)
function planEstimateInfo() {
  const frag = document.createDocumentFragment();
  frag.append(
    el("span", "ib-sec", "How it is computed"),
    el("span", "ib-row", "Race-day MAS (level + planned progression, ≤ +8 %) vs target MAS"),
    el("span", "ib-row", "More quality workouts or a higher intensity: faster progression"),
    el("span", "ib-row", "≥ 70 % realistic · 40-69 ambitious · 15-39 very ambitious · < 15 out of reach"),
    el("span", "ib-note", "Order of magnitude, not a race time prediction."),
  );
  return frag;
}

function planRenderEstimateBody(box, data) {
  const est = data.estimate;
  const input = document.getElementById("plan-target");
  input.placeholder = data.target && data.target.source === "race"
    ? `auto (${planFmtTime(data.target.seconds)})`
    : "h:mm:ss";

  if (!est) {
    box.appendChild(el("p", "load-note", "Enter a target time to adjust the workout paces and estimate your chances of success."));
    return;
  }
  if (!est.available) {
    box.appendChild(el("p", "load-note", est.reason));
    return;
  }
  const level = est.probability_pct >= 70 ? "good" : est.probability_pct >= 40 ? "mid" : "low";
  const gauge = el("div", `plan-gauge plan-gauge-${level}`);
  gauge.appendChild(el("span", "plan-gauge-value", `${est.probability_pct} %`));
  gauge.appendChild(el("span", "plan-gauge-label", est.verdict));
  gauge.appendChild(helpOn(planInfoBubble(planEstimateInfo()), "pp-stage-7")); // plan_status.js; corner of the circle
  box.appendChild(gauge);

  const text = el("div", "plan-estimate-text");
  const src = data.target.source === "race" ? " (read from the race)" : "";
  const gain = est.mas_gain_needed > 0
    ? `+${planNum(est.mas_gain_needed)} km/h to gain`
    : "already reached";
  const lead = el("p", "plan-estimate-lead",
    `Target ${planFmtTime(data.target.seconds)}${src}: target MAS ${planNum(est.target_mas)} km/h ` +
    `(${planPct(est.fraction_end)}) · current MAS ${planNum(est.current_mas)} km/h, ${gain} · ` +
    `Today ≈ ${planFmtTime(est.predicted_now_s)} (${planPct(est.fraction_now)} sustainable)`);
  text.appendChild(lead);
  const ul = el("ul");
  est.factors.forEach((f) => ul.appendChild(el("li", null, f)));
  text.appendChild(ul);
  if (est.intensity_note) text.appendChild(el("p", "plan-estimate-adjust", est.intensity_note));
  box.appendChild(text);
}

let planChartPlan = null; // plan shown by the chart (tooltip and click callbacks)
// Y scale kept while the same plan is shown (planChartScaleKey): a change of setting (intensity, runs per
// week...) moves the bars on fixed axes, the scale only grows when a week no longer fits
let planChartYMax = null;
let planChartScaleKey = null;

function planChartScale(plan, datasets) {
  const key = planLastData && planLastData.saved ? `saved-${planLastData.saved.id}` : `new-${plan.goal}`;
  const bars = datasets.filter((d) => d.type === "bar");
  const top = Math.max(0, ...plan.weeks.map((_, i) => bars.reduce((a, d) => a + (Number(d.data[i]) || 0), 0)),
    ...plan.weeks.map((w) => Number(w.done_km) || 0));
  const needed = Math.ceil((top * 1.05) / 10) * 10;
  planChartYMax = key === planChartScaleKey && planChartYMax ? Math.max(planChartYMax, needed) : needed;
  planChartScaleKey = key;
  return planChartYMax;
}

// Weekly chart. Re-rendered in place (Chart.js update): after a change of setting the bars move from
// their previous height instead of growing again from zero, so that what changed can be seen.
// A click on a bar goes to its week; on a family of a single workout (a threshold workout, the long
// run...), the workout's detail opens too.
// A week is over once all its days are past: its bars are lighter and its done figure is drawn
function planWeekOver(w) {
  return w.days.every((d) => d.past);
}

// Bar colour of a week (hex colour + alpha): dimmed in a recovery week (`recovery` alpha), lighter once the week
// is over (recovery weeks lighter still)
function planWeekBar(color, w, recovery = "66") {
  if (planWeekOver(w)) return color + (w.recovery_week ? "38" : "73");
  return color + (w.recovery_week ? recovery : "");
}

// Done figure of the weeks that are over: a dot on the value, dotted line from one week to the next (the current
// week is not drawn: its figure so far would read as a shortfall)
function planDoneLine(label, values, plan) {
  return {
    type: "line", label, data: plan.weeks.map((w, k) => (planWeekOver(w) ? values[k] : null)), spanGaps: false,
    borderColor: THEME.white, backgroundColor: THEME.white, borderWidth: 1.5, borderDash: [4, 4],
    pointRadius: 4, pointHoverRadius: 5, pointBorderColor: THEME.surface, pointBorderWidth: 1.5,
    order: -1, // drawn over the bars (Chart.js draws higher orders first)
  };
}

// Trail plan: weekly D+ planned (bars) against done (dots), under the volume chart; hidden without D+ targets
let planVerticalChart = null;

function planRenderVerticalChart(plan) {
  const box = document.getElementById("plan-vertical-box");
  const show = plan.weeks.some((w) => w.vertical && w.vertical.gain_m);
  box.hidden = !show;
  if (planVerticalChart) planVerticalChart.destroy();
  planVerticalChart = null;
  if (!show) return;
  const planned = plan.weeks.map((w) => (w.vertical ? w.vertical.gain_m : 0));
  const done = plan.weeks.map((w) => (w.days.some((d) => d.past) && w.vertical_done ? w.vertical_done.gain_m : null));
  const top = Math.max(...planned, ...done.map((v) => v || 0), 1);
  const step = [100, 250, 500, 1000, 2000].find((s) => top / s <= 5) || 2000;
  planVerticalChart = new Chart(document.getElementById("chart-plan-vertical"), {
    type: "bar",
    data: {
      labels: plan.weeks.map((w) => `W${w.index}`),
      datasets: [
        { type: "bar", label: "Planned D+", data: planned,
          backgroundColor: plan.weeks.map((w) => planWeekBar(planBarColor(), w)) },
        planDoneLine("Done D+", done, plan),
      ],
    },
    options: chartStyleScales({
      responsive: true,
      maintainAspectRatio: false,
      plugins: {
        legend: { display: false },
        tooltip: { mode: "index", callbacks: { label: (item) => `${item.dataset.label}: ${fmtElevation(item.raw)}` } },
      },
      scales: {
        x: { type: "category", ticks: { color: THEME.text }, grid: { color: THEME.grid } },
        y: { min: 0, max: Math.ceil(top / step) * step, ticks: { color: THEME.text, stepSize: step },
          grid: { color: THEME.grid }, title: { display: true, text: "m D+", color: THEME.text },
          afterFit: (axis) => { axis.width = 52; } }, // same axis width as the volume chart: weeks aligned
      },
    }),
  });
  document.getElementById("plan-vertical-legend").replaceChildren(
    planLegendItem(planBarColor(), "planned D+"), planLegendItem(THEME.white, "dots = D+ actually climbed (weeks over)", "plan-legend-dots"));
}

// km of the race(s) a week ends with (not in its planned volume), stacked on its bar
function planWeekRaceKm(w) {
  return w.days.flatMap((d) => d.sessions || []).reduce((a, x) => a + (x.kind === "R" && x.race_km ? x.race_km : 0), 0);
}

function planRenderChart(plan) {
  const ctx = document.getElementById("chart-plan");
  planChartPlan = plan;
  const labels = plan.weeks.map((w) => `W${w.index}`);
  const stacked = planIntensityDatasets(plan); // plan_intensity.js: bars per intensity
  const raceKm = plan.weeks.map((w) => planWeekRaceKm(w) || null);
  const datasets = [
    ...(stacked || [{
      type: "bar",
      label: "Planned running (km)",
      data: plan.weeks.map((w) => w.planned_km),
      backgroundColor: plan.weeks.map((w) => planWeekBar(planBarColor(), w)),
      stack: "km",
    }]),
    // the race on top of its week's bar (same stack), neutral grey: dark on a light theme, light on a dark one
    { type: "bar", label: "Race", data: raceKm, backgroundColor: plan.weeks.map((w) => planWeekBar(THEME.text, w, "")), borderColor: THEME.surface,
      borderWidth: { top: 1 }, borderSkipped: "start", stack: "km" }, // drawn like the intensity segments
    { ...planDoneLine("Done (km)", plan.weeks.map((w) => w.done_km), plan), stack: "done" }, // not stacked on the bars
  ];
  const same = planChart && planChart.canvas === ctx && planChart.data.datasets.length === datasets.length
    && planChart.data.datasets.every((d, k) => d.label === datasets[k].label);
  const yMax = planChartScale(plan, datasets);
  if (same) {
    planChart.data.labels = labels;
    datasets.forEach((d, k) => Object.assign(planChart.data.datasets[k], d));
    planChart.options.scales.y.max = yMax;
    planChart.update();
    return;
  }
  if (planChart) planChart.destroy();
  planChart = new Chart(ctx, {
    type: "bar",
    data: { labels, datasets },
    options: chartStyleScales({
      responsive: true,
      maintainAspectRatio: false,
      onClick: (evt) => planChartClick(evt),
      onHover: (evt, items) => { evt.native.target.style.cursor = items.length ? "pointer" : ""; },
      plugins: {
        legend: { display: false },
        tooltip: {
          mode: "index",
          filter: (item) => item.raw !== null && item.raw !== 0,
          callbacks: {
            title: (items) => {
              const w = planChartPlan.weeks[items[0].dataIndex];
              return `W${w.index} · ${w.phase}${w.recovery_week ? " (recovery)" : ""} · ${w.planned_km} km · ${w.planned_time}`;
            },
            label: (item) => `${item.dataset.label}: ${planIntensityNum(item.raw)} km`,
            footer: () => "Click: go to the week",
          },
        },
      },
      scales: {
        x: { type: "category", stacked: true, ticks: { color: THEME.text }, grid: { color: THEME.grid } },
        y: { stacked: true, min: 0, max: yMax, ticks: { color: THEME.text }, grid: { color: THEME.grid },
          title: { display: true, text: "km", color: THEME.text }, afterFit: (axis) => { axis.width = 52; } }, // fixed width: the plot does not shift
      },
    }),
  });
}

function planChartClick(evt) {
  const hit = planChart.getElementsAtEventForMode(evt, "nearest", { intersect: true }, true)[0]
    || planChart.getElementsAtEventForMode(evt, "index", { intersect: false }, true)[0];
  if (!hit) return;
  const plan = planChartPlan;
  const key = planChart.data.datasets[hit.datasetIndex].key;
  const mix = plan.meta && plan.meta.intensity;
  const dates = key && mix && mix.weeks[hit.index] && mix.weeks[hit.index].dates ? mix.weeks[hit.index].dates[key] || [] : [];
  planGoToWeek(plan.weeks[hit.index], dates.length === 1 ? dates[0] : null, key);
}

// Opens and scrolls to a week of the plan; `date`: also opens the detail of its workout of the family `key`
// (endurance: the long run; the others: the quality workout or test race)
function planGoToWeek(week, date, key) {
  const box = document.getElementById("plan-weeks");
  const node = [...box.querySelectorAll("details.plan-week")].find((x) => x.dataset.monday === week.monday);
  if (!node) return;
  node.open = true;
  node.scrollIntoView({ behavior: "smooth", block: "start" });
  if (!date) return;
  const day = week.days.find((d) => d.date === date);
  const kinds = key === "easy" ? ["L"] : ["Q", "T", "L"];
  const s = day && day.sessions.find((x) => kinds.includes(x.kind));
  if (s) setTimeout(() => planOpenSessionDetail(s, date), 450); // plan_session.js, after the scroll
}

function planLegendItem(color, label, extraClass = "") {
  const item = el("span", `zone-legend-item ${extraClass}`);
  const swatch = el("i");
  swatch.style.background = color;
  if (extraClass === "plan-legend-dots") { // dotted line with a dot, drawn like the series (style.css)
    swatch.style.background = "";
    swatch.style.color = color;
  }
  item.appendChild(swatch);
  item.appendChild(document.createTextNode(label));
  return item;
}

// Phases of the plan in order with their weeks ("base W1-W4 → build W5-W8 → ..."): consecutive weeks of the same
// phase make one block (a season plan lists the phases of each preparation)
function planPhaseBlocks(plan) {
  const blocks = [];
  plan.weeks.forEach((w) => {
    const last = blocks[blocks.length - 1];
    if (last && last.phase === w.phase) last.to = w.index;
    else blocks.push({ phase: w.phase, from: w.index, to: w.index });
  });
  return blocks.map((b) => `${b.phase} ${b.from === b.to ? `W${b.from}` : `W${b.from}-W${b.to}`}`).join(" → ");
}

// "Phases: base W1-W4 → ..." on a line of its own (the maintenance hint for a plan without a race)
function planPhaseLine(plan) {
  const line = el("span", "plan-phase-blocks");
  line.append(el("span", "plan-legend-title", "Phases: "), plan.maintenance ? PLAN_MAINTENANCE_HINT : planPhaseBlocks(plan));
  return line;
}

function planRenderLegends(plan) {
  const phases = document.getElementById("plan-phase-legend");
  phases.replaceChildren(
    Object.assign(planPhaseLine(plan), { title: plan.maintenance ? ""
      : Object.entries(PLAN_PHASE_HINTS).map(([p, h]) => `${p}: ${h}`).join("\n") }),
    ...(planIntensityDatasets(plan)
      ? Object.values(PLAN_INTENSITY).map((g) => planLegendItem(g.color, g.label))
      : [planLegendItem(planBarColor(), "planned km")]),
    ...(plan.weeks.some((w) => planWeekRaceKm(w)) ? [planLegendItem(THEME.text, "race")] : []),
    el("span", null, "dimmed colours = recovery week"),
    ...(plan.bike_easy || plan.hours_per_week ? [el("span", null, "bars = running km (the week's time includes cycling and strength)")] : []),
  );
}

function planSteps(steps) {
  const ol = el("ol", "wk-steps");
  steps.forEach((b) => {
    const li = el("li");
    if (b.label) li.appendChild(el("span", "wk-step-label", `${b.label}: `));
    li.appendChild(document.createTextNode(b.text));
    if (b.note) li.appendChild(el("span", "wk-step-note", ` (${b.note})`));
    ol.appendChild(li);
  });
  return ol;
}

// Workout in the day column: short tile (type, name, total). A click opens the detail
// window (plan_session.js): steps, alternatives, export, and for a past day what was done
// compared with the plan. `date`: day of the workout.
function planSession(s, date = null) {
  const kind = PLAN_KIND[s.kind] || PLAN_KIND.E;
  const hasSteps = Boolean(s.steps && s.steps.length);
  const box = el("div", `plan-session ${kind.cls}` + (s.extra != null ? " plan-session-extra" : "") + (hasSteps ? " plan-session-open" : ""));
  const head = el("div", "plan-session-head");
  const tag = el("span", "plan-session-kind");
  tag.appendChild(el("span", "plan-session-icon", kind.icon));
  // B / C race of the season (Calendar): its priority instead of "Test race", its rule on the tile (goals_season.js)
  const label = s.season_race_label || (s.season_race ? `${s.season_race} race` : kind.label);
  tag.title = label;
  tag.appendChild(document.createTextNode(label + (s.extra != null ? " · extra" : "")));
  if (s.season_race) tag.title = s.season_race_label
    ? "A race closer than the spacing minimum to the next one: run at controlled effort, like a C race"
    : `${s.season_race}: ${SEASON_RULES[s.season_race]}`;
  // four fixed lines, the same on every planned tile: type (colour), title, subtitle (bold), duration
  // and distance; statuses and chips go on the type line, so the tile never grows
  const kindRow = el("span", "plan-session-kind-row");
  kindRow.appendChild(tag);
  // easy run / long run adapted to perceived effort (app/plan/easy_runs.py)
  if ((s.kind === "E" || s.kind === "L") && s.adapted) {
    const chip = el("span", `plan-easy-role is-${s.adapted}`, s.adapted === "fatigue" ? "Lightened" : s.kind === "E" ? "Longer" : "Progression");
    chip.title = s.adapted === "fatigue" ? "Lightened based on your latest RPE (fatigue)"
      : s.kind === "E" ? "Lengthened: your latest workouts are well absorbed" : "Slightly longer blocks: your latest workouts are well absorbed";
    kindRow.appendChild(chip);
  }
  head.appendChild(kindRow);
  const [title, subtitle] = planTitleParts(s.name, s);
  const t = el("span", "plan-session-title", title);
  const sub = el("strong", "plan-session-detail", subtitle);
  t.title = sub.title = s.name;
  const total = el("span", "wk-total", s.total_text || "\u00a0");
  total.title = s.total_text || "";
  head.append(t, sub, total);
  if (s.gain_m) {
    const climb = climbRateOf(s.gain_m, s.total_s, s.climb_m_h);
    const line = el("span", "plan-session-climb", `D+ ${fmtElevation(s.gain_m)}`
      + (s.descent_m ? ` · D− ${fmtElevation(s.descent_m)}` : "") + (climb ? ` · ${fmtClimbRate(climb.rate)}` : ""));
    if (climb) line.title = `${climb.label}: ${fmtClimbRate(climb.rate)}`;
    head.appendChild(line);
  }
  box.appendChild(head);
  if (!hasSteps) return box;
  box.tabIndex = 0;
  box.setAttribute("role", "button");
  box.title = (s.description ? `${s.description}
` : "") + "Click: workout detail" +
    (date && planLastData && date <= planLastData.today && ["E", "Q", "L", "T"].includes(s.kind) ? " and done compared with planned" : "");
  const open = (e) => {
    if (e.target.closest("button, select, input, label")) return; // RPE, ×, etc. keep their role
    planOpenSessionDetail(s, date); // plan_session.js
  };
  box.addEventListener("click", open);
  box.addEventListener("keydown", (e) => {
    if (e.key === "Enter" || e.key === " ") {
      e.preventDefault();
      open(e);
    }
  });
  return box;
}

// Title and subtitle of a planned tile; the subtitle is never empty:
// quality "4 × 1200 m at threshold" -> "Threshold" / "4 × 1200 m";
// easy run "Easy run" / "Assimilation · RPE 1-2"; long run "Long run" / "Steady", "Progressive",
// "2 × 3 km VT1", "Brisk finish 3 km"; strength "Leg strength" / "Gym".
function planTitleParts(name, s = {}) {
  const cap = (t) => (t ? t.charAt(0).toUpperCase() + t.slice(1) : t);
  const fallback = s.category || (PLAN_KIND[s.kind] || {}).label || "";
  if (s.kind === "E" && /^easy run/i.test(name)) {
    const rest = name.replace(/^easy run\s*/i, "").replace(/^\+\s*/, "+ ");
    return [rest ? `Easy run ${rest}` : "Easy run", cap(PLAN_EASY_ROLE_NAMES[s.role]) || "Base endurance"];
  }
  if (s.kind === "L" && /long run/i.test(name)) {
    const progressive = /^progressive/i.test(name);
    const rest = name.replace(/^(progressive\s+)?long run\s+[\d.,]+\s*km/i, "").replace(/^[\s:,]+/, "").replace(/^including\s+/i, "");
    return ["Long run", cap(rest) || (progressive ? "Progressive" : "Steady")];
  }
  const colon = name.indexOf(": ");
  if (colon > 0) return [name.slice(0, colon), cap(name.slice(colon + 2))];
  const reps = name.search(/\d+(?:[.,]\d+)?\s*×/);
  if (reps === 0) {
    if (/^[^(]*×\s*\(/.test(name)) return [fallback || name, name]; // "6 × (3' at X / 1' at Y)": several paces
    const at = name.match(/^(.*?)\s+at\s+([^(]+?)\s*(\(.*\))?$/);
    if (at) return [cap(at[2]), at[1] + (at[3] ? ` ${at[3]}` : "")];
    return [fallback || name, name];
  }
  if (reps > 0) return [name.slice(0, reps).replace(/[\s,—–-]+$/, ""), name.slice(reps)];
  const paren = name.match(/^(.+?)\s*\((.+)\)$/);
  if (paren) return [paren[1], cap(paren[2])];
  return [name, fallback && fallback !== name ? fallback : "\u00a0"];
}

// Duration of a completed run: "52 min", "1 h 05".
function planDuration(seconds) {
  return fmtDuration(seconds); // format.js
}

// Planned running workout up to today, with the status computed by the server (plan/tracking.py):
// done (≥ 75 % of the planned km), partial, missed (or pending for today). Strength and cycling are
// not tracked.
function planMarkDone(d, sessionEls) {
  d.sessions.forEach((s, i) => {
    const box = sessionEls[i];
    const t = s.tracking;
    if (!box || !t || t.status === "pending") return;
    if (t.status === "missed") {
      box.classList.add("plan-session-missed");
      const badge = el("span", "plan-status plan-status-missed", "missed");
      badge.title = "No run covering this workout. Drag the workout onto an upcoming day of the week to postpone it.";
      (box.querySelector(".plan-session-kind-row") || box).appendChild(badge);
      return;
    }
    box.classList.add(t.status === "done" ? "plan-session-done" : "plan-session-partial");
  });
}

// "✓ 14.6 / 16 km (−9 %)": done vs planned of a workout; for a quality workout measured on its reps,
// a short line ("✓ 5.9/6.4 km at pace") and the other figures; pace gap for quality workouts only
// (easy runs are run by feel); day shift if the run was done the day before or after.
// Returns { summary, more: [figures], why: how the status is judged }.
function planTrackingParts(s, t) {
  const sign = (v) => (v > 0 ? "+" : v < 0 ? "−" : "");
  const mark = t.status === "done" ? "✓" : "½";
  const delta = `${sign(t.delta_pct)}${Math.abs(t.delta_pct)} %`;
  const p = t.at_pace;
  const parts = p
    ? [`${mark} ${p.done_km}/${p.planned_km} km at pace`, `${t.done_km} km`]
    : [`${mark} ${t.done_km} / ${t.planned_km} km (${delta})`];
  // road week: a run with more than 200 m of D+ counts in km-effort (distance + 1 km per 100 m of D+)
  if (t.effort) parts.push(`${fmtKm(t.effort.distance_km)} + D+ ${fmtElevation(t.effort.gain_m)} as km-effort`);
  if (s.kind === "Q" && t.pace_delta_s != null) parts.push(`pace ${sign(t.pace_delta_s)}${Math.abs(t.pace_delta_s)} s/km`);
  // trail: D+ / D- of the run against the session target (V2-3.8); a gap of 20 % or more joins the summary
  const v = t.vertical || {};
  [["gain", "D+"], ["descent", "D−"]].forEach(([key, label]) => {
    const g = v[key];
    if (!g) return;
    const text = `${label} ${fmtElevation(g.done_m)} / ${fmtElevation(g.planned_m)} (${sign(g.delta_pct)}${Math.abs(g.delta_pct)} %)`;
    if (g.short) parts[0] += ` · ⚠ ${label} ${sign(g.delta_pct)}${Math.abs(g.delta_pct)} %`;
    parts.push(text);
  });
  if (t.moved_days) parts.push(t.moved_days < 0 ? "a day early" : "a day late");
  const what = p ? "of the planned km at pace (reps at the planned pace or faster; a slightly slow rep counts in part, nothing beyond 5 % slower; warm-up, recoveries and cool-down not counted)"
    : "of the planned distance";
  const more = parts.slice(1);
  if (p) more.push(`km at pace ${delta} vs plan`, `total ${t.done_km} / ${t.planned_km} km`);
  const effort = t.effort && !p ? " Km-effort: the distance plus 1 km per 100 m of D+ beyond 200 m of D+." : "";
  const why = (t.status === "done" ? `Done: at least 75 % ${what}.` : `Partial: between 25 % and 75 % ${what}.`) + effort;
  return { summary: parts[0], more, why };
}

// Week tile: the main figure only; the analysis (other figures, how the status is judged) is in the
// workout detail ("Analysis", plan_session.js) and in the tooltip.
function planTrackingLine(s, t) {
  const { summary, more, why } = planTrackingParts(s, t);
  const line = el("div", `plan-track plan-track-${t.status}`, summary);
  line.title = [more.join(" · "), why].filter(Boolean).join("\n");
  return line;
}

// Tags of a week row: recovery, trail (big descent, trips), season (double peak, B race dose), own intensity,
// interruption (cross-training, return ramp), race week, current week, adherence, number of workouts, warnings.
function planWeekTags(w, plan, current) {
  const tags = el("span", "plan-week-tags");
  const forcedRec = (plan.recovery_weeks || {})[w.monday];
  if (w.recovery_week) tags.appendChild(el("span", "wk-tag wk-tag-muted", forcedRec ? "recovery (moved)" : "recovery"));
  if (w.vertical && w.vertical.big_descent) {
    const tag = el("span", "wk-tag", "big descent");
    tag.title = `Trail: one outing this week comes down about ${w.vertical.descent_m} m (descent schedule: primer 10-12 weeks out, then every 3 weeks, none in the last 2-3 weeks)`;
    tags.appendChild(tag);
  }
  const v = w.vertical;
  if (v && v.coverage < PLAN_DPLUS_OK && v.gain_m > v.placed_m && ["build", "specific"].includes(w.phase) && !w.recovery_week && !w.race_week) {
    const added = w.days.flatMap((d) => d.sessions).filter((s) => s.climb || s.id === "climbing-circuit")
      .map((s) => (s.climb ? "a climbing session" : "the climbing circuit"));
    const tag = el("span", "wk-tag wk-tag-warn", `D+ −${fmtElevation(v.gain_m - v.placed_m)}`);
    tag.title = `${fmtElevation(v.gain_m)} asked, ${fmtElevation(v.placed_m)} placed with your terrain.`
      + (added.length ? ` The plan added ${added.join(" and ")}.` : "");
    tags.appendChild(tag);
  }
  (w.trips || []).forEach((t) => { // mountain trip of the terrain profile (Calendar tab)
    const tag = el("span", t.shock ? "wk-tag" : "wk-tag wk-tag-muted", t.shock ? "shock weekend" : "mountain trip");
    tag.title = `${t.place}, ${t.days} day${t.days > 1 ? "s" : ""}: ${t.shock
      ? "shock weekend (long days at low intensity; no quality the day before, rest the day after)"
      : t.reason}`;
    tags.appendChild(tag);
  });
  if ((w.season_races || []).some((r) => r.endsWith("(A)"))) { // earlier A race of a double peak
    const tag = el("span", "wk-tag", "double peak");
    tag.title = "Earlier A race sharing the block with the plan's race: short taper (week at about 65 %), nothing hard in the 72 h before, then a recovery week and the build resumes";
    tags.appendChild(tag);
  }
  if ((w.season_doses || []).length) { // maintenance dose of a B race of the other family (road / trail)
    const tag = el("span", "wk-tag wk-tag-muted", "B race dose");
    tag.title = w.season_doses.join("\n");
    tags.appendChild(tag);
  }
  const ownAdjust = (plan.week_adjust || {})[w.monday];
  if (ownAdjust !== undefined) {
    const t = el("span", "wk-tag wk-tag-muted", `intensity ${ownAdjust > 0 ? "+" : ""}${ownAdjust}`);
    t.title = "Intensity specific to this week (Edit mode), instead of the plan's.";
    tags.appendChild(t);
  }
  if (w.cross_training) { // interruption: cross-training instead of runs, in the metabolic and vertical channels
    const ct = w.cross_training;
    const tag = el("span", "wk-tag wk-tag-muted", "cross-training");
    tag.title = `Interruption: ${fmtDuration(ct.minutes * 60)} of cross-training in ${ct.sessions} session${ct.sessions > 1 ? "s" : ""}`
      + (ct.gain_m ? `, ${fmtElevation(ct.gain_m)} D+ from the climbing modes` : "")
      + ". It counts in the planned time and hours, and the D+ in the vertical channel.";
    tags.appendChild(tag);
  }
  if (w.return_ramp) tags.appendChild(el("span", "wk-tag wk-tag-muted", `return ${Math.round(w.return_ramp * 100)} %`));
  if (w.race_week) tags.appendChild(el("span", "wk-tag", "race week"));
  if (current) tags.appendChild(el("span", "wk-tag", "this week"));
  const adh = w.adherence;
  if (adh && adh.count) {
    const tag = el("span", "wk-tag wk-tag-muted", `${adh.done}/${adh.count} done · ${adh.km_pct} % km`);
    tag.title = planAdherenceTitle(adh);
    tags.appendChild(tag);
  }
  if (w.runs && w.runs !== plan.runs_per_week && !w.race_week) tags.appendChild(el("span", "wk-tag wk-tag-muted", `${w.runs} workouts`));
  if ((w.warnings || []).length) {
    const warn = el("span", "wk-tag wk-tag-warn", `⚠ ${w.warnings.length}`);
    warn.title = w.warnings.join("\n");
    tags.appendChild(warn);
  }
  return tags;
}

// Total of a week row (planned time and km, D+ of a trail week, done so far) with its tooltip.
function planWeekTotal(w) {
  const vd = w.vertical_done; // trail: D+ / D- done this week (V2-3.8)
  const climbed = (gain, loss) => (gain != null ? ` · D+ ${fmtElevation(gain)}` : "")
    + (loss != null && gain != null ? ` · D− ${fmtElevation(loss)}` : "");
  const done = w.days.some((d) => d.past)
    ? ` · done ${w.done_km} km${vd ? climbed(vd.gain_m, vd.descent_m) : ""}` : "";
  // trail: the volume is set in hours (V2-3.2), km follow
  // race week: the race is not in the planned volume; its distance is shown beside it
  const race = w.days.flatMap((d) => d.sessions || []).find((x) => x.kind === "R" && x.race_km);
  const raceText = race ? ` + race ${fmtKm(race.race_km)}` : "";
  const total = w.planned_hours != null
    ? `≈ ${w.planned_time} running · ${w.planned_km} km${raceText}`
      + `${w.vertical && w.vertical.gain_m ? climbed(w.vertical.gain_m, w.vertical.descent_m) : ""}${done}`
    : `${w.planned_km} km running${raceText} · ≈ ${w.planned_time}${done}`;
  const tot = el("span", "wk-total", total);
  if (w.planned_hours != null) tot.title = "Trail: the week's volume is set in hours, the km follow at your easy pace"
    + (w.vertical ? `; D+ target ${fmtElevation(w.vertical.gain_m)}, D- ${fmtElevation(w.vertical.descent_m)}` : "")
    + (w.vertical && w.vertical.placed_m != null
      ? `; placed with your terrain ${fmtElevation(w.vertical.placed_m)} (${Math.round(w.vertical.coverage * 100)} %)` : "");
  return tot;
}

// Header row of a week: number and date, phase, tags, total.
function planWeekSummary(w, plan, current) {
  const summary = el("summary", "plan-week-summary");
  summary.appendChild(el("strong", null, `W${w.index} · ${planDate(w.monday, { day: "2-digit", month: "2-digit" })}`));
  // phase name only on the row; its content ("easy volume…") on hover, explained once in the legend
  const phase = el("span", "plan-week-phase", w.phase);
  phase.title = w.phase_label;
  summary.appendChild(phase);
  summary.appendChild(planWeekTags(w, plan, current));
  summary.appendChild(planWeekTotal(w));
  return summary;
}

// Cell of a day: sessions in their slots, runs done, reviews, strength, edit decoration.
function planDayCell(d, data) {
  const { today } = data;
  const multi = d.sessions.length > 1 ? " plan-day-multi" : "";
  const day = el("div", "plan-day" + multi + (d.past ? " plan-day-past" : "") + (d.date === today ? " plan-day-today" : ""));
  day.appendChild(el("div", "plan-day-head", `${d.day} ${planDate(d.date, { day: "numeric" })}`));
  // slots in a fixed order: strength, main workout, second workout, other done
  const slots = Object.fromEntries(PLAN_SLOTS.map((k) => [k, day.appendChild(el("div", `plan-slot plan-slot-${k}`))]));
  const mainIndex = planMainIndex(d); // plan_edit.js
  if (!d.sessions.length && !d.done.length && !(d.strength_done || []).length) slots.main.appendChild(el("div", "plan-rest", "Rest"));
  const sessionEls = d.sessions.map((s, i) => {
    const slot = i === mainIndex ? slots.main : s.kind === "S" ? slots.strength : slots.second;
    return slot.appendChild(planSession(s, d.date));
  });
  planMarkDone(d, sessionEls);
  const extraStrength = planMarkStrength(d, sessionEls, today); // plan_feedback.js
  // a run paired with a workout of the day goes into its tile; the others keep their own tile
  // (compared with the plan under the run: done vs planned is a review of what was done)
  const paired = new Map(d.sessions.map((s, i) => [s.tracking && s.tracking.run_id, i]));
  const reviewed = new Set();
  d.done.forEach((r) => {
    const i = r.id != null ? paired.get(r.id) : undefined;
    if (i === undefined || !sessionEls[i]) {
      slots.done.appendChild(planDoneItem(r, d));
      return;
    }
    const foot = sessionEls[i].appendChild(planDoneFoot(r)); // plan_feedback.js
    foot.appendChild(planTrackingLine(d.sessions[i], d.sessions[i].tracking));
    reviewed.add(i);
  });
  // run of the day before or after: the review stays on the planned tile
  d.sessions.forEach((s, i) => {
    const t = s.tracking;
    if (!reviewed.has(i) && sessionEls[i] && t && (t.status === "done" || t.status === "partial")) {
      sessionEls[i].appendChild(planTrackingLine(s, t));
    }
  });
  extraStrength.forEach((x) => slots.strength.appendChild(planStrengthDoneItem(x)));
  planEditDecorateDay(day, d, data, sessionEls); // plan_edit.js
  return day;
}

function planRenderWeeks(data) {
  const { plan, today } = data;
  const box = document.getElementById("plan-weeks");
  box.replaceChildren();
  box.classList.toggle("plan-editing", Boolean(data.saved) && planEditing);
  const key = data.saved ? `saved-${data.saved.id}` : "new";
  if (key !== planOpenWeeksKey) {
    planOpenWeeksKey = key;
    planOpenWeeks = null;
  }
  // on opening only the current week is unfolded (the first one when the plan has not started yet)
  const hasCurrent = plan.weeks.some((w) => w.days.some((d) => d.date === today));
  plan.weeks.forEach((w, i) => {
    const current = w.days.some((d) => d.date === today);
    const week = el("details", "plan-week" + (current ? " plan-week-current" : ""));
    week.open = planOpenWeeks ? planOpenWeeks.has(w.monday) : current || (!hasCurrent && i === 0);
    week.addEventListener("toggle", () => {
      if (!planOpenWeeks) {
        planOpenWeeks = new Set([...box.querySelectorAll("details.plan-week")].filter((x) => x.open).map((x) => x.dataset.monday));
      }
      if (week.open) planOpenWeeks.add(w.monday);
      else planOpenWeeks.delete(w.monday);
    });
    week.dataset.monday = w.monday;
    week.appendChild(planWeekSummary(w, plan, current));

    const grid = el("div", "plan-days");
    w.days.forEach((d) => grid.appendChild(planDayCell(d, data)));
    week.appendChild(grid);
    if ((w.warnings || []).length) {
      const ul = el("ul", "plan-week-warnings");
      w.warnings.forEach((t) => ul.appendChild(el("li", null, t)));
      week.appendChild(ul);
    }
    // trail race-week checklist: only the week of the trail race the safety data is about (season plan: its part)
    const sp = data.plan && data.plan.season_plan;
    if (w.race_week && data.safety && (!sp || w.part === sp.main)) week.appendChild(planRaceWeekChecklist(data.safety));
    planEditDecorateWeek(week, w, data); // plan_edit.js
    box.appendChild(week);
  });
}

// Slots of a day cell, in order. Planned tiles all have the same height (four fixed lines), so the
// first workout of each day lines up across the week without any alignment code; a done run below a
// workout lengthens its own day only.
const PLAN_SLOTS = ["strength", "main", "second", "done"];

// The form holds the choices of every plan (runs, volume, days); the rules behind them are set in Tuning. Links to the
// sections that change this plan: [label, section (tuning.js), what it changes]
function planTuningTargets(plan) {
  const trail = String(plan.goal || "").startsWith("trail-") && !plan.maintenance;
  const general = [["Weekly volume", "tn-general-macro-phases", "How fast the km rise, and how much the recovery weeks drop"],
    ["Paces", "tn-general-pace-zones", "Range of each intensity: every workout of the plan follows it"]];
  if (trail) {
    return [["D+ and descents", "tn-trail-d-and-descent", "Weekly D+, its ramp, the big descents"],
      ["Terrain", "terrain-card", "Hills, stairs and treadmill by weekday: where the plan places the D+"],
      ["Long efforts", "tn-trail-long-efforts", "Length and frequency of the longest outings"], ...general];
  }
  return [["Quality workouts", "tn-road-quality-workouts", plan.maintenance
    ? `Now in turn: ${planTypeLabels(plan.maintenance_types)}` : "Threshold, MAS, race pace, hills...: what each phase uses"],
  ["Quality dose", "tn-general-week-training-needs", "Size of the quality workouts, volume from which a 2nd one is placed"],
  ...(plan.maintenance ? [] : [["Long runs", "tn-road-week-budget", "Share of the week, longest distance, marathon pace"]]), ...general];
}

function planRenderTuningLinks(data) {
  const fresh = document.getElementById("plan-tuning-new");
  const saved = document.getElementById("plan-tuning-saved");
  const box = data.saved ? saved : fresh;
  [fresh, saved].forEach((b) => { b.replaceChildren(); b.hidden = b !== box || !data.plan; });
  if (!data.plan) return;
  const lead = el("span", "plan-tuning-lead");
  lead.append(el("strong", null, "Fine-tuning"), document.createTextNode(data.plan.tuning ? ` · ${planTuningCount(data.plan.tuning)} changed` : " · default values"));
  lead.title = data.saved ? "Rules this plan was computed with. After a change in Tuning: Update › Tuning." : "Rules this plan is computed with, set in the Tuning tab.";
  box.appendChild(lead);
  planTuningTargets(data.plan).forEach(([label, anchor, what]) => {
    const b = el("button", "plan-tuning-link", label);
    b.type = "button";
    b.title = `${what}. Opens Tuning.`;
    b.addEventListener("click", () => openTab("tuning", anchor, data.plan.maintenance ? "maintenance" : ["5k", "10k", "half", "marathon"].find((g) => g === data.plan.goal)));
    if (data.plan.maintenance && label === "Quality workouts") b.append(el("span", null, planTypeLabels(data.plan.maintenance_types)));
    box.appendChild(b);
  });
}
