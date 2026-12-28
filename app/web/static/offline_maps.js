// Window "Saved maps" (Settings, Map tab): what is kept on this computer, zone by zone (squares of 5°, app/maps/zones.py).
// One zone holds several things, each with its size and its button: the paths and roads to draw tracks without connection
// (app/tracks/road_data.py), and the images of each map already seen.

const OFF_MAPS = { osm: "Standard map", "ign-plan": "IGN plan", topo: "Topographic map", "ign-ortho": "Aerial photos", dem: "Relief and altitudes",
  hiking: "Marked trails", cycling: "Cycling routes", mtb: "MTB routes", slopes: "Steep slopes", pistes: "Ski pistes" };
// Main towns of the zones, to recognise them in the list
const OFF_TOWNS = { W5_N45: "Rennes, Nantes, Brest", E0_N45: "Paris, Lyon, Orleans", E5_N45: "Strasbourg, Geneva, Grenoble", E10_N45: "Munich, Venice, Innsbruck",
  W5_N40: "Bordeaux, Bilbao, Madrid", E0_N40: "Toulouse, Montpellier, Barcelona", E5_N40: "Marseille, Nice, Corsica", E10_N40: "Rome, Florence, Naples",
  W5_N50: "London, Birmingham, Cardiff", E0_N50: "Lille, Brussels, Amsterdam", E5_N50: "Cologne, Frankfurt, Hamburg", E10_N50: "Berlin, Leipzig, Dresden",
  E15_N45: "Vienna, Budapest, Zagreb", W10_N40: "Porto, Santiago", W10_N35: "Lisbon, Seville", W5_N35: "Valencia, Granada", W5_N55: "Edinburgh, Glasgow",
  W20_N25: "Canary Islands", E55_S25: "Reunion", W65_N15: "Guadeloupe", W65_N10: "Martinique" };
const OFF_DEG = MP_ZONE_DEG; // map_planner.js

let offMap = null;
let offKept = null; // { roads, images } of /api/offline
let offSizes = null; // zones with paths to download: { name: bytes }
let offZone = null; // zone shown at the right
let offKind = null; // map whose images are shown alone, null: all
let offAsked = 0; // requests sent; offSeen: the last one read for each part, an older answer is dropped
const offSeen = { roads: 0, images: 0 };
let offPolling = null;

// West and south of a zone, from its name
function offCorner(name) {
  const [, ew, x, ns, y] = name.match(/^([EW])(\d+)_([NS])(\d+)$/);
  return [ew === "W" ? -x : +x, ns === "S" ? -y : +y];
}

const offBox = ([w, s, e, n]) => ({ type: "Polygon", coordinates: [[[w, s], [e, s], [e, n], [w, n], [w, s]]] });
const offSquare = (name) => { const [w, s] = offCorner(name); return offBox([w, s, w + OFF_DEG, s + OFF_DEG]); };

// "45–50° N, 0–5° E"
function offDegrees(name) {
  const [w, s] = offCorner(name);
  const span = (from, plus, minus) => (from < 0 ? `${-from - OFF_DEG}–${-from}° ${minus}` : `${from}–${from + OFF_DEG}° ${plus}`);
  return `${span(s, "N", "S")}, ${span(w, "E", "W")}`;
}

const offName = (name) => OFF_TOWNS[name] || offDegrees(name);
const offImages = (name, kept = offKept) => Object.entries(kept.images.zones[name] || {}).sort((a, b) => b[1] - a[1]);
const offBytes = (name, kept = offKept) => (kept.roads.squares[name]?.bytes || 0) + offImages(name, kept).reduce((sum, [, n]) => sum + n, 0);

// { roads, images } of the server, or the roads alone, with the number of the request
async function offRead(path = "", method = "GET") {
  const turn = ++offAsked;
  const res = await fetch(`/api/offline${path}`, { method }).catch(() => null);
  const data = await res?.json().catch(() => null);
  if (!res?.ok) return { error: data?.detail || "The application does not answer." };
  return { ...(path.startsWith("/roads") ? { roads: data } : data), turn };
}

// --- map ---

const offFeatures = (list) => ({ type: "FeatureCollection", features: list });

