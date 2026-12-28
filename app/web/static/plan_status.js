// "Versions" button of the plan bar, next to "Update"
const PLAN_VERSIONS_BTN = document.getElementById("plan-versions-btn");
// "Plan" selector label: the saved plan status appears on its hover
const PLAN_PICKER_LABEL = document.querySelector(".plan-picker label");

// Plan tab: plan status.
// - saved plan (on hover of the plan selector): version, date of the last computation, runs completed since, and whether an
//   update is worthwhile, or the tuning changed (the "Update" button is only highlighted in that case);
// - new plan: what saving brings.
// A saved plan follows the recorded runs and the Analysis tab when it is opened (app/plan/saved.py follow): what changed is
// told once, by planFollowBanner.
// Uses el(), planDate(), planDateTime(), planFmtTime() from plan.js.

const PLAN_UPDATE_STALE_DAYS = 7; // last computation older: update advised
function planDaysSince(iso) {
  return Math.floor((Date.now() - new Date(iso).getTime()) / 86400000);
}

// Should the plan be updated? { worth, reason } according to the runs completed and the age of the computation.
function planUpdateAdvice(saved, calibration = null) {
  if (calibration && calibration.changed) {
    const fmt = (v) => `${v > 0 ? "+" : ""}${String(v)} %`;
    return { worth: true, calibration: true,
      reason: `MAS / VO2max calibration changed (${fmt(calibration.plan_pct)} → ${fmt(calibration.current_pct)}): update the workouts to apply it` };
  }
  // a race no plan can follow (beyond the planned range): said, without an update to press
  if (saved.race_change?.problem) return { worth: false, calendar: true, blocked: true,
    reason: `${saved.race_change.summary}. No update possible. ${saved.race_change.problem} The plan stays as it was` };
  if (saved.race_change) return { worth: true, calendar: true, reason: `${saved.race_change.summary}. Update the plan to follow it${saved.race_change.warning ? `. ${saved.race_change.warning.replace(/\.$/, "")}` : ""}` };
  // B / C races added or removed in Calendar: the next update places them (app/plan/saved_changes.py season_change)
  if (saved.season_change) return { worth: true, calendar: true, reason: `Calendar changed (${saved.season_change.summary.replace(/^season: /, "")}): update to place them` };
  if (saved.trip_change) return { worth: true, calendar: true, reason: `${saved.trip_change.summary}: update to place them` };
  if (saved.terrain_change) return { worth: true, calendar: true, reason: `${saved.terrain_change.summary}: update to apply it` };
  if (saved.interruption_change) return { worth: true, calendar: true, reason: `${saved.interruption_change.summary}: update to apply it` };
  const n = saved.pending ? saved.pending.new_activities : 0;
  const computed = saved.version ? saved.version.computed_at : saved.updated_at;
  const age = planDaysSince(computed);
  if (n > 0) return { worth: true, reason: `${n} new run${n > 1 ? "s" : ""} since the computation` };
  if (age > PLAN_UPDATE_STALE_DAYS) return { worth: true, reason: `last computation ${age} days ago` };
  return { worth: false, reason: "no new run since the computation" };
}

function planInfoBubble(text) {
  const info = el("span", "info", "ⓘ");
  info.tabIndex = 0;
  const bubble = el("span", "info-bubble");
  bubble.append(text);
  info.appendChild(bubble);
  return info;
}

// Number of values changed in the Tuning tab that a plan was computed with (+ those outside the advised range)
function planTuningCount(tuning) {
  const n = Object.values(tuning.overrides).reduce((sum, v) => sum + (typeof v === "object" && !Array.isArray(v) ? Object.keys(v).length : 1), 0);
  const out = tuning.outside_advised.length;
  const ignored = tuning.ignored || [];
  const unused = ignored.length ? `; not used with 3 runs, sized by the race table: ${ignored.join(", ")}` : "";
  return `${n} value${n > 1 ? "s" : ""}${out ? `, ${out} outside the advised range` : ""}${unused}`;
}

// New plan: explanation in the settings panel, no status line
function planDraftHint(data) {
  const maintenance = data.plan && data.plan.maintenance;
  document.getElementById("plan-setup-hint").textContent = maintenance
    ? "Fitness maintenance: recomputed at each opening. Save it to freeze its volume and duration, and adjust it to your perceived effort (RPE, intensity slider, recovery weeks)."
    : "Draft recomputed at each setting change. Save it to follow it: updated from your runs, with its versions kept, and organised by you (drag and drop, several workouts per day).";
  const custom = data.plan && data.plan.tuning;
  if (custom) document.getElementById("plan-setup-hint").textContent += ` Custom tuning applied (${planTuningCount(custom)}, Tuning tab).`;
}

const PLAN_QUALITY_TEXT = { "-2": "no quality workout", "-1": "1 quality / wk", 0: "2 quality / wk", 1: "3 quality / wk" };

