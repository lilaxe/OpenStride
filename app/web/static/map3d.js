// Overview › Activity map in 3D: the same tracks as the 2D map (dashboard.js), draped on the relief of a
// topographic background. MapLibre GL (WebGL) is loaded on the first click on "3D" only.
// - Relief: Terrarium elevation tiles (layer "dem"), terrain + hill shading; tiles of every layer come through
//   the local proxy (/api/tiles/layer/<layer>/z/x/y, app/maps/tiles.py LAYERS: disk cache, offline reuse).
// - Backgrounds (MAP3D_BASES): IGN plan (default), topographic (summer), winter (same map, snowy tint + ski pistes),
//   IGN aerial photos (France), OpenStreetMap; the choice is kept (localStorage "map3d-base").
// - Controls: drag = move, wheel = zoom, Shift + drag = rotate (horizontal) and tilt (vertical), right-drag
//   too (MapLibre), compass = back to north; fullscreen button.
// Hooks called by dashboard.js: map3dSetActivities (tracks of the period), map3dFocus (selected activity).
// Uses decodePolyline, colorForActivity, focusActivity, openActivityDetail, map (Leaflet) from dashboard.js.

const MAP3D_LIB = "https://unpkg.com/maplibre-gl@5.24.1/dist/maplibre-gl";
const MAP3D_EXAGGERATION = 1.4; // relief slightly exaggerated: a 300 m climb reads at overview zooms
const MAP3D_PITCH = 60;
const OSM_CREDIT = "© OpenStreetMap contributors";
const MAP3D_BASES = {
  "ign-plan": { label: "IGN plan (France)", layer: "ign-plan", maxzoom: 19, credit: "© IGN Géoplateforme" },
  topo: { label: "Topographic (summer)", layer: "topo", maxzoom: 17, credit: `${OSM_CREDIT} · OpenTopoMap (CC-BY-SA)` },
  // no keyless winter map exists: the topographic one, desaturated and lifted towards white, with the pistes
  winter: {
    label: "Winter", layer: "topo", maxzoom: 17, pistes: true,
    paint: { "raster-saturation": -0.85, "raster-brightness-min": 0.32, "raster-contrast": -0.08 },
    credit: `${OSM_CREDIT} · OpenTopoMap (CC-BY-SA) · OpenSnowMap`,
  },
  "ign-ortho": { label: "Aerial photos (IGN, France)", layer: "ign-ortho", maxzoom: 19, credit: "© IGN Géoplateforme" },
  osm: { label: "Standard (OpenStreetMap)", layer: "osm", maxzoom: 19, credit: OSM_CREDIT },
};
const MAP3D_DEFAULT_BASE = "ign-plan"; // outside France: OSM tiles (app/maps/tiles.py LAYER_FALLBACK)

let map3d = null;
let map3dReady = null; // Promise of the loaded style
let map3dActive = false;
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

// Dark themes: the background is dimmed (the 2D map inverts its tiles with a CSS filter, which would also
// recolour the tracks of a WebGL canvas)
function map3dDark() {
  const t = document.documentElement.dataset.theme;
  return t === "dark" || t === "night";
}

function map3dBasePaint(base) {
  return { "raster-fade-duration": 150, ...(base.paint || {}), ...(map3dDark() ? { "raster-brightness-max": 0.72 } : {}) };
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
    // soft shadow, white casing, colour: the track stays readable on photos, snow and dark backgrounds
    { id: "tracks-shadow", type: "line", source: "tracks", layout: MAP3D_LINE,
      paint: { "line-color": "#000000", "line-opacity": 0.35, "line-blur": 3, "line-width": map3dWidth(6, 9, 14) } },
    { id: "tracks-casing", type: "line", source: "tracks", layout: MAP3D_LINE,
      paint: { "line-color": "#ffffff", "line-opacity": 0.9, "line-width": map3dWidth(4, 6.5, 10) } },
    { id: "tracks", type: "line", source: "tracks", layout: MAP3D_LINE,
      paint: { "line-color": ["get", "color"], "line-width": map3dWidth(2.5, 4, 6.5) } },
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
  constructor(onChange) {
    this.onChange = onChange;
  }

  onAdd() {
    const box = document.createElement("div");
    box.className = "maplibregl-ctrl map3d-base";
    const select = document.createElement("select");
    select.setAttribute("aria-label", "Map background");
    Object.entries(MAP3D_BASES).forEach(([key, b]) => select.appendChild(new Option(b.label, key)));
    select.value = map3dBaseKey();
    select.addEventListener("change", () => {
      localStorage.setItem("map3d-base", select.value);
      this.onChange();
    });
    box.appendChild(select);
    return box;
  }

  onRemove() {}
}

// How to move, as a discreet line at the bottom left
class Map3dHintControl {
  onAdd() {
    const box = document.createElement("div");
    box.className = "maplibregl-ctrl map3d-hint";
    box.textContent = "Drag: move · Wheel: zoom · Shift + drag: rotate / tilt";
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
    const move = (ev) => {
      m.jumpTo({
        bearing: start.bearing - (ev.clientX - start.x) * 0.4,
        pitch: Math.max(0, Math.min(85, start.pitch - (ev.clientY - start.y) * 0.3)),
      });
    };
    const up = () => {
      window.removeEventListener("mousemove", move);
      window.removeEventListener("mouseup", up);
      container.classList.remove("map3d-rotating");
    };
    window.addEventListener("mousemove", move);
    window.addEventListener("mouseup", up);
  }, true);
}

