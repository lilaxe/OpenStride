// Passport of a track (Map tab): an image to share, two cards side by side. Front: view of the relief or a photo,
// distance, D+, D− and the shape of the profile. Back: map with the track, GPS of the start and of the finish.
// No text, except the credit that the licence of the map asks for.
// Its colours are fixed: the image leaves the application, it is the same whatever the theme.

const PP_CARD = { w: 1080, h: 1440, gap: 56, radius: 64 };
const PP_INK = "#16201c"; /* fixed: image to share */
const PP_TRACK = "#f0561d"; /* fixed: image to share */
const PP_TRACK_LIGHT = "#f58a5f"; /* fixed: image to share, foot of the profile */
const PP_PAPER = "#ffffff"; /* fixed: image to share */
const PP_TABLE = "#dfe3dc"; /* fixed: image to share, under the cards */
const PP_BLANK = "#eef0ec"; /* fixed: image to share, map without tile */
const PP_GREY = "#808080"; /* fixed: grey level of the map */
const PP_MARK = "#ffdf4d"; /* fixed: image to share */
const PP_IMAGES = { aerial: "Aerial view", relief: "Relief of the map", photo: "My photo" };

let ppImage = "aerial";
let ppPhoto = null;
let ppTurn = 0; // drawing in progress: an older one stops

// --- drawing helpers ------------------------------------------------------------------------------------------------------

function ppRound(c, x, y, w, h, r) {
  c.beginPath();
  c.roundRect(x, y, w, h, r);
}

// Icon of icons.js, `size` px wide
function ppIcon(c, key, x, y, size, color, width = 2) {
  c.save();
  c.translate(x, y);
  c.scale(size / 24, size / 24);
  c.strokeStyle = color;
  c.lineWidth = width;
  c.lineCap = c.lineJoin = "round";
  const svg = new DOMParser().parseFromString(`<svg xmlns="http://www.w3.org/2000/svg">${ICON_PATHS[key]}</svg>`, "image/svg+xml");
  svg.querySelectorAll("path").forEach((p) => c.stroke(new Path2D(p.getAttribute("d"))));
  svg.querySelectorAll("circle").forEach((p) => {
    c.beginPath();
    c.arc(+p.getAttribute("cx"), +p.getAttribute("cy"), +p.getAttribute("r"), 0, 2 * Math.PI);
    c.stroke();
  });
  c.restore();
}

function ppText(c, text, x, y, size, { weight = 600, color = PP_INK, align = "left" } = {}) {
  c.font = `${weight} ${size}px Inter, "Segoe UI", system-ui, sans-serif`;
  c.fillStyle = color;
  c.textAlign = align;
  c.textBaseline = "alphabetic";
  c.fillText(text, x, y);
  return c.measureText(text).width;
}

// The image over the whole rectangle, cut on its longer side
function ppCover(c, image, x, y, w, h) {
  const k = Math.max(w / image.width, h / image.height);
  c.drawImage(image, x + (w - image.width * k) / 2, y + (h - image.height * k) / 2, image.width * k, image.height * k);
}

// Same marks as on the map: a ring for the start, a chequered disc for the finish
function ppMark(c, kind, x, y, r) {
  const disc = (radius, color) => { c.beginPath(); c.arc(x, y, radius, 0, 2 * Math.PI); c.fillStyle = color; c.fill(); };
  disc(r * 1.22, PP_PAPER);
  disc(r, PP_INK);
  if (kind === "start") return disc(r * 0.46, PP_PAPER);
  const s = r * 0.42;
  c.fillStyle = PP_PAPER;
  c.fillRect(x, y - s, s, s);
  c.fillRect(x - s, y, s, s);
  return undefined;
}

// --- map of the back --------------------------------------------------------------------------------------------------------

