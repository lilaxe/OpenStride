// Calendar tab, right column: calendar, races.
// Any text coming from the server or the user goes through textContent (never innerHTML).

const CAL_WEEKDAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];
const CAL_SPORT_LABEL = { run: "Run", ride: "Ride", hike: "Hike" };

const today = new Date();
let calYear = today.getFullYear();
let calMonth = today.getMonth() + 1; // 1-12
let goalsState = null;

function isoDate(y, m, d) {
  return `${y}-${String(m).padStart(2, "0")}-${String(d).padStart(2, "0")}`;
}

function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = typeof text === "string" ? together(text) : text; // format.js
  return node;
}

async function loadGoals() {
  const res = await fetch("/api/goals");
  goalsState = await res.json();
  renderEvents();
  renderSeasonTimeline(); // goals_season.js
  loadEstimates();
  loadMoves();
}

let raceEstimates = {}; // {race id: {estimate, warnings}} of the upcoming races

async function loadEstimates() {
  const res = await fetch("/api/goals/estimates");
  if (!res.ok) return;
  raceEstimates = (await res.json()).estimates;
  renderEvents();
}

let raceMoves = {}; // {race id: plans to update since the race was changed} (app/plan/race_move.py)

async function loadMoves() {
  const res = await fetch("/api/goals/moves");
  if (!res.ok) return;
  raceMoves = (await res.json()).moves;
  renderEvents();
}

// Form: what a new date does to a plan, then the warning of a long delay decided late
function raceMoveRows(plan) {
  return [adviceRow({ title: plan.title, text: plan.text, level: "info" }), ...(plan.warning ? [adviceRow({ text: plan.warning })] : [])];
}

const raceMovesOpen = new Set(); // plans whose detail is open: kept when the list is drawn again

// Race row: one line, its detail on a click
function raceMoveFold(plan) {
  const fold = el("details", `race-move${plan.warning ? " warn" : ""}`);
  fold.open = raceMovesOpen.has(plan.plan_id);
  fold.addEventListener("toggle", () => raceMovesOpen[fold.open ? "add" : "delete"](plan.plan_id));
  fold.addEventListener("click", (ev) => ev.stopPropagation()); // the row opens the page of the race
  const body = el("div", "race-move-body");
  body.append(el("p", null, plan.text), ...(plan.warning ? [el("p", "race-move-warning", plan.warning)] : []), racePlanButton(plan.plan_id));
  fold.append(el("summary", null, plan.title), body);
  return fold;
}

function racePlanButton(id) {
  const b = el("button", "wk-secondary", "Open the plan");
  b.type = "button";
  b.addEventListener("click", (ev) => {
    ev.stopPropagation();
    planSetSavedId(String(id)); // plan.js
    planSavedListLoaded = false;
    openTab("plan");
  });
  return b;
}

// Kind of a race: runner on a flat line (road), on a ridge (trail), stopwatch (other)
const RACE_RUNNER = '<circle cx="15" cy="4" r="2"/><path d="M6.5 9.5l4-2.5 3.5 2 2 2.5h3M11 8l-1 5-3.5 4M10 13l3.5 2 1 3.5"/>';
const RACE_ICONS = {
  road: `${RACE_RUNNER}<path d="M3 21.5h18"/>`,
  trail: `${RACE_RUNNER}<path d="M2 21.5l5-3 4 2.5 5.5-1.5L22 15"/>`,
  other: '<circle cx="12" cy="13" r="7.5"/><path d="M12 9v4l2.5 2M10 2.5h4"/>',
};
const RACE_KIND = { road: "Road race", trail: "Trail race", other: "Other race" };
const RACE_PRIORITY = { A: "Main goal: full peak and taper", B: "Secondary: short taper", C: "Run as a workout: no taper" };

function raceIcon(e) {
  const kind = RACE_ICONS[e.kind] ? e.kind : "road";
  const box = el("span", `race-ico prio-${e.priority || "none"}`);
  box.innerHTML = `<svg viewBox="0 0 24 24" aria-hidden="true">${RACE_ICONS[kind]}</svg>`;
  box.setAttribute("role", "img");
  box.setAttribute("aria-label", RACE_KIND[kind]);
  box.title = RACE_KIND[kind];
  return box;
}