// Zones with paths, zones to download, and the cells of 13 km where a map was seen close up
function offShapes() {
  const roads = Object.keys(offKept.roads.squares);
  const cells = Object.entries(offKept.images.cells).filter(([kind]) => !offKind || kind === offKind);
  const once = new Map(cells.flatMap(([, boxes]) => boxes.map((b) => [b.join(), b])));
  const drawn = mp.legs.filter((leg) => leg.track).map((leg) => leg.track.map(([lat, lng]) => [lng, lat])); // track of the Map tab
  return {
    grid: offFeatures(Object.keys(offSizes || {}).map((n) => ({ type: "Feature", properties: {}, geometry: offSquare(n) }))),
    roads: offFeatures(roads.map((n) => ({ type: "Feature", properties: {}, geometry: offSquare(n) }))),
    seen: offFeatures([...once.values()].map((b) => ({ type: "Feature", properties: {}, geometry: offBox(b) }))),
    track: offFeatures([{ type: "Feature", properties: {}, geometry: { type: "MultiLineString", coordinates: drawn } }]),
    picked: offFeatures(offZone ? [{ type: "Feature", properties: {}, geometry: offSquare(offZone) }] : []),
  };
}

function offStyle() {
  const paint = { ...map3dBasePaint(MAP3D_BASES.osm), ...(map3dDark() ? MAP3D_NIGHT : {}) }; // map3d.js
  const shapes = offShapes();
  return { version: 8,
    sources: { base: { type: "raster", tiles: [map3dTileUrl("osm")], tileSize: 256, maxzoom: 8, attribution: OSM_CREDIT }, // 8: images of no zone
      ...Object.fromEntries(Object.entries(shapes).map(([k, data]) => [k, { type: "geojson", data }])) },
    layers: [{ id: "base", type: "raster", source: "base", paint },
      { id: "grid", type: "line", source: "grid", paint: { "line-color": THEME.grey, "line-opacity": 0.45, "line-width": 1 } },
      { id: "roads", type: "fill", source: "roads", paint: { "fill-color": THEME.accent, "fill-opacity": 0.22 } },
      { id: "seen", type: "fill", source: "seen", paint: { "fill-color": THEME.amber, "fill-opacity": 0.6 } },
      { id: "track", type: "line", source: "track", paint: { "line-color": MP_COLOR, "line-width": 2.5 } }, // map_view.js
      { id: "picked", type: "line", source: "picked", paint: { "line-color": THEME.white, "line-width": 2.5 } }] };
}

function offRedraw() {
  if (offMap?.isStyleLoaded()) Object.entries(offShapes()).forEach(([k, data]) => offMap.getSource(k).setData(data));
  else offMap?.once("idle", offRedraw);
}

async function offDrawMap() {
  await map3dLoadLib();
  offMap?.remove();
  const [w, s] = offCorner(offZone);
  offMap = new maplibregl.Map({ container: "offline-map", style: offStyle(), center: [w + OFF_DEG / 2, s + OFF_DEG / 2], zoom: 4, minZoom: 1.5, maxZoom: 9,
    dragRotate: false, pitchWithRotate: false, touchPitch: false, renderWorldCopies: false, attributionControl: { compact: true } });
  offMap.addControl(new maplibregl.NavigationControl({ showCompass: false }), "top-right");
  offMap.on("click", (e) => offPick(mpZoneOf(e.lngLat.lat, e.lngLat.lng)));
}

// --- list ---

const offTotal = () => Object.values(offKept.images.zones).flatMap((z) => Object.values(z)).reduce((a, b) => a + b, offKept.images.world);

function offButton(label, run, { danger = false, about = "" } = {}) {
  const b = el("button", `wk-secondary${danger ? " is-danger" : ""}`, label);
  b.type = "button";
  if (about) b.setAttribute("aria-label", `${label}: ${about}`);
  b.addEventListener("click", run);
  return b;
}

function offRow(name, size, button, hint, kind) {
  const row = el("li", "offline-row");
  const text = el(kind ? "button" : "span", null, name);
  if (kind) { // its images alone on the map, or all of them again
    text.type = "button";
    text.className = "offline-kind";
    text.setAttribute("aria-pressed", String(kind === offKind));
    text.addEventListener("click", () => {
      offKind = kind === offKind ? null : kind;
      offRender();
      offRedraw();
    });
  }
  if (hint) text.appendChild(el("small", null, hint));
  row.append(text, el("span", "offline-size", size), ...(button ? [button] : []));
  return row;
}