function ppWorld(lat, lng) { // position on the world map, 256 px wide at zoom 0
  const s = Math.sin((lat * Math.PI) / 180);
  return [((lng + 180) / 360) * 256, (0.5 - Math.log((1 + s) / (1 - s)) / (4 * Math.PI)) * 256];
}

function ppLoad(url) {
  return new Promise((resolve) => {
    const image = new Image();
    image.onload = () => resolve(image);
    image.onerror = () => resolve(null); // no tile there: the paper is seen
    image.src = url;
  });
}

// Grey map framed on the track, in the rectangle x, y, w, h
async function ppMap(c, x, y, w, h) {
  const base = MAP3D_BASES[map3dBaseKey()];
  const track = mp.legs.flatMap((leg) => leg.track).map(([lat, lng]) => ppWorld(lat, lng));
  const range = (k) => track.reduce(([a, b], p) => [Math.min(a, p[k]), Math.max(b, p[k])], [Infinity, -Infinity]);
  const [[x0, x1], [y0, y1]] = [range(0), range(1)];
  const pad = 130;
  const fit = Math.min((w - 2 * pad) / Math.max(x1 - x0, 1e-6), (h - 2 * pad) / Math.max(y1 - y0, 1e-6)); // px per world px
  const zoom = Math.max(0, Math.min(Math.floor(Math.log2(fit / 1.2)), base.maxzoom, 16));
  const k = Math.min(fit / 2 ** zoom, 3); // size of a tile pixel: 1.2 to 2.4, so that a small copy still reads
  const at = ([px, py]) => [x + w / 2 + (px - (x0 + x1) / 2) * 2 ** zoom * k, y + h / 2 + (py - (y0 + y1) / 2) * 2 ** zoom * k];
  const size = 256 * k;
  const [ox, oy] = at([0, 0]);
  const tiles = [];
  for (let tx = Math.floor((x - ox) / size); ox + tx * size < x + w; tx += 1) {
    for (let ty = Math.floor((y - oy) / size); oy + ty * size < y + h; ty += 1) {
      tiles.push(ppLoad(`/api/tiles/layer/${base.layer}/${zoom}/${tx}/${ty}`).then((image) => ({ image, tx, ty })));
    }
  }
  const loaded = await Promise.all(tiles);
  c.save();
  ppRound(c, x, y, w, h, 34);
  c.clip();
  c.fillStyle = PP_BLANK;
  c.fillRect(x, y, w, h);
  loaded.filter((t) => t.image).forEach((t) => c.drawImage(t.image, ox + t.tx * size, oy + t.ty * size, size + 0.6, size + 0.6));
  c.globalCompositeOperation = "saturation"; // to grey
  c.fillStyle = PP_GREY;
  c.fillRect(x, y, w, h);
  c.globalCompositeOperation = "source-over";
  c.fillStyle = "rgba(255, 255, 255, 0.38)"; // lighter: the track first
  c.fillRect(x, y, w, h);
  const line = (width, color) => {
    c.beginPath();
    track.forEach((p, i) => (i ? c.lineTo(...at(p)) : c.moveTo(...at(p))));
    c.lineWidth = width;
    c.strokeStyle = color;
    c.lineJoin = c.lineCap = "round";
    c.stroke();
  };
  line(20, PP_PAPER);
  line(11, PP_TRACK);
  if (!mpLoop()) ppMark(c, "finish", ...at(track[track.length - 1]), 25);
  ppMark(c, "start", ...at(track[0]), 25);
  ppCredit(c, base.credit, x + w, y + h);
  c.restore();
}

// Credit of a map, asked for by its licence: small, in the corner of the image that ends at x, y
function ppCredit(c, text, x, y) {
  c.font = '500 17px Inter, "Segoe UI", sans-serif';
  const width = c.measureText(text).width + 24;
  c.fillStyle = "rgba(255, 255, 255, 0.8)";
  c.fillRect(x - width, y - 30, width, 30);
  ppText(c, text, x - 12, y - 10, 17, { weight: 500, align: "right" });
}