function racePriority(e) {
  const badge = el("span", `event-badge prio-${e.priority || "none"}`, e.priority || "");
  badge.title = RACE_PRIORITY[e.priority] || "";
  badge.hidden = !e.priority;
  return badge;
}

// race added by saving a plan whose race was entered by hand
function raceOrigin(e) {
  const tag = el("span", "event-badge", "from plan");
  tag.title = "Added when a plan with a custom date was saved. Edit it here: the plan follows at its next update";
  tag.hidden = !e.from_plan;
  return tag;
}

function raceDate(e) {
  return fmtDate(new Date(`${e.event_date}T00:00`)); // dd/mm/yyyy
}

function raceWhen(e) {
  if (e.status === "dns") return e.days_left < 0 ? "not started" : "cancelled";
  if (e.status === "dnf") return "not finished";
  if (e.days_left < 0) return e.status === "done" ? "done" : "past";
  return e.days_left === 0 ? "today" : e.days_left === 1 ? "tomorrow" : `in ${e.days_left} days`;
}

// estimated time of an upcoming race at the right of its row, with a cut-off alert; the range is in the tooltip
// and on the page of the race
function raceEstimate(e) {
  const est = (raceEstimates[e.id] || {}).estimate;
  if (!est || e.days_left < 0) return null;
  const box = el("div", "race-est");
  if (est.finish_only) {
    box.append(el("strong", null, "Finish"), el("span", "race-line", "no trail result nor MAS to time it"));
    return box;
  }
  const fmt = est.kind === "trail" ? fmtDuration : fmtClock;
  box.title = est.kind === "trail" ? `Estimated time, from your ${est.method === "level" ? "MAS: no trail result yet, wide range" : "trail results (km-effort per hour)"}`
    : "Estimated time: today's level over this distance, as the prediction of the Analysis tab";
  box.title += `. Range: ${fmt(est.low_s)} – ${fmt(est.high_s)}`;
  const cutoff = { comfortable: "cut-off comfortable", tight: "cut-off tight", at_risk: "cut-off at risk" }[est.cutoff_level];
  box.append(el("span", "race-line", "Estimated time"), el("strong", null, fmt(est.mid_s)));
  if (cutoff) box.append(el("span", `race-line race-cutoff race-cutoff-${est.cutoff_level}`, cutoff));
  return box;
}

let eventsPastOpen = false; // past races expanded (kept from one render to the next)

function renderEvents() {
  const list = document.getElementById("event-list");
  list.replaceChildren();
  const pastBox = document.getElementById("event-past"); // past races: under the form of a new race
  pastBox.replaceChildren();
  if (!goalsState.events.length) {
    list.appendChild(el("li", "event-empty", "No race. Add one below or click a day in the calendar."));
    return;
  }
  // upcoming first (the nearest at the top); past ones collapsed, the most recent at the top
  const upcoming = goalsState.events.filter((e) => e.days_left >= 0).sort((a, b) => a.days_left - b.days_left);
  const past = goalsState.events.filter((e) => e.days_left < 0).sort((a, b) => b.days_left - a.days_left);
  if (!upcoming.length) list.appendChild(el("li", "event-empty", "No upcoming race."));
  else list.appendChild(el("li", "race-group", `Upcoming (${upcoming.length})`));
  upcoming.forEach((e) => list.appendChild(eventItem(e)));
  if (past.length) {
    const details = el("details");
    details.open = eventsPastOpen;
    details.addEventListener("toggle", () => (eventsPastOpen = details.open));
    details.appendChild(el("summary", null, `Past races (${past.length})`));
    const sub = el("ul", "event-list event-list-past");
    past.forEach((e) => sub.appendChild(eventItem(e)));
    details.appendChild(sub);
    pastBox.appendChild(details);
  }
}

