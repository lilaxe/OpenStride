// Plan tab: week-by-week plan towards a race, computed server-side
// (/api/plan) from actual recent volume. Server text always via textContent.
// `el()` is defined in performance.js (loaded before).

const PLAN_PREFS_KEY = "plan-prefs";
const PLAN_SAVED_KEY = "plan-saved-id"; // displayed saved plan ("" = new plan)
const PLAN_MANUAL = "manual"; // race entered by hand (date + distance)
const PLAN_MAINTENANCE = "maintenance"; // fitness maintenance plan, without a race
const PLAN_DEFAULT_KM = "21.1";
// icon: type pictogram (icons.js), to tell running, cycling and strength apart at a glance on the same day
// Function of an easy run (app/plan/easy_runs.py ROLES)
// full names (label tooltip)
const PLAN_EASY_ROLE_NAMES = {
  recovery: "recovery", assimilation: "assimilation", development: "aerobic development", strides: "stride maintenance",
};

const PLAN_KIND = {
  Q: { label: "Quality", cls: "plan-q", get color() { return THEME.amber; }, icon: "quality" },
  L: { label: "Long", cls: "plan-l", get color() { return THEME.blue; }, icon: "run" },
  E: { label: "Easy", cls: "plan-e", get color() { return THEME.green; }, icon: "run" },
  V: { label: "Bike", cls: "plan-v", get color() { return THEME.teal; }, icon: "ride" },
  X: { label: "Cross-training", cls: "plan-v", get color() { return THEME.teal; }, icon: "hike" },
  S: { label: "Strength", cls: "plan-s", get color() { return THEME.violet; }, icon: "strength" },
  O: { label: "Sport", cls: "plan-o", get color() { return THEME.grey; }, icon: "other" }, // plan_sports.js
  R: { label: "Race", cls: "plan-r", get color() { return THEME.white; }, icon: "race" },
  T: { label: "Test race", cls: "plan-r", get color() { return THEME.white; }, icon: "race" },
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
// "Half marathon", "Trail M"
const planGoalName = (goal) => PLAN_GOAL_LABELS[goal] || (goal.startsWith("trail-") ? `Trail ${goal.slice(6).toUpperCase()}` : goal);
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
  return fmtDate(new Date(iso), { day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit" });
}

// Plan opened while none was ever chosen on this computer: that of the next race, otherwise the last one updated
function planFirstChoice(plans) {
  const now = new Date();
  const today = isoDate(now.getFullYear(), now.getMonth() + 1, now.getDate()); // performance.js
  const coming = plans.filter((p) => p.race_date && p.race_date >= today).sort((a, b) => (a.race_date < b.race_date ? -1 : 1));
  return coming[0] || plans[0];
}

function planNeverChosen() {
  try {
    return localStorage.getItem(PLAN_SAVED_KEY) === null;
  } catch {
    return false;
  }
}

const planSavedLabel = (p) => `${p.params?.auto_paused ? "Manual · " : ""}${p.name} — ${p.race_date ? planDate(p.race_date) : "maintenance"}`;

// List of saved plans in the menu above the settings.
async function planLoadSavedList() {
  const res = await fetch("/api/plan/saved");
  if (!res.ok) return;
  const plans = await res.json();
  planSavedCount = plans.length;
  document.getElementById("plan-delete-all-btn").hidden = !plans.length;
  if (plans.length && planNeverChosen()) planSetSavedId(String(planFirstChoice(plans).id));
  const current = planSavedId();
  planFillSelect(
    document.getElementById("plan-saved"),
    [["", "New plan (not saved)"], ...plans.map((p) => [String(p.id), planSavedLabel(p)])],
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
  picker.addEventListener("change", (e) => {
    planSetSavedId(e.target.value);
    // Keyboard selection can leave the old plan's bubble over the next form.
    tipSetRich(PLAN_PICKER_LABEL, null);
    tipRefresh(PLAN_PICKER_LABEL);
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

// Race to come that this plan added to Calendar and that no other saved plan prepares
async function planOwnRace(id) {
  const res = await fetch("/api/plan/saved");
  const plans = res.ok ? await res.json() : [];
  const raceId = plans.find((p) => String(p.id) === id)?.params.event_id;
  if (!raceId || plans.filter((p) => p.params.event_id === raceId).length > 1) return null;
  return (planLastData?.events || []).find((e) => e.id === raceId && e.from_plan) || null;
}

async function planDelete() {
  const name = document.getElementById("plan-saved").selectedOptions[0]?.text || "this plan";
  const id = planSavedId();
  const race = await planOwnRace(id);
  const answer = await appConfirm(`Delete "${name}" and all its versions? This cannot be undone.${race ? ` Its race ${race.name} was added to Calendar by the plan.` : ""}`,
    race ? { title: "Delete the plan", ok: "Delete the plan only", other: "Delete the race too" } : { title: "Delete the plan", ok: "Delete", danger: true });
  if (!answer) return;
  let raceKept = false;
  try {
    await planRun("Deleting the plan…", async () => {
      const res = await fetch(`/api/plan/saved/${id}`, { method: "DELETE" });
      if (!res.ok && res.status !== 404) throw new Error(`deletion refused (${res.status})`);
      if (answer === "other") {
        const gone = await fetch(`/api/goals/events/${race.id}`, { method: "DELETE" }).catch(() => null);
        raceKept = !gone || (!gone.ok && gone.status !== 404);
      }
      planSetSavedId("");
      await planLoadSavedList();
      return planFetchCurrent();
    });
    if (raceKept) planStatusMessage(`Plan deleted, but ${race.name} is still in Calendar: delete it there.`);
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
  const option = saved && [...document.getElementById("plan-saved").options].find((o) => o.value === String(saved.id));
  if (option && option.textContent !== planSavedLabel(saved)) option.textContent = planSavedLabel(saved); // race moved, then updated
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

// Show earlier running races without promising a place in a particular week.
let planSeasonEvents = [];
function planSeasonBefore(e, events) {
  return events.filter((o) => o.id !== e.id && o.kind !== "other" && o.event_date < e.event_date
    && o.days_left >= 0);
}

// Hover of the target picker, including an earlier A race in a road-to-trail season.
function planSeasonTitle() {
  const select = document.getElementById("plan-event");
  const e = planSeasonEvents.find((o) => String(o.id) === select.value);
  const before = e ? planSeasonBefore(e, planSeasonEvents) : [];
  const label = document.getElementById("plan-others").checked ? "Earlier races" : "Ignored races";
  select.title = before.length ? `${label}: ${before.map((o) => `${o.name} (${o.priority || "A"}, ${planDate(o.event_date)})`).join(", ")}` : "";
}

function planSeasonOption(e, events) {
  const before = planSeasonBefore(e, events);
  const extra = before.length ? ` · ${before.length} earlier race${before.length > 1 ? "s" : ""}` : "";
  return `${e.name}${e.priority ? ` (${e.priority})` : ""} — ${planDate(e.event_date)}${extra}`;
}

// Fields and boxes filled from the preferences: [id, preference, value without one]
const PLAN_FIELDS = [["plan-date", "date", ""], ["plan-km", "km", PLAN_DEFAULT_KM], ["plan-kind", "kind", "road"], ["plan-gain", "gain", ""],
  ["plan-loss", "loss", ""], ["plan-priority", "priority", "A"], ["plan-quality", "quality", "0"], ["plan-maint-weeks", "maintWeeks", "4"],
  ["plan-mas", "mas", ""], ["plan-max-km", "maxKm", ""]];
const PLAN_BOXES = [["plan-others", "others", true], ["plan-long", "longRun", true], ["plan-bike", "bike", false], ["plan-tests", "tests", true]];

// Target time and share of MAS remembered for each race
function planFillRaceFields(prefs, eventId) {
  document.getElementById("plan-target").value = (prefs.targets || {})[eventId] || "";
  document.getElementById("plan-race-pct").value = (prefs.racePct || {})[eventId] || "";
}

function planBindControls() {
  const changed = () => {
    planToggleManual();
    planSavePrefs();
    loadPlan();
  };
  ["plan-date", "plan-start", "plan-km", "plan-goal", "plan-runs", "plan-quality", "plan-maint-weeks", "plan-strength", "plan-long", "plan-bike", "plan-tests", "plan-kind", "plan-gain", "plan-loss", "plan-priority", "plan-others", "plan-target", "plan-mas", "plan-max-km", "plan-race-pct", "plan-sports", ...PLAN_LAYOUT_INPUTS].forEach((id) =>
    document.getElementById(id).addEventListener("change", changed));
  // target-time pace updated while typing
  ["plan-target", "plan-km"].forEach((id) => document.getElementById(id).addEventListener("input", planShowTargetPace));
  // changing race reloads the target time remembered for it
  document.getElementById("plan-event").addEventListener("change", (e) => {
    planSeasonTitle();
    const prefs = planLoadPrefs();
    planFillRaceFields(prefs, e.target.value);
    planEnduranceSet((prefs.endurance || {})[e.target.value] || "");
    changed();
  });
  planEnduranceBind(); // plan_endurance.js
  planControlsReady = true;
}

function planInitControls(data) {
  const prefs = planLoadPrefs();
  planSeasonEvents = data.events;
  const missing = data.reason === "missing_race" && prefs.event;
  planFillSelect(
    document.getElementById("plan-event"),
    [
      ...(missing ? [[prefs.event, "Choose another race…"]] : []),
      [PLAN_MAINTENANCE, "Fitness maintenance (no race)"],
      ...data.events.map((e) => [String(e.id), planSeasonOption(e, data.events)]),
      [PLAN_MANUAL, "Custom date…"],
    ],
    // default: the next A race (a B / C race is placed inside its season), else the next race
    prefs.event ?? (data.events.length ? String((data.events.find((e) => e.priority === "A") || data.events[0]).id) : PLAN_MAINTENANCE),
  );
  if (missing) document.getElementById("plan-event").options[0].disabled = true;
  document.getElementById("plan-date").min = planIsoDate(1);
  PLAN_FIELDS.forEach(([id, key, usual]) => { document.getElementById(id).value = prefs[key] || usual; });
  PLAN_BOXES.forEach(([id, key, usual]) => { document.getElementById(id).checked = prefs[key] ?? usual; });
  planSeasonTitle();
  document.getElementById("plan-strength").value = planStrengthPref(prefs);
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
  planLayoutInit(prefs); // plan_layout.js
  const eventId = document.getElementById("plan-event").value;
  planFillRaceFields(prefs, eventId);
  if (planControlsReady) return;
  planEnduranceSet((prefs.endurance || {})[eventId] || "");
  planBindControls();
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
  const trailPlan = fromRace ? planLastData && planLastData.plan && planVolumeUnit(planLastData.plan) !== "km" : trailEntry;
  document.querySelector("#plan-max-km-box .pf-title").textContent = event === PLAN_MAINTENANCE ? "Km / wk"
    : trailPlan ? "Max km-effort" : "Max km / wk";
  const maxBox = document.getElementById("plan-max-km-box");
  maxBox.dataset.raceTitle ??= maxBox.title;
  maxBox.title = event === PLAN_MAINTENANCE
    ? "Weekly volume to hold. Reached by 10 % a week from your recent volume. Empty: your recent volume, raised if it is too low for the number of runs."
    : trailPlan ? `${maxBox.dataset.raceTitle} Trail: in km-effort per week (km + D+ / 100).` : maxBox.dataset.raceTitle;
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

// Setting of the plan: its field once the tab is ready, the saved preference before
const planSetting = (id, pref) => (planControlsReady ? document.getElementById(id).value : pref) || "";
const planBoxSetting = (id, pref) => (planControlsReady ? document.getElementById(id).checked : pref);

// Race entered by hand; returns its distance
function planQueryCustomRace(params, prefs, goal) {
  const raceDate = planSetting("plan-date", prefs.date);
  // chosen distance (5 km… marathon), otherwise free distance ("Other")
  const distanceKm = PLAN_GOAL_KM[goal] || parseFloat(planSetting("plan-km", prefs.km) || PLAN_DEFAULT_KM) || null;
  if (raceDate) params.set("race_date", raceDate);
  if (distanceKm) params.set("race_km", distanceKm);
  const kind = planSetting("plan-kind", prefs.kind) || "road";
  params.set("race_kind", kind);
  if (kind === "trail") {
    params.set("race_gain_m", parseFloat(planSetting("plan-gain", prefs.gain)) || 0);
    const loss = parseFloat(planSetting("plan-loss", prefs.loss));
    if (loss >= 0) params.set("race_loss_m", loss);
  }
  params.set("race_priority", planSetting("plan-priority", prefs.priority) || "A");
  return distanceKm;
}

// Number of runs, volume, strength and options of the weeks
function planQueryWeeks(params, prefs) {
  const runs = planSetting("plan-runs", prefs.runs);
  if (runs) params.set("runs_per_week", runs);
  const quality = planSetting("plan-quality", prefs.quality);
  if (quality && quality !== "0") params.set("quality_delta", quality);
  const mas = parseFloat(planSetting("plan-mas", prefs.mas));
  if (mas >= 8 && mas <= 26) params.set("mas", mas);
  const maxKm = parseFloat(planSetting("plan-max-km", prefs.maxKm));
  if (maxKm >= 15 && maxKm <= 250) params.set("max_week_km", maxKm);
  const strengthN = planControlsReady ? document.getElementById("plan-strength").value : planStrengthPref(prefs);
  params.set("strength", strengthN !== "0");
  if (strengthN !== "0" && strengthN !== "2") params.set("strength_per_week", strengthN);
  if (!planBoxSetting("plan-long", prefs.longRun ?? true)) params.set("long_run", false);
  params.set("bike_easy", planBoxSetting("plan-bike", prefs.bike ?? false));
  params.set("test_races", planBoxSetting("plan-tests", prefs.tests ?? true));
  if (!planBoxSetting("plan-others", prefs.others ?? true)) params.set("other_races", false);
}

// Target time, share of MAS held; distanceKm: that of a race entered by hand
function planQueryTarget(params, prefs, event, distanceKm) {
  const input = document.getElementById("plan-target");
  const text = planControlsReady ? input.value : (prefs.targets || {})[event] || "";
  const race = event === PLAN_MANUAL ? { distance_km: distanceKm } : planSelectedRace();
  const seconds = planParseTime(text, race && race.distance_km);
  input.classList.toggle("plan-invalid", Number.isNaN(seconds));
  if (seconds) params.set("target_s", seconds);
  if (event === PLAN_MAINTENANCE) return;
  const endurance = planControlsReady ? planEnduranceValue() : (prefs.endurance || {})[event];
  if (endurance) params.set("endurance_pct", endurance);
  const racePct = parseFloat(planControlsReady ? document.getElementById("plan-race-pct").value : (prefs.racePct || {})[event]);
  if (racePct >= 60 && racePct <= 100) params.set("race_pct", racePct);
}

function planQuery() {
  const params = new URLSearchParams();
  const prefs = planLoadPrefs();
  const event = planSetting("plan-event", prefs.event);
  const goal = planSetting("plan-goal", prefs.goal);
  let distanceKm = null;
  if (event === PLAN_MAINTENANCE) {
    params.set("maintenance", true);
    params.set("maintenance_weeks", planSetting("plan-maint-weeks", prefs.maintWeeks) || "4");
  } else if (event === PLAN_MANUAL) distanceKm = planQueryCustomRace(params, prefs, goal);
  else if (event) params.set("event_id", event);
  const start = planSetting("plan-start", prefs.start);
  if (start && event !== PLAN_MAINTENANCE) params.set("start_date", start);
  if (goal) params.set("goal", goal);
  planQueryWeeks(params, prefs);
  planLayoutParams(params, prefs); // plan_layout.js
  planQueryTarget(params, prefs, event, distanceKm);
  return params.toString();
}

const PLAN_DAY = { day: "2-digit", month: "2-digit" }; // 25/04: the year goes without saying

function planDate(iso, opts = { day: "2-digit", month: "2-digit", year: "numeric" }) {
  return fmtDate(new Date(`${iso}T00:00:00`), opts);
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
    planShowAskedPreview(); // plan_edit.js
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
  ["plan-summary", "plan-note", "plan-phase-legend", "plan-export-btn", "plan-print-btn"].forEach(
    (i) => (document.getElementById(i).hidden = !hasPlan),
  );
  document.querySelector(".plan-chart-box").hidden = !hasPlan;
  if (!hasPlan) document.getElementById("plan-vertical-box").hidden = true;
  planRenderSavedBar(data);
  planRenderSavedExtras(data);
  planRenderToday(data);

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
      other: "Choose a road or trail race to build a running plan.",
      missing_race: "This race is no longer upcoming. Choose another race.",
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

// Top of a saved plan: workout of the day, or the next one after a rest day. A click opens its detail.
function planRenderToday(data) {
  const old = document.getElementById("plan-today");
  const box = el("div", "plan-today"); // new node: planSessionOpens adds listeners
  box.id = old.id;
  old.replaceWith(box);
  const days = data.saved && data.plan ? data.plan.weeks.flatMap((w) => w.days).filter((d) => d.date >= data.today) : [];
  const day = days.find((d) => d.sessions.length);
  box.hidden = !day;
  if (!day) return;
  const s = day.sessions.find((x) => x.kind === "R") || day.sessions[planMainIndex(day)] || day.sessions[0];
  const others = day.sessions.filter((x) => x !== s).map((x) => x.name);
  const isToday = day.date === data.today;
  const when = isToday ? "Today" : `${days[0].date === data.today ? "Rest today, then " : "First workout: "}${planDate(day.date, { weekday: "long", day: "2-digit", month: "2-digit" })}`;
  const ran = isToday && (day.done || []).some((x) => x.sport === "run");
  box.append(el("span", null, when), el("strong", null, s.name), el("span", null, [s.total_text, others.length ? `+ ${others.join(", ")}` : ""].filter(Boolean).join(" · ")));
  if (ran) box.appendChild(el("span", "plan-status-done", "done"));
  if (s.steps && s.steps.length) planSessionOpens(box, s, day.date);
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

document.getElementById("plan-print-btn").addEventListener("click", () => {
  const savedId = planSavedId();
  const colours = `colours=${printTheme()}`; // accent.js
  window.open(savedId ? `/api/plan/saved/${savedId}/print?${colours}` : `/api/plan/print?${planQuery()}&${colours}`, "_blank");
});

// Goal "Auto": shows the goal kept for the distance (e.g. "Auto → Half marathon").
function planShowAutoGoal(data) {
  const select = document.getElementById("plan-goal");
  const goal = data.plan && data.plan.goal;
  const race = data.race;
  select.dataset.autoLabel = goal && !data.plan.maintenance
    ? `Auto (${planGoalName(goal)})`
    : "Auto (from the race)";
  // race distance in the hover (the option shows the plan type only)
  const baseTitle = (select.dataset.baseTitle ??= select.title);
  select.title = race && race.distance_km ? `Race distance: ${String(race.distance_km)} km. ${baseTitle}` : baseTitle;
  // empty weekly cap: peak week of the computed plan, as an example
  const weeks = (data.plan && data.plan.weeks) || [];
  const peak = Math.round(Math.max(0, ...weeks.map((w) => planWeekVolume(w) || 0)));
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

// Volume of a week in its own unit: km-effort (km + D+ / 100) in a trail week (app/plan/effort.py), km on the road
const planWeekVolume = (w) => w.planned_effort_km ?? w.planned_km;
const planWeekDone = (w) => w.done_effort_km ?? w.done_km;
const planVolumeUnit = (plan) => (plan.weeks.some((w) => w.planned_effort_km != null) ? "km-effort" : "km");

// Volume planned over the whole plan (past weeks of a saved plan included); its km and D+ on hover for a trail
function planTotalStat(plan) {
  const sum = (read) => plan.weeks.reduce((a, w) => a + (read(w) || 0), 0);
  const unit = planVolumeUnit(plan);
  const total = Math.round(sum(planWeekVolume));
  const km = sum((w) => w.planned_km);
  const done = Math.round(sum((w) => (w.days.some((d) => d.past) ? planWeekDone(w) : 0)));
  const what = plan.maintenance ? "over the cycle" : "in total";
  const title = [unit === "km" ? null : `${fmtKm(km, 0)} and ${fmtElevation((total - km) * 100)} of D+ in the workouts`,
    plan.maintenance ? null : "Race not counted"].filter(Boolean).join(". ");
  return planStat(total, unit, done > 0 ? `${what} · ${done} done` : what, title);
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
    planTotalStat(plan),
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
  const points = [`${planGoalName(plan.goal)} goal, ${plan.runs_per_week} runs per week.`];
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
// "How this plan is computed" (plan_explain.js), to keep the page short.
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
// "Finish" without a trail result nor a level.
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
    if (est.method === "level") frag.append(el("span", "ib-row", "From your MAS: no trail result yet. Your endurance in climbs and descents is unknown, hence the wide range. A long trail outing makes it yours."));
    else frag.append(el("span", "ib-row", est.method === "category"
      ? `From your km-effort per hour in ${est.results} past ${est.category} ${est.basis === "races" ? "race" : "outing"}${est.results > 1 ? "s" : ""}`
      : `From ${est.results} ${est.basis === "races" ? "race" : "outing"}${est.results > 1 ? "s" : ""} of other sizes, exponent `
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
    el("span", "ib-row", "No trail result: today's road time over the km-effort (100 m of D+ = 1 km), plus 15 %"),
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
  const card = planStat(est.probability_pct, "%", `estimated chance · ${est.verdict}`);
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
function planSteps(steps) {
  const ol = el("ol", "wk-steps");
  steps.forEach((b) => {
    const li = el("li");
    if (b.label) li.appendChild(el("span", "wk-step-label", `${b.label}: `));
    li.appendChild(document.createTextNode(together(b.text)));
    if (b.note) li.appendChild(el("span", "wk-step-note", ` (${b.note})`));
    ol.appendChild(li);
  });
  return ol;
}

// Type line of a tile: icon and name (B / C race of the season, Calendar: its priority instead of "Test race", its rule on the tile)
function planSessionTag(s, kind) {
  const tag = el("span", "plan-session-kind");
  tag.appendChild(textIcon(s.kind === "O" ? planSport(s.sport)[2] : kind.icon)); // icons.js
  const label = s.season_race_label || (s.season_race ? `${s.season_race} race` : kind.label);
  tag.appendChild(document.createTextNode(label + (s.extra != null && s.kind !== "O" ? " · extra" : "")));
  tag.title = !s.season_race ? label : s.season_race_label
    ? "A race closer than the spacing minimum to the next one: run at controlled effort, like a C race"
    : `${s.season_race}: ${SEASON_RULES[s.season_race]}`; // goals_season.js
  return tag;
}

// Easy run / long run adapted to perceived effort (app/plan/easy_runs.py)
function planAdaptedChip(s) {
  if (!["E", "L"].includes(s.kind) || !s.adapted) return null;
  const [text, title] = s.adapted === "fatigue" ? ["Lightened", "Lightened based on your latest RPE (fatigue)"]
    : s.kind === "E" ? ["Longer", "Lengthened: your latest workouts are well absorbed"]
      : ["Progression", "Slightly longer blocks: your latest workouts are well absorbed"];
  const chip = el("span", `plan-easy-role is-${s.adapted}`, text);
  chip.title = title;
  return chip;
}

// D+, D− and climbing speed of a tile, or the climbing its strength is worth
function planClimbLine(s) {
  if (!s.gain_m) return s.equiv_m ? el("span", "plan-session-climb", `Energy ≈ ${fmtElevation(s.equiv_m)}`) : null;
  const climb = climbRateOf(s.gain_m, s.total_s, s.climb_m_h);
  const line = el("span", "plan-session-climb", `D+ ${fmtElevation(s.gain_m)}`
    + (s.descent_m ? ` · D− ${fmtElevation(s.descent_m)}` : "") + (climb ? ` · ${fmtClimbRate(climb.rate)}` : ""));
  if (climb) line.title = `${climb.label}: ${fmtClimbRate(climb.rate)}`;
  return line;
}

// The tile opens the detail of its workout
function planSessionOpens(box, s, date) {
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
}

// Workout in the day column: short tile (type, name, total). A click opens the detail
// window (plan_session.js): steps, alternatives, export, and for a past day what was done
// compared with the plan. `date`: day of the workout.
function planSession(s, date = null) {
  const kind = PLAN_KIND[s.kind] || PLAN_KIND.E;
  const hasSteps = Boolean(s.steps && s.steps.length);
  const box = el("div", `plan-session ${kind.cls}` + (s.extra != null ? " plan-session-extra" : "") + (hasSteps ? " plan-session-open" : ""));
  const head = el("div", "plan-session-head");
  // four fixed lines, the same on every planned tile: type (colour), title, subtitle (bold), duration
  // and distance; statuses and chips go on the type line, so the tile never grows
  const kindRow = el("span", "plan-session-kind-row");
  kindRow.append(...[planSessionTag(s, kind), planAdaptedChip(s)].filter(Boolean));
  const [title, subtitle] = planTitleParts(s.name, s);
  const t = el("span", "plan-session-title", title);
  const sub = el("strong", "plan-session-detail", subtitle);
  t.title = sub.title = s.name;
  const total = el("span", "wk-total", s.total_text || "\u00a0");
  total.title = s.total_text || "";
  head.append(...[kindRow, t, sub, total, planClimbLine(s)].filter(Boolean));
  box.appendChild(head);
  if (hasSteps) planSessionOpens(box, s, date);
  return box;
}

const planCapital = (t) => (t ? t.charAt(0).toUpperCase() + t.slice(1) : t);

// Title and subtitle of an easy run or a long run, null for another name
function planRunTitle(name, s) {
  if (s.kind === "E" && /^easy run/i.test(name)) {
    const rest = name.replace(/^easy run\s*/i, "").replace(/^\+\s*/, "+ ");
    return [rest ? `Easy run ${rest}` : "Easy run", planCapital(PLAN_EASY_ROLE_NAMES[s.role]) || "Base endurance"];
  }
  if (s.kind === "L" && /long run/i.test(name)) {
    const progressive = /^progressive/i.test(name);
    const rest = name.replace(/^(progressive\s+)?long run\s+[\d.,]+\s*km/i, "").replace(/^[\s:,]+/, "").replace(/^including\s+/i, "");
    return ["Long run", planCapital(rest) || (progressive ? "Progressive" : "Steady")];
  }
  return null;
}

// Title and subtitle of a planned tile; the subtitle is never empty:
// quality "4 × 1200 m at threshold" -> "Threshold" / "4 × 1200 m";
// easy run "Easy run" / "Assimilation · RPE 1-2"; long run "Long run" / "Steady", "Progressive",
// "2 × 3 km VT1", "Brisk finish 3 km"; strength "Leg strength" / "Gym".
function planTitleParts(name, s = {}) {
  if (s.kind === "O") return [name, s.extra != null ? "This week only" : "Every week"];
  const fallback = s.category || (PLAN_KIND[s.kind] || {}).label || "";
  const run = planRunTitle(name, s);
  if (run) return run;
  const colon = name.indexOf(": ");
  if (colon > 0) return [name.slice(0, colon), planCapital(name.slice(colon + 2))];
  const reps = name.search(/\d+(?:[.,]\d+)?\s*×/);
  if (reps === 0) {
    if (/^[^(]*×\s*\(/.test(name)) return [fallback || name, name]; // "6 × (3' at X / 1' at Y)": several paces
    const at = name.match(/^(.*?)\s+at\s+([^(]+?)\s*(\(.*\))?$/);
    if (at) return [planCapital(at[2]), at[1] + (at[3] ? ` ${at[3]}` : "")];
    return [fallback || name, name];
  }
  if (reps > 0) return [name.slice(0, reps).replace(/[\s,—–-]+$/, ""), name.slice(reps)];
  const paren = name.match(/^(.+?)\s*\((.+)\)$/);
  if (paren) return [paren[1], planCapital(paren[2])];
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
  // trail: judged on its km or on its km-effort, whichever is the closest to the plan (app/plan/tracking.py)
  const e = t.km_effort;
  const km = `${t.done_km} / ${t.planned_km} km`;
  const effort = e && `${e.done} / ${e.planned} km-effort`;
  const parts = p
    ? [`${mark} ${p.done_km}/${p.planned_km} km at pace`, `${t.done_km} km`]
    : [`${mark} ${e && e.judged ? effort : km} (${delta})`, ...(e ? [e.judged ? km : effort] : [])];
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
    : e ? "of the planned km or km-effort (km + D+ / 100)" : "of the planned distance";
  const more = parts.slice(1);
  if (p) more.push(`km at pace ${delta} vs plan`, `total ${t.done_km} / ${t.planned_km} km`);
  const climb = t.effort && !p ? " Km-effort: the distance plus 1 km per 100 m of D+ beyond 200 m of D+." : "";
  const why = (t.status === "done" ? `Done: at least 75 % ${what}.` : `Partial: between 25 % and 75 % ${what}.`) + climb;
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

function planWeekTag(text, title = "", cls = "") {
  const tag = el("span", cls ? `wk-tag ${cls}` : "wk-tag", text);
  if (title) tag.title = title;
  return tag;
}

// Big descent, and D+ that the runs of the week lack
function planVerticalTags(w) {
  const v = w.vertical;
  if (!v) return [];
  const tags = [];
  if (v.big_descent) {
    tags.push(planWeekTag("big descent", `One outing of the week comes down about ${fmtElevation(v.descent_m)}.`));
  }
  const planned = w.dplus && w.dplus.planned;
  const lacking = planned ? planned.missing_m : v.gain_m - v.placed_m;
  if (v.coverage < PLAN_DPLUS_OK && lacking >= 10 && ["build", "specific"].includes(w.phase) && !w.recovery_week && !w.race_week) {
    const added = w.days.flatMap((d) => d.sessions).filter((s) => s.climb || s.id === "climbing-circuit")
      .map((s) => (s.climb ? "a climbing session" : `the climbing circuit${s.equiv_m ? ` (energy ≈ ${fmtElevation(s.equiv_m)})` : ""}`));
    tags.push(planWeekTag(`D+ −${fmtElevation(lacking)}`,
      `${fmtElevation(v.gain_m)} asked${planned ? `: ${planDplusText(planned)}` : `, ${fmtElevation(v.placed_m)} placed with your terrain`}.`
      + (added.length ? ` The plan added ${added.join(" and ")}.` : ""), "wk-tag-warn"));
  }
  return tags;
}

// Mountain trips of the terrain profile (Tuning tab), earlier A race, dose of a B race
function planSeasonTags(w) {
  const tags = (w.trips || []).map((t) => planWeekTag(t.shock ? "shock weekend" : "mountain trip",
    `${t.place}, ${t.days} day${t.days > 1 ? "s" : ""}: ${t.shock
      ? "shock weekend (long days at low intensity; no quality the day before, rest the day after)"
      : t.reason}`, t.shock ? "" : "wk-tag-muted"));
  if ((w.season_races || []).some((r) => r.endsWith("(A)"))) { // earlier A race of a double peak
    tags.push(planWeekTag("double peak", "Earlier A race sharing the block with the plan's race: short taper (week at about 65 %), nothing hard in the 72 h before, then a recovery week and the build resumes"));
  }
  // maintenance dose of a B race of the other family (road / trail)
  if ((w.season_doses || []).length) tags.push(planWeekTag("B race dose", w.season_doses.join("\n"), "wk-tag-muted"));
  return tags;
}

// Interruption: cross-training instead of runs, in the metabolic and vertical channels
function planCrossTag(ct) {
  return planWeekTag("cross-training", `Interruption: ${fmtDuration(ct.minutes * 60)} of cross-training in ${ct.sessions} session${ct.sessions > 1 ? "s" : ""}`
    + (ct.gain_m ? `, ${fmtElevation(ct.gain_m)} D+ from the climbing modes` : "")
    + ". It counts in the planned time and hours, and the D+ in the vertical channel.", "wk-tag-muted");
}

// Runs done against planned, number of workouts of its own, warnings
function planFollowTags(w, plan) {
  const tags = [];
  const adh = w.adherence;
  if (adh && adh.count) tags.push(planWeekTag(`${adh.done}/${adh.count} done`, planAdherenceTitle(adh), "wk-tag-muted"));
  if (w.runs && w.runs !== plan.runs_per_week && !w.race_week) tags.push(planWeekTag(`${w.runs} workouts`, "", "wk-tag-muted"));
  if ((w.warnings || []).length) tags.push(planWeekTag(`⚠ ${w.warnings.length}`, w.warnings.join("\n"), "wk-tag-warn"));
  return tags;
}

// Tags of a week row: recovery, trail (big descent, trips), season (double peak, B race dose), own intensity,
// interruption (cross-training, return ramp), race week, current week, adherence, number of workouts, warnings.
function planWeekTags(w, plan, current) {
  const tags = el("span", "plan-week-tags");
  if (w.recovery_week) tags.append(planWeekTag((plan.recovery_weeks || {})[w.monday] ? "recovery (moved)" : "recovery", "", "wk-tag-muted"));
  tags.append(...planVerticalTags(w), ...planSeasonTags(w));
  const ownAdjust = (plan.week_adjust || {})[w.monday];
  if (ownAdjust !== undefined) {
    tags.append(planWeekTag(`intensity ${ownAdjust > 0 ? "+" : ""}${ownAdjust}`, "Intensity specific to this week (Edit mode), instead of the plan's.", "wk-tag-muted"));
  }
  if (w.kept_as_is && !w.days.every((d) => d.past)) {
    tags.append(planWeekTag("left as planned", "Updates do not change this week. Tick it in Update, Preview to apply them again.", "wk-tag-muted"));
  }
  if (w.cross_training) tags.append(planCrossTag(w.cross_training));
  if (w.return_ramp) tags.append(planWeekTag(`return ${Math.round(w.return_ramp * 100)} %`, "", "wk-tag-muted"));
  if (w.race_week) tags.append(planWeekTag("race week"));
  if (current) tags.append(planWeekTag("this week"));
  tags.append(...planFollowTags(w, plan));
  return tags;
}

// "77 km-effort (63 km + 1,400 m D+)" of a trail week, "52 km" on the road
function planVolumeText(w) {
  if (w.planned_effort_km == null) return `${w.planned_km} km`;
  const runs = w.days.flatMap((d) => d.sessions || []).filter((s) => s.kind !== "X"); // no cross-training: not run
  const gain = runs.reduce((a, s) => a + (s.gain_m || 0), 0);
  return `${w.planned_effort_km} km-effort (${w.planned_km} km${gain ? ` + ${fmtElevation(gain)} D+` : ""})`;
}

// Figures of a week row, in columns: D+ of a trail week, distance, time; "done / planned" once the week has started. The rest
// (km-effort, D+ of the runs) is in the tooltip and in the open week.
function planWeekTotal(w) {
  const trail = w.planned_effort_km != null;
  const started = w.days.some((d) => d.past);
  const race = w.days.flatMap((d) => d.sessions || []).find((x) => x.kind === "R" && x.race_km); // not in the planned volume
  const training = !race || planWeekVolume(w); // nothing but the race: no "0 km" and "0 s" beside it
  const km = [training && `${w.planned_km} km`, race && `race ${fmtKm(race.race_km)}`].filter(Boolean).join(" + ");
  const v = w.vertical;
  const runs = w.days.flatMap((d) => d.sessions || []).filter((s) => s.kind !== "X");
  const gain = (v && v.gain_m) || runs.reduce((a, s) => a + (s.gain_m || 0), 0);
  const climbed = started && w.vertical_done && w.vertical_done.gain_m != null ? `done ${fmtElevation(w.vertical_done.gain_m).replace(/\s*m$/, "")} / ` : "";
  // before the week starts: the D+ your terrain allows, when it falls short of the target
  const reach = !started && v && v.placed_m != null && v.placed_m < v.gain_m ? `terrain ${fmtElevation(v.placed_m).replace(/\s*m$/, "")} / ` : "";
  const tot = el("span", "wk-total plan-week-total");
  if (trail) tot.appendChild(el("span", "plan-week-dplus", gain ? `${climbed}${reach}${fmtElevation(gain)} D+` : ""));
  tot.append(el("span", "plan-week-km", `${started ? `done ${w.done_km} km / ` : ""}${km}`),
    el("span", "plan-week-time", training ? `≈ ${w.planned_time}` : ""));
  if (!trail) return tot;
  tot.title = [`Planned: ${w.planned_effort_km} km-effort (km + D+ / 100)${started ? `, done: ${w.done_effort_km}` : ""}.`,
    v && v.placed_m != null && v.gain_m ? `D+ your terrain allows: ${fmtElevation(v.placed_m)}, target ${fmtElevation(v.gain_m)}.` : null].filter(Boolean).join("\n");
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

    const split = planDplusSplit(w, false);
    if (split) week.appendChild(split);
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
    const b = el("button", "plan-tuning-link");
    b.type = "button";
    b.append(textIcon(tnAnchorIcon(anchor)), label); // tuning.js
    b.title = `${what}. Opens Tuning.`;
    b.addEventListener("click", () => openTab("tuning", anchor, data.plan.maintenance ? "maintenance" : ["5k", "10k", "half", "marathon"].find((g) => g === data.plan.goal)));
    if (data.plan.maintenance && label === "Quality workouts") b.append(el("span", null, planTypeLabels(data.plan.maintenance_types)));
    box.appendChild(b);
  });
}
