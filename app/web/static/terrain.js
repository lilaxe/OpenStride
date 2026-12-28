// Terrain profile (app.terrain): the places to climb and their weekdays, whether they are enough for a trail race
// (Tuning tab), and the dated mountain trips (Calendar tab). Saved on each change; read by the trail plans.
const TR_DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];
// Icon of each means (viewBox 0 0 24 24, line style of the sport icons)
const TR_MEANS_ICONS = {
  // one slope and an up / down arrow; several peaks and a path
  road_hills: '<path d="M2 20L14.5 6v14z"/><path d="M20 6v14M17.8 8.4L20 6l2.2 2.4M17.8 17.6L20 20l2.2-2.4"/>',
  nature: '<path d="M2 12l5-8 4 6 3-4.5 6 6.5"/><path d="M3 20c3-4 5 1 8.5-1.5S18 17 21 19.5"/>',
  stairs: '<path d="M3 20h4.5v-4.5H12V11h4.5V6.5H21"/>',
  treadmill: '<circle cx="11" cy="4" r="1.8"/><path d="M3 20.5h15L20.5 8H17M10.5 8l-1 5 3 1.5v3.5M9.5 13l-1.5 3H5M7 10.5L10.5 8l3 2.5"/>',
  stair_machine: '<path d="M3 20.5h17V6h-4M4 17h4v-4h4V9h4"/>',
};
let trState = null; // { profile, default, is_default, means: [{key, label}], scenarios, assumed }

async function loadTerrain() {
  const res = await fetch("/api/terrain");
  if (!res.ok) return;
  trState = await res.json();
  trRender();
}

async function trSend(method, profile, errorId = "terrain-error") {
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
  trRender();
}

function trNum(id) {
  const v = document.getElementById(id).value.trim();
  return v === "" ? null : Number(v);
}

// Size of one climb of a place and most D+ of one run there: field ids, bounds, unit
const TR_SIZE = { nature: ["terrain-climb-nature", 5, 3000, "m"], road_hills: ["terrain-climb-hill", 5, 3000, "m"],
  stairs: ["terrain-stairs", 3, 500, "m"], treadmill: ["terrain-incline", 0, 40, "%"] };
const TR_MOST = { nature: "terrain-most-nature", road_hills: "terrain-most-hill", stairs: "terrain-most-stairs" };
// what the plan does there: each place has its role, one more never takes from another
const TR_HINTS = { nature: "long run, easy runs, reps", road_hills: "long run, reps", stairs: "reps, or replaces an easy run",
  treadmill: "reps, or replaces an easy run", stair_machine: "reps, or replaces strength" };

// profile read back from the form (the trips are kept from the state, edited through their own buttons)
function trCollect() {
  const days = {};
  TR_DAYS.forEach((_, d) => {
    days[d] = trState.means.map((m) => m.key)
      .filter((m) => document.querySelector(`#terrain-days input[data-day="${d}"][data-means="${m}"]`).checked);
  });
  const incline = trNum("terrain-incline");
  return {
    scenario: trState.profile.scenario,
    days,
    climb_m: { nature: trNum("terrain-climb-nature"), road_hills: trNum("terrain-climb-hill") },
    outing_m: Object.fromEntries(Object.entries(TR_MOST).map(([m, id]) => [m, trNum(id)])),
    stairs_height_m: trNum("terrain-stairs"),
    treadmill: incline != null ? { incline_max_pct: incline } : null,
    trips: trState.profile.trips,
  };
}

function trInput(id, value, min, max, placeholder, label) {
  const input = document.createElement("input");
  Object.assign(input, { type: "number", id, min, max, step: "1", placeholder });
  input.setAttribute("aria-label", label);
  input.value = value ?? "";
  return input;
}

function trScenarios() {
  const p = trState.profile;
  document.getElementById("terrain-scenarios").replaceChildren(...trState.scenarios.map((s) => {
    const b = el("button", "terrain-scenario");
    b.type = "button";
    b.setAttribute("aria-pressed", String(p.scenario === s.key));
    b.textContent = s.label;
    b.title = s.hint[0].toUpperCase() + s.hint.slice(1);
    b.addEventListener("click", async () => {
      const own = !trState.is_default && !trState.scenarios.some((o) => JSON.stringify(o.days) === JSON.stringify(p.days));
      if (own && !await appConfirm(`Replace the days you ticked with those of "${s.label}"? The sizes of your places stay.`, { title: s.label, ok: "Replace" })) return;
      trSend("PUT", { ...trCollect(), scenario: s.key, days: s.days });
    });
    return b;
  }));
}

