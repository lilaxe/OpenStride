// Flyover of an activity on the map of the Overview: a marker runs along the track at the recorded pace, the camera follows it.
// Started by the play button of Latest activities (dashboard.js); player at the bottom of the map: play / pause, position,
// speed, follow, close. Flat map or relief: the 2D / 3D buttons keep working, and so do zoom, turn and tilt.
// Camera: map3d.js (one continued move, easeId "steer"; above the ground on the relief). Data: GET /api/activities/{id}/playback
// (app/fitness/activity_playback.py); without a stored stream, the track is played at an even speed.

const FLY_SPEEDS = [0.5, 1, 2, 4];
const FLY_TURN_S = 1.6; // time constant of the turns of the camera (3D)
const FLY_RISE_S = 0.8; // and of its height
let fly = null; // flyover under way

// Length played at x1 (s): 30 s for a short run, 4 min for an ultra
const flyLength = (km) => Math.max(30, Math.min(240, 20 + 4 * km));

// Distance from the start to each point of [[lng, lat], ...] (m)
function flyDistances(coords) {
  const out = [0];
  for (let i = 1; i < coords.length; i++) {
    const [[x0, y0], [x1, y1]] = [coords[i - 1], coords[i]];
    const dx = (x1 - x0) * Math.cos(((y0 + y1) / 2) * (Math.PI / 180));
    out.push(out[i - 1] + Math.hypot(dx, y1 - y0) * 111195);
  }
  return out;
}

// Value of `ys` where the increasing `xs` reach x (linear between two points)
function flyAt(xs, ys, x) {
  let [low, high] = [0, xs.length - 1];
  if (x <= xs[0]) return ys[0];
  if (x >= xs[high]) return ys[high];
  while (high - low > 1) {
    const mid = (low + high) >> 1;
    if (xs[mid] <= x) low = mid;
    else high = mid;
  }
  const [a, b] = [ys[low], ys[high]];
  if (a == null || b == null) return a ?? b;
  const part = (x - xs[low]) / (xs[high] - xs[low] || 1);
  return Array.isArray(a) ? a.map((v, k) => v + (b[k] - v) * part) : a + (b - a) * part;
}

// Recording made as long as the activity: only the part with a heart rate is stored (belt put on late, or that stops). What is
// missing at either end is run at the average speed; `late`: seconds added before it
function flyWhole({ distance_m: d, time_s: t }, metres) {
  const speed = (d.at(-1) - d[0]) / t.at(-1);
  const late = d[0] > metres * 0.03 ? d[0] / speed : 0;
  const time = t.map((s) => s + late);
  const distance = [...d];
  if (late) { time.unshift(0); distance.unshift(0); }
  if (d.at(-1) < metres * 0.97) {
    time.push(time.at(-1) + (metres - d.at(-1)) / speed);
    distance.push(metres);
  }
  return { time, distance, late };
}

// Track and recording put together. `along(t)`: state after t seconds of movement; `part`: share of the track done (0 to 1)
function flyTrack(coords, recorded, activity) {
  const at = flyDistances(coords);
  const length = at[at.length - 1];
  const run = recorded && flyWhole(recorded, (activity.distance_km || 0) * 1000);
  const seconds = run ? run.time.at(-1) : activity.moving_time_s || 1;
  const placeAt = (part) => flyAt(at, coords, part * length);
  return {
    length, seconds, placeAt,
    along(t) {
      const part = run ? flyAt(run.time, run.distance, t) / run.distance.at(-1) : t / seconds;
      const own = run && t - run.late; // in the recording; before and after it, no figure
      const of = (values) => (run && values && own >= 0 && own <= recorded.time_s.at(-1) ? flyAt(recorded.time_s, values, own) : null);
      return { part, place: placeAt(part), km: part * (activity.distance_km || length / 1000),
        altitude: of(recorded?.altitude_m), bpm: of(recorded?.heartrate) };
    },
    // direction of the track (degrees from north), looked at over a stretch: a bend is taken early, a zigzag smoothed
    heading(part) {
      const reach = Math.max(120, length * 0.012) / length;
      const [[x0, y0], [x1, y1]] = [placeAt(Math.max(0, part - reach / 2)), placeAt(Math.min(1, part + reach))];
      return Math.atan2((x1 - x0) * Math.cos(y0 * (Math.PI / 180)), y1 - y0) * (180 / Math.PI);
    },
  };
}

// Shortest way from one bearing to another (-180 to 180)
const flyTurn = (from, to) => ((((to - from) % 360) + 540) % 360) - 180;

// --- style: the whole track faded, the part done in its colour ------------------------------------

