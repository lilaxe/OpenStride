// Calendar › page of a race: key figures, course on a 2D / 3D map, elevation profile. Opened by a click on a race
// (performance.js), closed by "Calendar", Esc or the Calendar button of the sidebar.
// The course comes from a file (.gpx, .tcx, .fit, .kml; app/imports/course_file.py) or, for a race already run, from the
// track of that run. One MapLibre map for both views (map3d.js: library, backgrounds, camera), created on first use.

const RACE_FILE_TYPES = ".gpx,.tcx,.fit,.kml";
const RACE_FIGURES = [["distance_km", "distance", 0.02], ["elevation_gain_m", "D+", 0.05], ["elevation_loss_m", "D−", 0.05]];
let racePageEvent = null; // race shown, null when the page is closed
let raceCourse = null; // answer of /course
let raceMap = null;
let raceMapReady = null;
let raceMarkers = []; // start and finish
let raceHoverMarker = null; // point of the course under the mouse on the profile
let raceChart = null;
let raceRelief = true; // 3D view (default), else seen from above

const raceUrl = (e) => `/api/goals/events/${e.id}/course`;

function racePageOpen(e) {
  racePageEvent = e;
  document.getElementById("tab-performance").classList.add("race-open");
  document.getElementById("race-page").hidden = false;
  window.scrollTo({ top: 0 });
  raceRenderHead();
  raceLoadCourse();
}

function racePageClose() {
  if (!racePageEvent) return;
  racePageEvent = null;
  document.getElementById("tab-performance").classList.remove("race-open");
  document.getElementById("race-page").hidden = true;
}

function raceRenderHead() {
  const e = racePageEvent;
  const head = document.getElementById("race-page-head");
  const title = el("h3", "race-page-title", e.name);
  const edit = el("button", "wk-secondary", "Edit the race");
  edit.type = "button";
  edit.addEventListener("click", () => { racePageClose(); eventFormFill(e); });
  head.replaceChildren(raceIcon(e), title, racePriority(e), el("span", "race-line", `${raceDate(e)} · ${raceWhen(e)}`), edit);
  const est = (raceEstimates[e.id] || {}).estimate;
  const fmt = est && est.kind === "trail" ? fmtDuration : fmtClock;
  const tiles = [
    e.distance_km && planStat(fmtKm(e.distance_km), "", "Distance"),
    e.elevation_gain_m != null && planStat(fmtElevation(e.elevation_gain_m), "", "D+"),
    e.elevation_loss_m != null && planStat(fmtElevation(e.elevation_loss_m), "", "D−"),
    e.kind === "trail" && e.km_effort && planStat(e.km_effort, "", "km-effort"),
    e.days_left >= 0 && est && !est.finish_only && planStat(fmt(est.mid_s), "", `estimate · ${fmt(est.low_s)} – ${fmt(est.high_s)}`),
    e.cutoff_h && planStat(fmtDuration(e.cutoff_h * 3600), "", "Cut-off"),
  ].filter(Boolean);
  document.getElementById("race-page-figures").replaceChildren(...tiles);
}

async function raceLoadCourse() {
  const e = racePageEvent;
  const res = await fetch(raceUrl(e));
  if (racePageEvent !== e) return; // another race opened meanwhile
  raceShowCourse(res.ok ? await res.json() : { source: null });
}

function raceShowCourse(course) {
  if (course.polyline) course.points = decodePolyline(course.polyline).map(([lat, lng]) => [lat, lng, null, null]);
  raceCourse = course;
  const drawn = course.points && course.points.length > 1;
  document.getElementById("race-course-empty").hidden = Boolean(drawn);
  document.getElementById("race-course-view").hidden = !drawn;
  document.getElementById("race-course-actions").hidden = !drawn;
  document.getElementById("race-course-remove").hidden = course.source !== "file";
  document.getElementById("race-course-name").textContent = course.source === "run" ? "track of your run" : course.file_name || "";
  raceError("");
  raceCompare();
  if (!drawn) return;
  raceDrawProfile();
  raceDrawMap();
}

function raceError(text) {
  const p = document.getElementById("race-course-error");
  p.textContent = text;
  p.hidden = !text;
}