// Settings of a saved plan, on one line
function planOptionsText(data) {
  const p = data.saved.params;
  const opts = (data.update_state && data.update_state.options) || {};
  const maintenance = data.plan && data.plan.maintenance;
  return [`${opts.runs || p.runs_per_week} runs / wk`, PLAN_QUALITY_TEXT[opts.quality_delta || 0],
    opts.max_week_km ? `${maintenance ? "" : "cap "}${opts.max_week_km} ${data.plan ? planVolumeUnit(data.plan) : "km"} / wk` : null,
    opts.long_run === false ? "no long run" : null, maintenance ? planTypeLabels(data.plan.maintenance_types) : null,
    p.hours_per_week ? `${p.hours_per_week} h / wk with bike` : null, p.bike_easy ? "easy runs by bike" : null,
    p.test_races === false ? "no test races" : null].filter(Boolean).join(" · ");
}

function planTuningText(data, changed) {
  if (changed) {
    const n = data.update_state.tuning.changes.length;
    return `${n} value${n > 1 ? "s" : ""} changed since the plan was generated`;
  }
  return data.plan && data.plan.tuning ? `custom (${planTuningCount(data.plan.tuning)})` : "default values";
}

// What the plan is made of, then what may call for an update: [name, text, action available in "Update"]
function planStatusRows(data, advice, tuningChanged) {
  const { version: v, updated_at: updated, params: p } = data.saved;
  return [
    ["Version", `${v ? v.number : "?"}${v && v.kind === "automatic" ? " (automatic)" : ""} · computed on ${planDateTime(v ? v.computed_at : updated)}`],
    ["Plan", [p.race_name, p.race_km ? `${p.race_km} km` : null, p.target_s ? `target ${planFmtTime(p.target_s)}` : null,
      p.start_date ? `start ${planDate(p.start_date)}` : null].filter(Boolean).join(" · ")],
    ["Options", planOptionsText(data)],
    ["Runs", advice.worth || advice.blocked ? `${advice.reason}`.replace(/: update the workouts to apply it$/, "") : "no new run since the computation", advice.worth],
    ["Tuning", planTuningText(data, tuningChanged), tuningChanged],
  ];
}

function planRenderStatus(data) {
  const box = document.getElementById("plan-status");
  box.replaceChildren();
  box.classList.remove("plan-status-error", "is-pending");
  const saved = data.saved;
  const refresh = document.getElementById("plan-refresh-btn");
  if (!saved) {
    tipSetRich(PLAN_PICKER_LABEL, null);
    planDraftHint(data);
    return;
  }
  const advice = planUpdateAdvice(saved, data.calibration);
  const tuningChanged = Boolean(data.update_state && data.update_state.tuning && data.update_state.tuning.changed);
  refresh.classList.toggle("plan-btn-attention", advice.worth || tuningChanged);

  const rows = planStatusRows(data, advice, tuningChanged);
  // rows on hover of the plan selector (each plan shows its own), to keep the bar short
  tipSetRich(PLAN_PICKER_LABEL, () => {
    const frag = document.createDocumentFragment();
    const dl = el("dl", "plan-status-rows");
    rows.forEach(([k, text, action]) => dl.append(el("dt", null, k), el("dd", action ? "is-action" : null, text)));
    frag.append(el("span", "ib-title", document.getElementById("plan-saved").selectedOptions[0]?.text || saved.params.race_name || "Saved plan"), dl);
    if (rows.some((r) => r[2])) frag.append(el("span", "ib-note", "Dot: available in Update"));
    return frag;
  }); // tooltip.js
  if (advice.calendar) box.appendChild(planOutdatedBanner(advice.reason, !advice.blocked));
  box.append(...[planFollowBanner(saved), planLowReadinessSwap(data), planRealignBanner(data)].filter(Boolean));
}

// Race, trip, terrain or interruption changed since the plan was computed: the weeks shown do not have it yet.
function planOutdatedBanner(reason, update = true) {
  const box = el("div", "plan-swap plan-realign plan-outdated");
  box.appendChild(el("span", null, `${reason[0].toUpperCase()}${reason.slice(1)}.`));
  if (!update) return box;
  const b = el("button", "plan-action-btn", "Update…");
  b.type = "button";
  b.addEventListener("click", () => planUpdateMenu("runs")); // plan_edit.js
  box.appendChild(b);
  return box;
}

// Current version made by the live follow-up: what changed, until "OK" (once per version).
const PLAN_FOLLOW_KEY = "plan-follow-seen";

function planFollowBanner(saved) {
  const v = saved.version;
  if (!v || v.kind !== "automatic" || saved.params.auto_paused) return null;
  const key = `${PLAN_FOLLOW_KEY}-${saved.id}`;
  try {
    if (localStorage.getItem(key) === String(v.id)) return null;
  } catch (e) { /* storage unavailable: shown at each display */ }
  const box = el("div", "plan-swap plan-follow");
  box.appendChild(el("span", null, `Plan updated. ${v.summary}.`));
  const see = el("button", "wk-secondary", "Versions");
  see.type = "button";
  see.title = "Compare with the previous version, or restore it";
  see.addEventListener("click", () => {
    if (document.getElementById("plan-versions-panel").hidden) planToggleVersions(); // plan_versions.js
  });
  const ok = el("button", "wk-secondary", "OK");
  ok.type = "button";
  ok.addEventListener("click", () => {
    try { localStorage.setItem(key, String(v.id)); } catch (e) { /* shown again */ }
    box.remove();
  });
  box.append(see, ok);
  return box;
}

