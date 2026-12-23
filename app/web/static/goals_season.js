// Calendar › Season: a 12-month window of weeks (one graduation per week, month names) with every race as a priority
// badge, moved with the mouse wheel or by dragging (double-click: back to today). The spacing conflicts of the next
// 12 months are listed in amber with the changes the athlete may make (app.season.spacing; nothing is applied).

const SEASON_RULES = {
  A: "Main goal: full preparation, peak and taper",
  B: "Secondary: mini-taper (week ≈ −30 %, nothing hard in the 48 h before), easy days after",
  C: "Run as a workout at controlled effort: no taper, easy days after",
};

const SEASON_MARK_PX = 44; // width of a badge and its margin: closer ones go to the second row
const SEASON_WEEKS = 52; // width of the window
const SEASON_PAN_LIMIT = 520; // weeks the window may move from today, either way
const SEASON_WHEEL_WEEKS = 2; // weeks per wheel notch
let seasonShift = 0; // weeks between the default window and the shown one (kept between renders)
let seasonData = null; // { events, conflicted } of the last render

function seasonDay(iso) {
  return new Date(`${iso}T00:00:00`);
}

// Monday of the week of `date`, `weeks` weeks later (calendar arithmetic: no daylight-saving drift)
function seasonMonday(date, weeks = 0) {
  return new Date(date.getFullYear(), date.getMonth(), date.getDate() - ((date.getDay() + 6) % 7) + 7 * weeks);
}

// first day of the window: four weeks before the current week, then moved by the athlete
function seasonStart() {
  return seasonMonday(new Date(), seasonShift - 4);
}

function seasonPan(weeks) {
  const next = Math.min(SEASON_PAN_LIMIT, Math.max(-SEASON_PAN_LIMIT, seasonShift + weeks));
  if (next === seasonShift) return;
  seasonShift = next;
  seasonDraw();
}

// a narrow band: month names that would touch the previous one are hidden (their graduation stays)
function seasonThinMonths(months) {
  let right = -Infinity;
  for (const label of months.children) label.hidden = false; // a hidden label has no position to measure
  for (const label of months.children) {
    const left = label.offsetLeft;
    label.hidden = left < right + 4;
    if (!label.hidden) right = left + label.offsetWidth;
  }
}

// graduations, month names, today and badges of the current window
function seasonDraw() {
  const box = document.getElementById("season-timeline");
  const track = box.querySelector(".season-track");
  const months = box.querySelector(".season-months");
  if (!track || !seasonData) return;
  const start = seasonStart();
  const end = seasonMonday(start, SEASON_WEEKS);
  const span = end - start;
  const pos = (date) => ((date - start) / span) * 100;
  track.replaceChildren();
  months.replaceChildren();
  for (let w = 0; w < SEASON_WEEKS; w++) {
    const monday = seasonMonday(start, w);
    const firstOfMonth = monday.getDate() <= 7;
    const tick = el("i", "season-week" + (firstOfMonth ? " month" : ""));
    tick.style.left = `${pos(monday)}%`;
    track.appendChild(tick);
    if (!firstOfMonth || pos(monday) > 96) continue;
    // three letters: "Sept" would be cut in a narrow band; the year on January
    const name = monday.toLocaleDateString("en-GB", { month: "short" }).slice(0, 3);
    const label = el("span", null, monday.getMonth() === 0 ? `${name} ${monday.getFullYear()}` : name);
    label.style.left = `${pos(monday)}%`;
    months.appendChild(label);
  }
  seasonThinMonths(months);
  const today = new Date();
  today.setHours(0, 0, 0, 0);
  if (today >= start && today < end) {
    const now = el("i", "season-today");
    now.style.left = `${pos(today)}%`;
    now.title = "Today";
    track.appendChild(now);
  }
  const close = (SEASON_MARK_PX / (track.clientWidth || 600)) * 100;
  let last = -100;
  let row = 0;
  seasonData.events.forEach((r) => {
    const day = seasonDay(r.event_date);
    if (day < start || day >= end) return;
    const at = pos(day);
    row = at - last < close ? 1 - row : 0; // close badges alternate between two rows
    last = at;
    const priority = r.priority || "A";
    const mark = el("span", `season-mark event-badge prio-${priority} row-${row}`
      + (seasonData.conflicted.has(r.id) ? " conflict" : "") + (day < today ? " past" : ""), priority);
    mark.style.left = `${at}%`;
    mark.prepend(raceIcon(r)); // performance.js: runner on a flat line or on a ridge
    const kind = r.kind === "trail" && r.km_effort ? `trail, ${Math.round(r.km_effort)} km-effort` : r.kind || "road";
    mark.title = `${r.name} · ${day.toLocaleDateString("en-GB")} · ${kind}\n${priority}: ${SEASON_RULES[priority]}`;
    track.appendChild(mark);
  });
  // names of the A races of the window under the band (the badges are too close to carry them)
  const main = seasonData.events
    .filter((r) => (r.priority || "A") === "A" && seasonDay(r.event_date) >= start && seasonDay(r.event_date) < end)
    .map((r) => `${r.name} (${seasonDay(r.event_date).toLocaleDateString("en-GB", { day: "numeric", month: "short" })})`);
  box.querySelector(".season-goals").textContent = main.length ? `A: ${main.join(" · ")}` : "No A race in this window.";
}