// Figures of the file against those entered for the race (the ones the plan reads): replaced only on request
function raceCompare() {
  const box = document.getElementById("race-course-compare");
  box.replaceChildren();
  const c = raceCourse;
  const e = racePageEvent;
  const differs = c.source !== "file" ? [] : RACE_FIGURES.filter(([key, , gap]) =>
    c[key] != null && (e[key] == null || Math.abs(c[key] - e[key]) > gap * Math.max(e[key], 1)));
  box.hidden = !differs.length;
  if (box.hidden) return;
  const show = (key, v) => (v == null ? "not entered" : key === "distance_km" ? fmtKm(v) : fmtElevation(v));
  const use = el("button", "wk-secondary", "Use the figures of the file");
  use.type = "button";
  use.title = "Replaces them in the race; a plan that prepares it then advises an update";
  use.addEventListener("click", async () => {
    const body = {};
    ["name", "event_date", "distance_km", "target", "kind", "priority", "elevation_gain_m", "elevation_loss_m",
      "target_kind", "target_s", "cutoff_h"].forEach((k) => { body[k] = e[k]; });
    differs.forEach(([key]) => { body[key] = c[key]; });
    body.priority = body.priority || "A";
    use.disabled = true;
    const res = await fetch(`/api/goals/events/${e.id}`, {
      method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
    });
    if (!res.ok) {
      use.disabled = false;
      raceError("Race not saved.");
      return;
    }
    markCoachStale();
    await raceReload(e.id);
  });
  box.append(el("span", null, `Different in the file: ${differs.map(([key, label]) =>
    `${label} ${show(key, c[key])} (race: ${show(key, e[key])})`).join(" · ")}`), use);
}

// List and page read again after a change
async function raceReload(id) {
  await loadGoals(); // performance.js
  loadCalendar();
  const e = goalsState.events.find((x) => x.id === id);
  if (!racePageEvent || racePageEvent.id !== id || !e) return;
  racePageEvent = e;
  raceRenderHead();
  raceCompare();
}

// Sends a course file; answer: the course, or null after showing the reason
async function raceSendFile(event, file, onError = raceError) {
  const res = await fetch(`${raceUrl(event)}?filename=${encodeURIComponent(file.name)}`, { method: "PUT", body: file });
  const answer = await res.json().catch(() => ({}));
  if (res.ok) return answer;
  onError(`Course not added: ${typeof answer.detail === "string" ? answer.detail : res.status}.`);
  return null;
}

async function raceAddFile(file) {
  const e = racePageEvent;
  if (!file || !e) return;
  const course = await raceSendFile(e, file);
  if (!course || racePageEvent !== e) return;
  raceShowCourse(course);
  raceReload(e.id);
}

// --- map -----------------------------------------------------------------------------------------

function raceTrack() {
  return { type: "FeatureCollection", features: [{
    type: "Feature", properties: { color: SPORT_COLORS.run },
    geometry: { type: "LineString", coordinates: raceCourse.points.map(([lat, lng]) => [lng, lat]) },
  }] };
}

function raceBounds() {
  const lats = raceCourse.points.map((p) => p[0]);
  const lngs = raceCourse.points.map((p) => p[1]);
  return [[Math.min(...lngs), Math.min(...lats)], [Math.max(...lngs), Math.max(...lats)]];
}

// Zoom added in 3D: the tilt flattens the height, so a course longer north-south than the map can come closer
function raceLift() {
  const [[west, south], [east, north]] = raceBounds();
  const { clientWidth: w, clientHeight: h } = raceMap.getContainer();
  const tall = (north - south) / Math.max((east - west) * Math.cos((north * Math.PI) / 180), 1e-6) > h / w;
  return tall ? 0.5 : -0.1;
}

function raceMarker(className, text, [lat, lng]) {
  const node = el("span", `race-marker ${className}`, text);
  return new maplibregl.Marker({ element: node, opacityWhenCovered: "0.7" }) // still read behind a ridge
    .setLngLat([lng, lat]).addTo(raceMap);
}

async function raceDrawMap() {
  const note = document.getElementById("race-map-message");
  note.hidden = true;
  const course = raceCourse;
  try {
    await map3dLoadLib();
  } catch (err) {
    note.textContent = "Map library (MapLibre) not loaded: check the internet connection.";
    note.hidden = false;
    return;
  }
  if (!racePageEvent || raceCourse !== course) return;
  if (!raceMap) {
    raceMap = map3dCreate("race-map", raceTrack(), raceMapStyle);
    raceMapReady = new Promise((resolve) => raceMap.once("load", resolve));
  }
  raceMap.resize();
  await raceMapReady;
  if (!racePageEvent || raceCourse !== course) return;
  raceMap.getSource("tracks").setData(raceTrack());
  raceMarkers.forEach((m) => m.remove());
  raceHoverMarker?.remove();
  raceHoverMarker = null;
  const { points } = course;
  const first = points[0];
  const last = points[points.length - 1];
  const loop = Math.hypot(first[0] - last[0], first[1] - last[1]) < 0.002; // about 200 m
  raceMarkers = [raceMarker("start", loop ? "Start / finish" : "Start", first)];
  if (!loop) raceMarkers.push(raceMarker("finish", "Finish", last));
  raceView(raceRelief, 0);
}