// Today's recovery below PLAN_SWAP_READINESS and hard workout planned today:
// offer to swap it with the next easy run of the week (days swapped, nothing lost).
const PLAN_SWAP_READINESS = 45;
const PLAN_SWAP_KEY = "plan-swap-kept"; // "Keep": no longer offered that day

function planLowReadinessSwap(data) {
  const r = data.readiness;
  if (!r || !r.available || r.score == null || r.score >= PLAN_SWAP_READINESS) return null;
  const today = data.today;
  try {
    if (localStorage.getItem(PLAN_SWAP_KEY) === today) return null;
  } catch (e) { /* storage unavailable: offered at each display */ }
  const week = data.plan.weeks.find((w) => w.days.some((d) => d.date === today));
  const day = week && week.days.find((d) => d.date === today);
  const main = day ? day.sessions[planMainIndex(day)] : null; // plan_edit.js
  if (!main || main.kind !== "Q" || !day.edit || (day.done || []).some((x) => x.sport === "run")) return null;
  const target = week.days.find((d) => d.date > today && d.edit && d.sessions[planMainIndex(d)]?.kind === "E");
  if (!target) return null;
  const box = el("div", "plan-swap");
  box.appendChild(el("span", null,
    `Recovery ${r.score}/100: swap today's hard workout (${main.name}) with the easy run of ${planDate(target.date, { weekday: "long" })}?`));
  const yes = el("button", "plan-action-btn", "Swap");
  yes.type = "button";
  yes.addEventListener("click", () => planSend("POST", "/overrides", {
    set: { [today]: planMoveValue(target.edit), [target.date]: planMoveValue(day.edit) },
  }));
  const keep = el("button", "wk-secondary", "Keep");
  keep.type = "button";
  keep.addEventListener("click", () => {
    try { localStorage.setItem(PLAN_SWAP_KEY, today); } catch (e) { /* rien */ }
    box.remove();
  });
  box.append(yes, keep);
  return box;
}

// Missed workouts (Runna): 3 running workouts missed over the last 7 days, or the whole
// past week missed -> choice of how to resume (once a week).
const PLAN_REALIGN_MISSED = 3;

function planMissedRuns(data) {
  const today = data.today;
  const weekAgo = new Date(`${today}T00:00:00`);
  weekAgo.setDate(weekAgo.getDate() - 7);
  const from = isoDate(weekAgo.getFullYear(), weekAgo.getMonth() + 1, weekAgo.getDate()); // performance.js, local day
  let recent = 0;
  let lastWeek = { planned: 0, missed: 0 };
  const monday = data.plan.weeks.find((w) => w.days.some((d) => d.date === today))?.monday;
  data.plan.weeks.forEach((w, i) => {
    const isLast = data.plan.weeks[i + 1] && data.plan.weeks[i + 1].monday === monday;
    w.days.forEach((d) => {
      if (d.date >= today || d.before_plan) return;
      const planned = d.sessions.some((s) => ["E", "Q", "L", "T"].includes(s.kind));
      if (!planned) return;
      const missed = !(d.done || []).some((x) => x.sport === "run");
      if (d.date >= from && missed) recent += 1;
      if (isLast) {
        lastWeek.planned += 1;
        if (missed) lastWeek.missed += 1;
      }
    });
  });
  return { recent, lastWeekAll: lastWeek.planned > 0 && lastWeek.missed === lastWeek.planned, monday };
}

function planRealignBanner(data) {
  if (data.plan.maintenance && !data.saved) return null;
  const m = planMissedRuns(data);
  if (!m.monday || data.realign_dismissed === m.monday) return null;
  if (m.recent < PLAN_REALIGN_MISSED && !m.lastWeekAll) return null;
  const box = el("div", "plan-swap plan-realign");
  box.appendChild(el("span", null, m.lastWeekAll
    ? "Last week entirely missed: how to resume?"
    : `${m.recent} workouts missed in the last 7 days: how to resume?`));
  [["shift", "Shift by one week", "This week takes over the content of the previous one, and so on until the next recovery week (race date unchanged)."],
    ["soft", "Resume gently", "Plan unchanged, current week lightened (−1)."],
    ["skip", "Skip", "The missed workouts are left aside, the plan continues as is."]].forEach(([action, label, title], i) => {
    const b = el("button", i === 0 ? "plan-action-btn" : "wk-secondary", label);
    b.type = "button";
    b.title = title;
    b.addEventListener("click", () => planSend("PUT", "/realign", { action }));
    box.appendChild(b);
  });
  return box;
}

// Failure message visible under the plan bar.
function planStatusMessage(text) {
  const box = document.getElementById("plan-status");
  box.classList.add("plan-status-error");
  box.classList.remove("is-pending");
  box.replaceChildren(el("p", "plan-status-hint", text));
}
