// Map of the Map tab: background, overlays, relief, track being drawn (state `mp`, map_planner.js), its pins and the
// drag of its line. Backgrounds, overlays and relief are those of every map (map3d.js).

const MP_OVERLAYS = [...MAP3D_OVERLAYS, { key: "mine", label: "My activities", load: () => mpLoadMine() }];
const MP_COLOR = "#1a73ff"; /* fixed: read on every background, next to the red, orange and violet of the marked trails */
const MP_CASING = "#ffffff"; /* fixed: on the map tiles */
const MP_SHADOW = "#000000"; /* fixed: on the map tiles */
const MP_HIT_PX = 7; // distance to the line at which it is grabbed

let mpMap = null;
let mpRelief = false;
let mpPins = [];
let mpHoverPin = null;
let mpPlacePin = null;
let mpPlaceAsked = null; // place chosen while the map was still loading
let mpMine = { type: "FeatureCollection", features: [] }; // activities, read when their overlay is asked for

// Marked trails of the activity: hiking trails, cycle routes or mountain bike routes
const mpLayerOf = (o) => (o.bike && mpBike() ? (mp.activity === "mtb" ? "mtb" : "cycling") : o.layer);

function mpShowTrails() {
  const o = MAP3D_OVERLAYS[0];
  const url = map3dTileUrl(mpLayerOf(o));
  map3dLayersOf(o).forEach(({ id }) => {
    const source = mpMap && mpMap.getSource(id);
    if (source && source.tiles && source.tiles[0] !== url) source.setTiles([url]);
  });
}

const mpLngLat = (p) => [p.lng, p.lat];

// Legs as lines: drawn ones, straight ones (dashed), and those waited for, as the crow flies
function mpRouteData() {
  return { type: "FeatureCollection", features: mp.legs.map((leg, k) => ({
    type: "Feature",
    properties: { leg: k, state: !leg.track ? "wait" : leg.by === "line" || leg.error ? "line" : "path" },
    geometry: { type: "LineString", coordinates: leg.track ? leg.track.map(([lat, lng]) => [lng, lat])
      : [mpLngLat(mp.points[k]), mpLngLat(mp.points[k + 1])] },
  })) };
}

function mpStyle() {
  const style = map3dStyle(map3dBaseKey(), mpMine);
  if (!mpRelief) map3dFlatten(style);
  map3dAddOverlays(style, "map-overlays", mpLayerOf);
  style.layers = style.layers.filter((l) => l.source !== "tracks" || (map3dOverlays("map-overlays").mine && l.id !== "tracks-shadow"));
  style.layers.filter((l) => l.source === "tracks").forEach((l) => { // thinner than the track being drawn
    l.paint = { ...l.paint, "line-opacity": 0.55, "line-width": l.id === "tracks" ? map3dWidth(1.5, 2, 3) : map3dWidth(2.5, 3.5, 5) };
  });
  style.sources.route = { type: "geojson", data: mpRouteData() };
  const line = (id, states, paint) => style.layers.push({ id, type: "line", source: "route", layout: MAP3D_LINE,
    filter: ["in", ["get", "state"], ["literal", states]], paint });
  line("route-shadow", ["path", "line"], { "line-color": MP_SHADOW, "line-opacity": 0.35, "line-blur": 3, "line-width": map3dWidth(6, 9, 14) });
  line("route-casing", ["path", "line"], { "line-color": MP_CASING, "line-opacity": 0.95, "line-width": map3dWidth(4.5, 7, 10) });
  line("route", ["path"], { "line-color": MP_COLOR, "line-width": map3dWidth(3, 4.5, 6.5) });
  line("route-line", ["line"], { "line-color": MP_COLOR, "line-width": map3dWidth(3, 4.5, 6.5), "line-dasharray": [0.2, 1.7] });
  line("route-wait", ["wait"], { "line-color": MP_COLOR, "line-opacity": 0.8, "line-width": 3, "line-dasharray": [1.5, 2] });
  line("route-hit", ["path", "line"], { "line-color": MP_SHADOW, "line-opacity": 0, "line-width": 2 * MP_HIT_PX });
  // direction of the way
  style.layers.push({ id: "route-arrows", type: "symbol", source: "route", minzoom: 11,
    filter: ["==", ["get", "state"], "path"],
    layout: { "symbol-placement": "line", "symbol-spacing": 140, "icon-image": "mp-arrow", "icon-allow-overlap": true, "icon-ignore-placement": true } });
  return style;
}