// --- image of the front ---------------------------------------------------------------------------------------------------------

// View of the relief with the track, drawn by a map of its own, out of the page
async function ppRelief(aerial, w, h) {
  await map3dLoadLib();
  const box = el("div", "pp-offscreen");
  box.style.width = `${w / 2}px`;
  box.style.height = `${h / 2}px`;
  document.body.appendChild(box);
  const key = aerial ? "ign-ortho" : map3dBaseKey();
  const style = map3dStyle(key, { type: "FeatureCollection", features: mp.legs.map((leg) => ({
    type: "Feature", properties: { color: PP_TRACK },
    geometry: { type: "LineString", coordinates: leg.track.map(([lat, lng]) => [lng, lat]) },
  })) });
  style.layers.find((l) => l.id === "base").paint = MAP3D_BASES[key].paint || {}; // never dimmed by a dark theme
  const wide = { "tracks-shadow": 16, "tracks-casing": 11, tracks: 6.5 }; // read on a phone
  style.layers.forEach((l) => { if (wide[l.id]) l.paint["line-width"] = wide[l.id]; });
  const bounds = mpBounds();
  const center = [(bounds[0][0] + bounds[1][0]) / 2, (bounds[0][1] + bounds[1][1]) / 2];
  const m = new maplibregl.Map({ container: box, style, center, zoom: 8, pixelRatio: 2, interactive: false, maxPitch: 80, fadeDuration: 0,
    attributionControl: false, centerClampedToGround: false, canvasContextAttributes: { preserveDrawingBuffer: true, antialias: true } });
  const idle = () => new Promise((resolve) => { m.once("idle", resolve); setTimeout(resolve, 12000); m.triggerRepaint(); });
  try {
    await idle();
    m.setSourceTileLodParams(1, 6, "base"); // same photos near and far: their colours change with the zoom level
    const elevation = await map3dHeight(center); // see map3dFit
    m.jumpTo({ center, elevation, zoom: Math.min(m.cameraForBounds(bounds, { padding: 60 }).zoom, 15), pitch: 58 });
    await idle();
    for (let i = 0; i < 2; i += 1) { // framed on the track as it is seen, relief included
      ppFrame(m, w / 2, h / 2, elevation);
      await idle();
    }
    for (let i = 0; i < 3 && ppEmpty(m.getCanvas()); i += 1) { // still behind a slope: from further away
      m.jumpTo({ elevation, zoom: m.getZoom() - 1 });
      await idle();
    }
    return await createImageBitmap(m.getCanvas());
  } finally {
    m.remove();
    box.remove();
  }
}

// Nothing drawn at the middle of the image
function ppEmpty(canvas) {
  const c = Object.assign(document.createElement("canvas"), { width: 9, height: 9 }).getContext("2d");
  c.drawImage(canvas, 0, 0, 9, 9);
  return c.getImageData(4, 4, 1, 1).data[3] === 0;
}

// Camera moved so that the track takes the middle of the view
function ppFrame(m, w, h, elevation) {
  const seen = mp.legs.flatMap((leg) => leg.track).filter((_, i, all) => i % Math.ceil(all.length / 300) === 0).map(([lat, lng]) => m.project([lng, lat]));
  const range = (key) => seen.reduce(([a, b], p) => [Math.min(a, p[key]), Math.max(b, p[key])], [Infinity, -Infinity]);
  const [[x0, x1], [y0, y1]] = [range("x"), range("y")];
  const grow = Math.log2(Math.min((0.74 * w) / Math.max(x1 - x0, 1), (0.6 * h) / Math.max(y1 - y0, 1)));
  m.panBy([(x0 + x1) / 2 - w / 2, (y0 + y1) / 2 - h * 0.54], { duration: 0 });
  m.jumpTo({ elevation, zoom: Math.min(m.getZoom() + Math.max(-1, Math.min(grow, 1)), 15.5) });
}

