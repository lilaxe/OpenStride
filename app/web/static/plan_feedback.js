// Plan tab: perceived effort of workouts (RPE 1-10, pain) and plan intensity slider
// (app/plan/feedback.py, generator.ADJUST_EFFECTS). RPE is recorded on each completed run; the
// "Perceived effort" card (saved plan) summarises the current week and the past week, suggests
// a slider position and applies it on request (upcoming weeks recomputed).
// Uses el() (performance.js), planSend() (plan_edit.js), loadPlan() (plan.js).

const PLAN_ADJUST_LEVELS = [
  [-2, "Unload", "Volume −15 %, paces −1, 2nd quality workout replaced by an easy run, shortened long run"],
  [-1, "Lighter", "Volume −8 %, paces −0.5, shortened long run"],
  [0, "Normal", "The plan as computed"],
  [1, "More", "Volume +5 %, paces +0.5"],
  [2, "Ambitious", "Volume +8 %, paces +1 (never during the taper)"],
];
const PLAN_RPE_HINT = "RPE: perceived effort of the workout, from 1 (very easy) to 10 (maximal). " +
  "Guides: easy run 2-3, long run 4-5, threshold 6-7, MAS 8-9, race 9-10.";

// Colour class of an RPE (easy → maximal).
function planRpeClass(rpe) {
  if (!rpe) return "";
  return rpe <= 3 ? "rpe-easy" : rpe <= 5 ? "rpe-moderate" : rpe <= 7 ? "rpe-hard" : "rpe-max";
}

async function planSaveFeedback(run, rpe, pain) {
  try {
    const res = await fetch(`/api/activities/${run.id}/feedback`, {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ rpe: rpe || null, pain }),
    });
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    run.rpe = rpe || null;
    run.pain = pain;
    if (planLastData && planLastData.saved) loadPlan(); // perceived effort summary recomputed
  } catch (e) {
    planEditMessage(`RPE not saved: ${e.message}`);
  }
}

// Line of a completed run: name, km, duration, then RPE selector and pain (running only).
// "Done" tile of a completed run, under the workouts of the day (own colour, distinct from the
// planned workouts). Running: click = detail window (plan_session.js), compared with the workout
// planned that day if there is one, otherwise the run alone; RPE and pain recorded in the tile.
function planDoneItem(run, day = null) {
  const ride = run.sport === "ride";
  const item = el("div", "plan-done" + (ride ? " plan-done-ride" : ""));
  const head = el("div", "plan-done-head");
  head.appendChild(el("span", "plan-done-kind", ride ? "✓ Done · bike" : "✓ Done"));
  if (run.run_type) head.appendChild(planRunTypeTag(run.run_type));
  item.appendChild(head);
  item.appendChild(el("strong", "plan-done-name", run.name || "Run"));
  item.appendChild(el("span", "plan-done-total",
    `${String(run.distance_km)} km` + (run.moving_time_s ? ` · ${planDuration(run.moving_time_s)}` : "")));
  if (!ride && run.id != null && day) {
    item.classList.add("plan-done-open");
    item.tabIndex = 0;
    item.setAttribute("role", "button");
    item.title = "Click: run detail (watch laps, comparison with the planned workout)";
    const planned = (day.sessions || []).find((x) => ["E", "Q", "L", "T"].includes(x.kind));
    const open = (e) => {
      if (e.target.closest("button, select, input, label")) return;
      planOpenRunDetail(day.date, planned); // plan_session.js
    };
    item.addEventListener("click", open);
    item.addEventListener("keydown", (e) => {
      if (e.key === "Enter" || e.key === " ") {
        e.preventDefault();
        open(e);
      }
    });
  }
  if (run.sport !== "run" || run.id == null) return item;
  const box = el("span", "plan-rpe");
  const select = el("select", `plan-rpe-select ${planRpeClass(run.rpe)}`);
  select.title = PLAN_RPE_HINT;
  select.setAttribute("aria-label", "Workout RPE (1 to 10)");
  select.appendChild(new Option("RPE ?", ""));
  for (let i = 1; i <= 10; i += 1) select.appendChild(new Option(`RPE ${i}`, String(i)));
  select.value = run.rpe ? String(run.rpe) : "";
  const pain = el("label", "plan-pain");
  pain.title = "Pain during or after the workout: the plan will suggest a cautious week";
  const check = el("input");
  check.type = "checkbox";
  check.checked = Boolean(run.pain);
  pain.append(check, document.createTextNode(" pain"));
  select.addEventListener("change", () => planSaveFeedback(run, Number(select.value), check.checked));
  check.addEventListener("change", () => planSaveFeedback(run, Number(select.value), check.checked));
  box.append(select, pain);
  item.appendChild(box);
  return item;
}

// Adherence to the plan (plan/tracking.py): workouts done, partial, missed, and km done within the plan,
// over the whole plan and over the last weeks; shown above the list of weeks.
function planAdherenceTitle(a) {
  return `${a.count} workouts up to today: ${a.done} done, ${a.partial} partial, ${a.missed} missed. ` +
    `${a.done_km} km done within the plan out of ${a.planned_km} km planned (a longer run does not make up for a missed one).`;
}

