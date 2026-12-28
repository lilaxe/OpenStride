// Maps of the application, flat or on the relief: background, overlays, camera and its buttons, then the activity map of the
// Overview. MapLibre GL (WebGL, vendor/maplibre) is loaded at the first map that needs it.
// - Relief: Terrarium elevation tiles (layer "dem"), terrain + hill shading; tiles of every layer come through
//   the local proxy (/api/tiles/layer/<layer>/z/x/y, app/maps/tiles.py LAYERS: disk cache, offline reuse).
// - Backgrounds (MAP3D_BASES): OpenStreetMap (default), IGN plan (France), topographic (summer), winter (same map, snowy
//   tint + ski pistes), IGN aerial photos (France). Background: one choice for every map, kept (localStorage).
// - Controls: drag = move, wheel = zoom, Shift + drag = rotate (horizontal) and tilt (vertical), right-drag
//   too (MapLibre), compass = back to north; pad at the bottom right (Map3dPadControl) = turn, tilt, height; fullscreen button.
// Hooks called by dashboard.js: map3dSetActivities (tracks of the period), map3dFocus (selected activity).
// Flyover of an activity: flyover.js.
// Uses decodePolyline, colorForActivity, focusActivity, openActivityDetail, setMapMessage from dashboard.js.

const MAP3D_LIB = "/static/vendor/maplibre/maplibre-gl";
const MAP3D_EXAGGERATION = 1.4; // relief slightly exaggerated: a 300 m climb reads at overview zooms
const MAP3D_PITCH = 60;
const OSM_CREDIT = "© OpenStreetMap contributors";
const MAP3D_SOFT = { "raster-saturation": -0.35, "raster-brightness-min": 0.08 }; // main roads quieter than the tracks
const MAP3D_BASES = {
  osm: { label: "Standard (OpenStreetMap)", layer: "osm", maxzoom: 19, paint: MAP3D_SOFT, credit: OSM_CREDIT },
  "ign-plan": { label: "IGN plan (France)", layer: "ign-plan", maxzoom: 19, paint: MAP3D_SOFT, credit: "© IGN Géoplateforme" },
  topo: { label: "Topographic (summer)", layer: "topo", maxzoom: 17, paint: MAP3D_SOFT, credit: `${OSM_CREDIT} · OpenTopoMap (CC-BY-SA)` },
  // no keyless winter map exists: the topographic one, desaturated and lifted towards white, with the pistes
  winter: {
    label: "Winter", layer: "topo", maxzoom: 17, pistes: true,
    paint: { "raster-saturation": -0.85, "raster-brightness-min": 0.32, "raster-contrast": -0.08 },
    credit: `${OSM_CREDIT} · OpenTopoMap (CC-BY-SA) · OpenSnowMap`,
  },
  "ign-ortho": { label: "Aerial photos (IGN, France)", layer: "ign-ortho", maxzoom: 19, credit: "© IGN Géoplateforme" },
};
const MAP3D_DEFAULT_BASE = "osm";

const MAP3D_OVERLAYS = [
  { key: "hiking", label: "Marked trails", layer: "hiking", bike: true, thin: true, maxzoom: 18, opacity: 0.75, credit: "Trails: Waymarked Trails (CC BY-SA)" },
  { key: "slopes", label: "Steep slopes", layer: "slopes", maxzoom: 17, opacity: 0.45, credit: "Slopes: © IGN" },
];
// overlays shown at first, by the place where the choice is kept: Map tab, Overview (nothing over the activities)
const MAP3D_OVERLAYS_ON = { "map-overlays": { hiking: true }, "overview-overlays": {} };
const MAP3D_CHOICE = "map3d-choice"; // event: another background or overlay was chosen

let map3d = null; // map of the Overview
let map3dRelief = false;
let map3dTracks = { type: "FeatureCollection", features: [] };
let map3dFocusId = null;

function map3dTileUrl(layer) {
  return `${location.origin}/api/tiles/layer/${layer}/{z}/{x}/{y}`; // absolute: MapLibre fetches from a worker
}

function map3dBaseKey() {
  const k = localStorage.getItem("map3d-base");
  return MAP3D_BASES[k] ? k : MAP3D_DEFAULT_BASE;
}