function seasonBindPan(track) {
  track.addEventListener("wheel", (e) => {
    e.preventDefault();
    const delta = Math.abs(e.deltaX) > Math.abs(e.deltaY) ? e.deltaX : e.deltaY;
    seasonPan(Math.sign(delta) * SEASON_WHEEL_WEEKS);
  }, { passive: false });
  let from = null; // { x, shift } while dragging
  track.addEventListener("pointerdown", (e) => {
    from = { x: e.clientX, shift: seasonShift };
    track.setPointerCapture(e.pointerId);
    track.classList.add("dragging");
  });
  track.addEventListener("pointermove", (e) => {
    if (!from) return;
    const weeks = Math.round(((from.x - e.clientX) / track.clientWidth) * SEASON_WEEKS);
    seasonPan(from.shift + weeks - seasonShift);
  });
  const release = () => {
    from = null;
    track.classList.remove("dragging");
  };
  track.addEventListener("pointerup", release);
  track.addEventListener("pointercancel", release);
  track.addEventListener("dblclick", () => seasonPan(-seasonShift));
}

function seasonConflictText(c) {
  const [first, second] = c.races;
  const level = c.level === "short" ? "too close" : "tight";
  let head;
  if (c.kind === "gap") {
    head = `${first} → ${second}: ${c.gap_weeks} weeks apart, ${c.needed_weeks[0]}-${c.needed_weeks[1]} advised (${level})`;
  } else if (c.kind === "a_races") {
    head = `${c.races.length} A races within 12 months (${level}: 2 advised, 3 at most)`;
  } else {
    head = `${c.races.length} races of 155 km-effort or more within 12 months (2 at most)`;
  }
  const options = c.suggestions.map((s) =>
    s.action === "downgrade" ? `run ${s.race} as ${s.priority}`
      : s.action === "finish" ? `run ${s.race} for the finish` : `drop ${s.races.join(" or ")}`);
  return `${head}. Options: ${options.join("; ")}.`;
}

async function renderSeasonTimeline() {
  const box = document.getElementById("season-timeline");
  if (!box) return;
  const events = [...goalsState.events].sort((a, b) => a.event_date.localeCompare(b.event_date));
  const data = await (await fetch("/api/goals/season")).json();
  box.replaceChildren();
  if (!events.length) {
    box.hidden = true;
    return;
  }
  box.hidden = false;
  seasonData = { events, conflicted: new Set(data.conflicts.flatMap((c) => c.race_ids)) };
  const months = el("div", "season-months");
  const track = el("div", "season-track");
  track.title = "Scroll or drag to move the window; double-click: back to today";
  seasonBindPan(track);
  box.append(months, track, el("p", "season-goals"));
  // drawn while the tab was hidden (no widths) or after a resize: the month names are thinned again
  new ResizeObserver(() => seasonThinMonths(months)).observe(months);
  seasonDraw();
  if (data.conflicts.length) {
    const list = el("div", "advice-list season-conflicts"); // rows as the Plan warnings (ui_states.js)
    data.conflicts.forEach((c) => list.appendChild(adviceRow({ text: seasonConflictText(c) })));
    box.appendChild(list);
  }
}
