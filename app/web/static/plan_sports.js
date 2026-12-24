// Other sports of a plan (skiing, tennis...): a sport and a duration in hours, shown on their day in a neutral colour,
// without effect on the runs (app/plan/other_sports.py). Every week: chosen in the "Layout" step of a new plan, kept in
// the hidden field plan-sports ("5:ski:180,2:tennis:90"). One day only: "+" of a saved plan (plan_edit.js).

// same keys and names as SPORTS (server); icon of icons.js
const PLAN_SPORTS = [
  ["ski", "Skiing", "ski"], ["xc_ski", "Cross-country skiing", "xc_ski"], ["snowshoe", "Snowshoeing", "snowshoe"],
  ["tennis", "Tennis", "tennis"], ["padel", "Padel", "padel"], ["badminton", "Badminton / squash", "badminton"],
  ["football", "Football", "football"], ["team", "Team sport", "team"], ["swim", "Swimming", "swim"],
  ["cycling", "Cycling", "ride"], ["climbing", "Climbing", "climbing"], ["hike", "Hiking", "hike"],
  ["rowing", "Rowing", "rowing"], ["combat", "Combat sport", "combat"], ["yoga", "Yoga / Pilates", "yoga"],
  ["dance", "Dance", "dance"], ["other", "Other sport", "other"],
];
const planSport = (key) => PLAN_SPORTS.find(([k]) => k === key) || PLAN_SPORTS[PLAN_SPORTS.length - 1];

// Sport and duration fields, shared by the layout and by the editor of a day; `minutes()`: null when out of range
function planSportFields() {
  const sport = el("select");
  sport.setAttribute("aria-label", "Sport");
  planFillSelect(sport, PLAN_SPORTS.map(([k, label]) => [k, label]), "ski");
  const hours = el("input");
  Object.assign(hours, { type: "number", min: 0.25, max: 10, step: 0.25, value: 1 });
  hours.setAttribute("aria-label", "Duration (hours)");
  hours.title = "Duration in hours (1.5 = 1 h 30)";
  const minutes = () => {
    const n = Math.round(parseFloat(hours.value) * 60);
    return n >= 15 && n <= 600 ? n : null;
  };
  return { sport, hours, minutes };
}

// { "5": ["ski", 180] } <-> "5:ski:180"
function planSportsRead() {
  return Object.fromEntries(document.getElementById("plan-sports").value.split(",").filter(Boolean)
    .map((x) => x.split(":")).map(([d, k, m]) => [d, [k, Number(m)]]));
}

function planSportsWrite(byDay) {
  const input = document.getElementById("plan-sports");
  input.value = Object.entries(byDay).map(([d, [k, m]]) => `${d}:${k}:${m}`).join(",");
  input.dispatchEvent(new Event("change"));
}

// Drop on another day of the template week; a sport already there takes the freed day
function planSportMove(from, to) {
  const byDay = planSportsRead();
  if (from === to || !byDay[from]) return;
  const [moved, other] = [byDay[from], byDay[to]];
  delete byDay[from];
  if (other) byDay[from] = other;
  byDay[to] = moved;
  planSportsWrite(byDay);
}

// Tile of the template week; `name`: day shown when nothing else is planned
function planSportChip(day, [key, minutes], name = null) {
  const chip = el("span", "plan-wp-day plan-wp-o is-draggable");
  if (name) chip.appendChild(el("span", "plan-wp-name", name));
  const note = el("span", "plan-wp-note", fmtDuration(minutes * 60));
  chip.append(el("span", "plan-wp-kind", planSport(key)[1]), note);
  const del = el("button", "plan-wp-del");
  del.appendChild(signIcon("close"));
  del.type = "button";
  del.title = `Remove ${planSport(key)[1]} from every week`;
  del.addEventListener("click", () => {
    const byDay = planSportsRead();
    delete byDay[day];
    planSportsWrite(byDay);
  });
  note.appendChild(del);
  chip.draggable = true;
  chip.title = "Every week. Drag onto another day";
  chip.addEventListener("dragstart", (e) => {
    e.stopPropagation(); // the run of the day stays in place
    e.dataTransfer.setData("text/plain", `sport:${day}`);
    e.dataTransfer.effectAllowed = "move";
    chip.classList.add("is-dragging");
  });
  chip.addEventListener("dragend", () => chip.classList.remove("is-dragging"));
  return chip;
}

// "+ Other sport" under the template week: day, sport, duration
function planSportsInit(value) {
  document.getElementById("plan-sports").value = value || "";
  const box = document.getElementById("plan-sports-box");
  if (box.childElementCount) return;
  const open = el("button", "wk-secondary", "+ Other sport");
  open.type = "button";
  open.title = "Skiing, tennis...: shown every week, without effect on the runs";
  const row = el("span", "plan-sports-form");
  row.hidden = true;
  const day = el("select");
  day.setAttribute("aria-label", "Day");
  planFillSelect(day, PLAN_LAYOUT_DAYS.map((d, i) => [String(i), d]), "5");
  const { sport, hours, minutes } = planSportFields();
  const add = el("button", null, "Add every week");
  add.type = "button";
  const cancel = el("button", "wk-secondary", "Cancel");
  cancel.type = "button";
  const show = (on) => {
    row.hidden = !on;
    open.hidden = on;
  };
  open.addEventListener("click", () => show(true));
  cancel.addEventListener("click", () => show(false));
  add.addEventListener("click", () => {
    if (minutes() === null) {
      hours.reportValidity();
      return;
    }
    show(false);
    planSportsWrite({ ...planSportsRead(), [day.value]: [sport.value, minutes()] });
  });
  row.append(day, sport, hours, el("span", "plan-sports-unit", "h"), add, cancel);
  box.append(open, row);
}