// White chevron of the direction, drawn once per style
function mpArrowImage() {
  const size = 20;
  const canvas = document.createElement("canvas");
  canvas.width = canvas.height = size;
  const c = canvas.getContext("2d");
  c.strokeStyle = MP_CASING;
  c.lineWidth = 3;
  c.lineCap = c.lineJoin = "round";
  c.beginPath();
  c.moveTo(7, 5); c.lineTo(13, 10); c.lineTo(7, 15);
  c.stroke();
  return c.getImageData(0, 0, size, size);
}

function mpRestyle() {
  if (mpMap) mpMap.setStyle(mpStyle());
}
map3dOnTheme(mpRestyle); // map3d.js

// Lock and whole track (index.html, map_planner.js), above the zoom
const mpToolsControl = {
  onAdd() {
    const box = document.getElementById("mp-map-tools");
    box.hidden = false;
    return box;
  },
  onRemove() {},
};

async function mpLoadMine() {
  const res = await fetch("/api/fitness/recent?weeks=520");
  if (!res.ok) return;
  const features = [];
  (await res.json()).activities.forEach((a) => {
    const track = decodePolyline(a.summary_polyline); // dashboard.js
    if (track.length > 1) {
      features.push({ type: "Feature", properties: { id: a.id, color: colorForActivity(a.type) },
        geometry: { type: "LineString", coordinates: track.map(([lat, lng]) => [lng, lat]) } });
    }
  });
  mpMine = { type: "FeatureCollection", features };
}

// Bounds [[w, s], [e, n]] of the track; null without a point
function mpBounds() {
  const all = [...mp.points.map((p) => [p.lat, p.lng]), ...mp.legs.flatMap((leg) => leg.track || [])];
  if (!all.length) return null;
  const lats = all.map((p) => p[0]);
  const lngs = all.map((p) => p[1]);
  const range = (v) => [v.reduce((a, b) => Math.min(a, b)), v.reduce((a, b) => Math.max(a, b))];
  const [[s, n], [w, e]] = [range(lats), range(lngs)];
  return [[w, s], [e, n]];
}

function mpFit(duration = 600) {
  const bounds = mpBounds();
  if (!mpMap || !bounds) return;
  if (mpRelief) map3dFit(duration, mpMap, bounds, -0.2);
  else mpMap.fitBounds(bounds, { padding: 56, maxZoom: 15, pitch: 0, bearing: 0, duration });
}

async function mpOpenMap() {
  if (mpMap) {
    mpMap.resize();
    return;
  }
  await map3dLoadLib();
  if (mpMap) return;
  if (map3dOverlays("map-overlays").mine) await mpLoadMine();
  mpMap = map3dCreate("mp-map", mpMine, mpRestyle, { style: mpStyle(), pitch: 0, zoomSnap: 1, clickTolerance: 4, tools: mpToolsControl, overlays: new Map3dOverlayControl("map-overlays", MP_OVERLAYS),
    hint: "Click: add a point · Drag it, or the line: change the way · Right-click: remove a point" });
  mpMap.on("styleimagemissing", (e) => { if (e.id === "mp-arrow" && !mpMap.hasImage("mp-arrow")) mpMap.addImage("mp-arrow", mpArrowImage(), { pixelRatio: 2 }); });
  mpBindMap(mpMap);
  if (mpBounds()) mpFit(0);
  else if (!mpPlaceAsked) mpFirstView();
  if (mpPlaceAsked) mpShowPlace(mpPlaceAsked);
}