const offPct = ({ done, total }) => (total ? Math.min(Math.floor((done / total) * 100), 99) : 0);

// Paths and roads of the zone: kept, on their way, to download, or none there
function offRoadsRow(zone) {
  const { squares, waiting, progress, errors, router_bytes: router } = offKept.roads;
  const title = "Paths and roads";
  const at = waiting.indexOf(zone);
  if (at >= 0) {
    const pct = offPct(progress);
    const row = offRow(title, at ? "waiting" : `${pct} %`, offButton("Cancel", () => offSend(`/roads/${zone}/download`, "DELETE"), { about: title }), "Downloading. You can close this window.");
    const bar = row.appendChild(el("span", "offline-bar"));
    bar.appendChild(el("i")).style.width = `${at ? 0 : pct}%`;
    return row;
  }
  const have = squares[zone];
  if (have) {
    const last = Object.keys(squares).length + waiting.length === 1; // the program goes with it
    const freed = have.bytes + (last ? offKept.roads.program_bytes : 0);
    return offRow(title, fmtBytes(have.bytes), offButton("Delete", () => offDelete(title, freed, `/roads/${zone}`), { danger: true, about: title }),
      `Tracks are drawn without connection. Data of ${fmtDate(new Date(`${have.date}T00:00:00`), { day: "numeric", month: "short", year: "numeric" })}.`);
  }
  const size = offSizes?.[zone];
  if (!size) return offRow(title, "", null, offSizes && Object.keys(offSizes).length ? "None here." : "No connection: the list of zones is not known.");
  return offRow(title, fmtBytes(size), offButton("Download", () => offSend(`/roads/${zone}`, "PUT"), { about: title }),
    errors[zone] ? `${errors[zone][0].toUpperCase()}${errors[zone].slice(1)}.` : `To draw tracks without connection.${router ? ` The first time, ${fmtBytes(router)} more for the program that finds the way.` : ""}`);
}

// The lists are drawn again only when they change: during a download, the button aimed at stays in place
function offProgress() {
  if (offKept.roads.waiting[0] !== offZone) return;
  const pct = offPct(offKept.roads.progress);
  const bar = document.querySelector("#offline-zone .offline-bar");
  bar.firstChild.style.width = `${pct}%`;
  bar.parentNode.querySelector(".offline-size").textContent = `${pct} %`;
}

function offRender() {
  const box = document.getElementById("offline-zone");
  const side = box.parentNode;
  const focused = side.contains(document.activeElement) && document.activeElement.textContent;
  const rows = el("ul", "offline-rows");
  rows.appendChild(offRoadsRow(offZone));
  rows.appendChild(offRow("Map images", "", null, "Each map keeps what it shows. Before an outing, go over your track, zoomed in, on the map you will use."));
  offImages(offZone).forEach(([kind, n]) => rows.appendChild(offRow(OFF_MAPS[kind] || kind, fmtBytes(n),
    offButton("Delete", () => offDelete(OFF_MAPS[kind] || kind, n, `/images/${offZone}/${kind}`), { danger: true, about: OFF_MAPS[kind] || kind }), null, kind)));
  document.getElementById("offline-shown").textContent = offKind ? `Images kept: ${OFF_MAPS[offKind] || offKind}` : "Images kept, all maps";
  box.replaceChildren(el("h4", null, offName(offZone)), ...(OFF_TOWNS[offZone] ? [el("p", "offline-degrees", offDegrees(offZone))] : []), rows);

  const zones = [...new Set([...Object.keys(offKept.roads.squares), ...offKept.roads.waiting, ...Object.keys(offKept.images.zones)])].sort((a, b) => offBytes(b) - offBytes(a));
  const list = el("ul", "offline-zones");
  zones.forEach((name) => {
    const b = el("button", name === offZone ? "is-picked" : null);
    b.type = "button";
    if (name === offZone) b.setAttribute("aria-current", "true");
    const label = el("span", null, offName(name));
    const roads = Boolean(offKept.roads.squares[name]);
    label.appendChild(el("small", null, offKept.roads.waiting.includes(name) ? "Paths downloading" : !roads ? "Images only" : offImages(name).length ? "Paths and images" : "Paths only"));
    b.append(label, el("span", "offline-size", fmtBytes(offBytes(name))));
    b.addEventListener("click", () => { offPick(name); const [w, s] = offCorner(name); offMap?.easeTo({ center: [w + OFF_DEG / 2, s + OFF_DEG / 2], duration: 400 }); });
    list.appendChild(el("li")).appendChild(b);
  });
  const roads = Object.values(offKept.roads.squares).reduce((a, z) => a + z.bytes, 0);
  document.getElementById("offline-kept").replaceChildren(el("h4", null, "On this computer"),
    zones.length ? list : el("p", "offline-degrees", "Nothing yet."),
    el("p", "offline-degrees", `Paths and roads ${fmtBytes(roads)}${offKept.roads.program_bytes ? ` + ${fmtBytes(offKept.roads.program_bytes)} for the program` : ""}, map images ${fmtBytes(offTotal())}${offKept.images.world ? ` (${fmtBytes(offKept.images.world)} of zoomed-out views)` : ""}.`));
  if (focused) ([...side.querySelectorAll("button")].find((b) => b.textContent === focused) || side.querySelector("button"))?.focus({ preventScroll: true });
}