function flyGradient() {
  const part = Math.max(0.0001, Math.min(0.9999, fly.now.part));
  return ["step", ["line-progress"], fly.color, part, "rgba(0, 0, 0, 0)"];
}

// Called by map3dOverviewStyle at each new background, theme or view
function flyStyle(style) {
  if (!fly?.track) return;
  style.layers.forEach((l) => { if (l.id === "tracks") l.paint = { ...l.paint, "line-opacity": 0.35 }; });
  const line = style.layers.find((l) => l.id === "tracks");
  style.sources.flown = { type: "geojson", lineMetrics: true, data: { type: "Feature", properties: {}, geometry: { type: "LineString", coordinates: fly.coords } } };
  style.layers.push({ id: "flown", type: "line", source: "flown", layout: MAP3D_LINE,
    paint: { "line-gradient": flyGradient(), "line-width": line.paint["line-width"] } });
}

// --- camera -----------------------------------------------------------------------------------------

// The centre of the view is at the height of the ground under the runner, reached during the approach
function flyHeight(tr) {
  if (!fly || !map3dRelief) return map3d.above(tr);
  const left = Math.max(0, Math.min(1, (fly.busy - performance.now()) / fly.approach));
  const elevation = fly.height + (fly.from - fly.height) * left;
  tr?.setElevation(elevation);
  return { elevation, ...map3d.above(tr) };
}

function flyCamera(dt) {
  if (!fly.follow) return;
  if (map3dRelief) {
    const ground = map3d.queryTerrainElevation(fly.now.place);
    if (ground != null) fly.height += (ground - fly.height) * (1 - Math.exp(-dt / FLY_RISE_S));
  }
  if (fly.held || performance.now() < fly.busy) return;
  const camera = { center: fly.now.place, ...fly.arrival };
  fly.arrival = null;
  if (map3dRelief && fly.turning) {
    fly.bearing += flyTurn(fly.bearing, fly.track.heading(fly.now.part)) * (1 - Math.exp((-dt * Math.max(1, fly.speed)) / FLY_TURN_S));
    camera.bearing = fly.bearing;
  }
  map3dSteer(map3d, camera); // map3d.js
}

// Where the runner will be in `ms`
const flyAhead = (ms) => fly.track.along(Math.min(fly.track.seconds, fly.time + (fly.playing ? (ms / 1000) * fly.pace() : 0)));

// Camera brought to the runner in `ms`, who goes on meanwhile. `whole`: zoom, tilt and direction too
function flyApproach(ms, whole = true) {
  const { part, place } = flyAhead(ms);
  const camera = { center: place, duration: ms, freezeElevation: true };
  if (whole) {
    fly.turning = true;
    fly.bearing = map3dRelief ? fly.track.heading(part) : 0;
    // again at the first step after: a map busy with its tiles may miss the end of the move
    fly.arrival = { pitch: map3dRelief ? MAP3D_PITCH : 0, zoom: Math.max(12.5, Math.min(15, 15.4 - 0.55 * Math.log2(Math.max(1, fly.track.length / 5000)))) };
    Object.assign(camera, { bearing: fly.bearing, ...fly.arrival });
  }
  map3d.fitToken = (map3d.fitToken || 0) + 1; // no fit still on its way (map3dFit)
  fly.from = map3d.getCenterElevation();
  if (map3dRelief) fly.height = map3d.queryTerrainElevation(place) ?? fly.height;
  map3d.easeTo(camera);
  map3d.transformCameraUpdate = flyHeight; // after easeTo: the end of a fit under way puts its own back
  fly.approach = ms;
  fly.busy = performance.now() + ms;
  flyGround();
}

// Paused: the relief under the runner may be loaded after the approach, which then ends at a wrong height
function flyGround() {
  clearTimeout(flyGround.later);
  if (!fly?.bar || !fly.follow || fly.playing || !map3dRelief) return;
  const ground = map3d.queryTerrainElevation(fly.now.place);
  // relief not loaded yet: 0 or null
  if (!ground || !map3d.areTilesLoaded() || fly.held || performance.now() < fly.busy) flyGround.later = setTimeout(flyGround, 200);
  else if (Math.abs(ground - map3d.getCenterElevation()) > 5) flyApproach(300, false);
}

// 2D / 3D chosen during a flyover (map3d.js)
function flyChangeView() {
  map3dApplyStyle();
  if (!map3dRelief) map3dFlat(map3d);
  flyFollow(true, 900);
}

