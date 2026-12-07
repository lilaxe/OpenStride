// Overview tab: detail window of an activity (double-click in "Latest activities").
// Same window and same lap table as the detail of a plan workout (plan_session.js:
// psdLapsTable, psdSummary); data: GET /api/activities/{id}/detail (app/fitness/activity_detail.py).
// Uses el() (performance.js), planDuration() (plan.js), planRunTypeTag() (plan_feedback.js),
// formatDuration(), colorForActivity(), recentById (dashboard.js).

function adFact(label, value) {
  const box = el("div", "ad-fact");
  box.append(el("span", "ad-fact-value", value), el("span", "ad-fact-label", label));
  return box;
}

// Stored cadence of a run is per leg (Strava convention, ~85; Garmin's steps/min halved at import,
// app/garmin/mapping.py): shown in steps/min (×2, ~170) like the watch. Rides: rpm. Others: as stored.
function adCadence(a) {
  if (a.is_run) return `${Math.round(a.average_cadence * 2)} spm`;
  if (a.type && a.type.includes("Ride")) return `${Math.round(a.average_cadence)} rpm`;
  return `${Math.round(a.average_cadence)}`;
}

// Key figures: distance, duration, pace (running, swimming) or speed, elevation gain, HR, cadence, weather
function adFacts(a, weather) {
  const grid = el("div", "ad-facts");
  const facts = [];
  if (a.distance_km) facts.push(["Distance", `${String(a.distance_km)} km`]);
  if (a.moving_time_s) facts.push(["Duration", planDuration(a.moving_time_s)]);
  const speed = activitySpeed(a.type, a.distance_km, a.moving_time_s); // dashboard.js
  if (speed) facts.push([speed.label, speed.value]);
  if (a.elevation_m) facts.push(["Elevation gain", `${Math.round(a.elevation_m)} m`]);
  if (a.average_heartrate) facts.push(["Avg HR", `${Math.round(a.average_heartrate)} bpm`]);
  if (a.max_heartrate) facts.push(["Max HR", `${Math.round(a.max_heartrate)} bpm`]);
  if (a.average_cadence) facts.push(["Cadence", adCadence(a)]);
  if (weather) facts.push(["Weather at start", `${weather.icon} ${Math.round(weather.temp_c)}°C`]);
  facts.forEach(([l, v]) => grid.appendChild(adFact(l, v)));
  return grid;
}

async function openActivityDetail(id) {
  const dialog = document.getElementById("plan-session-dialog");
  const body = document.getElementById("psd-body");
  const recent = recentById.get(id) || {};
  document.getElementById("psd-title").textContent = recent.name || "Activity";
  dialog.querySelector(".psd-close").onclick = () => dialog.close();
  dialog.onclick = (e) => { if (e.target === dialog) dialog.close(); }; // click outside the window
  dialog.classList.add("psd-single");
  body.replaceChildren(el("p", "status-meta", "Loading watch laps…"));
  if (!dialog.open) dialog.showModal();

  let a;
  try {
    const res = await fetch(`/api/activities/${id}/detail`);
    if (!res.ok) throw new Error(`the server responded ${res.status}`);
    a = await res.json();
  } catch (e) {
    body.replaceChildren(el("p", "status-meta", `Loading failed: ${e.message}`));
    return;
  }

  const col = el("section", "psd-col ad-col");
  col.style.setProperty("--ad-color", colorForActivity(a.type));
  const head = el("p", "ad-when");
  if (a.start_date_local) {
    head.textContent = new Date(a.start_date_local).toLocaleString("en-GB",
      { weekday: "long", day: "2-digit", month: "2-digit", year: "numeric", hour: "2-digit", minute: "2-digit" });
  }
  if (a.run_type) head.appendChild(planRunTypeTag(a.run_type));
  col.append(head, adFacts(a, recent.weather));

  col.appendChild(el("h4", null, "Tours"));
  if (!a.laps_available || !a.laps.length) {
    col.appendChild(el("p", "status-meta", "Laps unavailable (source without an original file, or download failed: try again later)."));
  } else {
    const sum = psdSummary(a.summary);
    if (sum && a.summary.done) col.appendChild(sum);
    col.appendChild(psdLapsTable(a));
  }
  body.replaceChildren(col);
}