// Race deleted or cancelled: when a saved plan prepares it, asks whether to keep that plan, then runs `change`. A deletion
// is always confirmed: the race was typed by hand. False: nothing changed.
async function raceWithPlans(e, verb, change) {
  const res = await fetch("/api/plan/saved");
  const plans = (res.ok ? await res.json() : []).filter((p) => p.params.event_id === e.id);
  let answer = true;
  if (plans.length) {
    const [it, many] = plans.length > 1 ? ["them", "s"] : ["it", ""];
    answer = await appConfirm(`This race has ${plans.length > 1 ? `${plans.length} saved plans` : "a saved plan"}. Keep ${it}, with the date of the race, or delete ${it}?`,
      { title: `${verb} ${e.name}`, ok: `Keep the plan${many}`, other: `Delete the plan${many}` });
  } else if (verb === "Delete") {
    answer = await appConfirm("It leaves the Calendar for good, with its course.", { title: `Delete ${e.name}`, ok: "Delete", danger: true });
  }
  if (!answer) return false;
  const res2 = await change();
  if (answer !== "other" || (res2 && !res2.ok)) return res2 || true;
  for (const p of plans) {
    await fetch(`/api/plan/saved/${p.id}`, { method: "DELETE" });
    if (planSavedId() === String(p.id)) planSetSavedId(""); // plan.js
  }
  planSavedListLoaded = false; // read again when the Plan tab opens
  return res2 || true;
}

const raceDelete = (e) => raceWithPlans(e, "Delete", () => fetch(`/api/goals/events/${e.id}`, { method: "DELETE" }));

function raceButton(className, content, title, onClick) { // content: text or icon
  const b = el("button", `wk-secondary ${className}`);
  b.append(content);
  b.type = "button";
  b.title = title;
  b.setAttribute("aria-label", title);
  b.addEventListener("click", (ev) => { ev.stopPropagation(); onClick(); });
  return b;
}

// One race: icon of its kind, name and date, figures, estimated time; a click opens its page (race_course.js)
function eventItem(e) {
  const li = el("li", "race-row" + (e.days_left < 0 || e.status === "dns" ? " past" : ""));
  const figures = [];
  if (e.distance_km) figures.push(fmtKm(e.distance_km));
  if (e.elevation_gain_m != null) figures.push(`${fmtElevation(e.elevation_gain_m)} D+`);
  if (e.kind === "trail" && e.km_effort) figures.push(`${e.km_effort} km-effort`);
  if (e.cutoff_h) figures.push(`cut-off ${fmtDuration(e.cutoff_h * 3600)}`);
  if (e.target || e.target_kind === "finish") figures.push(`goal: ${e.target || "finish"}`);
  if (!e.in_plan_range) figures.push("beyond the plan range (170 km, 10,000 m D+)");

  const main = el("div", "race-main");
  const line = el("div", "race-head");
  const name = el("button", "race-name", e.name);
  name.type = "button";
  name.title = "Open the page of the race";
  line.append(name, racePriority(e), raceOrigin(e));
  main.append(line, el("div", "race-line", `${raceDate(e)} · ${raceWhen(e)}`), el("div", "race-figures", figures.join(" · ")));

  const actions = el("div", "race-actions");
  actions.append(
    raceButton("race-map-btn", e.has_course ? "Course" : "+ GPX", e.has_course ? "See the course on the map" : "Add a course file (.gpx...)", () => racePageOpen(e)),
    raceButton("event-edit", signIcon("pencil"), "Edit", () => eventFormFill(e)),
    raceButton("event-del", signIcon("close"), "Delete", async () => {
      if (!(await raceDelete(e))) return;
      if (eventEditId === e.id) eventFormReset();
      markCoachStale();
      await loadGoals();
      loadCalendar();
    }));
  const est = raceEstimate(e);
  li.append(raceIcon(e), main, ...(est ? [est] : []), actions);
  const warnings = e.days_left >= 0 ? (raceEstimates[e.id] || {}).warnings || [] : [];
  const moves = raceMoves[e.id] || [];
  if (warnings.length || moves.length) {
    const notes = el("div", "event-warnings");
    notes.append(...moves.map(raceMoveFold));
    if (warnings.length) { // rows as the Plan warnings (ui_states.js)
      const box = el("div", "advice-list");
      warnings.forEach((w) => box.appendChild(adviceRow({ text: w })));
      notes.append(box);
    }
    li.append(notes);
  }
  li.addEventListener("click", () => racePageOpen(e));
  return li;
}