function planRenderAdherence(plan) {
  const box = document.getElementById("plan-adherence");
  box.replaceChildren();
  const a = plan.adherence;
  box.hidden = !a || !a.count;
  if (box.hidden) return;
  const chips = el("div", "help-chips");
  const chip = (text, title, cls = "") => {
    const c = el("span", `help-chip ${cls}`.trim(), text);
    if (title) c.title = title;
    chips.appendChild(c);
  };
  chip(`${a.done}/${a.count} workouts done`, planAdherenceTitle(a));
  if (a.partial) chip(`${a.partial} partial`, "Between 25 % and 75 % of the planned distance.");
  if (a.missed) chip(`${a.missed} missed`, "No run covering the workout (a run of the day before or after counts).", "help-chip-warn");
  chip(`${a.km_pct} % of planned km`, "Km done within the plan, workout by workout, over the planned km of past workouts.");
  const r = a.recent;
  if (r && r.count && a.recent_weeks > 1) {
    chip(`last ${a.recent_weeks} weeks: ${r.done}/${r.count} · ${r.km_pct} % km`, planAdherenceTitle(r));
  }
  box.appendChild(chips);
}

// Strength on a past day or today: "done" box, stored in the strength log
// (/api/strength/log, Strength tab).
function planMarkStrength(d, sessionEls, today) {
  if (d.date > today) return;
  d.sessions.forEach((s, i) => {
    if (s.kind !== "S" || !sessionEls[i]) return;
    const entry = (d.strength_done || []).find((x) => x.session_id === s.id);
    const label = el("label", "plan-strength-done");
    const box = el("input");
    box.type = "checkbox";
    box.checked = Boolean(entry);
    label.append(box, document.createTextNode(entry ? " done" : " done?"));
    label.title = "Tick when the strength workout is done: it goes into the strength log (Strength tab).";
    box.addEventListener("change", async () => {
      box.disabled = true;
      const minutes = Math.round((s.total_s || 0) / 60) || null;
      const res = entry
        ? await fetch(`/api/strength/log/${entry.id}`, { method: "DELETE" })
        : await fetch("/api/strength/log", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ date: d.date, name: s.name, session_id: s.id, minutes }),
        });
      if (res.ok) loadPlan();
      else box.disabled = false;
    });
    sessionEls[i].querySelector(".plan-session-head").appendChild(label);
    if (entry) sessionEls[i].classList.add("plan-session-done");
  });
}

// Workout type detected on the completed run (app/fitness/run_type.py), tinted like the closest
// plan workout (easy run, long run, quality)
function planRunTypeTag(rt) {
  const cls = (PLAN_KIND[rt.kind] || {}).cls || "";
  const tag = el("span", `plan-run-type ${cls}` + (rt.key === "unknown" ? " is-unknown" : ""), rt.label);
  tag.title = "Type detected from the structure of the workout (steps, laps), the training effect and the time in zones 4-5 from the watch, then the distance";
  return tag;
}

// Summary of a perceived effort week, one line.
function planFeedbackWeekText(w, label) {
  if (!w) return null;
  const parts = [`${w.done}/${w.planned} done`];
  if (w.rpe_avg != null) parts.push(`RPE ${String(w.rpe_avg)}` + (w.rpe_expected != null ? ` (~${w.rpe_expected} expected)` : ""));
  if (w.ratio != null) parts.push(`load × ${String(w.ratio)}`);
  if (w.readiness != null) parts.push(`recovery ${w.readiness}/100`);
  if (w.pain) parts.push("pain");
  return `${label}: ${parts.join(" · ")}`;
}

function planFeedbackInfo() {
  const frag = document.createDocumentFragment();
  frag.append(
    el("span", "ib-title", "Perceived effort and intensity"),
    el("span", "ib-lead", "Acts on the upcoming weeks only."),
    ...PLAN_ADJUST_LEVELS.map(([lvl, name, what]) => el("span", "ib-row", `${lvl > 0 ? "+" : ""}${lvl} ${name}: ${what}`)),
    el("span", "ib-note", "Suggestion (hover the highlighted level): from your RPE, workouts done and recovery."),
  );
  return frag;
}

// Average RPE shown in the intensity tile: past week, otherwise current week.
function planRpeMetric(fb) {
  // chip "RPE 4.5" (as the training status), coloured by effort; period and guides on hover
  const pick = [[fb.last, "past week"], [fb.current, "this week"]].find(([w]) => w && w.rpe_avg != null);
  const box = el("span", "plan-adjust-rpe " + (pick ? planRpeClass(Math.round(pick[0].rpe_avg)) : ""),
    pick ? `RPE ${String(pick[0].rpe_avg)}` : "RPE —");
  box.title = (pick ? `Average RPE, ${pick[1]} (${pick[0].rated} rated)` : "Average RPE: no rated workout") + "\n" + PLAN_RPE_HINT;
  return box;
}

