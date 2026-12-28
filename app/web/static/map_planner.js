// Map tab: tracks drawn point by point, along the paths, on foot or by bike (server: app/tracks).
// `mp` holds the points and the legs between them. An edit empties the legs it changes and the figures; POST
// /api/tracks/draw then fills them and gives the figures and the profile (mpDraw). Until its answer the track is
// unfinished (mpUnfinished): nothing to save nor to share. The map itself is in map_view.js, the passport in map_passport.js.

// trail: tracks saved before it was joined to the hike
const MP_ACTIVITIES = { hike: "Hike / Trail", run: "Run", trail: "Trail", road: "Road bike", gravel: "Gravel bike", mtb: "Mountain bike" };
const MP_BIKES = ["road", "gravel", "mtb"];
const MP_SPORT_STOPS = [{ key: "hike", label: "Hike / Trail" }, { key: "run", label: "Run" }, { key: "bike", label: "Bike" }];
const MP_BIKE_STOPS = [{ key: "road", label: "Road", title: "Paved roads only" }, { key: "gravel", label: "Gravel" }, { key: "mtb", label: "MTB" }];
const mpMode = (activity) => (activity === "trail" ? "hike" : activity);
const mpBike = () => MP_BIKES.includes(mp.activity);
const mpSport = () => (mpBike() ? "ride" : mp.activity === "hike" ? "hike" : "run"); // its colour
const MP_SAC = ["", "T1 hiking", "T2 mountain hiking", "T3 demanding mountain hiking", "T4 alpine hiking",
  "T5 demanding alpine hiking", "T6 difficult alpine hiking"]; // Swiss Alpine Club scale
const MP_FILE_TYPES = ".gpx,.tcx,.fit,.kml";
const MP_MAX_UNDO = 60;
const MP_MAX_NAME = 80;

const mp = {
  activity: "hike", // key of MP_ACTIVITIES
  points: [], // { lat, lng, alt, name }
  legs: [], // { by: "path" | "line" | "file", track: [[lat, lng, alt]] | null, ways, error, figures }
  figures: null,
  name: "",
  id: null, // saved track open here
  dirty: false, // changed since it was saved
  past: [],
  future: [],
};
let mpTurn = 0; // last request: the answer of an older one is left out
let mpEdits = 0; // changes so far: an answer to "Save" does not speak for those made since
let mpOpened = 0; // tracks opened so far
let mpDrawing = false; // the answer of the last request is awaited
let mpSaving = false;
let mpChart = null;
let mpLocked = localStorage.getItem("map-locked") === "1"; // the mouse moves the map, the track stays as it is
const mpEditable = () => !mpLocked || !mp.points.length; // an empty map always takes its first point

const mpEl = (id) => document.getElementById(id);

function mpPointName(i) {
  const p = mp.points[i];
  if (p.name) return p.name;
  return i === 0 ? "Start" : i === mp.points.length - 1 ? "Finish" : `Point ${i}`;
}

// --- edits ---------------------------------------------------------------------------------------------------

const mpNewLeg = (by) => ({ by, track: null, ways: null, error: null });
// a leg whose end moved: a straight one stays straight, a part of a file has to be drawn along the paths
const mpAgain = (leg) => mpNewLeg(leg.by === "line" ? "line" : "path");
const mpNewPoint = (at) => ({ lat: at.lat, lng: at.lng, alt: null, name: at.name || null });

const mpUnfinished = () => mp.points.length > 0 && (!mp.figures || mp.legs.some((leg) => !leg.track));

function mpState() {
  return { activity: mp.activity, points: mp.points, legs: mp.legs, figures: mp.figures };
}

// Every change of the track: `next` = { points, legs, activity }, those left out stay
function mpEdit(next) {
  mp.past.push(mpState());
  if (mp.past.length > MP_MAX_UNDO) mp.past.shift();
  mp.future = [];
  mpEdits += 1;
  Object.assign(mp, next, { dirty: true, figures: null });
  mpDraw();
}

function mpAddPoint(at) {
  if (mp.points.length >= 100) return mpMessage("100 points at most.");
  const straight = !mpEl("mp-follow").checked;
  return mpEdit({ points: [...mp.points, mpNewPoint(at)],
    legs: mp.points.length ? [...mp.legs, mpNewLeg(straight ? "line" : "path")] : [] });
}

function mpMovePoint(i, at) {
  const last = mp.points.length - 1;
  const both = mpLoop() && (i === 0 || i === last); // start and finish of a loop move together
  const moved = both ? [0, last] : [i];
  mpEdit({ points: mp.points.map((p, k) => (moved.includes(k) ? mpNewPoint({ lat: at.lat, lng: at.lng }) : p)),
    legs: mp.legs.map((leg, k) => (moved.includes(k) || moved.includes(k + 1) ? mpAgain(leg) : leg)) });
}

// A point put in a leg: on the line it is cut there, elsewhere (`away`) its two parts are drawn again
function mpInsertPoint(k, at, away) {
  const leg = mp.legs[k];
  if (!leg || !leg.track || mp.points.length >= 100) return;
  const parts = away ? [mpAgain(leg), mpAgain(leg)] : mpCut(leg, at);
  const [lat, lng] = away ? [at.lat, at.lng] : parts[1].track[0];
  mpEdit({ points: mp.points.toSpliced(k + 1, 0, mpNewPoint({ lat, lng })), legs: mp.legs.toSpliced(k, 1, ...parts) });
}

