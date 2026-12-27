// Profile of the athlete (app/fitness/physio_settings.py): max HR and heart rate zones (Tuning › Profile, and Analysis
// beside the zone distribution), weight (Tuning › Profile, Strength), VO2max calibration (Analysis). Empty = original
// values (.env, watch zones, max HR derived from runs). After saving max HR or zones, the analysis is recomputed
// (markCoachStale / loadCoach, coach.js); a calibration only refreshes the VO2max tile and
// today's prediction (the rest of the analysis will pick it up at the next load).

let physioSettings = { hr_max: null, hr_rest: null, zones: null, vo2max_pct: null, weight_kg: null };
let physioAuto = null; // automatic values and their sources (app/fitness/physio_auto.py), once read

// Fields kept by reference: Tuning takes its cards out of the page while a filter hides them
const physioForm = (prefix) => ({
  hr: document.getElementById(`${prefix}-hrmax`),
  rest: document.getElementById(`${prefix}-hrrest`),
  zones: [1, 2, 3, 4].map((z) => document.getElementById(`${prefix}-z${z}`)),
  weight: document.getElementById(`${prefix}-weight`), // Tuning only
  source: document.getElementById(`${prefix}-source`),
  msg: document.getElementById(`${prefix}-msg`),
  save: document.getElementById(`${prefix}-save`),
  reset: document.getElementById(`${prefix}-reset`),
});
const PHYSIO_FORMS = [physioForm("physio"), physioForm("profile")];

const physioValue = (input) => {
  const v = input.value.trim().replace(",", ".");
  return v === "" ? null : Number(v);
};

const PHYSIO_MAX_SOURCE = { runs: "highest of your runs", config: "configuration file" };
const PHYSIO_REST_SOURCE = { watch: "this week on the watch (7-day median)", default: "default, too few watch readings this week" };
const PHYSIO_ZONES_SOURCE = { garmin: "Garmin", strava: "Strava" };

// Where each heart rate in use comes from
function physioSourceText() {
  if (!physioAuto) return "";
  const from = (entered, source) => (entered ? "entered by hand" : source || "unknown");
  return `Sources: max HR, ${from(physioSettings.hr_max, PHYSIO_MAX_SOURCE[physioAuto.hr_max_source])} · resting HR, ${
    from(physioSettings.hr_rest, PHYSIO_REST_SOURCE[physioAuto.hr_rest_source])} · zones, ${
    from(physioSettings.zones, PHYSIO_ZONES_SOURCE[physioAuto.zones_source])}.`;
}

// Values entered, in both forms; automatic values greyed out (placeholder)
function physioFill() {
  const { hr_max: hrMax, hr_rest: hrRest, zones } = physioAuto || {};
  PHYSIO_FORMS.forEach((form) => {
    form.hr.value = physioSettings.hr_max ?? "";
    form.rest.value = physioSettings.hr_rest ?? "";
    form.hr.placeholder = hrMax ? `${hrMax} (auto)` : "auto";
    form.rest.placeholder = hrRest ? `${hrRest} (auto)` : "auto";
    form.source.textContent = physioSourceText();
    form.zones.forEach((input, i) => {
      input.value = physioSettings.zones ? physioSettings.zones[i] : "";
      input.placeholder = zones && zones[i] > 0 ? String(zones[i]) : "auto";
    });
    if (form.weight) form.weight.value = physioSettings.weight_kg ?? "";
  });
}

function physioRender(data) {
  physioSettings = data.physio || physioSettings;
  const vo2 = data.vo2max || {};
  physioFill();
  physioLoadAuto();
  const calib = document.getElementById("vo2-calib");
  calib.value = physioSettings.vo2max_pct ?? "";
  // without a setting: calibration coming from VO2MAX_FACTOR (private/.env), greyed out
  calib.placeholder = vo2.factor && vo2.factor !== 1 ? String(Math.round((vo2.factor - 1) * 1000) / 10) : "0";
  document.getElementById("vo2-calib-hint").textContent = "";
}

async function physioLoadAuto() {
  const res = await fetch("/api/fitness/physio-settings/auto");
  if (!res.ok) return;
  physioAuto = await res.json();
  // a value being typed is not replaced
  if (!PHYSIO_FORMS.some((f) => [f.hr, f.rest, f.weight, ...f.zones].includes(document.activeElement))) physioFill();
}

// Tuning › Profile, at each opening of the tab (tuning.js)
async function loadProfile() {
  try {
    const res = await fetch("/api/fitness/physio-settings");
    if (res.ok) physioSettings = await res.json();
    physioFill();
    await physioLoadAuto();
  } catch (e) {
    /* automatic values not shown */
  }
}

