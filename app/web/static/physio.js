// Analysis tab: max HR, heart rate zones and VO2max calibration on the watch, entered in the app
// (app/fitness/physio_settings.py). Empty = original values (.env, watch zones, max HR
// derived from runs). After saving max HR or zones, the analysis is recomputed
// (markCoachStale / loadCoach, coach.js); a calibration only refreshes the VO2max tile and
// today's prediction (the rest of the analysis will pick it up at the next load).

let physioSettings = { hr_max: null, zones: null, vo2max_pct: null };
const PHYSIO_ZONE_IDS = ["physio-z1", "physio-z2", "physio-z3", "physio-z4"];

function physioNumber(id) {
  const v = document.getElementById(id).value.trim().replace(",", ".");
  return v === "" ? null : Number(v);
}

// Values entered in the fields; original values greyed out (placeholder).
function physioRender(data) {
  physioSettings = data.physio || physioSettings;
  const vo2 = data.vo2max || {};
  const zones = data.hr_zones || [];
  const hr = document.getElementById("physio-hrmax");
  hr.value = physioSettings.hr_max ?? "";
  hr.placeholder = vo2.hr_max ? String(vo2.hr_max) : "auto";
  PHYSIO_ZONE_IDS.forEach((id, i) => {
    const input = document.getElementById(id);
    input.value = physioSettings.zones ? physioSettings.zones[i] : "";
    input.placeholder = zones[i] && zones[i].max > 0 ? String(zones[i].max) : "";
  });
  const calib = document.getElementById("vo2-calib");
  calib.value = physioSettings.vo2max_pct ?? "";
  // without a setting: calibration coming from VO2MAX_FACTOR (private/.env), greyed out
  calib.placeholder = vo2.factor && vo2.factor !== 1 ? String(Math.round((vo2.factor - 1) * 1000) / 10) : "0";
  document.getElementById("vo2-calib-hint").textContent = "";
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
    const res = await fetch("/api/fitness/physio-settings", {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ ...physioSettings, vo2max_pct: physioNumber("vo2-calib") }),
    });
    if (!res.ok) {
      const err = await res.json().catch(() => ({}));
      throw new Error(typeof err.detail === "string" ? err.detail : "value refused");
    }
    physioSettings = await res.json();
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
  const body = { ...physioSettings, ...changes };
    msg.textContent = "Saving…";
  try {
    const res = await fetch("/api/fitness/physio-settings", {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
    if (!res.ok) {
      const err = await res.json().catch(() => ({}));
      const detail = typeof err.detail === "string" ? err.detail : "values refused";
      throw new Error(detail);
    }
    physioSettings = await res.json();
    msg.textContent = "Saved: analysis recomputed.";
    markCoachStale();
    loadCoach();
    loadRacePrediction(); // dashboard.js: today's prediction follows the calibration
  } catch (e) {
    msg.textContent = `Not saved: ${e.message}`;
  }
}

document.getElementById("physio-save").addEventListener("click", () => {
  const msg = document.getElementById("physio-msg");
  const bounds = PHYSIO_ZONE_IDS.map(physioNumber);
  const filled = bounds.filter((b) => b != null).length;
  if (filled && filled < bounds.length) {
    msg.textContent = "Zones: fill in the 4 bounds, or none.";
    return;
  }
  physioSave({ hr_max: physioNumber("physio-hrmax"), zones: filled ? bounds : null }, msg);
});

document.getElementById("physio-reset").addEventListener("click", () => {
  physioSave({ hr_max: null, zones: null }, document.getElementById("physio-msg"));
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
  const cur = physioNumber("vo2-calib") ?? 0;
  const next = Math.max(-30, Math.min(30, Math.round((cur + (e.key === "ArrowUp" ? 0.1 : -0.1)) * 10) / 10));
  vo2CalibInput.value = String(next);
  physioScheduleCalib();
});

// floating panel: a click elsewhere closes it
document.addEventListener("click", (e) => {
  const form = document.getElementById("physio-form");
  if (form.open && !form.contains(e.target)) form.open = false;
});