// MapLibre script + stylesheet, once
function map3dLoadLib() {
  if (window.maplibregl) return Promise.resolve();
  if (map3dLoadLib.pending) return map3dLoadLib.pending;
  map3dLoadLib.pending = new Promise((resolve, reject) => {
    const css = document.createElement("link");
    css.rel = "stylesheet";
    css.href = `${MAP3D_LIB}.css`;
    document.head.appendChild(css);
    const js = document.createElement("script");
    js.src = `${MAP3D_LIB}.js`;
    js.onload = () => resolve();
    js.onerror = () => { map3dLoadLib.pending = null; reject(new Error("3D map library not loaded")); };
    document.head.appendChild(js);
  });
  return map3dLoadLib.pending;
}

// Dark themes: the background is dimmed. On the flat map of the Overview, a drawn one is inverted (lightest value under the
// darkest; hues turned back): not in relief nor on the Map tab, where valleys would read as ridges
const MAP3D_NIGHT = { "raster-brightness-min": 0.86, "raster-brightness-max": 0.1, "raster-hue-rotate": 180, "raster-saturation": -0.45 };
function map3dDark() {
  return MODES[themeMode(document.documentElement.dataset.theme)].vars["color-scheme"] === "dark"; // colors.js, theme.js
}

function map3dBasePaint(base) {
  return { "raster-fade-duration": 150, ...(base.paint || {}), ...(map3dDark() ? { "raster-brightness-max": 0.72 } : {}) };
}

// Overlays shown, { key: true or false }
function map3dOverlays(kept) {
  try {
    return { ...MAP3D_OVERLAYS_ON[kept], ...JSON.parse(localStorage.getItem(kept) || "{}") };
  } catch (e) {
    return { ...MAP3D_OVERLAYS_ON[kept] };
  }
}

// Layers of an overlay. `thin`: seen from afar, the tiles of the next zoom at half their size. Drawn as they are, the lines of
// the marked trails are up to 10 px wide and hide the map; closer, their full size keeps the numbers readable.
const MAP3D_NEAR = 13.5; // zoom
const map3dLayersOf = (o) => (o.thin ? [{ id: `${o.key}-far`, size: 128, zooms: { maxzoom: MAP3D_NEAR } }, { id: o.key, size: 256, zooms: { minzoom: MAP3D_NEAR } }]
  : [{ id: o.key, size: 256 }]);

// Overlays shown, put in the style under the tracks. `layerOf`: tiles of an overlay (map_view.js: they follow the sport)
function map3dAddOverlays(style, kept, layerOf = (o) => o.layer) {
  const shown = map3dOverlays(kept);
  const under = [];
  MAP3D_OVERLAYS.filter((o) => shown[o.key]).forEach((o) => map3dLayersOf(o).forEach(({ id, size, zooms }) => {
    style.sources[id] = { type: "raster", tiles: [map3dTileUrl(layerOf(o))], tileSize: size, maxzoom: o.maxzoom, attribution: o.credit };
    under.push({ id, type: "raster", source: id, ...zooms, paint: { "raster-opacity": o.opacity } });
  }));
  style.layers.splice(style.layers.findIndex((l) => l.source === "tracks"), 0, ...under);
}

// Style without the relief: the backgrounds have their own shading
function map3dFlatten(style) {
  delete style.terrain;
  style.layers = style.layers.filter((l) => l.id !== "shade");
  // finer tracks than on the relief, where a thin line is lost: the streets stay readable
  const fine = { "tracks-shadow": map3dWidth(4, 6, 8), "tracks-casing": map3dWidth(2.6, 3.8, 5), tracks: map3dWidth(1.6, 2.4, 3.2) };
  style.layers.forEach((l) => { if (fine[l.id]) l.paint["line-width"] = fine[l.id]; });
}

// Track lines (shadow, casing, colour): round joins, width growing with the zoom (at zooms 6, 11, 15)
const MAP3D_LINE = { "line-join": "round", "line-cap": "round" };
const map3dWidth = (z6, z11, z15) => ["interpolate", ["linear"], ["zoom"], 6, z6, 11, z11, 15, z15];