// Saves the changed values over those of the server; throws the reason of a refusal
async function physioPut(changes) {
  const url = "/api/fitness/physio-settings";
  const now = await (await fetch(url)).json(); // another tab may hold older values
  const res = await fetch(url, { method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ ...now, ...changes }) });
  if (!res.ok) {
    const err = await res.json().catch(() => ({}));
    throw new Error(typeof err.detail === "string" ? err.detail : "value refused");
  }
  physioSettings = await res.json();
}

// Calibration alone: saved, then VO2max tile and prediction refreshed, without reloading the tab.
// Several close changes (field arrows): a single save (DEBOUNCE).
const PHYSIO_CALIB_DEBOUNCE_MS = 600;
let physioCalibTimer = null;
let physioCalibSeq = 0;

function physioScheduleCalib() {
  clearTimeout(physioCalibTimer);
  physioCalibTimer = setTimeout(physioSaveCalib, PHYSIO_CALIB_DEBOUNCE_MS);
}

async function physioSaveCalib() {
  const seq = ++physioCalibSeq;
  const hint = document.getElementById("vo2-calib-hint");
    hint.textContent = "Saving…";
  try {
    await physioPut({ vo2max_pct: physioValue(document.getElementById("vo2-calib")) });
    const vo2 = await (await fetch(`/api/fitness/vo2max?weeks=${coachWeeks}`)).json();
    if (seq !== physioCalibSeq) return; // a more recent calibration is in progress
    renderVo2Tile(vo2); // coach.js
    hint.textContent = "";
    markCoachStale(); // the rest of the analysis (coach facts, status) at the next load
    loadRacePrediction(); // dashboard.js: today's prediction follows the calibration
  } catch (e) {
    if (seq === physioCalibSeq) hint.textContent = `Not saved: ${e.message}`;
  }
}

async function physioSave(changes, msg) {
  msg.textContent = "Saving…";
  const before = JSON.stringify([physioSettings.hr_max, physioSettings.hr_rest, physioSettings.zones]);
  try {
    await physioPut(changes);
    physioFill();
    if (before === JSON.stringify([physioSettings.hr_max, physioSettings.hr_rest, physioSettings.zones])) {
      msg.textContent = "Saved.";
      return;
    }
    msg.textContent = "Saved: analysis recomputed.";
    markCoachStale();
    loadCoach();
    loadRacePrediction(); // dashboard.js: today's prediction follows
  } catch (e) {
    msg.textContent = `Not saved: ${e.message}`;
  }
}

PHYSIO_FORMS.forEach((form) => {
  form.save.addEventListener("click", () => {
    if (!form.rest.reportValidity()) return;
    const bounds = form.zones.map(physioValue);
    const filled = bounds.filter((b) => b != null).length;
    if (filled && filled < bounds.length) {
      form.msg.textContent = "Zones: fill in the 4 bounds, or none.";
      return;
    }
    physioSave({ hr_max: physioValue(form.hr), hr_rest: physioValue(form.rest), zones: filled ? bounds : null,
      ...(form.weight ? { weight_kg: physioValue(form.weight) } : {}) }, form.msg);
  });
  form.reset.addEventListener("click", () => physioSave({ hr_max: null, hr_rest: null, zones: null }, form.msg));
});

// Text field (decimal with a point, consistent with the rest of the interface):
// up / down arrows = ±0.1 like a number field, bounded at ±30 %.
const vo2CalibInput = document.getElementById("vo2-calib");
vo2CalibInput.addEventListener("change", () => {
  vo2CalibInput.value = vo2CalibInput.value.replace(",", ".");
  physioScheduleCalib();
});
vo2CalibInput.addEventListener("keydown", (e) => {
  if (e.key !== "ArrowUp" && e.key !== "ArrowDown") return;
  e.preventDefault();
  const cur = physioValue(vo2CalibInput) ?? 0;
  const next = Math.max(-30, Math.min(30, Math.round((cur + (e.key === "ArrowUp" ? 0.1 : -0.1)) * 10) / 10));
  vo2CalibInput.value = String(next);
  physioScheduleCalib();
});

// name in the sidebar
document.getElementById("profile-open").addEventListener("click", () => openTab("tuning", "profile-card")); // tabs.js

// floating panel: a click elsewhere closes it
document.addEventListener("click", (e) => {
  const form = document.getElementById("physio-form");
  if (form.open && !form.contains(e.target)) form.open = false;
});