// The two parts of a leg cut at its position nearest to `at`; the metres by kind of way are shared by length
function mpCut(leg, at) {
  const flat = Math.cos((at.lat * Math.PI) / 180);
  const far = (p) => Math.hypot(p[0] - at.lat, (p[1] - at.lng) * flat);
  let track = leg.track;
  let cut = track.reduce((best, p, i) => (far(p) < far(track[best]) ? i : best), 0);
  if (track.length < 3) { // a straight line without a position between its ends
    track = [track[0], [at.lat, at.lng, null], track[1]];
    cut = 1;
  }
  cut = Math.min(Math.max(cut, 1), track.length - 2);
  const share = cut / (track.length - 1);
  const ways = (s) => leg.ways && Object.fromEntries(Object.entries(leg.ways).map(([key, v]) => [key, key === "sac" || key === "mtb" ? v : Math.round(v * s)]));
  return [{ ...leg, track: track.slice(0, cut + 1), ways: ways(share), figures: null },
    { ...leg, track: track.slice(cut), ways: ways(1 - share), figures: null }];
}

function mpRemovePoint(i) {
  const last = mp.points.length - 1;
  const legs = i === 0 ? mp.legs.slice(1) : i === last ? mp.legs.slice(0, -1)
    : mp.legs.toSpliced(i - 1, 2, mpNewLeg(mp.legs[i - 1].by === "line" && mp.legs[i].by === "line" ? "line" : "path"));
  mpEdit({ points: mp.points.toSpliced(i, 1), legs });
}

// by bike, the way back is asked for: one-way streets
const mpTurned = (leg) => (mpBike() && leg.by === "path" ? mpNewLeg("path") : { ...leg, track: leg.track && [...leg.track].reverse(), figures: null });

function mpReverse() {
  mpEdit({ points: [...mp.points].reverse(), legs: [...mp.legs].reverse().map(mpTurned) });
}

// The point `from` of the list takes the place `to`; the legs between the same two points are kept
function mpReorder(from, to) {
  if (from === to) return;
  const points = mp.points.toSpliced(from, 1).toSpliced(to, 0, mp.points[from]);
  const legs = points.slice(1).map((p, k) => {
    const old = mp.points.indexOf(points[k]);
    const now = mp.points.indexOf(p);
    return now === old + 1 ? mp.legs[old] : now === old - 1 ? mpTurned(mp.legs[now]) : mpNewLeg("path");
  });
  mpEdit({ points, legs });
}

function mpSetActivity(activity) {
  if (activity === mp.activity) return;
  if (MP_BIKES.includes(activity)) localStorage.setItem("map-bike", activity);
  mpEdit({ activity, legs: mp.legs.map((leg) => (leg.by === "path" ? mpNewLeg("path") : leg)) });
}

function mpSetSport(sport) {
  if (sport !== "bike") mpSetActivity(sport);
  else if (!mpBike()) mpSetActivity(MP_BIKES.find((b) => b === localStorage.getItem("map-bike")) || "road");
}

function mpUndo(from, to) {
  if (!from.length) return;
  to.push(mpState());
  mpEdits += 1;
  Object.assign(mp, from.pop(), { dirty: true });
  if (mpUnfinished()) mpDraw(); // the change after it came before its answer
  else {
    mpTurn += 1;
    mpDrawing = false;
    mpShow();
  }
}

async function mpClear() {
  if (!(await mpLeave())) return;
  mpOpen({ activity: mp.activity, points: [], legs: [], figures: null, name: "", id: null });
  mpEl("mp-search").value = "";
  mpLoadSaved(); // none of them is the open one
  mpMap?.easeTo({ bearing: 0, pitch: mpRelief ? MAP3D_PITCH : 0, duration: 400 });
}

// --- drawing by the server --------------------------------------------------------------------------------------

async function mpDraw() {
  const turn = ++mpTurn;
  mpMessage("");
  mpShow();
  if (!mp.points.length) return;
  const waited = mp.legs.some((leg) => !leg.track && leg.by === "path");
  const slow = waited && setTimeout(() => { if (turn === mpTurn) mpMessage(mpSaved() && mp.activity !== "road" ? "BRouter is computing the way…" : `Asking ${mp.activity === "road" ? "Valhalla" : "BRouter"} for the way${mpFar() ? (mp.activity === "road" ? ": about a minute for far points" : ": a minute or more for far points") : ""}…`, "wait"); }, 700);
  let answer = null;
  mpDrawing = true;
  try {
    const res = await fetch("/api/tracks/draw", { method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ activity: mp.activity, points: mp.points, legs: mp.legs }) });
    if (res.ok) answer = await res.json();
  } catch (e) { /* the application is closing */ }
  clearTimeout(slow);
  if (turn !== mpTurn) return; // changed meanwhile: the answer of the last change draws everything
  mpDrawing = false;
  if (!answer) {
    mpMessage("Track not drawn. Undo, then try again.");
    return;
  }
  Object.assign(mp, mpWithFigures(answer));
  const lost = mp.legs.find((leg) => leg.error);
  mpMessage(lost ? `${lost.error[0].toUpperCase()}${lost.error.slice(1)}: straight line instead.` : "");
  if (lost && /not reachable/.test(lost.error)) mpOfferSaved();
  if (!lost && mp.legs.some((leg) => leg.rough)) mpOfferRetry();
  mpShow();
}