function map3dStyle(key, tracks = map3dTracks) {
  const base = MAP3D_BASES[key];
  const winter = Boolean(base.pistes);
  const sources = {
    base: { type: "raster", tiles: [map3dTileUrl(base.layer)], tileSize: 256, maxzoom: base.maxzoom, attribution: base.credit },
    // two DEM sources: the terrain and the hill shading should not share one (MapLibre advice)
    dem: { type: "raster-dem", tiles: [map3dTileUrl("dem")], tileSize: 256, maxzoom: 15, encoding: "terrarium",
      attribution: "Elevation: Mapzen Terrarium (AWS open data)" },
    shade: { type: "raster-dem", tiles: [map3dTileUrl("dem")], tileSize: 256, maxzoom: 15, encoding: "terrarium" },
    tracks: { type: "geojson", data: tracks },
  };
  const layers = [
    { id: "base", type: "raster", source: "base", paint: map3dBasePaint(base) },
    { id: "shade", type: "hillshade", source: "shade", paint: {
      "hillshade-exaggeration": winter ? 0.45 : 0.3,
      "hillshade-shadow-color": winter ? "#5b6f86" : "#3d4a3e",
      "hillshade-highlight-color": "#ffffff",
    } },
  ];
  if (base.pistes) {
    sources.pistes = { type: "raster", tiles: [map3dTileUrl("pistes")], tileSize: 256, maxzoom: 18 };
    layers.push({ id: "pistes", type: "raster", source: "pistes" });
  }
  layers.push(
    // soft shadow, thin white casing, colour: the track stays readable on photos, snow and dark backgrounds
    { id: "tracks-shadow", type: "line", source: "tracks", layout: MAP3D_LINE,
      paint: { "line-color": "#000000", "line-opacity": 0.35, "line-blur": 2, "line-width": map3dWidth(5, 8, 10) } },
    { id: "tracks-casing", type: "line", source: "tracks", layout: MAP3D_LINE,
      paint: { "line-color": "#ffffff", "line-opacity": 0.9, "line-width": map3dWidth(3.8, 5, 6) } },
    { id: "tracks", type: "line", source: "tracks", layout: MAP3D_LINE,
      paint: { "line-color": ["get", "color"], "line-width": map3dWidth(2.4, 3.2, 4) } },
  );
  return {
    version: 8, sources, layers,
    terrain: { source: "dem", exaggeration: MAP3D_EXAGGERATION },
    sky: map3dDark()
      ? { "sky-color": "#1d2a3a", "horizon-color": "#3a4656", "fog-color": "#2a3340", "sky-horizon-blend": 0.6, "horizon-fog-blend": 0.6, "fog-ground-blend": 0.4 }
      : { "sky-color": "#a9cbe8", "horizon-color": "#e8eef2", "fog-color": "#eef2f4", "sky-horizon-blend": 0.6, "horizon-fog-blend": 0.6, "fog-ground-blend": 0.35 },
  };
}

// Background picker, as a map control (stays on the map in fullscreen)
class Map3dBaseControl {
  onAdd() {
    const box = document.createElement("div");
    box.className = "maplibregl-ctrl map3d-base";
    const select = document.createElement("select");
    select.setAttribute("aria-label", "Map background");
    Object.entries(MAP3D_BASES).forEach(([key, b]) => select.appendChild(new Option(b.label, key)));
    select.value = map3dBaseKey();
    select.addEventListener("change", () => {
      localStorage.setItem("map3d-base", select.value);
      document.dispatchEvent(new Event(MAP3D_CHOICE));
    });
    document.addEventListener(MAP3D_CHOICE, () => { select.value = map3dBaseKey(); });
    box.appendChild(select);
    return box;
  }

  onRemove() {}
}

// Overlays, under the choice of the background. An entry with `load` waits for it before it is shown
class Map3dOverlayControl {
  constructor(kept, list = MAP3D_OVERLAYS) {
    Object.assign(this, { kept, list });
  }

  onAdd() {
    const box = document.createElement("div");
    box.className = "maplibregl-ctrl map3d-base map3d-overlays";
    const shown = map3dOverlays(this.kept);
    this.list.forEach((o) => {
      const label = document.createElement("label");
      const input = document.createElement("input");
      input.type = "checkbox";
      input.checked = Boolean(shown[o.key]);
      input.addEventListener("change", async () => {
        localStorage.setItem(this.kept, JSON.stringify({ ...map3dOverlays(this.kept), [o.key]: input.checked }));
        if (o.load && input.checked) await o.load();
        document.dispatchEvent(new Event(MAP3D_CHOICE));
      });
      label.append(input, o.label);
      box.appendChild(label);
    });
    return box;
  }

  onRemove() {}
}

