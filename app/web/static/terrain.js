// Terrain profile (app.terrain): what each weekday gives access to, local climbs, stairs, treadmill (Tuning tab) and
// the dated mountain trips (Calendar tab). Saved on each change; read by the trail plans.
const TR_DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];
// Icon of each means (viewBox 0 0 24 24, line style of the sport icons)
const TR_MEANS_ICONS = {
  flat: '<path d="M9 5L4 19M15 5l5 14M12 5v2.5M12 11v2.5M12 17v2"/>',
  road_hills: '<path d="M2 18c4.5 0 5.5-10 10-10s5.5 10 10 10"/>',
  nature: '<path d="M3 19l6-10 4 6 2-3 6 7z"/>',
  stairs: '<path d="M3 20h4.5v-4.5H12V11h4.5V6.5H21"/>',
  treadmill: '<circle cx="11" cy="4" r="1.8"/><path d="M3 20.5h15L20.5 8H17M10.5 8l-1 5 3 1.5v3.5M9.5 13l-1.5 3H5M7 10.5L10.5 8l3 2.5"/>',
  stair_machine: '<path d="M3 20.5h17V6h-4M4 17h4v-4h4V9h4"/>',
};
let trState = null; // { profile, default, is_default, means: [{key, label}] }

async function loadTerrain() {
  const res = await fetch("/api/terrain");
  if (!res.ok) return;
  trState = await res.json();
  trRender();
}

// Paired fields only count once complete (climb min + grade, weekend from + to, treadmill incline + decline once ticked).
// A half-filled pair is not in the saved profile: its typed values are kept as drafts across the re-render.
const TR_PAIRS = [
  { ids: ["terrain-climb-min", "terrain-climb-grade"], saved: (p) => !!p.longest_climb },
  { ids: ["terrain-weekend-lo", "terrain-weekend-hi"], saved: (p) => !!p.weekend_gain_m },
  { ids: ["terrain-incline", "terrain-decline"], saved: (p) => !!p.treadmill },
];

// {input id: typed text} of the pairs missing from `profile`; `read(id)` gives the text of an input
function trDrafts(profile, read) {
  const drafts = {};
  TR_PAIRS.filter((pair) => !pair.saved(profile)).forEach((pair) => pair.ids.forEach((id) => {
    const text = read(id);
    if (text) drafts[id] = text;
  }));
  return drafts;
}

async function trSend(method, profile, errorId = "terrain-error", keepDrafts = true) {
  const res = await fetch("/api/terrain", {
    method,
    headers: { "Content-Type": "application/json" },
    body: method === "PUT" ? JSON.stringify({ profile }) : undefined,
  });
  const msg = document.getElementById(errorId);
  if (!res.ok) {
    const err = await res.json().catch(() => ({}));
    msg.textContent = `Not saved: ${err.detail || res.status}`;
    msg.hidden = false;
    return;
  }
  msg.hidden = true;
  trState = await res.json();
  const drafts = keepDrafts ? trDrafts(trState.profile, (id) => document.getElementById(id)?.value ?? "") : {};
  trRender();
  Object.entries(drafts).forEach(([id, text]) => { document.getElementById(id).value = text; });
}

function trNum(id) {
  const v = document.getElementById(id).value.trim();
  return v === "" ? null : Number(v);
}

// profile read back from the form (the trips are kept from the state, edited through their own buttons)
function trCollect() {
  const days = {};
  TR_DAYS.forEach((_, d) => {
    days[d] = trState.means.map((m) => m.key)
      .filter((m) => document.querySelector(`#terrain-days input[data-day="${d}"][data-means="${m}"]`).checked);
  });
  const climbMin = trNum("terrain-climb-min");
  const grade = trNum("terrain-climb-grade");
  const hasTm = document.getElementById("terrain-treadmill").checked;
  const lo = trNum("terrain-weekend-lo");
  const hi = trNum("terrain-weekend-hi");
  return {
    days,
    longest_climb: climbMin != null && grade != null ? { duration_s: Math.round(climbMin * 60), grade_pct: grade } : null,
    stairs_height_m: trNum("terrain-stairs"),
    treadmill: hasTm ? { incline_max_pct: trNum("terrain-incline") ?? 15, decline_max_pct: trNum("terrain-decline") ?? 0 } : null,
    stair_machine: document.getElementById("terrain-machine").checked,
    weekend_gain_m: lo != null && hi != null ? [lo, hi] : null,
    road_hills: document.getElementById("terrain-road-hills").checked,
    trips: trState.profile.trips,
  };
}

// one row of the form: label, then its controls (inputs and unit texts)
function trRow(label, ...controls) {
  const row = el("div", "terrain-row");
  row.appendChild(el("span", "terrain-field-label", label));
  const box = el("span", "terrain-controls");
  controls.forEach((c) => box.appendChild(typeof c === "string" ? el("span", "terrain-unit", c) : c));
  row.appendChild(box);
  return row;
}

function trInput(id, value, min, max, step = "1", placeholder = "") {
  const input = document.createElement("input");
  Object.assign(input, { type: "number", id, min, max, step, placeholder });
  input.value = value ?? "";
  return input;
}