// Race form: add, or edit the race whose pencil was clicked (Save / Cancel)
let eventEditId = null;
const eventField = (id) => document.getElementById(`event-${id}`);

function eventFormFill(e) {
  eventEditId = e.id;
  eventField("name").value = e.name;
  eventField("date").value = e.event_date;
  eventField("distance").value = e.distance_km ?? "";
  eventField("kind").value = e.kind ?? "";
  eventField("priority").value = e.priority ?? "";
  eventField("gain").value = e.elevation_gain_m ?? "";
  eventField("loss").value = e.elevation_loss_m ?? "";
  eventField("cutoff").value = e.cutoff_h ?? "";
  eventField("finish").checked = e.target_kind === "finish";
  const gone = e.days_left < 0;
  eventField("status").replaceChildren(...[["planned", gone ? "Run" : "Planned"], ["dns", gone ? "Not started" : "Cancelled"],
    ...(e.days_left <= 0 ? [["dnf", "Not finished"]] : [])].map(([v, t]) => new Option(t, v)));
  eventField("status").value = ["dns", "dnf"].includes(e.status) ? e.status : "planned";
  eventField("status-box").hidden = false;
  eventField("submit").textContent = "Save";
  eventField("fold-title").textContent = `Edit ${e.name}`;
  eventField("cancel").hidden = false;
  eventCourseNote("");
  eventField("move-note").hidden = true;
  eventField("fold").open = true;
  eventField("form").scrollIntoView({ block: "nearest" });
  eventField("error").hidden = true;
  eventField("name").focus();
}

function eventFormReset() {
  eventEditId = null;
  eventField("form").reset();
  eventField("submit").textContent = "Add the race";
  eventField("fold-title").textContent = "Add a race";
  eventField("fold").open = false;
  eventField("move-note").hidden = true;
  eventCourseNote("");
  eventField("cancel").hidden = true;
  eventField("error").hidden = true;
  eventField("status-box").hidden = true;
}

// Date changed in the form: what it does to the plans of the race, before it is saved
async function eventMoveNote() {
  const box = eventField("move-note");
  const [id, day] = [eventEditId, eventField("date").value];
  const race = id != null && goalsState.events.find((x) => x.id === id);
  box.hidden = true;
  if (!race || !day || day === race.event_date) return;
  const res = await fetch(`/api/goals/events/${id}/move?day=${day}`);
  if (!res.ok || eventEditId !== id || eventField("date").value !== day) return; // changed again meanwhile
  const { plans } = await res.json();
  box.replaceChildren(...plans.flatMap((p) => raceMoveRows(p)));
  box.hidden = !plans.length;
}
eventField("date").addEventListener("change", eventMoveNote);

function eventCourseNote(text) {
  eventField("course-note").textContent = text;
  eventField("course-note").hidden = !text;
}

// Course file chosen in the form: its figures fill the fields left empty
eventField("course").addEventListener("change", async () => {
  const file = eventField("course").files[0];
  eventCourseNote("");
  if (!file) return;
  const res = await fetch(`/api/goals/course/read?filename=${encodeURIComponent(file.name)}`, { method: "POST", body: file });
  const read = await res.json().catch(() => ({}));
  if (!res.ok) {
    eventField("course").value = "";
    eventCourseNote(`File not used: ${typeof read.detail === "string" ? read.detail : res.status}.`);
    return;
  }
  [["distance", read.distance_km], ["gain", read.elevation_gain_m], ["loss", read.elevation_loss_m]].forEach(([id, v]) => {
    if (v != null && eventField(id).value === "") eventField(id).value = v;
  });
  eventCourseNote(`Read in the file: ${fmtKm(read.distance_km)}`
    + (read.elevation_gain_m == null ? ", no altitude" : `, ${fmtElevation(read.elevation_gain_m)} D+, ${fmtElevation(read.elevation_loss_m)} D−`));
});