// Background or overlays chosen on any map: `restyle` this one; hidden, when it is shown again
function map3dFollow(m, restyle) {
  let late = false;
  const hidden = () => !m.getContainer().clientWidth;
  document.addEventListener(MAP3D_CHOICE, () => { late = hidden(); if (!late) restyle(); });
  m.on("resize", () => { if (late && !hidden()) { late = false; restyle(); } });
}

// How to move, as a discreet line at the bottom left
class Map3dHintControl {
  constructor(text = "Drag: move · Wheel: zoom · Shift + drag: rotate / tilt") {
    this.text = text;
  }

  onAdd() {
    const box = document.createElement("div");
    box.className = "maplibregl-ctrl map3d-hint";
    box.textContent = this.text;
    return box;
  }

  onRemove() {}
}

// Camera led by hand (Shift + drag, pad): at each frame, exactly where it is asked to be. One move from the first step to the
// last (easeId): its end is not worked out at each step. `easing` at 1: no delay, or the map would still turn one way when the
// hand already goes the other.
// Two asked for before the next frame (hand and flyover) are joined; `m.followed`: place kept in the middle (flyover.js)
function map3dSteer(m, camera) {
  if (!m.steered) m.once("move", () => { m.steered = null; });
  m.steered = { ...m.steered, ...camera, ...(m.followed && { center: m.followed() }) };
  m.easeTo({ ...m.steered, duration: 80, easing: () => 1, easeId: "steer", noMoveStart: true, freezeElevation: true, essential: true });
}

const map3dTilt = (pitch) => Math.max(0, Math.min(85, pitch));

// Relief: the camera stays above the ground, under which nothing is drawn (the map vanished on zooming in towards a hillside).
const MAP3D_CLEAR = 100; // m between the camera and the ground below it

// Camera asked for (`tr`) and too low: same place, higher, still looking at the centre. Called by MapLibre at each step of a move.
function map3dAbove(m, tr) {
  if (!m.getTerrain()) return {};
  const place = tr.getCameraLngLat();
  const lowest = (m.queryTerrainElevation(place) ?? 0) + MAP3D_CLEAR;
  if (tr.getCameraAltitude() > lowest - 1) return {};
  const { zoom, pitch } = m.calculateCameraOptionsFromTo(place, lowest, tr.center, tr.elevation);
  return { zoom, pitch };
}

// Map still: a centre left above or under the ground is put on the ground seen in the middle of the view, without moving the
// camera; the next zoom or turn goes by it. Not during a fit, which sets its own height.
function map3dSettle(m) {
  if (!m.getTerrain() || m.isMoving() || m.transformCameraUpdate !== m.above) return;
  const camera = map3dAbove(m, m.transform);
  if (camera.zoom != null) return void m.jumpTo(camera); // its end calls this again
  const ground = m.queryTerrainElevation(m.getCenter());
  if (ground != null && Math.abs(ground - m.getCenterElevation()) > 60) m.transform.recalculateZoomAndCenter(m.terrain);
}

// Which tiles are in view: MapLibre takes the ones whose relief is not loaded yet as no higher than the centre. A hillside above
// it, near the camera, was then never asked for and left a hole. Until its relief is known, it may be as high as the camera.
function map3dUnknownRelief(m) {
  const terrain = m.terrain;
  if (!terrain || terrain.withUnknown) return;
  terrain.withUnknown = true;
  const known = terrain.getMinMaxElevation.bind(terrain);
  terrain.getMinMaxElevation = (tile) => {
    const range = known(tile);
    return range.maxElevation == null ? { minElevation: 0, maxElevation: Math.max(0, m.transform.getCameraAltitude()) } : range;
  };
}

// Camera straight up or down, looking the same way: its distance to the centre and to the ground change alike. Answer: the
// camera for `times` its present height, never under the ground below it.
function map3dRise(m) {
  const { MercatorCoordinate } = maplibregl;
  const place = m.transform.getCameraLngLat();
  const [eye, centre] = [place, m.getCenter()].map((p) => MercatorCoordinate.fromLngLat(p));
  const zoom = m.getZoom();
  const height = m.transform.getCameraAltitude() - m.getCenterElevation(); // above the ground at the centre
  const floor = (m.queryTerrainElevation(place) ?? 0) + MAP3D_CLEAR - m.getCenterElevation();
  const lowest = Math.min(1, Math.max(floor / height, 2 ** (zoom - m.getMaxZoom())));
  const highest = Math.max(1, 2 ** (zoom - Math.max(m.getMinZoom(), 5)));
  return (times) => {
    const k = Math.max(lowest, Math.min(highest, times));
    return { center: new MercatorCoordinate(eye.x + (centre.x - eye.x) * k, eye.y + (centre.y - eye.y) * k).toLngLat(), zoom: zoom - Math.log2(k) };
  };
}