function flyFollow(on, ms = 500) {
  fly.follow = on;
  flyButton("follow", "follow", on ? "The camera follows: click to free it" : "Follow again");
  fly.bar.querySelector(".fly-follow").setAttribute("aria-pressed", String(on));
  map3d.followed = on ? () => fly.now.place : null; // the pad and Shift + drag turn around the runner (map3dSteer)
  if (on) flyApproach(ms);
  else map3d.transformCameraUpdate = map3d.above; // freed: the height is that of the place looked at
}

// The mouse while the camera follows: a drag frees it, a turn by hand is kept, the wheel, + and − zoom on the runner.
// MapLibre gives up its own moves at each step of the camera: it is left alone while a button is held.
function flyListen(box) {
  const stop = new AbortController();
  const on = (type, f) => box.addEventListener(type, f, { capture: true, signal: stop.signal });
  const onMap = (e) => e.target.closest(".maplibregl-canvas-container");
  const zoomBy = (e, change) => {
    if (!fly.follow) return;
    e.preventDefault();
    e.stopPropagation();
    const { zoom: aimed, ...rest } = fly.arrival || {}; // an approach cut short keeps its tilt
    const from = map3d.steered?.zoom ?? (performance.now() < fly.busy ? aimed : null) ?? map3d.getZoom();
    fly.arrival = null;
    map3dSteer(map3d, { ...rest, zoom: Math.max(9, Math.min(18, from + change)) });
  };
  on("pointerdown", (e) => {
    if (e.shiftKey || e.button === 2 || e.target.closest(".map3d-pad .is-turn, .maplibregl-ctrl-compass")) fly.turning = false;
    if (e.shiftKey || e.button === 2 || e.target.closest(".map3d-pad")) fly.arrival = null; // the tilt given by hand stays
    if (onMap(e) && !e.shiftKey) fly.held = true;
  });
  const release = () => {
    if (!fly.held) return;
    fly.held = false;
    if (fly.follow) flyApproach(300, false);
  };
  ["pointerup", "pointercancel", "blur"].forEach((type) => window.addEventListener(type, release, { signal: stop.signal }));
  on("wheel", (e) => { if (onMap(e)) zoomBy(e, Math.max(-0.5, Math.min(0.5, -e.deltaY / 300))); });
  on("click", (e) => {
    if (e.target.closest(".map3d-pad")) fly.arrival = null; // keyboard
    if (e.target.closest(".maplibregl-ctrl-zoom-in")) zoomBy(e, 1);
    else if (e.target.closest(".maplibregl-ctrl-zoom-out")) zoomBy(e, -1);
    else if (e.target.closest(".maplibregl-ctrl-compass") && fly.follow) { e.stopPropagation(); map3dSteer(map3d, { bearing: 0 }); }
  });
  const free = (e) => { if (e.originalEvent) flyFollow(false); };
  map3d.on("dragstart", free);
  map3d.on("idle", flyGround);
  stop.signal.addEventListener("abort", () => { map3d.off("dragstart", free); map3d.off("idle", flyGround); });
  return stop;
}

// --- player -----------------------------------------------------------------------------------------

function flyButton(name, icon, title) {
  const b = fly.bar.querySelector(`.fly-${name}`);
  b.replaceChildren(textIcon(icon)); // icons.js
  b.title = title;
  b.setAttribute("aria-label", title);
}

function flyBar() {
  const bar = el("div", "fly-bar"); // performance.js
  bar.setAttribute("role", "group");
  bar.setAttribute("aria-label", "Flyover");
  const button = (name, action) => {
    const b = el("button", `fly-${name}`);
    b.type = "button";
    b.addEventListener("click", action);
    return b;
  };
  const range = el("input", "fly-seek");
  Object.assign(range, { type: "range", min: 0, max: 1000, step: 1, value: 0 });
  range.setAttribute("aria-label", "Position in the activity");
  range.addEventListener("input", () => {
    fly.time = (range.value / 1000) * fly.track.seconds;
    flyDraw(0);
    if (fly.follow) flyApproach(250, false); // zoom, tilt and direction stay
  });
  const speed = el("select", "fly-speed");
  speed.title = "Speed of the flyover";
  speed.setAttribute("aria-label", speed.title);
  FLY_SPEEDS.forEach((v) => speed.appendChild(new Option(`× ${v}`, v, false, v === fly.speed)));
  speed.addEventListener("change", () => { fly.speed = Number(speed.value); });
  bar.append(button("play", () => flyPlay(!fly.playing)), range, el("span", "fly-facts"), speed,
    button("follow", () => flyFollow(!fly.follow)), button("close", () => { flyStop(); map3dFrame(); }));
  return bar;
}