function trRender() {
  const p = trState.profile;
  const { assumed } = trState;
  document.getElementById("terrain-reset").hidden = trState.is_default;
  trScenarios();
  // one row per place: its days, the size of one climb, the most D+ of one run
  const size = { nature: p.climb_m.nature, road_hills: p.climb_m.road_hills, stairs: p.stairs_height_m, treadmill: p.treadmill?.incline_max_pct };
  const usual = { nature: "?", road_hills: assumed.road_hills_m, stairs: assumed.stairs_m, treadmill: 15 };
  const table = document.getElementById("terrain-days");
  const head = el("tr");
  ["Place", ...TR_DAYS, "One climb", "Most in a run"].forEach((t, i) => head.appendChild(el("th", i && i < 8 ? "terrain-day" : i ? "terrain-size" : null, t)));
  const body = el("tbody");
  trState.means.forEach((m) => {
    const tr = el("tr");
    const name = tr.appendChild(el("td")).appendChild(el("span", "terrain-means"));
    name.innerHTML = `<svg class="sport-ico" viewBox="0 0 24 24" aria-hidden="true">${TR_MEANS_ICONS[m.key]}</svg>`;
    const text = name.appendChild(el("span", null, m.label));
    if (TR_HINTS[m.key]) text.appendChild(el("small", null, TR_HINTS[m.key]));
    const used = TR_DAYS.some((_, d) => (p.days[d] || []).includes(m.key));
    tr.classList.toggle("is-unused", !used);
    TR_DAYS.forEach((day, d) => {
      const box = document.createElement("input");
      Object.assign(box, { type: "checkbox", checked: (p.days[d] || []).includes(m.key) });
      box.dataset.day = d;
      box.dataset.means = m.key;
      box.setAttribute("aria-label", `${m.label}, ${day}`);
      tr.appendChild(el("td", "terrain-day")).appendChild(box);
    });
    const cell = (input, unit) => {
      const td = tr.appendChild(el("td", "terrain-size"));
      if (input) td.append(input, el("span", "terrain-unit", unit));
    };
    const [id, min, max, unit] = TR_SIZE[m.key] || [];
    cell(id && trInput(id, size[m.key], min, max, String(usual[m.key]), `${m.label}: ${unit === "%" ? "max incline" : "one climb"}`), unit);
    const most = TR_MOST[m.key];
    cell(most && trInput(most, p.outing_m[m.key], 0, 5000, m.key === "nature" ? "any" : String(assumed.repeats * (size[m.key] || usual[m.key])),
      `${m.label}: most D+ in a run`), "m");
    body.appendChild(tr);
  });
  const thead = el("thead");
  thead.appendChild(head);
  table.replaceChildren(thead, body);
  trRenderTrips();
  trReachWhenSeen();
}

// Weekly D+ the terrain allows (app/plan/terrain_reach.py): five plans are generated, so only once the card is on screen, then after
// each change of the terrain or of the runs a week (null: those of the latest saved trail plan)
let trReachWatch = null;
let trReachRace = null; // id of the race chosen, null: the next one

function trReachWhenSeen() {
  trReachWatch?.disconnect();
  trReachWatch = new IntersectionObserver((entries, watch) => {
    if (!entries.some((e) => e.isIntersecting)) return;
    watch.disconnect();
    trReachLoad();
  });
  trReachWatch.observe(document.getElementById("terrain-card"));
}

async function trReachLoad() {
  const box = document.getElementById("terrain-reach");
  const state = () => JSON.stringify([trState.profile, trReachRace]);
  const asked = state();
  const stale = (on) => ["terrain-reach", "terrain-detail"].forEach((id) => document.getElementById(id).classList.toggle("is-stale", on));
  stale(true);
  const read = (url) => fetch(url).then((res) => (res.ok ? res.json() : null)).catch(() => null); // null: hidden below
  const query = new URLSearchParams(trReachRace ? { race: trReachRace } : {});
  const [plans, data] = [await read("/api/terrain/plans"), await read(`/api/terrain/reach?${query}`)];
  if (asked !== state()) return; // changed meanwhile: another request is under way
  stale(false);
  box.hidden = !data;
  if (!data) document.getElementById("terrain-detail").hidden = true;
  if (data) trRenderReach(data);
  document.getElementById("terrain-plans").replaceChildren(...(trState.is_default ? [] : plans || []).map(trPlanEffect)); // not described: nothing to compare
}