// Pad for the mouse alone: row, then its two buttons (icon, name, change in one second: degrees, or times the height)
const MAP3D_PAD = [
  ["Turn", ["turn_left", "Turn left", { turn: 60 }], ["turn_right", "Turn right", { turn: -60 }]],
  ["Tilt", ["view_top", "Tilt towards the view from above", { tilt: -30 }], ["view_low", "Tilt towards the horizon", { tilt: 30 }]],
  ["Height", ["down", "Lower the camera", { rise: 0.5 }], ["up", "Raise the camera", { rise: 2 }]],
];
const MAP3D_PRESS = 250; // ms of movement of a single click

// Moves the camera until the answer (a function) is called
function map3dHold(m, { turn = 0, tilt = 0, rise = 0 }) {
  const start = performance.now();
  const bearing = m.getBearing();
  const pitch = m.getPitch();
  const height = rise && map3dRise(m);
  let held = true;
  m.fitToken = (m.fitToken || 0) + 1; // see map3dFit
  const step = () => {
    const ms = performance.now() - start;
    const s = ms / 1000;
    if (turn) map3dSteer(m, { bearing: bearing + turn * s });
    if (tilt) map3dSteer(m, { pitch: map3dTilt(pitch + tilt * s) });
    if (rise) map3dSteer(m, height(rise ** s));
    if (held || ms < MAP3D_PRESS) requestAnimationFrame(step);
  };
  requestAnimationFrame(step);
  return () => { held = false; };
}

class Map3dPadControl {
  onAdd(m) {
    const box = document.createElement("div");
    box.className = "maplibregl-ctrl map3d-base map3d-pad";
    MAP3D_PAD.forEach(([row, ...buttons]) => {
      const name = document.createElement("span");
      name.textContent = row;
      box.append(name, ...buttons.map(([icon, title, change]) => {
        const b = document.createElement("button");
        Object.assign(b, { type: "button", title });
        b.classList.toggle("is-turn", row === "Turn"); // flyover.js
        b.setAttribute("aria-label", title);
        b.append(textIcon(icon)); // icons.js
        b.addEventListener("pointerdown", (e) => {
          if (e.button !== 0) return;
          const release = map3dHold(m, change);
          b.setPointerCapture(e.pointerId); // released outside the button too
          b.addEventListener("lostpointercapture", release, { once: true });
        });
        b.addEventListener("click", (e) => { if (e.detail === 0) map3dHold(m, change)(); }); // keyboard
        return b;
      }));
    });
    const show = () => { box.hidden = !m.getTerrain(); }; // flat map: nothing to go around
    m.on("terrain", show);
    show();
    return box;
  }

  onRemove() {}
}

// Shift + left drag: horizontal = rotate, vertical = tilt (MapLibre's own Shift + drag is a box zoom, disabled)
function map3dShiftRotate(m) {
  const container = m.getContainer();
  container.addEventListener("mousedown", (e) => {
    if (!e.shiftKey || e.button !== 0 || !e.target.closest(".maplibregl-canvas-container")) return;
    e.preventDefault();
    e.stopPropagation(); // capture phase on the container: MapLibre's pan never starts
    const start = { x: e.clientX, y: e.clientY, bearing: m.getBearing(), pitch: m.getPitch() };
    container.classList.add("map3d-rotating");
    m.fitToken = (m.fitToken || 0) + 1; // see map3dFit
    const move = (ev) => {
      ev.stopPropagation();
      map3dSteer(m, { bearing: start.bearing - (ev.clientX - start.x) * 0.4, pitch: map3dTilt(start.pitch - (ev.clientY - start.y) * 0.3) });
    };
    const up = (ev) => {
      if (Math.hypot(ev.clientX - start.x, ev.clientY - start.y) > 3) { // a turn, not a click: no point added to the track
        const drop = (click) => click.stopPropagation();
        container.addEventListener("click", drop, true);
        setTimeout(() => container.removeEventListener("click", drop, true));
      }
      window.removeEventListener("mousemove", move, true);
      window.removeEventListener("mouseup", up);
      container.classList.remove("map3d-rotating");
    };
    window.addEventListener("mousemove", move, true); // before the map, which would look for a line under the pointer
    window.addEventListener("mouseup", up);
  }, true);
}