// A leg to draw in stages (app.tracks.routing, WHOLE_M): several requests
const mpMetres = (a, b) => Math.hypot(b.lat - a.lat, (b.lng - a.lng) * Math.cos((a.lat * Math.PI) / 180)) * 111195;
function mpFar() {
  const far = mp.activity === "road" ? 90000 : 40000; // drawn in pieces, app/tracks/routing.py
  return mp.legs.some((leg, k) => !leg.track && leg.by === "path" && mpMetres(mp.points[k], mp.points[k + 1]) > far);
}

// Zones whose paths are on this computer (offline_maps.js): the server decides whether the way is computed here (local_router.py)
const MP_ZONE_DEG = 5;
let mpRoads = {};
const mpZoneOf = (lat, lng) => { // as app/maps/zones.py zone_of
  const [x, y] = [lng, lat].map((v) => Math.floor(v / MP_ZONE_DEG) * MP_ZONE_DEG);
  return `${x < 0 ? "W" : "E"}${Math.abs(x)}_${y < 0 ? "S" : "N"}${Math.abs(y)}`;
};
const mpSaved = () => mp.points.length > 0 && mp.points.every((p) => mpRoads[mpZoneOf(p.lat, p.lng)]);
const mpShowSaved = () => { mpEl("mp-offline").textContent = mpSaved() ? "Paths saved" : "Saved maps"; };
mpEl("mp-offline").addEventListener("click", () => offOpen(mp.points.at(-1) || mpMap?.getCenter()));
async function mpRoadsLoad() {
  const res = await fetch("/api/offline/roads").catch(() => null);
  if (res?.ok) mpRoads = (await res.json()).squares;
  mpShowSaved();
}

// No service answered: the paths of the zone can be saved for the next time
function mpOfferSaved() {
  const save = el("button", null, "Saved maps");
  save.type = "button";
  save.addEventListener("click", () => offOpen(mp.points.at(-1)));
  mpEl("mp-message").append(" ", save);
}

// The usual service did not answer: way by Valhalla, or over the zones saved when one around misses
function mpOfferRetry() {
  mpMessage(mp.activity === "road" ? "No connection: way over the roads of cars, computed on this computer." : "Approximate way: the BRouter service did not answer.");
  const again = el("button", null, "Try again");
  again.type = "button";
  again.addEventListener("click", () => mpEdit({ legs: mp.legs.map((leg) => (leg.rough ? mpNewLeg("path") : leg)) }));
  mpEl("mp-message").append(" ", again);
}

// Each leg carries its own figures: they stay right while the others are drawn again
function mpWithFigures({ points, legs, figures }) {
  return { points, figures, legs: legs.map((leg, k) => ({ ...leg, figures: figures.legs[k] })) };
}

function mpMessage(text, kind = "") {
  const box = mpEl("mp-message");
  box.textContent = text;
  box.hidden = !text;
  box.classList.toggle("is-wait", kind === "wait");
}

// Kept on this computer: a track being drawn comes back after a change of theme or a restart
function mpKeepDraft() {
  try {
    if (mp.points.length) localStorage.setItem("map-draft", JSON.stringify({ ...mpState(), name: mp.name, id: mp.id, dirty: mp.dirty }));
    else localStorage.removeItem("map-draft");
  } catch (e) { /* storage full or unavailable: the track stays on screen only */ }
}

// A restored database may reuse this id for a different route, even before Map has been opened.
function mpDetachDraft() {
  if (mpStarted) {
    mpOpened += 1;
    Object.assign(mp, { id: null, dirty: true });
  }
  try {
    const draft = JSON.parse(localStorage.getItem("map-draft") || "null");
    if (draft?.id != null) localStorage.setItem("map-draft", JSON.stringify({ ...draft, id: null, dirty: true }));
  } catch (e) { /* storage unavailable or unreadable, as in loadMap */ }
}

// --- panel --------------------------------------------------------------------------------------------------------

