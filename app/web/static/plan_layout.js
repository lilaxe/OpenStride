// New plan form, "Layout" step: day of the long run and of the quality
// and easy runs (app/plan/week_layout.py), set by dragging the workouts of the template-week preview
// computed by the server (plan.layout). The chosen days are kept in hidden fields (read by
// plan.js with the other form preferences); easy runs: the list of their days ("0,2,4"), empty = automatic.
// Days offered according to the chosen number of qualities (plan-quality): 0 none, 1 "Quality"
// only, 2 "Quality" and "Quality 2", 3 all three.

const PLAN_LAYOUT_DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"];
const PLAN_LAYOUT_SELECTS = ["plan-long-day", "plan-q1-day", "plan-q2-day", "plan-q3-day"];
const PLAN_LAYOUT_INPUTS = [...PLAN_LAYOUT_SELECTS, "plan-easy-days", "plan-strength-days"];
const PLAN_LAYOUT_KINDS = {
  Q1: ["Q", "Quality"],
  Q2: ["Q", "Quality"],
  L: ["L", "Long"],
  E: ["E", "Easy"],
};

function planLayoutInit(prefs) {
  const options = [["", "Auto"], ...PLAN_LAYOUT_DAYS.map((d, i) => [String(i), d])];
  planFillSelect(document.getElementById("plan-long-day"), options, prefs.longDay ?? "");
  planFillSelect(document.getElementById("plan-q1-day"), options, prefs.q1Day ?? "");
  planFillSelect(document.getElementById("plan-q2-day"), options, prefs.q2Day ?? "");
  planFillSelect(document.getElementById("plan-q3-day"), options, prefs.q3Day ?? "");
  document.getElementById("plan-easy-days").value = prefs.easyDays ?? "";
  document.getElementById("plan-strength-days").value = prefs.strengthDays ?? "";
  planSportsInit(prefs.sports); // plan_sports.js
}

// Chosen number of qualities: -2 none, -1 one, 0 two, +1 three (plan-quality value)
function planLayoutQualityDelta(prefs) {
  const v = planControlsReady ? document.getElementById("plan-quality").value : prefs.quality;
  return parseInt(v || "0", 10) || 0;
}

function planLayoutPrefs() {
  const v = (id) => document.getElementById(id).value;
  return { longDay: v("plan-long-day"), q1Day: v("plan-q1-day"), q2Day: v("plan-q2-day"), q3Day: v("plan-q3-day"), easyDays: v("plan-easy-days"), strengthDays: v("plan-strength-days"), sports: v("plan-sports") };
}

// /api/plan parameters: long_day, quality_days ("1,3"; one quality: its only day, kept
// by the server), q3_day (3 qualities), easy_days ("0,2,4")
function planLayoutParams(params, prefs) {
  const get = (id, pref) => (planControlsReady ? document.getElementById(id).value : pref) || "";
  const easy = get("plan-easy-days", prefs.easyDays);
  if (easy) params.set("easy_days", easy);
  const strength = get("plan-strength-days", prefs.strengthDays);
  if (strength) params.set("strength_days", strength);
  const sports = get("plan-sports", prefs.sports);
  if (sports) params.set("sports", sports);
  const delta = planLayoutQualityDelta(prefs);
  const longDay = get("plan-long-day", prefs.longDay);
  if (longDay) params.set("long_day", longDay);
  if (delta <= -2) return;
  const q2Box = document.getElementById("plan-q2-box");
  const q2 = delta <= -1 || (q2Box && q2Box.hidden) ? "" : get("plan-q2-day", prefs.q2Day);
  const days = [get("plan-q1-day", prefs.q1Day), q2].filter((d) => d && d !== longDay);
  const unique = [...new Set(days)];
  if (unique.length) params.set("quality_days", unique.join(","));
  const q3 = delta >= 1 ? get("plan-q3-day", prefs.q3Day) : "";
  if (q3 && q3 !== longDay && !unique.includes(q3)) params.set("q3_day", q3);
}

// Day of each draggable workout of the preview: { "6": "plan-long-day", "1": "plan-q1-day", ... }
let planLayoutSources = {};
// Days of the easy runs of the preview (numbers)
let planLayoutEasyDays = [];

function planLayoutSetEasy(days) {
  const input = document.getElementById("plan-easy-days");
  input.value = [...new Set(days)].sort((a, b) => a - b).join(",");
  input.dispatchEvent(new Event("change"));
}

// Days of the strength sessions of the preview (numbers)
let planLayoutStrengthDays = [];

// Drop of a strength session on a day, with or without a run: the displayed days are fixed, this one moves
function planLayoutMoveStrength(from, to) {
  if (planLayoutStrengthDays.includes(to)) return;
  const input = document.getElementById("plan-strength-days");
  input.value = planLayoutStrengthDays.map((d) => (d === from ? to : d)).sort((a, b) => a - b).join(",");
  input.dispatchEvent(new Event("change"));
}