// Saved plan built with another terrain: what the new one changes, and the way to its preview
function trPlanEffect(p) {
  const row = el("div", "plan-swap plan-follow");
  const known = p.before_m != null && p.after_m != null;
  const gain = !known ? "" : p.before_m === p.after_m ? `, same D+ a week (${fmtElevation(p.after_m)})`
    : `, D+ a week from ${fmtElevation(p.before_m)} to ${fmtElevation(p.after_m)}`;
  const text = el("span");
  text.append(el("strong", null, p.name), ` is unchanged for now. With this terrain, ${p.sessions_changed} workout${p.sessions_changed === 1 ? "" : "s"} would change${gain}.`);
  const open = el("button", "plan-action-btn", "Preview in Plan");
  open.type = "button";
  open.addEventListener("click", () => planOpenPreview(p.id)); // plan_edit.js
  row.append(text, open);
  return row;
}

const TR_NO_REACH = { terrain: "Pick a preset or tick your days to see it.", close: "Too close: no build or specific week left to place D+ in.", no_plan: "No plan yet: runs with heart rate or a race time in the Calendar tab are needed." };
const TR_CASES = { mine: "Your places", stairs: "Stairs", stair_machine: "Stair machine", treadmill: "Treadmill", gym: "Both machines" };
// Outdoor places ticked; "" without any
function trOutdoors() {
  const on = Object.entries({ nature: "Loop", road_hills: "Hill" }).filter(([m]) => Object.values(trState.profile.days).some((means) => means.includes(m))).map(([, name]) => name);
  return on.length ? `${on.join(" and ").replace("and H", "and h")} only` : "";
}
const trCaseName = (c) => (c.case === "terrain" ? trOutdoors() : TR_CASES[c.case]);
const TR_ADDS = { stairs: ["stairs"], stair_machine: ["stair_machine"], treadmill: ["treadmill"], gym: ["stair_machine", "treadmill"] }; // places of each case
const TR_WITH = { stairs: "stairs", stair_machine: "a stair machine", treadmill: "a treadmill", gym: "both machines" };
const trPct = (share) => Math.floor(share * 100 + 1e-6); // never rounded up to the target

// What the added places do in this plan: read in its sessions
function trRole(c) {
  if (c.case === "gym") return ""; // told by the two rows above
  const at = (kind) => (c.parts.find((p) => p.kind === kind)?.places || {});
  const does = (kind) => (TR_ADDS[c.case] || []).some((p) => at(kind)[p]);
  const roles = [does("strength") && "strength", does("easy") && "an easy run"].filter(Boolean);
  return roles.length ? `replaces ${roles.join(" and ")}` : does("workout") ? "in climb workouts" : "";
}
const TR_PLACES = { nature: "hilly loop", road_hills: "one hill", stairs: "stairs", stair_machine: "stair machine", treadmill: "treadmill", trip: "mountain trip" };
const TR_ON = { nature: "on a hilly loop", road_hills: "on one hill, up and down", stairs: "on stairs", stair_machine: "on a stair machine", treadmill: "on a treadmill", trip: "on a mountain trip" };
// Sessions that climb (app/plan/urban.py placed_parts), in the order of the bars: neighbours told apart in every colour set,
// colour-blind too. Colours: style.css .tr-<part>. "circuit": strength without stairs, not D+
const TR_PARTS = { long: "Long run", workout: "Climb workouts", easy: "Easy runs", strength: "Stair machine", circuit: "Strength (not D+)" };

// Strength only stands for D+ the runs do not place; a few metres (core work) are left out
const trStrength = (c, target) => (c.strength_m < target * 0.02 ? 0 : Math.min(c.strength_m, Math.max(target - c.placed_m, 0)));