function mpShow() {
  const waiting = mpUnfinished();
  stopSlider(mpEl("mp-activity"), MP_SPORT_STOPS, mpBike() ? "bike" : mp.activity, "Activity", mpSetSport); // ui_states.js
  mpEl("mp-bike").classList.toggle("is-out", !mpBike()); // its place stays: the map does not move
  if (mpBike()) stopSlider(mpEl("mp-bike"), MP_BIKE_STOPS, mp.activity, "Bike", mpSetActivity);
  ["run", "hike", "ride"].forEach((sport) => mpEl("mp-card").classList.toggle(`sport-${sport}`, mpSport() === sport));
  mpShowPoints();
  mpEl("mp-figures").classList.toggle("is-waiting", waiting);
  if (!waiting) mpShowFigures(); // the previous ones stay, dimmed, until the answer
  mpKeepDraft();
  const ready = mp.points.length > 1;
  mpEl("mp-undo").disabled = !mp.past.length;
  mpEl("mp-redo").disabled = !mp.future.length;
  mpEl("mp-reverse").disabled = !ready;
  mpEl("mp-fit").disabled = !ready;
  mpShowLock();
  mpShowSaved();
  mpEl("mp-back").disabled = !ready || mpLoop();
  mpEl("mp-save-row").hidden = !ready;
  ["mp-gpx", "mp-passport"].forEach((id) => { mpEl(id).disabled = waiting; });
  mpEl("mp-save").title = mp.id ? "Save the changes" : "Save the track";
  mpEl("mp-save").disabled = waiting || mpSaving || (mp.id != null && !mp.dirty);
  mpEl("mp-copy").disabled = waiting || mpSaving;
  mpEl("mp-copy").hidden = !mp.id;
  if (document.activeElement !== mpEl("mp-name")) mpEl("mp-name").value = mp.name;
  if (!waiting) mpEl("mp-name").placeholder = ready ? mpDefaultName() : "";
  mpDrawTrack(); // map_view.js
}

function mpShowLock() {
  const b = mpEl("mp-lock");
  b.replaceChildren(textIcon(mpLocked ? "lock" : "unlock"));
  b.title = mpLocked ? "Unlock the track, to add or move points" : "Lock the track: a click on the map no longer adds a point";
  b.classList.toggle("active", mpLocked);
  b.setAttribute("aria-pressed", String(mpLocked));
  mpEl("mp-card").classList.toggle("is-locked", !mpEditable());
}

function mpDefaultName() {
  const [a, b] = [mp.points[0].name, mp.points[mp.points.length - 1].name];
  if (a && b) return a === b ? `${a} (loop)` : `${a} to ${b}`;
  const km = mp.figures ? ` ${fmtKm(mp.figures.distance_km)}` : "";
  return `${mp.activity === "hike" ? "Track" : MP_ACTIVITIES[mp.activity]}${km}${a || b ? `, ${a || b}` : ""}`;
}

function mpButton(cls, title, icon, onClick) {
  const b = el("button", cls);
  b.type = "button";
  b.title = title;
  b.setAttribute("aria-label", title);
  b.appendChild(signIcon(icon));
  b.addEventListener("click", onClick);
  return b;
}

function mpShowPoints() {
  const list = mpEl("mp-points");
  list.replaceChildren();
  mpEl("mp-empty").hidden = mp.points.length > 1;
  mpEl("mp-empty").textContent = mp.points.length ? (mpLocked ? "Unlock the track to go on, or search the next place." : "Click on the map to go on, or search the next place.")
    : "Click on the map to place the start, or search a place.";
  const last = mp.points.length - 1;
  mp.points.forEach((p, i) => {
    const row = el("li", "mp-point");
    const kind = i === 0 ? "start" : i === last ? "finish" : "via";
    row.draggable = true;
    row.title = "Drag to change the order";
    row.append(el("span", `mp-pin ${kind}`, kind === "via" ? String(i) : ""), el("span", "mp-point-name", mpPointName(i)),
      el("span", "mp-point-alt", p.alt == null ? "" : fmtElevation(p.alt)),
      mpButton("wk-icon mp-remove", `Remove ${mpPointName(i)}`, "close", () => mpRemovePoint(i)));
    row.addEventListener("click", (e) => { if (!e.target.closest("button")) mpMap?.easeTo({ center: mpLngLat(mp.points[i]), duration: 500 }); });
    mpBindReorder(row, i);
    list.appendChild(row);
    if (i < last) list.appendChild(mpLegRow(i));
  });
}

// Between two points: length and climb, and paths or straight line
function mpLegRow(k) {
  const leg = mp.legs[k];
  const f = leg.track && leg.figures;
  const row = el("li", "mp-leg");
  const text = !f ? "…" : [fmtKm(f.distance_km), f.elevation_gain_m ? `D+ ${fmtElevation(f.elevation_gain_m)}` : "",
    leg.error ? (mp.activity === "road" ? "no road found" : "no path found") : leg.by === "file" ? "from the file" : ""].filter(Boolean).join(" · ");
  const straight = leg.by === "line";
  row.append(el("span", leg.error ? "mp-leg-lost" : null, text),
    mpButton("wk-icon mp-by", straight ? `Straight line: follow the ${mp.activity === "road" ? "roads" : "paths"} instead` : `Follows the ${mp.activity === "road" ? "roads" : "paths"}: straight line instead`,
      straight ? "line" : "route", () => mpEdit({ legs: mp.legs.with(k, mpNewLeg(straight ? "path" : "line")) })));
  return row;
}

function mpBindReorder(row, i) {
  row.addEventListener("dragstart", (e) => {
    e.dataTransfer.setData("text/x-map-point", String(i));
    e.dataTransfer.effectAllowed = "move";
  });
  row.addEventListener("dragover", (e) => {
    if (!e.dataTransfer.types.includes("text/x-map-point")) return;
    e.preventDefault();
    row.classList.add("is-over");
  });
  row.addEventListener("dragleave", () => row.classList.remove("is-over"));
  row.addEventListener("drop", (e) => {
    const from = e.dataTransfer.getData("text/x-map-point");
    row.classList.remove("is-over");
    if (from === "") return;
    e.preventDefault();
    e.stopPropagation(); // not a file dropped on the card
    mpReorder(Number(from), i);
  });
}