function eventNumber(id) {
  const v = eventField(id).value;
  return v === "" ? null : parseFloat(v);
}

// Calendar view: "month" (month grid) or "year" (zoomed out: 12 mini-months, click = zoom)
let calView = "month";

// Activity types hidden in the calendar (legend click, as on the chart legends): run, ride, hike, event, trip
const CAL_HIDDEN_KEY = "cal-hidden-kinds";
let calHidden = new Set();
try {
  calHidden = new Set(JSON.parse(localStorage.getItem(CAL_HIDDEN_KEY)) || []);
} catch (e) {
  /* storage unavailable: everything shown */
}
const calShown = (kind) => !calHidden.has(kind);

function calRefreshLegend() {
  document.querySelectorAll("#cal-legend [data-cal-kind]").forEach((b) => {
    const off = calHidden.has(b.dataset.calKind);
    b.classList.toggle("is-off", off);
    b.setAttribute("aria-pressed", String(!off));
  });
}

document.querySelectorAll("#cal-legend [data-cal-kind]").forEach((b) => {
  b.addEventListener("click", () => {
    const kind = b.dataset.calKind;
    if (calHidden.has(kind)) calHidden.delete(kind);
    else calHidden.add(kind);
    try {
      localStorage.setItem(CAL_HIDDEN_KEY, JSON.stringify([...calHidden]));
    } catch (e) {
      /* not remembered */
    }
    calRefreshLegend();
    loadCalendar();
  });
});
calRefreshLegend();
let calRequestId = 0;
let calData = null; // last answer drawn
let calTripDays = {}; // iso date -> { label, title }: shock weekends and mountain trips

// Trips of the terrain profile, day by day; called by terrain.js when they are read or changed
function calSetTrips(trips) {
  calTripDays = {};
  trips.forEach((t) => {
    const [y, m, d] = t.start.split("-").map(Number);
    const label = t.place || "Mountain trip";
    const gain = t.gain_m ? `, D+ ${fmtElevation(t.gain_m)}` : "";
    for (let i = 0; i < t.days; i++) {
      const day = new Date(y, m - 1, d + i);
      calTripDays[isoDate(day.getFullYear(), day.getMonth() + 1, day.getDate())] = { label, title: `Mountain trip${t.place ? `: ${label}` : ""} (${t.days > 1 ? `day ${i + 1} of ${t.days}` : "1 day"}${gain})` };
    }
  });
  if (calData) calDraw();
}

function calDraw() {
  if (calData.view === "year") renderCalendarYear(calData);
  else renderCalendar(calData);
}

async function loadCalendar() {
  const myId = ++calRequestId; // fast navigation: only the latest response is displayed
  const url = calView === "year"
    ? `/api/goals/calendar/year?year=${calYear}`
    : `/api/goals/calendar?year=${calYear}&month=${calMonth}`;
  const data = await (await fetch(url)).json();
  if (myId !== calRequestId) return;
  calData = { ...data, view: calView };
  calDraw();
}

function setCalView(view) {
  calView = view;
  document.querySelectorAll("[data-cal-view]").forEach((b) => b.classList.toggle("active", b.dataset.calView === view));
  document.getElementById("cal-prev").setAttribute("aria-label", view === "year" ? "Previous year" : "Previous month");
  document.getElementById("cal-next").setAttribute("aria-label", view === "year" ? "Next year" : "Next month");
  loadCalendar();
}

// Year view: one mini-month per month (total km), days coloured by dominant sport, races circled
const CAL_MONTHS_SHORT = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