// Strength session: a tile like the runs; under the run of the day, or alone on a rest day (`name`)
function planStrengthChip(day, name = null) {
  const chip = el("span", "plan-wp-day plan-wp-s is-draggable");
  if (name) chip.appendChild(el("span", "plan-wp-name", name));
  chip.appendChild(el("span", "plan-wp-kind", "Strength"));
  chip.draggable = true;
  chip.title = "Drag onto another day";
  chip.addEventListener("dragstart", (e) => {
    e.stopPropagation(); // the run of the day stays in place
    e.dataTransfer.setData("text/plain", `strength:${day}`);
    e.dataTransfer.effectAllowed = "move";
    chip.classList.add("is-dragging");
  });
  chip.addEventListener("dragend", () => chip.classList.remove("is-dragging"));
  return chip;
}

// Fewer sessions than chosen days: the first ones are kept (runs before the plan is reloaded)
document.getElementById("plan-strength").addEventListener("change", (e) => {
  const input = document.getElementById("plan-strength-days");
  input.value = input.value.split(",").filter(Boolean).slice(0, Number(e.target.value)).join(",");
});

// Drop of an easy run on a day: a rest day gives it its place; a hard workout there takes the easy run's
// day (swap). The displayed hard days are fixed first, so that the other workouts stay in place.
function planLayoutMoveEasy(from, to) {
  Object.entries(planLayoutSources).forEach(([d, id]) => (document.getElementById(id).value = d));
  const hard = planLayoutSources[String(to)];
  if (hard) document.getElementById(hard).value = String(from);
  planLayoutSetEasy(planLayoutEasyDays.map((d) => (d === from ? to : d)));
}

// Drop of a workout on a day: the displayed days are fixed (so that the other workouts stay in place),
// then the dragged one takes the target day. Two hard workouts may share a day: flagged.
function planLayoutMove(selectId, day) {
  Object.entries(planLayoutSources).forEach(([d, id]) => (document.getElementById(id).value = d));
  const origin = Object.keys(planLayoutSources).find((d) => planLayoutSources[d] === selectId);
  // dropped on an easy run: it takes the day the workout leaves (swap)
  if (planLayoutEasyDays.includes(day) && origin !== undefined) {
    document.getElementById("plan-easy-days").value = planLayoutEasyDays.map((d) => (d === day ? Number(origin) : d)).join(",");
  }
  const select = document.getElementById(selectId);
  select.value = String(day);
  select.dispatchEvent(new Event("change"));
}

// `col`: column of the day, where a workout is dropped; `chip`: its run or rest tile
function planLayoutBindDrag(col, chip, day) {
  const source = planLayoutSources[String(day)] || (planLayoutEasyDays.includes(day) ? `easy:${day}` : "");
  if (source) {
    chip.draggable = true;
    chip.classList.add("is-draggable");
    chip.title = "Drag onto another day";
    chip.addEventListener("dragstart", (e) => {
      e.dataTransfer.setData("text/plain", source);
      e.dataTransfer.effectAllowed = "move";
      chip.classList.add("is-dragging");
    });
    chip.addEventListener("dragend", () => chip.classList.remove("is-dragging"));
  }
  col.addEventListener("dragover", (e) => {
    e.preventDefault();
    col.classList.add("is-drop");
  });
  col.addEventListener("dragleave", () => col.classList.remove("is-drop"));
  col.addEventListener("drop", (e) => {
    e.preventDefault();
    col.classList.remove("is-drop");
    const id = e.dataTransfer.getData("text/plain");
    if (id.startsWith("strength:")) planLayoutMoveStrength(Number(id.slice(9)), day);
    else if (id.startsWith("sport:")) planSportMove(id.slice(6), String(day)); // plan_sports.js
    else if (id.startsWith("easy:")) {
      const from = Number(id.slice(5));
      if (from !== day && !planLayoutEasyDays.includes(day)) planLayoutMoveEasy(from, day);
    } else if (PLAN_LAYOUT_SELECTS.includes(id) && planLayoutSources[String(day)] !== id) planLayoutMove(id, day);
  });
}

// Chosen days that hold two hard workouts: [[day, ["Long run", "Quality"]], ...]
function planLayoutClashes() {
  const names = { "plan-long-day": "Long run", "plan-q1-day": "Quality", "plan-q2-day": "Quality 2", "plan-q3-day": "Quality 3" };
  const byDay = {};
  PLAN_LAYOUT_SELECTS.forEach((id) => {
    const select = document.getElementById(id);
    if (!select.value || select.closest("label").hidden) return;
    (byDay[select.value] = byDay[select.value] || []).push(names[id]);
  });
  return Object.entries(byDay).filter(([, list]) => list.length > 1);
}

document.getElementById("plan-layout-auto").addEventListener("click", () => {
  PLAN_LAYOUT_INPUTS.forEach((id) => (document.getElementById(id).value = ""));
  document.getElementById("plan-long-day").dispatchEvent(new Event("change"));
});