function mpFigure(value, label, title = "") {
  const tile = el("div", "stat-card");
  if (title) tile.title = title;
  tile.append(el("span", "stat-value", value), el("span", "stat-label", label));
  return tile;
}

function mpShowFigures() {
  const f = mp.figures;
  const shown = mp.points.length > 1 && f;
  mpEl("mp-figures").hidden = !shown;
  mpEl("mp-profile").hidden = !shown || !f.profile.length;
  mpChart?.destroy();
  mpChart = null;
  if (!shown) return;
  const time = (seconds, label, title) => mpFigure(`≈ ${fmtDuration(seconds)}`, label, title);
  const effort = `${f.effort_km} km-effort at your easy speed`;
  const climb = [mpFigure(fmtElevation(f.elevation_gain_m), "D+"), mpFigure(fmtElevation(f.elevation_loss_m), "D−")];
  mpEl("mp-tiles").replaceChildren(mpFigure(fmtKm(f.distance_km), "Distance"), ...(mp.activity === "hike"
    ? [mpFigure(f.lowest_m == null ? fmtElevation(null) : `${fmtElevation(f.lowest_m).replace(/\sm$/, "")}–${fmtElevation(f.highest_m)}`, "Altitude"), ...climb,
      time(f.walk_s, "Walking", "At the pace of the signposts, breaks excluded"), time(f.run_s, "Running", effort)]
    : [time(f.time_s, "Time", mpBike() ? "At the speed of your rides, 100 m of D+ counted as 2 km" : effort), ...climb,
      mpFigure(fmtElevation(f.highest_m), "Highest"), mpFigure(fmtElevation(f.lowest_m), "Lowest")]));
  mpShowWays(f);
  if (f.profile.length) mpDrawProfile(f.profile);
}

// Kinds of ways as a bar with its legend, share of marked trails, hardest path
function mpShowWays(f) {
  const box = mpEl("mp-ways");
  box.replaceChildren();
  if (!f.ways) return;
  const kinds = [["path", "Paths"], ["track", "Tracks"], ["cycleway", "Cycle ways"], ["road", "Roads"], ["other", "Other"]];
  const total = kinds.reduce((sum, [key]) => sum + (f.ways[key] || 0), 0) || 1;
  const percent = (m) => Math.round((m / total) * 100);
  const bar = el("div", "mp-ways-bar");
  const legend = el("div", "mp-ways-legend");
  kinds.filter(([key]) => percent(f.ways[key] || 0) > 0).forEach(([key, label]) => {
    const part = el("i", `mp-way-${key}`);
    part.style.flexGrow = f.ways[key];
    bar.appendChild(part);
    const item = el("span");
    item.append(el("i", `mp-way-${key}`), `${label} ${percent(f.ways[key])}%`);
    legend.appendChild(item);
  });
  const notes = [f.ways.marked && `${percent(f.ways.marked)}% on marked ${mpBike() ? "cycle routes" : "trails"}`,
    f.ways.main && `${percent(f.ways.main)}% on main roads`, f.ways.sac && `up to ${MP_SAC[f.ways.sac]}`,
    f.ways.mtb && `up to S${f.ways.mtb - 1} paths`].filter(Boolean).join(", ");
  box.append(bar, legend);
  if (notes) box.append(el("p", f.ways.sac > 3 ? "mp-ways-note is-hard" : "mp-ways-note", notes[0].toUpperCase() + notes.slice(1)));
}

// --- elevation profile ----------------------------------------------------------------------------------------------

// rows: [metres, altitude, slope in %, lat, lng]
function mpDrawProfile(rows) {
  const data = rows.map((r) => ({ x: r[0] / 1000, y: r[1] }));
  const range = chartNiceRange(data.map((p) => p.y), 10);
  mpChart = new Chart(mpEl("mp-chart"), {
    type: "line",
    data: { datasets: [{ ...chartLineStyle(SPORT_COLORS[mpSport()], data, { fill: true }), tension: 0, label: "Altitude" }] },
    options: chartStyleScales({
      responsive: true, maintainAspectRatio: false, animation: false, parsing: false,
      interaction: { mode: "nearest", axis: "x", intersect: false },
      onHover: (_, items) => mpShowHover(items.length ? [rows[items[0].index][4], rows[items[0].index][3]] : null),
      scales: {
        x: { type: "linear", min: 0, max: mp.figures.distance_km, grid: { display: false },
          ticks: { color: THEME.text, callback: (v) => fmtKm(v) } },
        y: { min: range.min, max: range.max, grid: { color: THEME.grid },
          ticks: { color: THEME.text, stepSize: range.step, callback: (v) => fmtElevation(v) } },
      },
      plugins: { legend: { display: false }, tooltip: { displayColors: false, callbacks: {
        title: (items) => fmtKm(items[0].parsed.x),
        label: (item) => `${fmtElevation(item.parsed.y)} · slope ${rows[item.dataIndex][2]}%`,
      } } },
    }),
  });
}