function renderCalendarYear(data) {
  document.getElementById("cal-title").textContent = String(calYear);
  const grid = document.getElementById("cal-grid");
  grid.className = "cal-grid cal-year";
  grid.replaceChildren();
  const todayIso = isoDate(today.getFullYear(), today.getMonth() + 1, today.getDate());
  for (let m = 1; m <= 12; m++) {
    const box = el("div", "cal-mini");
    const head = el("button", "cal-mini-head");
    head.type = "button";
    const tot = data.months[m - 1];
    head.append(el("strong", null, CAL_MONTHS_SHORT[m - 1]),
      el("span", null, tot.count ? `${Math.round(tot.km)} km · ${tot.count}` : "—"));
    head.title = `View ${CAL_MONTHS_SHORT[m - 1]} ${calYear}`;
    head.addEventListener("click", () => { calMonth = m; setCalView("month"); });
    box.appendChild(head);
    const days = el("div", "cal-mini-grid");
    const offset = (new Date(calYear, m - 1, 1).getDay() + 6) % 7;
    for (let i = 0; i < offset; i++) days.appendChild(el("span", "cal-mini-day empty"));
    const n = new Date(calYear, m, 0).getDate();
    for (let d = 1; d <= n; d++) {
      const iso = isoDate(calYear, m, d);
      const info = data.days[iso];
      const cell = el("span", "cal-mini-day" + (iso === todayIso ? " today" : ""));
      const tip = [fmtDate(new Date(iso + "T00:00"), { weekday: "short", day: "2-digit", month: "2-digit" })];
      if (info) {
        const sports = Object.entries(info.km).filter(([sport]) => calShown(sport)).sort((a, b) => b[1] - a[1]);
        if (sports.length) {
          cell.classList.add(`cal-${sports[0][0]}`);
          const total = sports.reduce((s, [, km]) => s + km, 0);
          cell.style.opacity = String(Math.min(1, 0.45 + total / 40)); // more km, darker
          sports.forEach(([sport, km]) => tip.push(`${CAL_SPORT_LABEL[sport]} ${km} km`));
        }
        if (info.events.length && calShown("event")) {
          cell.classList.add("has-event");
          info.events.forEach((e) => tip.push(`Race: ${e}`));
        }
      }
      if (calTripDays[iso] && calShown("trip")) {
        cell.classList.add("has-trip");
        tip.push(calTripDays[iso].title);
      }
      cell.title = tip.join("\n");
      days.appendChild(cell);
    }
    box.appendChild(days);
    grid.appendChild(box);
  }
  // sport colours: the legend under the calendar (index.html); only the year-view reading here
  const legend = el("div", "cal-year-legend");
  legend.appendChild(el("span", "cal-year-hint", "darker = more km · click a month to zoom in"));
  grid.appendChild(legend);
}

function renderCalendar(data) {
  document.getElementById("cal-title").textContent = fmtDate(new Date(calYear, calMonth - 1, 1), {
    month: "long",
    year: "numeric",
  });

  const byDay = {};
  const add = (date, item) => (byDay[date] = byDay[date] || []).push(item);
  data.activities.filter((a) => calShown(a.sport)).forEach((a) => add(a.date, { kind: a.sport, label: String(a.distance_km), unit: " km", title: `${CAL_SPORT_LABEL[a.sport]} — ${a.name} (${fmtKm(a.distance_km)}, ${fmtDuration(a.moving_time_min * 60)})` }));
  data.events.filter(() => calShown("event")).forEach((e) => add(e.event_date, { kind: e.status === "dns" ? "event cal-event-off" : "event", label: e.name, title: `Race — ${e.name}${e.status === "dns" || e.status === "dnf" ? ` (${raceWhen(e)})` : ""}` }));

  if (calShown("trip")) Object.entries(calTripDays).forEach(([iso, trip]) => add(iso, { kind: "trip", ...trip }));

  const grid = document.getElementById("cal-grid");
  grid.className = "cal-grid";
  grid.replaceChildren();
  CAL_WEEKDAYS.forEach((d) => grid.appendChild(el("div", "cal-weekday", d)));

  const offset = (new Date(calYear, calMonth - 1, 1).getDay() + 6) % 7; // Monday = 0
  const daysInMonth = new Date(calYear, calMonth, 0).getDate();
  for (let i = 0; i < offset; i++) grid.appendChild(el("div", "cal-cell empty"));

  const todayIso = isoDate(today.getFullYear(), today.getMonth() + 1, today.getDate());
  for (let d = 1; d <= daysInMonth; d++) {
    const iso = isoDate(calYear, calMonth, d);
    const cell = el("div", "cal-cell" + (iso === todayIso ? " today" : ""));
    cell.appendChild(el("span", "cal-day", String(d)));
    (byDay[iso] || []).slice(0, 3).forEach((it) => {
      const chip = el("span", `cal-chip cal-${it.kind}`, it.label);
      if (it.unit) chip.appendChild(el("span", "cal-unit", it.unit)); // hidden in a narrow cell (style.css)
      chip.title = it.title;
      cell.appendChild(chip);
    });
    const extra = (byDay[iso] || []).length - 3;
    if (extra > 0) cell.appendChild(el("span", "cal-more", `+${extra}`));
    cell.addEventListener("click", () => {
      document.getElementById("event-fold").open = true;
      document.getElementById("event-date").value = iso;
      document.getElementById("event-name").focus();
    });
    grid.appendChild(cell);
  }
}

