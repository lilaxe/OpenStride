// Overview tab: detail window of an activity ("›" or double-click in "Latest activities").
// Same window and same lap table as the detail of a plan workout (plan_session.js:
// psdLapsTable, psdSummary); data: GET /api/activities/{id}/detail (app/fitness/activity_detail.py).
// Uses el() (performance.js), planDuration() (plan.js), planRunTypeTag() (plan_feedback.js),
// formatDuration(), colorForActivity(), recentById (dashboard.js).

function adFact(label, value, icon = null) {
  const box = el("div", "ad-fact");
  const figure = el("span", "ad-fact-value", value);
  if (icon) figure.prepend(textIcon(icon), " "); // icons.js
  box.append(figure, el("span", "ad-fact-label", label));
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
  if (a.vertical_m) facts.push(["Elevation gain (entered)", fmtElevation(a.vertical_m)]);
  else if (a.elevation_m) facts.push(["Elevation gain", fmtElevation(a.elevation_m)]);
  if (a.elevation_loss_m) facts.push(["Elevation loss", fmtLoss(a.elevation_loss_m, a.elevation_loss_source)]);
  if (a.average_heartrate) facts.push(["Avg HR", `${Math.round(a.average_heartrate)} bpm`]);
  if (a.max_heartrate) facts.push(["Max HR", `${Math.round(a.max_heartrate)} bpm`]);
  if (a.average_cadence) facts.push(["Cadence", adCadence(a)]);
  if (weather) facts.push(["Weather at start", `${Math.round(weather.temp_c)}°C`, weather.icon]);
  facts.forEach(([l, v, icon]) => grid.appendChild(adFact(l, v, icon)));
  return grid;
}

// Category of a run, hike or other session (treadmill, stairs), chosen by the athlete and kept across syncs
// (app/fitness/activity_category.py). `onDone(result)` after a change; views depending on the type reload.
const AD_CATEGORIES = [["run", "Run"], ["trail", "Trail run"], ["hike", "Hike / walk"], ["other", "Other"]];
const AD_CATEGORY_LABEL = Object.fromEntries(AD_CATEGORIES);
function activityCategorySelect(a, onDone) {
  const select = el("select", "ad-category");
  select.setAttribute("aria-label", "Category");
  select.title = "Category of the activity: a run counts in the running volume and records, Other only for its D+ (treadmill, stairs). Kept when the activity syncs again.";
  AD_CATEGORIES.forEach(([v, label]) => select.appendChild(new Option(label, v, false, v === a.category)));
  if (a.category_chosen) select.appendChild(new Option("Auto (as recorded)", ""));
  select.addEventListener("change", async () => {
    select.disabled = true;
    const res = await fetch(`/api/activities/${a.id}/category`, {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ category: select.value || null }),
    });
    select.disabled = false;
    if (!res.ok) return;
    const out = await res.json();
    Object.assign(a, out);
    select.value = out.category;
    markCoachStale(); // coach.js
    loadSummary(currentWeeks); loadRecent(currentWeeks); loadRecords(); // dashboard.js: totals by sport
    // Database tab: the row of the activity shows its new category
    const cell = document.querySelector(`#activities-table tr[data-id="${a.id}"] .act-category`);
    if (cell) cell.textContent = AD_CATEGORY_LABEL[out.category] || out.type;
    if (onDone) onDone(out);
  });
  return select;
}

// D+ entered by hand: a session recorded without elevation (stairs, treadmill incline) or an indoor one whose
// barometer recorded noise; it replaces the recorded D+ in the weekly D+ totals
function adVerticalForm(a) {
  const form = el("form", "ad-vertical");
  form.autocomplete = "off";
  const label = el("label", null, a.elevation_m ? "D+ climbed (replaces the recorded value)" : "D+ climbed indoors (stairs, treadmill incline)");
  const input = el("input");
  Object.assign(input, { type: "number", min: 0, max: 10000, step: 1, placeholder: "m", value: a.vertical_m ?? "" });
  input.setAttribute("aria-label", "D+ climbed indoors, metres");
  label.appendChild(input);
  const save = el("button", null, "Save");
  save.type = "submit";
  const note = el("span", "status-meta");
  form.append(label, el("span", "ad-vertical-unit", "m"), save, note);
  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    const vertical = input.value === "" ? null : Math.round(Number(input.value));
    const res = await fetch(`/api/activities/${a.id}/feedback`, {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ vertical_m: vertical }),
    });
    note.textContent = res.ok ? (vertical ? "Counted in the weekly D+." : "Removed.") : `Not saved (HTTP ${res.status}).`;
    if (res.ok) loadSummary(currentWeeks); // Overview weekly totals
  });
  return form;
}

// "Delete the activity": out of every computation and of the next syncs; restored in the Database tab
function adDeleteButton(id, name, dialog) {
  const button = el("button", "wk-secondary wk-danger ad-delete", "Delete the activity");
  button.type = "button";
  button.addEventListener("click", async () => {
    if (!(await appConfirm("It no longer counts anywhere, and the next syncs leave it out. To restore it: Database › Deleted activities.",
      { title: `Delete ${name || "the activity"}`, ok: "Delete", danger: true }))) return;
    const res = await fetch(`/api/activities/${id}`, { method: "DELETE" });
    if (!res.ok) {
      appAlert("Activity not deleted.");
      return;
    }
    dialog.close();
    await refreshAllTabs(); // app.js
  });
  return button;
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
    head.textContent = fmtDate(new Date(a.start_date_local),
      { weekday: "long", day: "2-digit", month: "2-digit", year: "numeric", hour: "2-digit", minute: "2-digit" });
  }
  if (a.run_type) head.appendChild(planRunTypeTag(a.run_type));
  col.append(head, adFacts(a, recent.weather));

  if (a.category) {
    const row = el("label", "ad-category-row", "Category ");
    row.appendChild(activityCategorySelect(a));
    col.appendChild(row);
  }
  if (recentById.has(id) && strengthTaggable(recent)) col.appendChild(strengthTagToggle(recent)); // dashboard.js
  // D+ editable without a recorded one, indoors (no GPS track) and for an "other" session
  if (!a.elevation_m || a.indoor || a.category === "other" || a.vertical_m) col.appendChild(adVerticalForm(a));

  col.appendChild(el("h4", null, "Laps"));
  if (!a.laps_available || !a.laps.length) {
    col.appendChild(el("p", "status-meta", "Laps unavailable (source without an original file, or download failed: try again later)."));
  } else {
    const sum = psdSummary(a.summary);
    if (sum && a.summary.done) col.appendChild(sum);
    col.appendChild(psdLapsTable(a));
  }
  col.appendChild(adDeleteButton(a.id, recent.name, dialog));
  body.replaceChildren(col);
}
