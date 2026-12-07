// Goals tab, right column: calendar, races.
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
  if (text !== undefined) node.textContent = text;
  return node;
}

async function loadGoals() {
  const res = await fetch("/api/goals");
  goalsState = await res.json();
  renderEvents();
}

let eventsPastOpen = false; // past races expanded (kept from one render to the next)

function renderEvents() {
  const list = document.getElementById("event-list");
  list.replaceChildren();
  if (!goalsState.events.length) {
    list.appendChild(el("li", "event-empty", "No race. Add one below or click a day in the calendar."));
    return;
  }
  // upcoming first (the nearest at the top); past ones collapsed, the most recent at the top
  const upcoming = goalsState.events.filter((e) => e.days_left >= 0).sort((a, b) => a.days_left - b.days_left);
  const past = goalsState.events.filter((e) => e.days_left < 0).sort((a, b) => b.days_left - a.days_left);
  if (!upcoming.length) list.appendChild(el("li", "event-empty", "No upcoming race."));
  upcoming.forEach((e) => list.appendChild(eventItem(e)));
  if (past.length) {
    const group = el("li", "event-past-group");
    const details = el("details");
    details.open = eventsPastOpen;
    details.addEventListener("toggle", () => (eventsPastOpen = details.open));
    details.appendChild(el("summary", null, `Past races (${past.length})`));
    const sub = el("ul", "event-list event-list-past");
    past.forEach((e) => sub.appendChild(eventItem(e)));
    details.appendChild(sub);
    group.appendChild(details);
    list.appendChild(group);
  }
}

function eventItem(e) {
  const li = el("li", "event-item" + (e.days_left < 0 ? " past" : ""));
  const when = e.days_left < 0 ? "past" : e.days_left === 0 ? "today" : `in ${e.days_left} d`;
  const details = [new Date(e.event_date + "T00:00").toLocaleDateString("en-GB"), when];
  if (e.distance_km) details.push(`${e.distance_km} km`);
  if (e.target) details.push(e.target);
  li.appendChild(el("strong", null, e.name));
  li.appendChild(el("span", "event-meta", details.join(" · ")));
  const del = el("button", "event-del", "×");
  del.type = "button";
  del.title = "Delete";
  del.addEventListener("click", async () => {
    await fetch(`/api/goals/events/${e.id}`, { method: "DELETE" });
    markCoachStale();
    await loadGoals();
    loadCalendar();
  });
  li.appendChild(del);
  return li;
}

// Calendar view: "month" (month grid) or "year" (zoomed out: 12 mini-months, click = zoom)
let calView = "month";

// Activity types hidden in the calendar (legend click, as on the chart legends): run, ride, hike, event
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

async function loadCalendar() {
  const myId = ++calRequestId; // fast navigation: only the latest response is displayed
  const url = calView === "year"
    ? `/api/goals/calendar/year?year=${calYear}`
    : `/api/goals/calendar?year=${calYear}&month=${calMonth}`;
  const data = await (await fetch(url)).json();
  if (myId !== calRequestId) return;
  if (calView === "year") renderCalendarYear(data);
  else renderCalendar(data);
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
      const tip = [new Date(iso + "T00:00").toLocaleDateString("en-GB", { weekday: "short", day: "2-digit", month: "2-digit" })];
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
  document.getElementById("cal-title").textContent = new Date(calYear, calMonth - 1, 1).toLocaleDateString("en-GB", {
    month: "long",
    year: "numeric",
  });

  const byDay = {};
  const add = (date, item) => (byDay[date] = byDay[date] || []).push(item);
  data.activities.filter((a) => calShown(a.sport)).forEach((a) => add(a.date, { kind: a.sport, label: `${a.distance_km} km`, title: `${CAL_SPORT_LABEL[a.sport]} — ${a.name} (${a.distance_km} km, ${a.moving_time_min} min)` }));
  data.events.filter(() => calShown("event")).forEach((e) => add(e.event_date, { kind: "event", label: e.name, title: `Race — ${e.name}` }));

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
      chip.title = it.title;
      cell.appendChild(chip);
    });
    const extra = (byDay[iso] || []).length - 3;
    if (extra > 0) cell.appendChild(el("span", "cal-more", `+${extra}`));
    cell.addEventListener("click", () => {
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
  const distance = document.getElementById("event-distance").value;
  const res = await fetch("/api/goals/events", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      name: document.getElementById("event-name").value.trim(),
      event_date: document.getElementById("event-date").value,
      distance_km: distance === "" ? null : parseFloat(distance),
      // target time: set in the plan (New plan › Race), not on the race
    }),
  });
  if (!res.ok) return;
  markCoachStale();
  e.target.reset();
  await loadGoals();
  loadCalendar();
});

async function loadPerformance() {
  await loadGoals();
  loadCalendar();
}