function shiftMonth(delta) {
  if (calView === "year") {
    calYear += delta;
  } else {
    calMonth += delta;
    if (calMonth < 1) { calMonth = 12; calYear -= 1; }
    if (calMonth > 12) { calMonth = 1; calYear += 1; }
  }
  loadCalendar();
}

document.getElementById("cal-prev").addEventListener("click", () => shiftMonth(-1));
document.getElementById("cal-next").addEventListener("click", () => shiftMonth(1));
document.querySelectorAll("[data-cal-view]").forEach((b) => b.addEventListener("click", () => setCalView(b.dataset.calView)));
document.getElementById("cal-today").addEventListener("click", () => {
  calYear = today.getFullYear();
  calMonth = today.getMonth() + 1;
  setCalView("month");
});

document.getElementById("event-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const body = {
    name: eventField("name").value.trim(),
    event_date: eventField("date").value,
    distance_km: eventNumber("distance"),
    kind: eventField("kind").value || null,
    priority: eventField("priority").value,
    elevation_gain_m: eventNumber("gain"),
    elevation_loss_m: eventNumber("loss"),
    cutoff_h: eventNumber("cutoff"),
    target_kind: eventField("finish").checked ? "finish" : null,
    // target time: set in the plan (New plan › Race), not on the race
  };
  const editing = eventEditId != null;
  const race = editing && goalsState.events.find((x) => x.id === eventEditId);
  if (editing) body.status = eventField("status").value;
  const send = () => fetch(editing ? `/api/goals/events/${eventEditId}` : "/api/goals/events", {
    method: editing ? "PUT" : "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  const cancelled = race && race.days_left >= 0 && body.status === "dns" && race.status !== "dns";
  const res = await (cancelled ? raceWithPlans(race, "Cancel", send) : send());
  if (!res) return;
  if (!res.ok) {
    // validation message of the server (priority missing, trail without D+...)
    const detail = (await res.json().catch(() => ({}))).detail;
    const msg = Array.isArray(detail) ? detail.map((d) => String(d.msg).replace(/^Value error, /, "")).join(" · ") : detail;
    const text = msg || "Race not saved.";
    eventField("error").textContent = text.charAt(0).toUpperCase() + text.slice(1);
    eventField("error").hidden = false;
    return;
  }
  const file = eventField("course").files[0];
  let courseError = "";
  if (file) await raceSendFile(await res.json(), file, (text) => { courseError = text; }); // race_course.js
  markCoachStale();
  eventFormReset();
  if (courseError) { // the race is saved, its course is not: said under the list
    eventField("fold").open = true;
    eventCourseNote(courseError);
  }
  await loadGoals();
  loadCalendar();
});

document.getElementById("event-cancel").addEventListener("click", eventFormReset);

async function loadPerformance() {
  await loadGoals();
  loadCalendar();
  if (typeof loadTerrain === "function") loadTerrain(); // terrain.js
}