function offPick(zone) {
  offZone = zone;
  offRender();
  offRedraw();
}

// --- actions ---

async function offDelete(name, bytes, path) {
  if (!await appConfirm(`${offName(offZone)}: frees ${fmtBytes(bytes)}. ${path.startsWith("/roads") ? "New tracks there will need a connection. Your saved tracks stay." : "The images download again when a map shows them."}`,
    { title: `Delete: ${name}?`, ok: "Delete", danger: true })) return;
  offSend(path, "DELETE");
}

async function offSend(path, method) {
  const answer = await offRead(path, method);
  if (answer.error) {
    appAlert(`${answer.error[0].toUpperCase()}${answer.error.slice(1)}.`, { title: "Saved maps" });
    return;
  }
  offTake(answer);
}

// Answer of the server, unless a later one has been read: an image deletion is slower than the start of a download
function offTake(answer) {
  const lists = () => JSON.stringify([offKept?.roads?.squares, offKept?.roads?.waiting, offKept?.roads?.errors, offKept?.roads?.router_bytes, offKept?.images]);
  const before = lists();
  const waited = offKept.roads?.waiting.length;
  offKept = { ...offKept };
  for (const part of ["roads", "images"]) {
    if (!answer[part] || answer.turn < offSeen[part]) continue;
    offKept[part] = answer[part];
    offSeen[part] = answer.turn;
  }
  if (offKind && !offKept.images.cells[offKind]) offKind = null; // its last image is gone
  if (offKept.roads.waiting.length !== waited) mpRoadsLoad(); // map_planner.js
  if (lists() === before) offProgress();
  else {
    offRender();
    offRedraw();
  }
  clearTimeout(offPolling);
  if (offKept.roads.waiting.length && document.getElementById("offline-dialog").open) {
    offPolling = setTimeout(async () => {
      const answer = await offRead("/roads");
      offTake(answer.error ? {} : answer);
    }, 800);
  }
}

// `at`: position to show; else the zone that holds the most, else that of Paris
async function offOpen(at = null) {
  const dialog = document.getElementById("offline-dialog");
  if (dialog.open) return;
  const kept = await offRead();
  if (kept.error) {
    appAlert(kept.error, { title: "Saved maps" });
    return;
  }
  if (dialog.open) return; // opened twice
  offKept = {};
  offKind = null;
  const bytes = (z) => offBytes(z, kept);
  const largest = [...Object.keys(kept.roads.squares), ...Object.keys(kept.images.zones)].sort((a, b) => bytes(b) - bytes(a))[0];
  offZone = at ? mpZoneOf(at.lat, at.lng) : largest || "E0_N45";
  dialog.showModal();
  offTake(kept);
  offDrawMap().catch(() => { document.getElementById("offline-map").textContent = "Map not available."; });
  const sizes = await offRead("/catalogue");
  offSizes = sizes.zones || {};
  offRender();
  offRedraw();
}

document.getElementById("offline-close").addEventListener("click", () => document.getElementById("offline-dialog").close());
document.getElementById("offline-dialog").addEventListener("click", (e) => { if (e.target === e.currentTarget && e.detail < 2) e.currentTarget.close(); });
document.getElementById("offline-dialog").addEventListener("close", () => {
  clearTimeout(offPolling);
  offMap?.remove();
  offMap = null;
  mpRoadsLoad();
  storageLoad(); // settings.js
});