// Pointer on the line of the map: the same place on the profile
function mpProfileAt(at) {
  if (!mpChart || !mp.figures) return; // figures awaited after a change
  const rows = mp.figures.profile;
  let items = [];
  if (at) {
    const flat = Math.cos((at.lat * Math.PI) / 180);
    const far = (r) => Math.hypot(r[3] - at.lat, (r[4] - at.lng) * flat);
    const index = rows.reduce((best, r, i) => (far(r) < far(rows[best]) ? i : best), 0);
    items = [{ datasetIndex: 0, index }];
  } else if (!mpChart.tooltip.getActiveElements().length) return;
  mpChart.setActiveElements(items);
  mpChart.tooltip.setActiveElements(items, { x: 0, y: 0 });
  mpChart.update("none");
}

// --- search ------------------------------------------------------------------------------------------------------------

const MP_SEARCH_MS = 400; // pause in the typing before a request: Photon is a free service
const mpFound = new Map(); // places by request: a letter erased asks nothing again
let mpSearchTimer = null;
let mpListed = ""; // text the places listed are for

// While typing (from 3 letters); the places listed stay until the next ones come
function mpSuggest() {
  clearTimeout(mpSearchTimer);
  const text = mpEl("mp-search").value.trim();
  if (text.length < 3) mpClosePlaces();
  else mpSearchTimer = setTimeout(mpSearch, MP_SEARCH_MS);
}

// Enter or the button: the first place when they are listed for this text, otherwise the search at once
function mpSubmitSearch() {
  clearTimeout(mpSearchTimer);
  const first = mpEl("mp-places").querySelector("button");
  if (first && !mpEl("mp-places").hidden && mpListed === mpEl("mp-search").value.trim()) first.click();
  else mpSearch();
}

function mpClosePlaces() {
  mpListed = "";
  mpEl("mp-places").replaceChildren();
  mpEl("mp-places").hidden = true;
}

async function mpSearch() {
  const text = mpEl("mp-search").value.trim();
  if (text.length < 2) return mpClosePlaces();
  const list = mpEl("mp-places");
  if (list.hidden || !list.querySelector("button")) list.replaceChildren(el("li", "mp-places-note", "Searching…"));
  list.hidden = false;
  const near = mpMap?.getCenter();
  const url = `/api/tracks/places?q=${encodeURIComponent(text)}${near ? `&lat=${near.lat.toFixed(2)}&lng=${near.lng.toFixed(2)}` : ""}`;
  let places = mpFound.get(url);
  if (!places) {
    const res = await fetch(url).catch(() => null);
    places = res?.ok ? (await res.json()).places : null;
    if (places) mpFound.set(url, places);
    if (mpEl("mp-search").value.trim() !== text) return undefined; // typed further meanwhile
  }
  mpListed = text;
  list.replaceChildren(...(places?.length ? places.map(mpPlaceRow)
    : [el("li", "mp-places-note", places ? "No place found." : "Search not reachable: check the internet connection.")]));
  return undefined;
}

function mpPlaceRow(place) {
  const item = el("li");
  const b = el("button");
  b.type = "button";
  b.append(el("strong", null, place.name), el("span", null, place.detail));
  b.addEventListener("click", () => {
    mpEl("mp-search").value = "";
    mpClosePlaces();
    mpShowPlace(place.detail === "coordinates" ? { ...place, label: place.name, name: null } : place);
  });
  item.appendChild(b);
  return item;
}

// Up and down arrows: from the field to the places and back
function mpPlaceKeys(e) {
  if (!["ArrowDown", "ArrowUp"].includes(e.key)) return;
  const stops = [mpEl("mp-search"), ...mpEl("mp-places").querySelectorAll("button")];
  const next = stops[stops.indexOf(document.activeElement) + (e.key === "ArrowDown" ? 1 : -1)];
  if (!next || mpEl("mp-places").hidden) return;
  e.preventDefault();
  next.focus();
}

// --- files and saved tracks -----------------------------------------------------------------------------------------------

function mpName() {
  return mpEl("mp-name").value.trim() || mpDefaultName().replace(/\u00a0/g, " ").slice(0, MP_MAX_NAME).trim();
}

// Another track in the planner: saved, read from a file, or none
function mpOpen(track) {
  mpTurn += 1; // the answer awaited was for the previous track
  mpDrawing = false;
  mpOpened += 1;
  Object.assign(mp, { dirty: false, past: [], future: [], id: null }, track);
  mpEl("mp-name").value = mp.name;
  mpMessage("");
  mpShowPlace(null);
  mpShow();
  mpFit();
}

// The track leaves the map: asked about when it is not saved
async function mpLeave() {
  if (!mp.dirty || mp.points.length < 2) return true;
  return appConfirm("The track on the map is not saved. Remove it?", { title: "Remove the track", ok: "Remove" });
}