// Parts of the bar of a case: [part, metres]
const trSegments = (c, target) => [...Object.keys(TR_PARTS).flatMap((k) => c.parts.filter((p) => p.kind === k).map((p) => [k, p.gain_m])), ["circuit", trStrength(c, target)]]
  .filter(([, m]) => m > 0);

// Long runs held by the "Most in a run" of their place: said with its figure when they all climb in one place
function trLimitText(c) {
  const places = Object.keys(c.parts.find((p) => p.kind === "long")?.places || {}).filter((p) => p !== "trip");
  const [place] = places;
  const own = trState.profile.outing_m[place];
  const { assumed, profile } = trState;
  const climb = { road_hills: profile.climb_m.road_hills || assumed.road_hills_m, stairs: profile.stairs_height_m || assumed.stairs_m }[place];
  const most = places.length > 1 ? null : own ?? (climb ? assumed.repeats * climb : null);
  const held = `${c.limited === c.weeks ? "Every week" : `In ${c.limited} of ${c.weeks} weeks`}, "Most in a run" stops the long run`;
  const why = own == null ? ` (${assumed.repeats} climbs, assumed)` : "";
  return `${held}${most ? ` at ${fmtElevation(most)}${why}` : ""}. If you can climb more there, raise it in the table.`;
}

// Detail of a bar, on hover or click
function trReachDetail(c, target) {
  const box = el("div", "terrain-split");
  const list = el("div", "terrain-split-list");
  const line = (part, label, note, gain) => {
    const name = el("span", null, label);
    if (note) name.appendChild(el("small", null, note));
    list.append(el("i", `tr-${part}`), name, el("strong", null, fmtElevation(gain)));
  };
  trSegments(c, target).forEach(([k, m]) => {
    const places = Object.entries(c.parts.find((p) => p.kind === k)?.places || {}).filter(([, gain]) => gain);
    const where = places.map(([p, gain]) => (places.length > 1 ? `${TR_PLACES[p]} ${fmtElevation(gain)}` : TR_ON[p])).join(", ");
    line(k, TR_PARTS[k], k === "circuit" ? "same effort for the legs" : k === "strength" ? "in place of leg strength" : where, m);
  });
  if (c.placed_m < target) line("missing", "Missing", "to reach the target, strength not counted", target - c.placed_m);
  box.append(el("span", "ib-title", TR_ADDS[c.case] ? `Your places and ${TR_WITH[c.case]}` : trCaseName(c)), el("p", null, `${fmtElevation(c.placed_m)} a week, target ${fmtElevation(target)}`), list);
  if (c.limited) box.appendChild(el("p", null, trLimitText(c)));
  return box;
}

// One row per case, all on the same scale: D+ placed by session, strength (hatched: it is not D+), then the empty rest up to
// the target. `top`: D+ at the right end
function trReachBar(c, top, target) {
  const row = el("button", "terrain-bar");
  row.type = "button";
  const at = (m) => `${(m / top) * 100}%`;
  const track = el("span", "terrain-track");
  track.appendChild(el("span", "terrain-asked")).style.width = at(target);
  const stack = track.appendChild(el("span", "terrain-stack"));
  trSegments(c, target).forEach(([part, m]) => {
    stack.appendChild(el("i", `tr-${part}`)).style.width = at(m);
  });
  const name = el("span", "terrain-bar-name", trCaseName(c));
  if (trRole(c)) name.appendChild(el("small", null, trRole(c)));
  row.append(name, track, el("strong", "terrain-bar-total", fmtElevation(c.placed_m)),
    el("span", `terrain-bar-share${c.share >= 1 ? " is-enough" : ""}`, `${trPct(c.share)} %`));
  tipSetRich(row, () => trReachDetail(c, target)); // tooltip.js
  row.addEventListener("click", () => { // pressing the mouse closes the bubble; also opens it from the keyboard
    const { left, width } = track.getBoundingClientRect();
    row.dispatchEvent(new MouseEvent("mouseover", { bubbles: true, clientX: left + width / 4 }));
  });
  return row;
}