// Smooth relief. A place of the screen is found on it by reading the graphics card back, which then waits: the scale and the
// pins did it at each frame of a move, and halved the speed. They now wait for its end (map3dScale, map3dPin).
function map3dScale(m) {
  const scale = new maplibregl.ScaleControl({ unit: "metric" });
  m.addControl(scale, "bottom-left");
  m.off("move", scale._onMove);
  m.on("move", () => { if (!m.getTerrain()) scale._onMove(); });
  m.on("moveend", scale._onMove);
}

// Marker of a map with relief: fainter behind a ridge, once the map is still
function map3dPin(options) {
  const pin = new maplibregl.Marker(options);
  const shade = pin._updateOpacity;
  pin._updateOpacity = (now) => { if (now || !pin._map?.isMoving()) shade.call(pin, now); };
  return pin;
}

// Map of the Overview, of a race course (race_course.js) and of the Map tab (map_view.js); `onBase`: another background was
// chosen; `options`: of the MapLibre map, `hint`, the line at the bottom left, `tools`, a control above the zoom, and
// `overlays`, the control that proposes some
function map3dCreate(container, tracks, onBase, { hint, tools, overlays, ...options } = {}) {
  const m = new maplibregl.Map({
    container,
    style: map3dStyle(map3dBaseKey(), tracks),
    center: [2.4, 46.6],
    zoom: 4,
    pitch: MAP3D_PITCH,
    maxPitch: 85,
    boxZoom: false,
    attributionControl: { compact: true },
    fadeDuration: 150,
    centerClampedToGround: false, // the centre keeps the height given by map3dFit (no slide after the move)
    ...options,
  });
  m.above = (tr) => map3dAbove(m, tr);
  m.transformCameraUpdate = m.above;
  m.on("terrain", () => map3dUnknownRelief(m));
  m.on("moveend", () => map3dSettle(m));
  m.on("idle", () => map3dSettle(m)); // relief loaded after the move
  if (tools) m.addControl(tools, "top-right");
  m.addControl(new maplibregl.NavigationControl({ visualizePitch: true }), "top-right");
  m.addControl(new Map3dBaseControl(), "top-left");
  if (overlays) m.addControl(overlays, "top-left");
  map3dFollow(m, onBase);
  map3dScale(m);
  m.addControl(new Map3dHintControl(hint), "bottom-left");
  m.addControl(new Map3dPadControl(), "bottom-right");
  map3dShiftRotate(m);
  m.on("movestart", (e) => { if (e.originalEvent) m.fitToken = (m.fitToken || 0) + 1; }); // see map3dFit
  // the credits fold into their ⓘ after a while: open, they cover a good part of a small map
  setTimeout(() => m.getContainer().querySelector(".maplibregl-compact-show")?.classList.remove("maplibregl-compact-show"), 6000);
  return m;
}

// Buttons 2D | 3D of a map
function map3dShowView(picker, relief) {
  document.querySelectorAll(`#${picker} [data-view]`).forEach((b) => {
    const active = (b.dataset.view === "3d") === relief;
    b.classList.toggle("active", active);
    b.setAttribute("aria-pressed", String(active));
  });
}

// Flat map or relief: style, then camera. `frame`: puts it on the tracks, null without any
function map3dSetRelief(m, on, restyle, frame) {
  m.setZoomSnap(on ? 0 : 1); // flat: whole zooms, the tiles are drawn at their own size
  restyle();
  if (on && frame) frame();
  else if (on) m.easeTo({ pitch: MAP3D_PITCH, duration: 600 });
  else {
    map3dFlat(m);
    m.easeTo({ pitch: 0, bearing: 0, zoom: m.getZoom(), duration: 400 });
  }
}

// Track hover (name), click = select, double-click = activity detail
function map3dBindTracks(m) {
  const popup = new maplibregl.Popup({ closeButton: false, closeOnClick: false, className: "map3d-popup", offset: 10 });
  m.on("mousemove", "tracks", (e) => {
    m.getCanvas().style.cursor = "pointer";
    const p = e.features[0].properties;
    popup.setLngLat(e.lngLat).setText(p.label).addTo(m);
  });
  m.on("mouseleave", "tracks", () => { m.getCanvas().style.cursor = ""; popup.remove(); });
  m.on("click", "tracks", (e) => focusActivity(Number(e.features[0].properties.id)));
  m.on("dblclick", "tracks", (e) => { e.preventDefault(); openActivityDetail(Number(e.features[0].properties.id)); });
}