// Intensity tile ("Plan management" bar): average RPE + horizontal −2..+2 slider.
// tipBuild(description): rich hover content of the suggested level (the current one when it is kept).
function planAdjustControl(fb, tipBuild = null) {
  const sugg = fb.suggestion || { level: fb.level, delta: 0 };
  const tipLevel = sugg.delta ? sugg.level : fb.level;
  const tile = el("div", "plan-adjust");
  const head = el("div", "plan-adjust-head");
  head.appendChild(el("span", "plan-adjust-title", "Plan intensity"));
  head.appendChild(planRpeMetric(fb));
  tile.appendChild(head);
  const row = el("div", "plan-adjust-row");
  PLAN_ADJUST_LEVELS.forEach(([lvl, name, what]) => {
    const b = el("button", "plan-adjust-btn" + (lvl === fb.level ? " active" : "") + (sugg.delta && lvl === sugg.level ? " suggested" : ""));
    b.type = "button";
    const desc = `${name}: ${what}` + (sugg.delta && lvl === sugg.level
      ? ` — suggested from your perceived effort${sugg.provisional ? " (provisional, current week)" : ""}` : "");
    // suggested level: its description, then the perceived effort and the suggestion (tooltip.js)
    if (tipBuild && lvl === tipLevel) tipSetRich(b, () => tipBuild(desc));
    else b.title = desc;
    b.appendChild(el("strong", null, `${lvl > 0 ? "+" : ""}${lvl}`));
    b.appendChild(el("span", null, name));
    b.addEventListener("click", () => {
      if (lvl !== fb.level) planSend("PUT", "/adjust", { level: lvl });
    });
    row.appendChild(b);
  });
  tile.appendChild(row);
  const unwell = planUnwellBanner();
  if (unwell) tile.appendChild(unwell);
  return tile;
}

// "Unwell" period still running (set before the menu was removed: the −1 / −2 slider levels cover it):
// banner with the end date and "I feel better"; nothing otherwise.
function planUnwellBanner() {
  const unwell = planLastData && planLastData.unwell;
  if (!unwell) return null;
  const box = el("div", "plan-unwell is-active");
  const until = planDate(unwell.until, { weekday: "long", day: "2-digit", month: "2-digit" });
  box.appendChild(el("span", null, `Unwell (${unwell.level}) until ${until}, then back to the plan slider.`));
  const stop = el("button", "wk-secondary", "I feel better");
  stop.type = "button";
  stop.addEventListener("click", () => planSend("PUT", "/unwell", { level: 0 }));
  box.appendChild(stop);
  return box;
}

function planRenderFeedback(data) {
  // tile to the right of the "Plan management" bar: RPE, slider, perceived effort of the 2 weeks
  const tile = document.getElementById("plan-adjust-box");
  const fb = data.feedback;
  tile.hidden = !data.saved || !fb || !data.plan;
  if (tile.hidden) return;
  // perceived effort of the 2 weeks, suggestion and adaptation of the next days: on hover of the
  // suggested level (the current one when it is kept), to keep the tile short
  const sugg = fb.suggestion || { level: fb.level, delta: 0, reasons: [] };
  const label = (lvl) => (PLAN_ADJUST_LEVELS.find(([l]) => l === lvl) || [0, "Normal"])[1];
  const sign = (v) => `${v > 0 ? "+" : v < 0 ? "−" : ""}${Math.abs(v)}`;
  const reasons = (sugg.reasons || []).map((r) => r.replace(/\.+$/, ""));
  const weeks = [planFeedbackWeekText(fb.last, "Past wk"), planFeedbackWeekText(fb.current, "This wk")].filter(Boolean);
  // easy runs of the next days adapted to the latest RPE (app/plan/easy_runs.py)
  const ea = data.plan.easy_adapt;
  const n = ea && ea.state !== "neutral" && ea.changed ? ea.changed.length : 0;
  const tipBuild = (desc) => {
    const frag = document.createDocumentFragment();
    frag.append(el("span", "ib-lead", desc));
    if (weeks.length) frag.append(el("span", "ib-sec", "Perceived effort"), ...weeks.map((t) => el("span", "ib-row", t)));
    frag.append(
      el("span", "ib-sec", "Suggestion"),
      el("span", "ib-row", (sugg.delta ? `${sign(sugg.level)} ${label(sugg.level)}` : `${sign(fb.level)} keep the level`) +
        (reasons.length ? `: ${reasons.join(" · ")}` : ": no reason to change the level")),
      ...(sugg.provisional ? [el("span", "ib-row", "Provisional: current week, for lack of a finished rated week; may change by Sunday")] : []),
      el("span", "ib-sec", "Next days"),
      el("span", "ib-row", n
        ? `${n} easy workout${n > 1 ? "s" : ""} ${ea.state === "fatigue" ? "lightened" : "lengthened"}: ${ea.reasons.join(" · ")}`
        : "As planned: latest RPE in line with the plan"),
      el("span", "ib-note", "A suggestion only: the level changes when you select it."),
    );
    return frag;
  };
  const control = planAdjustControl(fb, tipBuild);
  control.querySelector(".plan-adjust-title").appendChild(planInfoBubble(planFeedbackInfo())); // plan_status.js
  tile.replaceChildren(control);
}