// New background or theme: the style is rebuilt with the course
function raceMapStyle() {
  if (!raceMap || !raceCourse) return;
  raceMap.setStyle(map3dStyle(map3dBaseKey(), raceTrack()));
  raceMap.once("styledata", () => { if (!raceRelief) raceMap.setTerrain(null); });
}

function raceView(relief, duration = 700) {
  raceRelief = relief;
  document.querySelectorAll("#race-view [data-view]").forEach((b) => {
    const on = (b.dataset.view === "3d") === relief;
    b.classList.toggle("active", on);
    b.setAttribute("aria-pressed", String(on));
  });
  if (!raceMap) return;
  raceMap.setTerrain(relief ? { source: "dem", exaggeration: MAP3D_EXAGGERATION } : null);
  if (relief) map3dFit(duration, raceMap, raceBounds(), raceLift());
  else raceMap.fitBounds(raceBounds(), { padding: 40, pitch: 0, bearing: 0, duration });
}

// --- elevation profile ------------------------------------------------------------------------------

function raceDrawProfile() {
  const wrap = document.getElementById("race-profile");
  const points = raceCourse.points.filter((p) => p[2] != null && p[3] != null);
  raceChart?.destroy();
  raceChart = null;
  wrap.hidden = points.length < 2;
  if (wrap.hidden) return;
  const data = points.map((p) => ({ x: p[2] / 1000, y: p[3] }));
  const range = chartNiceRange(data.map((p) => p.y), 10);
  raceChart = new Chart(document.getElementById("race-profile-chart"), {
    type: "line",
    data: { datasets: [{ ...chartLineStyle(SPORT_COLORS.run, data, { fill: true }), tension: 0, label: "Altitude" }] },
    options: chartStyleScales({
      responsive: true, maintainAspectRatio: false, animation: false, parsing: false,
      interaction: { mode: "nearest", axis: "x", intersect: false },
      onHover: (_, items) => raceHover(items.length ? points[items[0].index] : null),
      scales: {
        x: { type: "linear", min: 0, max: data[data.length - 1].x, grid: { display: false },
          ticks: { color: THEME.text, callback: (v) => `${Number(v.toFixed(1))} km` } },
        y: { min: range.min, max: range.max, grid: { color: THEME.grid },
          ticks: { color: THEME.text, stepSize: range.step, callback: (v) => fmtElevation(v) } },
      },
      plugins: { legend: { display: false }, tooltip: { displayColors: false, callbacks: {
        title: (items) => fmtKm(items[0].parsed.x),
        label: (item) => fmtElevation(item.parsed.y),
      } } },
    }),
  });
}

function raceHover(point) {
  if (!point) {
    raceHoverMarker?.remove();
    raceHoverMarker = null;
  } else if (raceMap && raceHoverMarker) raceHoverMarker.setLngLat([point[1], point[0]]);
  else if (raceMap) raceHoverMarker = raceMarker("hover", "", point);
}

// --- controls ------------------------------------------------------------------------------------------

document.getElementById("race-page-back").addEventListener("click", racePageClose);
document.querySelector('.tab-btn[data-tab="performance"]').addEventListener("click", racePageClose);
document.addEventListener("keydown", (e) => {
  if (e.key === "Escape" && !document.querySelector("dialog[open], .ib-pinned")) racePageClose();
});
document.querySelectorAll("#race-view [data-view]").forEach((b) => b.addEventListener("click", () => raceView(b.dataset.view === "3d")));
document.getElementById("race-profile-chart").addEventListener("mouseleave", () => raceHover(null));
document.querySelectorAll("#race-page input[type='file']").forEach((input) => {
  input.accept = RACE_FILE_TYPES;
  input.addEventListener("change", () => { raceAddFile(input.files[0]); input.value = ""; });
});
document.getElementById("race-course-remove").addEventListener("click", async () => {
  const e = racePageEvent;
  const res = await fetch(raceUrl(e), { method: "DELETE" });
  if (!res.ok) return raceError("Course not removed.");
  await raceReload(e.id);
  return raceLoadCourse();
});
const raceDrop = document.getElementById("race-page");
raceDrop.addEventListener("dragover", (e) => { e.preventDefault(); raceDrop.classList.add("is-drop"); });
raceDrop.addEventListener("dragleave", (e) => { if (!raceDrop.contains(e.relatedTarget)) raceDrop.classList.remove("is-drop"); });
raceDrop.addEventListener("drop", (e) => {
  e.preventDefault();
  raceDrop.classList.remove("is-drop");
  raceAddFile(e.dataTransfer.files[0]);
});
let raceWasDark = map3dDark();
new MutationObserver(() => {
  if (map3dDark() === raceWasDark) return;
  raceWasDark = map3dDark();
  raceMapStyle();
  if (racePageEvent && raceCourse && raceCourse.points) raceDrawProfile();
}).observe(document.documentElement, { attributes: true, attributeFilter: ["data-theme"] });