// First visit: the last view, else where the last activities are
async function mpFirstView() {
  try {
    const last = JSON.parse(localStorage.getItem("map-view") || "null");
    if (last) return void mpMap.jumpTo({ center: last.center, zoom: last.zoom });
  } catch (e) { /* unreadable: as without it */ }
  const res = await fetch("/api/fitness/recent?weeks=12");
  const tracks = res.ok ? (await res.json()).activities.map((a) => decodePolyline(a.summary_polyline)).filter((t) => t.length > 1) : [];
  if (!tracks.length || mp.points.length || mpPlacePin) return undefined;
  const [lat, lng] = tracks[0][0];
  mpMap.jumpTo({ center: [lng, lat], zoom: 12 });
  return undefined;
}

// Flat map or relief
function mpSetRelief(on) {
  mpRelief = on;
  map3dShowView("mp-view", on);
  if (mpMap) map3dSetRelief(mpMap, on, mpRestyle, mp.points.length > 1 && mpBounds() ? () => mpFit() : null);
}

// --- track on the map ---------------------------------------------------------------------------------------

// Start and finish at the same place: one pin
function mpLoop() {
  const [a, b] = [mp.points[0], mp.points[mp.points.length - 1]];
  return mp.points.length > 2 && a.lat === b.lat && a.lng === b.lng;
}

function mpPinNode(kind, text) {
  return el("div", `mp-pin ${kind}`, text);
}

function mpDrawTrack() {
  if (!mpMap) return;
  mpShowTrails();
  mpMap.getSource("route")?.setData(mpRouteData());
  mpPins.forEach((pin) => pin.remove());
  mpPins = [];
  const last = mp.points.length - 1;
  mp.points.forEach((p, i) => {
    if (i === last && mpLoop()) return;
    const kind = i === 0 ? "start" : i === last ? "finish" : "via";
    const node = mpPinNode(kind, kind === "via" ? String(i) : "");
    const pin = map3dPin({ element: node, opacityWhenCovered: "0.6" }).setLngLat(mpLngLat(p)).addTo(mpMap);
    node.addEventListener("mousedown", (e) => {
      if (e.button !== 0 || !mpEditable()) return;
      e.preventDefault();
      e.stopPropagation(); // the map does not follow
      mpPull(e, (at) => { pin.setLngLat(at); mpStretch(i, at); }, (at) => mpMovePoint(i, at));
    });
    node.addEventListener("contextmenu", (e) => { e.preventDefault(); e.stopPropagation(); if (mpEditable()) mpRemovePoint(i); });
    mpPins.push(pin);
  });
}

// While a point is dragged: its legs as the crow flies (the way is asked for when it is dropped)
function mpStretch(i, at) {
  const data = mpRouteData();
  const ends = (k, from, to) => {
    const f = data.features[k];
    if (f) Object.assign(f, { properties: { ...f.properties, state: "wait" }, geometry: { type: "LineString", coordinates: [from, to] } });
  };
  const here = [at.lng, at.lat];
  const last = mp.points.length - 1;
  if (i > 0) ends(i - 1, mpLngLat(mp.points[i - 1]), here);
  if (i < last) ends(i, here, mpLngLat(mp.points[i + 1]));
  if (i === 0 && mpLoop()) ends(last - 1, mpLngLat(mp.points[last - 1]), here);
  mpMap.getSource("route")?.setData(data);
}

// Leg under a place of the screen, null outside the line
function mpLegAt({ x, y }) {
  if (!mpMap.getLayer("route-hit")) return null;
  // on the relief each corner is read back from the graphics card: one place only, on the wide invisible line
  const near = mpRelief ? [x, y] : [[x - MP_HIT_PX, y - MP_HIT_PX], [x + MP_HIT_PX, y + MP_HIT_PX]];
  const hit = mpMap.queryRenderedFeatures(near, { layers: ["route-hit"] });
  return hit.length ? hit[0].properties.leg : null;
}