// Also the map of a race course (race_course.js); `onBase`: another background was chosen
function map3dCreate(container, tracks, onBase) {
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
  });
  m.addControl(new maplibregl.NavigationControl({ visualizePitch: true }), "top-right");
  m.addControl(new Map3dBaseControl(onBase), "top-left");
  m.addControl(new maplibregl.ScaleControl({ unit: "metric" }), "bottom-left");
  m.addControl(new Map3dHintControl(), "bottom-left");
  map3dShiftRotate(m);
  m.on("movestart", (e) => { if (e.originalEvent) m.fitToken = (m.fitToken || 0) + 1; }); // see map3dFit
  return m;
}

// Track hover (name), click = select (as the 2D map), double-click = activity detail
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

// New background (or theme): the style is rebuilt, the camera and the tracks stay
function map3dApplyStyle() {
  if (!map3d) return;
  map3d.setStyle(map3dStyle(map3dBaseKey()));
  map3d.once("styledata", () => map3dFilter());
}

function map3dFilter() {
  if (!map3d || !map3d.getLayer("tracks")) return;
  const filter = map3dFocusId == null ? null : ["==", ["get", "id"], map3dFocusId];
  ["tracks", "tracks-casing", "tracks-shadow"].forEach((id) => map3d.setFilter(id, filter));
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
// The centre is then raised to its ground height (else the camera aims at sea level, below the relief: the
// track sits 2-3 km towards the top of the view in the mountains). That height is only known once the relief
// of the destination is loaded, and easeTo ignores it (MapLibre 5): a short jumpTo tween when the map is idle.
function map3dFit(duration = 900, m = map3d, b = map3dBounds(), lift = -0.4) {
  if (!m || !b) return;
  const top = m.cameraForBounds(b, { padding: 40, bearing: m.getBearing() });
  if (!top) return;
  const center = [(b[0][0] + b[1][0]) / 2, (b[0][1] + b[1][1]) / 2];
  const pitch = m.getPitch() < 20 ? MAP3D_PITCH : m.getPitch();
  const token = (m.fitToken = (m.fitToken || 0) + 1);
  m.easeTo({ center, zoom: Math.min(top.zoom + lift, 15.5), pitch, bearing: m.getBearing(), duration });
  m.once("idle", () => {
    const ground = map3dGround(m, center);
    // not after a newer fit, nor once the user has moved the map (map3dCreate: a user move bumps the token)
    if (token === m.fitToken && ground != null) map3dRaiseCenter(m, center, ground, token);
  });
}

function map3dRaiseCenter(m, center, ground, token, duration = 500) {
  const from = m.getCenterElevation();
  if (Math.abs(ground - from) < 30) return;
  const t0 = performance.now();
  const step = (now) => {
    if (token !== m.fitToken) return;
    const t = Math.min(1, (now - t0) / duration);
    const k = t * (2 - t); // ease-out
    m.jumpTo({ center, elevation: from + (ground - from) * k });
    if (t < 1) requestAnimationFrame(step);
  };
  requestAnimationFrame(step);
}

// Ground height (m, without the exaggeration) at [lng, lat]; null while the relief there is not loaded
function map3dGround(m, lngLat) {
  const h = m.queryTerrainElevation(lngLat);
  return h == null ? null : h / MAP3D_EXAGGERATION;
}

// --- hooks of dashboard.js -------------------------------------------------------------------

function map3dSetActivities(activities) {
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
  if (map3d && map3d.getSource("tracks")) {
    map3d.getSource("tracks").setData(map3dTracks);
    map3dFilter();
    if (map3dActive) map3dFit();
  }
}

function map3dFocus(id) {
  map3dFocusId = id;
  map3dFilter();
  if (map3dActive) map3dFit();
}

// --- 2D / 3D switch ----------------------------------------------------------------------------

async function map3dToggle() {
  const btn = document.getElementById("map-3d-btn");
  const box3d = document.getElementById("recent-map-3d");
  const box2d = document.getElementById("recent-map");
  if (map3dActive) {
    // back to 2D at the same place (Leaflet zoom = MapLibre zoom + 1: 256 vs 512 px reference tiles)
    map3dActive = false;
    const c = map3d.getCenter();
    box3d.hidden = true;
    box2d.hidden = false;
    btn.setAttribute("aria-pressed", "false");
    if (map) {
      map.invalidateSize();
      map.setView([c.lat, c.lng], Math.round(map3d.getZoom() + 1), { animate: false });
    }
    return;
  }
  btn.disabled = true;
  try {
    await map3dLoadLib();
  } catch (e) {
    setMapMessage("3D map library (MapLibre) not loaded — check the internet connection.");
    btn.disabled = false;
    return;
  }
  btn.disabled = false;
  const start = map ? { c: map.getCenter(), z: map.getZoom() } : null;
  box2d.hidden = true;
  box3d.hidden = false;
  btn.setAttribute("aria-pressed", "true");
  map3dActive = true;
  if (!map3d) {
    map3d = map3dCreate("recent-map-3d", map3dTracks, map3dApplyStyle);
    map3dBindTracks(map3d);
    map3dReady = new Promise((resolve) => map3d.once("load", resolve));
  }
  map3d.resize();
  if (start) map3d.jumpTo({ center: [start.c.lng, start.c.lat], zoom: Math.max(1, start.z - 1), pitch: MAP3D_PITCH });
  await map3dReady;
  map3d.getSource("tracks").setData(map3dTracks);
  map3dFilter();
  map3dFit(1200);
}

document.getElementById("map-3d-btn")?.addEventListener("click", map3dToggle);

// light <-> dark theme: sky and background dimming follow (only on a real change: the attribute is also
// rewritten with the same value)
let map3dWasDark = map3dDark();
new MutationObserver(() => {
  if (map3dDark() === map3dWasDark) return;
  map3dWasDark = map3dDark();
  map3dApplyStyle();
}).observe(document.documentElement, { attributes: true, attributeFilter: ["data-theme"] });