function ppProfile(c, x, y, w, h) {
  const rows = mp.figures.profile;
  if (!rows.length) return;
  const low = mp.figures.lowest_m;
  const span = Math.max(mp.figures.highest_m - low, 60); // a flat track stays flat
  const end = rows[rows.length - 1][0] || 1;
  const px = (r) => [x + (r[0] / end) * w, y + h - 34 - ((r[1] - low) / span) * (h - 44)];
  const fill = c.createLinearGradient(0, y, 0, y + h);
  fill.addColorStop(0, PP_TRACK);
  fill.addColorStop(1, PP_TRACK_LIGHT);
  c.beginPath();
  c.moveTo(x, y + h);
  rows.forEach((r) => c.lineTo(...px(r)));
  c.lineTo(x + w, y + h);
  c.fillStyle = fill;
  c.fill();
}

function ppGps({ lat, lng }) {
  return `${Math.abs(lat).toFixed(5)}° ${lat < 0 ? "S" : "N"}, ${Math.abs(lng).toFixed(5)}° ${lng < 0 ? "W" : "E"}`;
}

// The two cards on a new canvas; null when another drawing was asked for meanwhile
async function ppDraw() {
  const turn = ++ppTurn;
  const { w, h, gap, radius } = PP_CARD;
  const canvas = document.createElement("canvas");
  canvas.width = 2 * w + 3 * gap;
  canvas.height = h + 2 * gap;
  const c = canvas.getContext("2d");
  await Promise.all([600, 700].map((weight) => document.fonts.load(`${weight} 40px Inter`)));
  const image = ppImage === "photo" ? ppPhoto : await ppRelief(ppImage === "aerial", w, 860).catch(() => null);
  if (turn !== ppTurn) return null;
  c.fillStyle = PP_TABLE;
  c.fillRect(0, 0, canvas.width, canvas.height);
  const card = (x) => {
    c.save();
    c.shadowColor = "rgba(22, 32, 28, 0.28)";
    c.shadowBlur = 40;
    c.shadowOffsetY = 12;
    ppRound(c, x, gap, w, h, radius);
    c.fillStyle = PP_PAPER;
    c.fill();
    c.restore();
  };

  // front
  card(gap);
  c.save();
  ppRound(c, gap, gap, w, h, radius);
  c.clip();
  if (image) {
    ppCover(c, image, gap, gap, w, 860);
    if (ppImage !== "photo") ppCredit(c, `${MAP3D_BASES[ppImage === "aerial" ? "ign-ortho" : map3dBaseKey()].credit} · Elevation: Mapzen Terrarium`, gap + w, gap + 860);
  }
  else {
    c.fillStyle = PP_TABLE;
    c.fillRect(gap, gap, w, 860);
  }
  ppProfile(c, gap, gap + 1180, w, 260);
  const pill = (x, icon, color) => {
    ppRound(c, x, gap + 48, 132, 88, 44);
    c.fillStyle = color;
    c.fill();
    c.strokeStyle = PP_INK;
    c.lineWidth = 5;
    c.stroke();
    ppIcon(c, icon, x + 38, gap + 64, 56, PP_INK, 2.2);
  };
  pill(gap + 48, mpBike() ? "ride" : mp.activity, PP_MARK);
  pill(gap + 196, mpLoop() ? "loop" : "route", PP_TRACK);
  const f = mp.figures;
  ppIcon(c, "span", gap + 52, gap + 968, 84, PP_INK, 2);
  const number = ppText(c, String(Number(f.distance_km.toFixed(1))), gap + 158, gap + 1062, 148, { weight: 700 });
  ppText(c, "km", gap + 158 + number + 18, gap + 1062, 60);
  [["up", f.elevation_gain_m, 988], ["down", f.elevation_loss_m, 1080]].forEach(([icon, value, y]) => {
    if (value == null) return;
    const text = fmtElevation(value);
    c.font = "700 66px Inter, sans-serif";
    ppIcon(c, icon, gap + w - 60 - c.measureText(text).width - 74, gap + y - 54, 60, PP_INK, 2.4);
    ppText(c, text, gap + w - 60, gap + y, 66, { weight: 700, align: "right" });
  });
  c.restore();

  // back
  const x = 2 * gap + w;
  card(x);
  await ppMap(c, x + 40, gap + 40, w - 80, h - (mpLoop() ? 200 : 290));
  const rows = mpLoop() ? [["start", mp.points[0]]] : [["start", mp.points[0]], ["finish", mp.points[mp.points.length - 1]]];
  rows.forEach(([kind, point], i) => {
    const y = gap + h - 80 - (rows.length - 1 - i) * 92;
    ppMark(c, kind, x + 92, y, 26);
    ppText(c, ppGps(point), x + 150, y + 17, 48);
  });
  return turn === ppTurn ? canvas : null;
}