function mpBindMap(m) {
  const onPin = (e) => e.originalEvent.target.closest(".maplibregl-marker, .maplibregl-popup");
  m.on("click", (e) => {
    if (onPin(e) || !mpEditable()) return;
    const leg = mpLegAt(e.point);
    if (leg == null) mpAddPoint(e.lngLat);
    else mpInsertPoint(leg, e.lngLat, false);
  });
  m.on("mousedown", (e) => {
    if (e.originalEvent.button !== 0 || e.originalEvent.shiftKey || onPin(e) || !mpEditable()) return;
    const leg = mpLegAt(e.point);
    if (leg == null) return;
    e.preventDefault(); // the map does not follow
    mpDragLine(leg, e.originalEvent);
  });
  m.on("mousemove", (e) => {
    if (m.isMoving()) return;
    const leg = onPin(e) ? null : mpLegAt(e.point);
    m.getCanvas().style.cursor = !mpEditable() ? "" : leg == null ? "crosshair" : "grab";
    mpProfileAt(leg == null ? null : e.lngLat); // map_planner.js
  });
  m.on("mouseout", () => mpProfileAt(null));
  m.on("moveend", () => {
    const c = m.getCenter();
    localStorage.setItem("map-view", JSON.stringify({ center: [c.lng, c.lat], zoom: m.getZoom() }));
  });
}

// Follows the mouse until its button is released, even outside the map: `move` then `drop` receive the place, kept
// inside the map; neither is called when the mouse did not move
function mpPull(start, move, drop) {
  const box = mpMap.getContainer().getBoundingClientRect();
  let at = null;
  const follow = (e) => {
    if (!at && Math.hypot(e.clientX - start.clientX, e.clientY - start.clientY) < 4) return;
    const inside = (v, size) => Math.min(Math.max(v, 4), size - 4);
    at = mpMap.unproject([inside(e.clientX - box.left, box.width), inside(e.clientY - box.top, box.height)]);
    move(at);
  };
  window.addEventListener("mousemove", follow);
  window.addEventListener("mouseup", () => {
    window.removeEventListener("mousemove", follow);
    if (at) drop(at);
  }, { once: true });
}

// The line is pulled: a new point is put in the leg, where it is dropped
function mpDragLine(leg, start) {
  let pin = null;
  mpPull(start, (at) => {
    pin ??= map3dPin({ element: mpPinNode("via") }).setLngLat(at).addTo(mpMap);
    pin.setLngLat(at);
    const data = mpRouteData();
    data.features[leg].properties.state = "wait";
    data.features[leg].geometry.coordinates = [mpLngLat(mp.points[leg]), [at.lng, at.lat], mpLngLat(mp.points[leg + 1])];
    mpMap.getSource("route")?.setData(data);
  }, (at) => {
    pin.remove();
    mpInsertPoint(leg, at, true);
  });
}

// Position of the elevation profile under the pointer
function mpShowHover(at) {
  if (!at || !mpMap) {
    mpHoverPin?.remove();
    mpHoverPin = null;
  } else if (mpHoverPin) mpHoverPin.setLngLat(at);
  else mpHoverPin = map3dPin({ element: el("span", "race-marker hover") }).setLngLat(at).addTo(mpMap);
}

// Place found by the search: a pin, with the button that adds it to the track
function mpShowPlace(place) {
  mpPlacePin?.remove();
  mpPlacePin = null;
  mpPlaceAsked = mpMap ? null : place;
  if (!place || !mpMap) return;
  const box = el("div", "mp-place");
  const add = el("button", "wk-secondary", mp.points.length ? "Go there" : "Start here");
  add.type = "button";
  add.addEventListener("click", () => { mpShowPlace(null); mpAddPoint(place); });
  box.append(el("strong", null, place.label || place.name), add);
  mpPlacePin = new maplibregl.Popup({ closeOnClick: false, className: "mp-popup", maxWidth: "340px", offset: 6 }).setLngLat(mpLngLat(place)).setDOMContent(box).addTo(mpMap);
  mpMap.easeTo({ center: mpLngLat(place), zoom: Math.max(mpMap.getZoom(), 13), duration: 700 });
}