async function mpReadFile(file) {
  if (!file || !(await mpLeave())) return;
  const res = await fetch(`/api/tracks/read?filename=${encodeURIComponent(file.name)}`, { method: "POST", body: file });
  const answer = await res.json().catch(() => ({}));
  if (!res.ok) {
    mpMessage(`File not opened: ${typeof answer.detail === "string" ? answer.detail : res.status}.`);
    return;
  }
  mpOpen({ name: answer.name, ...mpWithFigures(answer), activity: mp.activity, dirty: true });
  mpDraw(); // its time for the activity chosen
}

async function mpSave(asNew) {
  if (mpSaving) return; // double click
  const id = asNew ? null : mp.id;
  const [edits, opened] = [mpEdits, mpOpened];
  mpSaving = true;
  mpShow();
  const res = await fetch(id ? `/api/tracks/${id}` : "/api/tracks", { method: id ? "PUT" : "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ name: mpName(), activity: mp.activity, points: mp.points, legs: mp.legs }) }).catch(() => null);
  const saved = res && res.ok ? await res.json() : null;
  mpSaving = false;
  if (opened === mpOpened) { // otherwise another track took its place on the map meanwhile
    if (saved) mp.id = saved.id;
    else if (res && res.status === 404) mp.id = null; // deleted meanwhile: the next save makes a new one
    if (saved && edits === mpEdits) {
      Object.assign(mp, { name: saved.name, dirty: false });
      mpEl("mp-name").value = saved.name;
    }
    if (!saved) mpMessage("Track not saved: try again.");
  }
  mpShow();
  mpLoadSaved();
}

function mpFileName() {
  return mpName().replace(/[\\/:*?"<>|]+/g, "").trim() || "track";
}

async function mpDownload() {
  const res = await fetch("/api/tracks/gpx", { method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ name: mpName(), activity: mp.activity, points: mp.points, legs: mp.legs }) });
  if (!res.ok) return mpMessage("GPX file not written.");
  const url = URL.createObjectURL(await res.blob());
  const a = el("a");
  a.href = url;
  a.download = `${mpFileName()}.gpx`;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
  return undefined;
}

// Shape of a track for the list
function mpOutline(outline) {
  const flat = Math.cos((outline[0][0] * Math.PI) / 180);
  const xy = outline.map(([lat, lng]) => [lng * flat, -lat]);
  const [xs, ys] = [xy.map((p) => p[0]), xy.map((p) => p[1])];
  const [x0, y0] = [Math.min(...xs), Math.min(...ys)];
  const size = Math.max((Math.max(...xs) - x0) / 52, (Math.max(...ys) - y0) / 34, 1e-9);
  const [w, h] = [(Math.max(...xs) - x0) / size, (Math.max(...ys) - y0) / size];
  const points = xy.map(([x, y]) => `${((x - x0) / size + 4 + (52 - w) / 2).toFixed(1)},${((y - y0) / size + 4 + (34 - h) / 2).toFixed(1)}`);
  const box = el("span", "mp-outline");
  box.innerHTML = `<svg viewBox="0 0 60 42" aria-hidden="true"><polyline points="${points.join(" ")}"/></svg>`;
  return box;
}

async function mpLoadSaved() {
  const res = await fetch("/api/tracks");
  if (!res.ok) return;
  const { tracks } = await res.json();
  mpEl("mp-saved-card").hidden = !tracks.length;
  mpEl("mp-saved").replaceChildren(...tracks.map((t) => {
    const row = el("li", `mp-track${t.id === mp.id ? " is-open" : ""}`);
    const open = el("button", "mp-track-open");
    open.type = "button";
    open.title = `${t.name}: open on the map`; // the name may be cut
    const text = el("span", "mp-track-text");
    text.append(el("strong", null, t.name), el("span", null, [MP_ACTIVITIES[t.activity], fmtKm(t.distance_km),
      t.elevation_gain_m == null ? "" : `D+ ${fmtElevation(t.elevation_gain_m)}`, `≈ ${fmtDuration(t.time_s)}${{ hike: " walking", trail: " running" }[t.activity] || ""}`].filter(Boolean).join(" · ")));
    open.append(mpOutline(t.outline), text);
    open.addEventListener("click", () => mpOpenSaved(t.id));
    row.append(open, mpButton("wk-icon mp-track-delete", `Delete ${t.name}`, "trash", () => mpDelete(t)));
    return row;
  }));
}

async function mpOpenSaved(id) {
  if (!(await mpLeave())) return;
  const res = await fetch(`/api/tracks/${id}`);
  if (!res.ok) return void mpLoadSaved();
  const track = await res.json();
  mpOpen({ id, name: track.name, activity: mpMode(track.activity), ...mpWithFigures(track) });
  mpLoadSaved();
  mpEl("mp-card").scrollIntoView({ block: "start", behavior: "smooth" });
}

async function mpDelete(t) {
  if (!(await appConfirm(`Delete "${t.name}"? This cannot be undone.`, { title: "Delete the track", ok: "Delete", danger: true }))) return;
  await fetch(`/api/tracks/${t.id}`, { method: "DELETE" });
  if (mp.id === t.id) Object.assign(mp, { id: null, dirty: true });
  mpShow();
  mpLoadSaved();
}

// --- tab ----------------------------------------------------------------------------------------------------------------------

// The map alone, with its profile and its buttons, comes out over the page, as on the Overview; the panel stays behind
function mpExpand(on) {
  const main = mpEl("mp-main");
  if (main.classList.contains("is-enlarged") === on) return;
  const button = mpEl("mp-expand");
  const focused = document.activeElement === button;
  setEnlarged(main, button, on, "the map"); // ui_states.js
  (on ? main : mpEl("mp-card")).prepend(mpEl("mp-head"));
  if (focused) button.focus();
}

let mpStarted = false;
async function loadMap() {
  if (!mpStarted) {
    mpStarted = true;
    try {
      const draft = JSON.parse(localStorage.getItem("map-draft") || "null");
      if (draft) Object.assign(mp, draft, { activity: mpMode(draft.activity) });
      if (mp.activity === "hike" && mp.figures?.run_s === undefined) mp.figures = null; // kept by an older version
    } catch (e) { /* unreadable draft: empty map */ }
  }
  if (mpUnfinished() && !mpDrawing) mpDraw(); // closed before the answer
  else mpShow();
  mpRoadsLoad();
  const lists = mpLoadSaved().catch(() => {}); // shown under the map, they shorten it: before the track is framed
  const wait = "Loading the map…";
  if (!mpMap && mpEl("mp-message").hidden) mpMessage(wait, "wait");
  try {
    await lists;
    await mpOpenMap();
    mpMap.once("idle", () => { if (mpEl("mp-message").textContent === wait) mpMessage(""); });
  } catch (e) {
    mpMessage("Map not displayed: it needs WebGL (graphics acceleration).");
  }
}

// New colours or new activities (app.js)
async function refreshMap() {
  if (map3dOverlays("map-overlays").mine) await mpLoadMine();
  mpRestyle();
  mpShow();
}

document.querySelectorAll(".mp-tools [data-icon], #mp-map-tools [data-icon]").forEach((b) => b.appendChild(textIcon(b.dataset.icon)));
mpEl("mp-view").addEventListener("click", (e) => { if (e.target.dataset.view) mpSetRelief(e.target.dataset.view === "3d"); });
mpEl("mp-undo").addEventListener("click", () => mpUndo(mp.past, mp.future));
mpEl("mp-redo").addEventListener("click", () => mpUndo(mp.future, mp.past));
mpEl("mp-reverse").addEventListener("click", mpReverse);
mpEl("mp-back").addEventListener("click", () => mpAddPoint(mp.points[0]));
mpEl("mp-clear").addEventListener("click", mpClear);
mpEl("mp-fit").addEventListener("click", () => mpFit());
mpEl("mp-lock").addEventListener("click", () => {
  mpLocked = !mpLocked;
  localStorage.setItem("map-locked", mpLocked ? "1" : "0");
  mpShow();
});
mpEl("mp-save").addEventListener("click", () => mpSave(false));
mpEl("mp-copy").addEventListener("click", () => mpSave(true));
mpEl("mp-gpx").addEventListener("click", mpDownload);
mpEl("mp-name").addEventListener("input", (e) => {
  mp.name = e.target.value;
  mp.dirty = true;
  mpEdits += 1;
  mpEl("mp-save").disabled = mpSaving || mpUnfinished();
  mpKeepDraft();
});
mpEl("mp-expand").addEventListener("click", () => mpExpand(!mpEl("mp-main").classList.contains("is-enlarged")));
mpEl("mp-search-form").addEventListener("submit", (e) => { e.preventDefault(); mpSubmitSearch(); });
mpEl("mp-search-form").addEventListener("keydown", mpPlaceKeys);
mpEl("mp-search").addEventListener("input", mpSuggest);
mpEl("mp-search").addEventListener("click", () => { if (mpEl("mp-places").hidden) mpSuggest(); }); // closed by a click elsewhere
mpEl("mp-chart").addEventListener("mouseleave", () => mpShowHover(null));
mpEl("mp-file").accept = MP_FILE_TYPES;
mpEl("mp-file").addEventListener("change", (e) => { mpReadFile(e.target.files[0]); e.target.value = ""; });
document.addEventListener("click", (e) => { if (!e.target.closest("#mp-search-form")) mpEl("mp-places").hidden = true; });
document.addEventListener("keydown", (e) => {
  if (currentTab !== "map" || document.querySelector("dialog[open]") || e.target.closest("input, textarea, select")) return;
  const key = e.key.toLowerCase();
  if ((e.ctrlKey || e.metaKey) && (key === "z" || key === "y")) {
    e.preventDefault();
    if (key === "y" || e.shiftKey) mpUndo(mp.future, mp.past);
    else mpUndo(mp.past, mp.future);
  } else if (e.key === "Escape") mpExpand(false);
});
const mpDrop = mpEl("mp-card");
mpDrop.addEventListener("dragover", (e) => { if (e.dataTransfer.types.includes("Files")) { e.preventDefault(); mpDrop.classList.add("is-drop"); } });
mpDrop.addEventListener("dragleave", (e) => { if (!mpDrop.contains(e.relatedTarget)) mpDrop.classList.remove("is-drop"); });
mpDrop.addEventListener("drop", (e) => {
  mpDrop.classList.remove("is-drop");
  if (!e.dataTransfer.files.length) return;
  e.preventDefault();
  mpReadFile(e.dataTransfer.files[0]);
});