// --- window ----------------------------------------------------------------------------------------------------------------------

async function ppRefresh() {
  const box = mpEl("pp-preview");
  box.classList.add("is-waiting");
  document.querySelectorAll("#pp-image button").forEach((b) => {
    b.classList.toggle("active", b.dataset.image === ppImage);
    b.setAttribute("aria-pressed", String(b.dataset.image === ppImage));
  });
  ["pp-save", "pp-copy"].forEach((id) => { mpEl(id).disabled = true; });
  const canvas = await ppDraw();
  if (!canvas) return;
  canvas.setAttribute("role", "img");
  canvas.setAttribute("aria-label", "Passport of the track, front and back");
  box.replaceChildren(canvas);
  box.classList.remove("is-waiting");
  ["pp-save", "pp-copy"].forEach((id) => { mpEl(id).disabled = false; });
}

function ppBlob() {
  return new Promise((resolve) => mpEl("pp-preview").querySelector("canvas").toBlob(resolve, "image/png"));
}

async function ppSave() {
  const url = URL.createObjectURL(await ppBlob());
  const a = el("a");
  a.href = url;
  a.download = `${mpFileName()} passport.png`;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

async function ppCopy() {
  const b = mpEl("pp-copy");
  try {
    await navigator.clipboard.write([new ClipboardItem({ "image/png": ppBlob() })]);
    b.textContent = "Copied";
  } catch (e) {
    b.textContent = "Not copied: save it";
  }
  setTimeout(() => { b.textContent = "Copy"; }, 2500);
}

function ppOpen() {
  mpEl("pp-preview").replaceChildren();
  mpEl("mp-passport-dialog").showModal();
  ppRefresh();
}

mpEl("mp-passport").addEventListener("click", ppOpen);
mpEl("pp-image").append(...Object.entries(PP_IMAGES).map(([key, label]) => {
  const b = el("button", "mode-btn", label);
  b.type = "button";
  b.dataset.image = key;
  b.addEventListener("click", () => {
    if (key === "photo") return mpEl("pp-photo").click(); // chosen again each time
    ppImage = key;
    return ppRefresh();
  });
  return b;
}));
mpEl("pp-photo").addEventListener("change", async (e) => {
  const file = e.target.files[0];
  e.target.value = "";
  if (!file) return;
  const photo = await createImageBitmap(file).catch(() => null);
  if (!photo) return void appAlert("This image cannot be read: choose a .jpg, .png or .webp file.");
  ppPhoto = photo;
  ppImage = "photo";
  ppRefresh();
});
mpEl("pp-save").addEventListener("click", ppSave);
mpEl("pp-copy").addEventListener("click", ppCopy);
mpEl("pp-close").addEventListener("click", () => mpEl("mp-passport-dialog").close());
mpEl("mp-passport-dialog").addEventListener("click", (e) => { if (e.target === e.currentTarget) e.currentTarget.close(); });
mpEl("mp-passport-dialog").addEventListener("close", () => { ppTurn += 1; });