function trCheck(id, checked) {
  const input = document.createElement("input");
  Object.assign(input, { type: "checkbox", id, checked: !!checked });
  return input;
}

function trRender() {
  const p = trState.profile;
  document.getElementById("terrain-reset").hidden = trState.is_default;
  // means per weekday: one row per means, one box per day
  const table = document.getElementById("terrain-days");
  table.replaceChildren();
  const head = el("tr", "");
  head.appendChild(el("th", "", "Means"));
  TR_DAYS.forEach((d) => head.appendChild(el("th", "terrain-day", d)));
  table.appendChild(el("thead", "")).appendChild(head);
  const body = table.appendChild(el("tbody", ""));
  trState.means.forEach((m) => {
    const tr = el("tr", "");
    const name = tr.appendChild(el("td", "terrain-means", m.label));
    name.insertAdjacentHTML("afterbegin", `<svg class="sport-ico" viewBox="0 0 24 24" aria-hidden="true">${TR_MEANS_ICONS[m.key] || ""}</svg>`);
    TR_DAYS.forEach((day, d) => {
      const box = document.createElement("input");
      Object.assign(box, { type: "checkbox", checked: (p.days[d] || []).includes(m.key) });
      box.dataset.day = d;
      box.dataset.means = m.key;
      box.setAttribute("aria-label", `${m.label}, ${day}`);
      tr.appendChild(el("td", "terrain-day")).appendChild(box);
    });
    body.appendChild(tr);
  });
  // local climbs, stairs, treadmill, weekend outings
  const fields = document.getElementById("terrain-fields");
  const climb = p.longest_climb;
  const tm = p.treadmill;
  fields.replaceChildren(
    trRow("Longest climb nearby", trInput("terrain-climb-min", climb ? Math.round(climb.duration_s / 6) / 10 : null, 0.5, 240, "0.1", "min"),
      "min at", trInput("terrain-climb-grade", climb ? climb.grade_pct : null, 2, 60, "1", "%"), "%"),
    trRow("Stairs, one climb", trInput("terrain-stairs", p.stairs_height_m, 3, 500, "1", "m"), "m"),
    trRow("Treadmill", trCheck("terrain-treadmill", !!tm)),
    trRow("its max incline / decline", trInput("terrain-incline", tm ? tm.incline_max_pct : null, 0, 40, "1", "%"), "% /",
      trInput("terrain-decline", tm ? tm.decline_max_pct : null, 0, 10, "1", "%"), "%"),
    trRow("Stair machine", trCheck("terrain-machine", p.stair_machine)),
    trRow("Weekend outing D+", trInput("terrain-weekend-lo", p.weekend_gain_m ? p.weekend_gain_m[0] : null, 0, 5000, "50", "from"),
      "to", trInput("terrain-weekend-hi", p.weekend_gain_m ? p.weekend_gain_m[1] : null, 0, 5000, "50", "to"), "m"),
    trRow("Hill sessions on road hills", trCheck("terrain-road-hills", p.road_hills)),
  );
  trRenderTrips();
}

// Calendar tab: dated mountain trips and shock weekends
function trRenderTrips() {
  const p = trState.profile;
  const list = document.getElementById("terrain-trips");
  list.replaceChildren();
  if (!p.trips.length) list.appendChild(el("li", "event-empty", "No mountain trip planned."));
  p.trips.forEach((t, i) => {
    const li = el("li", "event-item");
    li.append(el("strong", "", t.place || "Mountain trip"),
      el("span", "event-meta", `${trDate(t.start)} · ${t.days} day${t.days > 1 ? "s" : ""} · D+ ${fmtElevation(t.gain_m)}`));
    const del = el("button", "wk-secondary event-del", "×");
    del.type = "button";
    del.title = "Remove this trip";
    del.addEventListener("click", () => trSend("PUT", { ...p, trips: p.trips.filter((_, k) => k !== i) }, "trips-error"));
    li.appendChild(del);
    list.appendChild(li);
  });
}

function trDate(iso) {
  return new Date(`${iso}T00:00:00`).toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" });
}

document.getElementById("terrain-card").addEventListener("change", (e) => {
  if (!trState) return;
  trSend("PUT", trCollect());
});
// "Defaults": nature terrain every day; the dated trips are races-side objectives and stay
document.getElementById("terrain-reset").addEventListener("click", () => trSend("PUT", { ...trState.default, trips: trState.profile.trips }, "terrain-error", false));
document.getElementById("trips-terrain-link").addEventListener("click", (e) => {
  e.preventDefault();
  openTab("tuning");
});
document.getElementById("terrain-trip-form").addEventListener("submit", (e) => {
  e.preventDefault();
  const trip = { start: document.getElementById("trip-start").value, days: Number(document.getElementById("trip-days").value || 1),
    place: document.getElementById("trip-place").value, gain_m: Number(document.getElementById("trip-gain").value || 0) };
  trSend("PUT", { ...trState.profile, trips: [...trState.profile.trips, trip] }, "trips-error");
  e.target.reset();
});
