// Profile of the athlete (app/fitness/physio_settings.py): max HR and heart rate zones (Tuning › Profile, and Analysis
// beside the zone distribution), weight (Tuning › Profile, Strength), VO2max calibration (Analysis). Empty = original
// values (.env, watch zones, max HR derived from runs). After saving max HR or zones, the analysis is recomputed
// (markCoachStale / loadCoach, coach.js); a calibration only refreshes the VO2max tile and
// today's prediction (the rest of the analysis will pick it up at the next load).

let physioSettings = { hr_max: null, zones: null, vo2max_pct: null, weight_kg: null };
let physioOriginal = null; // { hr_max, zones } of the watch and of the runs, once the analysis is read

// Fields kept by reference: Tuning takes its cards out of the page while a filter hides them
const physioForm = (prefix) => ({
  hr: document.getElementById(`${prefix}-hrmax`),
  zones: [1, 2, 3, 4].map((z) => document.getElementById(`${prefix}-z${z}`)),
  weight: document.getElementById(`${prefix}-weight`), // Tuning only
  msg: document.getElementById(`${prefix}-msg`),
  save: document.getElementById(`${prefix}-save`),
  reset: document.getElementById(`${prefix}-reset`),
});
const PHYSIO_FORMS = [physioForm("physio"), physioForm("profile")];

const physioValue = (input) => {
  const v = input.value.trim().replace(",", ".");
  return v === "" ? null : Number(v);
};

// Values entered, in both forms; original values greyed out (placeholder)
function physioFill() {
  const { hr_max: hrMax, zones } = physioOriginal || {};
  PHYSIO_FORMS.forEach((form) => {
    form.hr.value = physioSettings.hr_max ?? "";
    form.hr.placeholder = hrMax ? String(hrMax) : "auto";
    form.zones.forEach((input, i) => {
      input.value = physioSettings.zones ? physioSettings.zones[i] : "";
      input.placeholder = zones && zones[i] && zones[i].max > 0 ? String(zones[i].max) : "auto";
    });
    if (form.weight) form.weight.value = physioSettings.weight_kg ?? "";
  });
}

function physioRender(data) {
  physioSettings = data.physio || physioSettings;
  const vo2 = data.vo2max || {};
  physioOriginal = { hr_max: vo2.hr_max, zones: data.hr_zones };
  physioFill();
  const calib = document.getElementById("vo2-calib");
  calib.value = physioSettings.vo2max_pct ?? "";
  // without a setting: calibration coming from VO2MAX_FACTOR (private/.env), greyed out
  calib.placeholder = vo2.factor && vo2.factor !== 1 ? String(Math.round((vo2.factor - 1) * 1000) / 10) : "0";
  document.getElementById("vo2-calib-hint").textContent = "";
}

// Tuning › Profile, at each opening of the tab (tuning.js)
async function loadProfile() {
  try {
    const res = await fetch("/api/fitness/physio-settings");
    if (res.ok) physioSettings = await res.json();
    physioFill();
    if (physioOriginal) return;
    const data = await (await fetch(`/api/fitness/coach?weeks=${coachWeeks}`)).json(); // original values
    if (data.hr_zones && !physioOriginal && !document.activeElement.closest?.("#profile-card")) physioRender(data);
  } catch (e) {
    /* original values not shown */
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
  const before = JSON.stringify([physioSettings.hr_max, physioSettings.zones]);
  try {
    await physioPut(changes);
    physioFill();
    if (before === JSON.stringify([physioSettings.hr_max, physioSettings.zones])) { // weight alone: nothing to recompute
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
    const bounds = form.zones.map(physioValue);
    const filled = bounds.filter((b) => b != null).length;
    if (filled && filled < bounds.length) {
      form.msg.textContent = "Zones: fill in the 4 bounds, or none.";
      return;
    }
    physioSave({ hr_max: physioValue(form.hr), zones: filled ? bounds : null, ...(form.weight ? { weight_kg: physioValue(form.weight) } : {}) }, form.msg);
  });
  form.reset.addEventListener("click", () => physioSave({ hr_max: null, zones: null }, form.msg));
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