const MAP3D_TRACK_LAYERS = ["tracks-shadow", "tracks-casing", "tracks"];
const map3dShown = () => (map3dFocusId == null ? null : ["==", ["get", "id"], map3dFocusId]); // filter of the tracks

function map3dOverviewStyle() {
  const style = map3dStyle(map3dBaseKey());
  if (!map3dRelief) {
    map3dFlatten(style);
    if (map3dDark() && MAP3D_BASES[map3dBaseKey()].paint === MAP3D_SOFT) Object.assign(style.layers[0].paint, MAP3D_NIGHT);
  }
  map3dAddOverlays(style, "overview-overlays");
  flyStyle(style); // flyover.js
  const filter = map3dShown();
  if (filter) style.layers.forEach((l) => { if (l.source === "tracks") l.filter = filter; });
  return style;
}

// New background (or theme): the style is rebuilt, the camera and the tracks stay
function map3dApplyStyle() {
  if (map3d) map3d.setStyle(map3dOverviewStyle());
}

function map3dFilter() {
  if (map3d && map3d.getLayer("tracks")) MAP3D_TRACK_LAYERS.forEach((id) => map3d.setFilter(id, map3dShown()));
}

// Bounds [[w, s], [e, n]] of the shown tracks (all, or the selected one), null without any
function map3dBounds() {
  let w = 180, s = 90, e = -180, n = -90;
  map3dTracks.features.forEach((f) => {
    if (map3dFocusId != null && f.properties.id !== map3dFocusId) return;
    f.geometry.coordinates.forEach(([x, y]) => { w = Math.min(w, x); e = Math.max(e, x); s = Math.min(s, y); n = Math.max(n, y); });
  });
  return w <= e ? [[w, s], [e, n]] : null;
}

// Camera on the shown tracks: zoom of the top view framing them, centred on them, then tilted. A tilted
// cameraForBounds frames them as on flat ground: with the relief, the track ends at the top of the view,
// behind the ridges. Tilted, the far half needs a little more room (zoom - 0.4).
// The centre takes the height of the ground during the move: aimed at sea level, the camera shows the track 2-3 km too
// high in the view in the mountains, and nothing when it is itself under the ground (short track in a high valley).
async function map3dFit(duration = 900, m = map3d, b = map3dBounds(), lift = -0.4) {
  if (!m || !b) return;
  const token = (m.fitToken = (m.fitToken || 0) + 1);
  const center = [(b[0][0] + b[1][0]) / 2, (b[0][1] + b[1][1]) / 2];
  const height = await map3dHeight(center);
  // not after a newer fit, nor once the user has moved the map (map3dCreate: a user move bumps the token)
  if (token !== m.fitToken) return;
  const top = m.cameraForBounds(b, { padding: 40, bearing: m.getBearing() });
  if (!top) return;
  const [from, t0] = [m.getCenterElevation(), performance.now()];
  m.transformCameraUpdate = (tr) => {
    const elevation = from + (height - from) * Math.min(1, (performance.now() - t0) / Math.max(duration, 1));
    tr?.setElevation(elevation);
    return { elevation, ...m.above?.(tr) };
  };
  m.once("moveend", () => {
    m.transformCameraUpdate = m.above ?? null;
    if (m.getCenterElevation() !== height) m.setCenterElevation(height);
    if (m.above) map3dSettle(m);
  });
  m.easeTo({ center, zoom: Math.min(top.zoom + lift, 15.5), pitch: m.getPitch() < 20 ? MAP3D_PITCH : m.getPitch(),
    bearing: m.getBearing(), duration, freezeElevation: true }); // the height above, not the one of the relief loaded so far
}

// Before the flat view: camera back at sea level, and no 3D view still on its way
function map3dFlat(m) {
  m.fitToken = (m.fitToken || 0) + 1;
  m.setCenterElevation(0);
}

// Height of the ground at [lng, lat] as it is drawn (m, exaggeration included). Asked from the server: the map only knows
// the relief on the screen. 0 without elevation tile, as the map draws it.
async function map3dHeight([lng, lat]) {
  try {
    const res = await fetch(`/api/tiles/altitude?lat=${lat}&lng=${lng}`, { signal: AbortSignal.timeout(2500) });
    return ((await res.json()).altitude_m || 0) * MAP3D_EXAGGERATION;
  } catch (e) {
    return 0;
  }
}