function flyPlay(on) {
  if (on && fly.time >= fly.track.seconds) { // played to its end: again
    fly.time = 0;
    flyDraw(0);
    flyFollow(true);
  }
  fly.playing = on;
  fly.waiting = false;
  flyButton("play", on ? "pause" : "play", on ? "Pause" : "Play");
  fly.last = performance.now();
  if (on) requestAnimationFrame(fly.step);
}

// State at fly.time: marker, part done, figures
function flyDraw(dt) {
  fly.now = fly.track.along(fly.time);
  fly.pin.setLngLat(fly.now.place);
  if (map3d.getLayer("flown")) map3d.setPaintProperty("flown", "line-gradient", flyGradient());
  const { km, altitude, bpm } = fly.now;
  const facts = [fmtKm(km), fmtClock(fly.time), altitude != null && fmtElevation(altitude), bpm != null && `${Math.round(bpm)} bpm`];
  fly.bar.querySelector(".fly-facts").replaceChildren(...facts.filter(Boolean).map((f) => el("span", null, f)));
  fly.bar.querySelector(".fly-seek").value = Math.round((fly.time / fly.track.seconds) * 1000);
  if (dt) flyCamera(dt);
}

function flyStep(own) {
  if (fly !== own || !own.playing) return; // closed, or another one started
  const now = performance.now();
  const dt = Math.min(0.1, (now - own.last) / 1000); // window left aside: no jump
  own.last = now;
  if (!map3d.getContainer().clientWidth) return void flyPlay(false); // another tab
  own.time = Math.min(own.track.seconds, own.time + dt * own.pace());
  flyDraw(dt);
  if (own.time < own.track.seconds) return void requestAnimationFrame(own.step);
  flyPlay(false);
  flyFollow(false);
  map3dFrame(1500); // the whole track at the end
}

const flyHasTrack = (id) => map3dTracks.features.some((f) => f.properties.id === id);

async function flyStart(a) {
  flyStop();
  if (!flyHasTrack(a.id)) return;
  focusActivity(a.id, true); // dashboard.js: this track alone
  const own = fly = { id: a.id, speed: 1, time: 0, height: 0, playing: false, follow: true, turning: true, held: false, busy: 0, approach: 1, from: 0, bearing: 0, waiting: true };
  let recorded = null;
  try {
    await map3dOpen();
    const res = await fetch(`/api/activities/${a.id}/playback`);
    recorded = res.ok ? await res.json() : null;
  } catch (e) { /* even speed */ }
  if (fly !== own) return;
  if (!map3d) { fly = null; return; }
  const feature = map3dTracks.features.find((f) => f.properties.id === a.id);
  own.coords = feature.geometry.coordinates;
  own.color = feature.properties.color;
  own.track = flyTrack(own.coords, recorded, a);
  own.step = () => flyStep(own);
  own.pace = () => (own.speed * own.track.seconds) / flyLength(own.track.length / 1000); // seconds of the activity in one second
  own.bar = flyBar();
  own.pin = map3dPin({ element: el("span", "fly-pin") });
  own.pin.getElement().style.setProperty("--fly-color", own.color);
  const wrap = map3d.getContainer();
  own.now = own.track.along(0);
  own.pin.setLngLat(own.now.place).addTo(map3d);
  wrap.append(own.bar);
  wrap.classList.add("is-flying");
  own.listen = flyListen(wrap);
  flyButton("close", "close", "Close the flyover");
  map3dApplyStyle(); // with the part done
  map3d.setZoomSnap(0);
  own.height = map3d.getCenterElevation();
  flyDraw(0);
  flyFollow(true, 1400);
  if (!wrap.closest(".map-card").classList.contains("is-enlarged")) wrap.scrollIntoView({ behavior: "smooth", block: "nearest" });
  const [arrived, latest] = [performance.now() + 1400, performance.now() + 5000];
  const ready = () => { // the first tiles drawn, 5 s at most
    if (fly !== own || !own.waiting) return; // closed, or play already used
    const now = performance.now();
    if (now > latest || (now > arrived && map3d.areTilesLoaded())) flyPlay(true);
    else setTimeout(ready, 100);
  };
  flyButton("play", "play", "Play");
  ready();
}

// Another activity, period or sport, or the close button: the map as it was
function flyStop() {
  if (!fly) return;
  const { pin, bar, listen } = fly;
  fly = null;
  if (!bar) return; // still loading
  pin.remove();
  bar.remove();
  listen.abort();
  map3d.getContainer().classList.remove("is-flying");
  map3d.transformCameraUpdate = map3d.above;
  map3d.followed = null;
  map3d.setZoomSnap(map3dRelief ? 0 : 1); // map3dSetRelief
  map3dApplyStyle();
}