// Target of the race, from which the terrain is enough, across the bars (their figures are at the right: no scale)
function trReachTarget(target, top, rows, race) {
  const plot = el("div", "terrain-scale");
  plot.style.gridRow = `1 / span ${rows}`;
  const line = plot.appendChild(el("span", "terrain-enough"));
  line.style.left = `${(target / top) * 100}%`;
  const name = race.name.length > 28 ? `${race.name.slice(0, 27).trim()}…` : race.name;
  line.appendChild(el("span", null, `Target for ${name}: ${fmtElevation(target)} a week`));
  return plot;
}

// The answer in words: enough or not, and what would close the gap
function trVerdict(cases) {
  const [mine, , ...others] = cases;
  const pct = (c) => `${trPct(c.share)}\u00a0%`;
  if (mine.share >= 1) return `Enough: your places cover ${pct(mine)} of the target.`;
  const more = others.filter((c) => c.share > mine.share).sort((a, b) => a.share - b.share);
  const best = more.find((c) => c.share >= 1) || more.at(-1);
  const start = `Not enough: your places cover ${pct(mine)} of the target.`;
  if (!best) return `${start} Mountain trips (Calendar) would help.`;
  const name = `${TR_WITH[best.case]} from Monday to Friday`;
  return `${start} ${best.share >= 1 ? `With ${name}: ${pct(best)}.` : `The most here is ${pct(best)}, with ${name}: add mountain trips (Calendar).`}`;
}

// A typical week of the plan with your places, drawn as in Plan; each tile says how much it climbs and where
function trRenderWeek(week) {
  document.getElementById("terrain-week").replaceChildren(...week.map((sessions, d) => {
    const day = el("div", `plan-day${sessions.length > 1 ? " plan-day-multi" : ""}`);
    day.appendChild(el("div", "plan-day-head", TR_DAYS[d]));
    if (!sessions.length) day.appendChild(el("div", "plan-rest", "Rest"));
    sessions.forEach(({ gain_m: gain, source, ...s }) => {
      const tile = day.appendChild(planSession(s)); // plan.js
      if (gain) tile.querySelector(".plan-session-head").appendChild(el("span", "plan-session-climb", `D+ ${fmtElevation(gain)}, ${TR_PLACES[source]}`));
    });
    return day;
  }));
}

// Race the bars are drawn for: a list when several trail races are planned
function trReachPick(races, race) {
  const pick = el("select", "terrain-reach-pick");
  pick.setAttribute("aria-label", "Trail race");
  races.forEach((r) => pick.add(new Option(`${r.name} (${planDate(r.date, { day: "numeric", month: "short", year: "numeric" })})`, r.id, false, r.id === race.id)));
  pick.addEventListener("change", () => {
    trReachRace = Number(pick.value);
    trReachLoad();
  });
  return pick;
}