// --- activity map of the Overview ---------------------------------------------------------------

// Camera on the shown tracks; hidden or still loading, once the map is there
let map3dLate = false;
function map3dFrame(duration = 700) {
  const bounds = map3dBounds();
  map3dLate = !map3d || !map3d.getContainer().clientWidth;
  if (map3dLate || !bounds) return;
  if (map3dRelief) map3dFit(duration);
  else map3d.fitBounds(bounds, { padding: 40, maxZoom: 15, pitch: 0, bearing: 0, duration });
}

// Button above the zoom: every track shown again
class Map3dWholeControl {
  onAdd() {
    const box = document.createElement("div");
    box.className = "maplibregl-ctrl maplibregl-ctrl-group map3d-tools";
    const b = document.createElement("button");
    Object.assign(b, { type: "button", title: "Whole track, or every activity" });
    b.setAttribute("aria-label", b.title);
    b.append(textIcon("whole")); // icons.js
    b.addEventListener("click", () => {
      if (fly?.bar) flyFollow(false); // flyover.js
      map3dFrame();
    });
    box.append(b);
    return box;
  }

  onRemove() {}
}

// Answer once the map can be drawn on, or could not be made (map3d stays null)
function map3dOpen() {
  return (map3dOpen.asked ??= map3dMake());
}

async function map3dMake() {
  try {
    await map3dLoadLib();
    map3d = map3dCreate("recent-map", map3dTracks, map3dApplyStyle, { style: map3dOverviewStyle(), pitch: 0, zoomSnap: 1,
      tools: new Map3dWholeControl(), overlays: new Map3dOverlayControl("overview-overlays") });
  } catch (e) {
    map3dOpen.asked = null;
    setMapMessage("Map not available: its library is missing from the application, or the graphics card does not draw WebGL.");
    return;
  }
  map3dBindTracks(map3d);
  map3d.on("resize", () => { if (map3dLate) map3dFrame(0); });
  map3d.once("load", () => { // what came while the style was loading
    map3d.getSource("tracks").setData(map3dTracks);
    map3dFilter();
  });
  const styled = new Promise((done) => map3d.once("style.load", done));
  map3dFrame(0);
  await styled;
}

function map3dSetActivities(activities) {
  flyStop(); // flyover.js
  const features = [];
  activities.forEach((a) => {
    let coords = [];
    try {
      coords = decodePolyline(a.summary_polyline);
    } catch (e) {
      return;
    }
    if (coords.length < 2) return;
    features.push({
      type: "Feature",
      properties: { id: a.id, color: colorForActivity(a.type), label: `${a.name ?? ""} — ${a.distance_km} km` },
      geometry: { type: "LineString", coordinates: coords.map(([lat, lng]) => [lng, lat]) },
    });
  });
  map3dTracks = { type: "FeatureCollection", features };
  map3dFocusId = null;
  map3dOpen();
  if (map3d && map3d.getSource("tracks")) map3d.getSource("tracks").setData(map3dTracks);
  map3dFilter();
  map3dFrame();
}

// One activity alone on the map, or every one (null). Answer: whether it has a track
function map3dFocus(id) {
  if (fly && fly.id !== id) flyStop(); // flyover.js
  if (id !== map3dFocusId) {
    map3dFocusId = id;
    map3dFilter();
  }
  if (!fly?.bar) map3dFrame();
  return map3dTracks.features.some((f) => f.properties.id === id);
}

document.getElementById("map-view")?.addEventListener("click", (e) => {
  const view = e.target.dataset.view;
  if (!view) return;
  map3dRelief = view === "3d";
  map3dShowView("map-view", map3dRelief);
  if (fly?.bar) flyChangeView(); // flyover.js
  else if (map3d) map3dSetRelief(map3d, map3dRelief, map3dApplyStyle, map3dBounds() && (() => map3dFrame(1200)));
});

// light <-> dark theme: sky and background dimming follow (only on a real change: the attribute is also
// rewritten with the same value). `restyle`: gives the map its style again
function map3dOnTheme(restyle) {
  let was = map3dDark();
  new MutationObserver(() => {
    if (map3dDark() === was) return;
    was = map3dDark();
    restyle();
  }).observe(document.documentElement, { attributes: true, attributeFilter: ["data-theme"] });
}
map3dOnTheme(map3dApplyStyle);