// Days offered: according to the qualities of the template week (number of runs) and the chosen number
function planLayoutOffered(tpl, delta) {
  const nQuality = Object.values(tpl).filter((k) => k === "Q1" || k === "Q2").length;
  document.getElementById("plan-long-day").closest("label").hidden = !Object.values(tpl).includes("L");
  document.getElementById("plan-q1-day").closest("label").hidden = nQuality < 1 || delta <= -2;
  document.getElementById("plan-q2-box").hidden = nQuality < 2 || delta <= -1;
  document.getElementById("plan-q3-box").hidden = nQuality < 2 || delta < 1;
}

// Preview: qualities removed as easy runs (a single one: that of the chosen day)
function planLayoutQualities(tpl, delta) {
  const qDays = Object.keys(tpl).filter((d) => tpl[d] === "Q1" || tpl[d] === "Q2");
  if (delta <= -2) qDays.forEach((d) => (tpl[d] = "E"));
  else if (delta === -1 && qDays.length > 1) {
    const chosen = document.getElementById("plan-q1-day").value;
    const keep = qDays.includes(chosen) ? chosen : qDays.find((d) => tpl[d] === "Q1");
    qDays.forEach((d) => (tpl[d] = d === keep ? "Q1" : "E"));
  }
}

// 3rd quality on its day
function planLayoutThird(tpl) {
  const q3 = document.getElementById("plan-q3-day").value;
  if (!q3 || (tpl[q3] && tpl[q3] !== "E")) return;
  planLayoutSources[q3] = "plan-q3-day";
  if (!tpl[q3]) { // rest day: an easy run gives up its place (same number of runs)
    const donor = Object.keys(tpl).filter((d) => tpl[d] === "E").pop();
    if (donor !== undefined) delete tpl[donor];
  }
  tpl[q3] = "Q2";
}

// A day of the preview: workout, strength, other sport
function planLayoutDay(name, i, tpl, sports) {
  const [kind, label] = PLAN_LAYOUT_KINDS[tpl[String(i)]] || [null, "Rest"];
  const chip = el("span", `plan-wp-day${kind ? ` plan-wp-${kind.toLowerCase()}` : " plan-wp-rest"}`);
  chip.append(el("span", "plan-wp-name", name.slice(0, 3)), el("span", "plan-wp-kind", label));
  const col = el("div", "plan-wp-col");
  const strength = planLayoutStrengthDays.includes(i);
  if (kind || !(strength || sports[i])) col.appendChild(chip);
  if (strength) col.appendChild(planStrengthChip(i, kind ? null : name.slice(0, 3)));
  if (sports[i]) col.appendChild(planSportChip(String(i), sports[i], kind || strength ? null : name.slice(0, 3)));
  planLayoutBindDrag(col, chip, i);
  return col;
}

// Two hard workouts on a day, strength before the long run, hard workouts in a row
function planLayoutAlerts(tpl, pairs) {
  const short = (d) => PLAN_LAYOUT_DAYS[d].slice(0, 3);
  const alerts = planLayoutClashes().map(([d, list]) =>
    `${list.join(" and ")} on ${PLAN_LAYOUT_DAYS[d]}: two hard workouts on the same day, the plan moves one of them.`);
  planLayoutStrengthDays.filter((d) => tpl[d] === "L" || tpl[(d + 1) % 7] === "L").forEach((d) =>
    alerts.push(`Strength on ${PLAN_LAYOUT_DAYS[d]}, ${tpl[d] === "L" ? "the day of" : "the day before"} the long run: tired legs, another day is better.`));
  if (pairs.length) {
    alerts.push(`Hard workouts in a row: ${pairs.map(([a, b]) => `${short(a)} → ${short(b)}`).join(", ")}. ` +
      "Possible, but an easy day in between improves recovery.");
  }
  return alerts;
}

// Template week preview (draggable workouts) and the alerts: same day, hard workouts in a row
function planRenderLayout(plan) {
  const box = document.getElementById("plan-week-preview");
  const warn = document.getElementById("plan-layout-warn");
  const layout = plan && plan.layout;
  box.replaceChildren();
  warn.hidden = true;
  if (!layout) return;
  const tpl = { ...(layout.template || {}) };
  const delta = planLayoutQualityDelta({});
  planLayoutOffered(tpl, delta);
  planLayoutQualities(tpl, delta);
  // which hidden select each displayed hard workout belongs to (drag and drop)
  planLayoutSources = {};
  const selects = { L: "plan-long-day", Q1: "plan-q1-day", Q2: "plan-q2-day" };
  Object.keys(tpl).filter((d) => selects[tpl[d]]).forEach((d) => (planLayoutSources[d] = selects[tpl[d]]));
  if (delta >= 1) planLayoutThird(tpl);
  planLayoutStrengthDays = layout.strength || [];
  planLayoutEasyDays = Object.keys(tpl).filter((d) => tpl[d] === "E").map(Number);
  const sports = planSportsRead();
  box.append(...PLAN_LAYOUT_DAYS.map((name, i) => planLayoutDay(name, i, tpl, sports)));
  document.getElementById("plan-layout-auto").hidden = !PLAN_LAYOUT_INPUTS.some((id) => document.getElementById(id).value);
  const alerts = planLayoutAlerts(tpl, layout.adjacent_hard || []);
  warn.textContent = alerts.join(" ");
  warn.hidden = !alerts.length;
}