function trRenderReach({ available, reason, races, race, runs, cases, target_m: target, phase, week }) {
  const [chart, empty, name] = ["chart", "empty", "race"].map((k) => document.getElementById(`terrain-reach-${k}`));
  chart.hidden = !available;
  document.getElementById("terrain-detail").hidden = !available;
  empty.hidden = available;
  empty.textContent = available ? "" : TR_NO_REACH[reason];
  name.textContent = "";
  if (!available) {
    if (race && races.length > 1) name.append(trReachPick(races, race)); // another race can still be checked
    return;
  }
  const asks = `average ${phase} week, ${runs} runs`;
  if (races.length > 1) name.append(trReachPick(races, race), asks);
  else name.textContent = `${race.planned ? race.name : `example: ${race.name} (no trail race planned)`}, ${asks}`;
  if (race.moved) name.append(" (as if it were 16 weeks away)");
  name.title = race.saved ? "Figures of your saved plan once updated with this terrain" : "";
  // the link with the race, folded: the answer in short stays in its title
  const title = document.getElementById("terrain-detail-title");
  const ok = cases[0].share >= 1;
  title.textContent = `Details for ${race.name}: ${ok ? "" : "not "}enough D+`;
  title.classList.toggle("is-enough", ok);
  document.getElementById("terrain-verdict").textContent = trVerdict(cases);
  const [mine, outdoors] = cases;
  const climbed = week.flat().reduce((sum, s) => sum + s.gain_m, 0);
  document.getElementById("terrain-week-title").textContent = `Example of a ${phase} week with your places: ${fmtElevation(climbed)} of D+${climbed === mine.placed_m ? "" : `, average ${fmtElevation(mine.placed_m)}`}`;
  // left out: a place that adds next to nothing, the outdoor places when nothing else is ticked, or none of them
  const rows = cases.filter((c) => c === mine || (c === outdoors ? trOutdoors() && c.placed_m !== mine.placed_m : c.share - mine.share >= 0.02));
  const top = Math.max(target * 1.08, ...rows.map((c) => c.placed_m)); // the target stands clear of the right end
  const own = rows.filter((c) => !TR_ADDS[c.case]).length;
  const heading = rows.length > own && el("span", "terrain-bar-group", "If you add, Monday to Friday");
  if (heading) heading.style.gridRow = own + 1;
  document.getElementById("terrain-reach-bars").replaceChildren(trReachTarget(target, top, rows.length + (heading ? 1 : 0), race), ...(heading ? [heading] : []), ...rows.flatMap((c, i) => {
    const side = el("span", "terrain-bar-add");
    if (TR_ADDS[c.case]) {
      const add = side.appendChild(el("button", "wk-icon"));
      add.appendChild(signIcon("plus"));
      add.setAttribute("aria-label", `Add ${TR_WITH[c.case]}`);
      add.type = "button";
      add.title = `Tick ${TR_WITH[c.case]} from Monday to Friday; then untick the days you cannot go`;
      add.addEventListener("click", () => {
        const p = trCollect();
        ["0", "1", "2", "3", "4"].forEach((d) => { p.days[d] = [...new Set([...p.days[d], ...TR_ADDS[c.case]])]; });
        trSend("PUT", p);
      });
    }
    const bar = trReachBar(c, top, target);
    [bar, side].forEach((e) => { e.style.gridRow = i + (i < own ? 1 : 2); }); // over the scale, which spans all the rows
    return [bar, side];
  }));
  trRenderWeek(week);
  const shown = Object.keys(TR_PARTS).filter((k) => rows.some((c) => trSegments(c, target).some(([part]) => part === k)));
  document.getElementById("terrain-reach-legend").replaceChildren(...[...shown.map((k) => [k, TR_PARTS[k]]), ["missing", "Missing"]].map(([s, label]) => {
    const item = el("span", null, label);
    item.prepend(el("i", `tr-${s}`));
    return item;
  }));
}

// Calendar tab: dated mountain trips and shock weekends
function trRenderTrips() {
  const p = trState.profile;
  calSetTrips(p.trips); // performance.js
  const list = document.getElementById("terrain-trips");
  list.replaceChildren();
  if (!p.trips.length) list.appendChild(el("li", "event-empty", "No mountain trip planned."));
  p.trips.forEach((t, i) => {
    const li = el("li", "event-item");
    li.append(el("strong", "", t.place || "Mountain trip"),
      el("span", "event-meta", `${trDate(t.start)} · ${t.days} day${t.days > 1 ? "s" : ""} · D+ ${fmtElevation(t.gain_m)}${t.days > 1 ? " in all" : ""}`));
    const del = el("button", "wk-secondary event-del");
    del.appendChild(signIcon("close"));
    del.type = "button";
    del.title = "Remove this trip";
    del.addEventListener("click", (e) => { // not on a double click: the next trip is already under the pointer
      if (e.detail < 2) trSend("PUT", { ...p, trips: p.trips.filter((_, k) => k !== i) }, "trips-error");
    });
    li.appendChild(del);
    list.appendChild(li);
  });
}

function trDate(iso) {
  return fmtDate(new Date(`${iso}T00:00:00`));
}

document.getElementById("terrain-card").addEventListener("change", (e) => {
  if (!trState) return;
  trSend("PUT", trCollect());
});
// "Clear": terrain not described; the dated trips are races-side objectives and stay
document.getElementById("terrain-reset").addEventListener("click", () => trSend("PUT", { ...trState.default, trips: trState.profile.trips }));
document.getElementById("terrain-trip-form").addEventListener("submit", (e) => {
  e.preventDefault();
  const trip = { start: document.getElementById("trip-start").value, days: Number(document.getElementById("trip-days").value || 1),
    place: document.getElementById("trip-place").value, gain_m: Number(document.getElementById("trip-gain").value || 0) };
  trSend("PUT", { ...trState.profile, trips: [...trState.profile.trips, trip] }, "trips-error");
  e.target.reset();
});
