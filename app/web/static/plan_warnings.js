// Plan tab: what the plan lacks or has to watch: missing D+, season with several races, warnings, free weekends proposed as
// shock weekends, checklist of the race week (called by plan.js).

// Trail plan whose weeks lack D+ (app/plan/urban.py): what the race asks for, what fits in the weeks, what the plan
// added for it and what is left to the runner. Too little D+: a row of the Warnings. Enough: its own panel.
const PLAN_DPLUS_OK = 0.8;

function planDplusShort(plan) {
  const g = plan.urban && plan.urban.gauges;
  if (!g || g.climb == null) return false;
  return g.target_m_week != null ? g.placed_m_week < g.target_m_week : g.climb < PLAN_DPLUS_OK; // the target of Tuning, Terrain
}

// One load: name and state, bar, what the plan does about it
function planLoad(name, share, value, note, ok = share >= PLAN_DPLUS_OK) {
  const item = el("div", `plan-load${ok ? "" : " is-short"}`);
  const top = el("div", "plan-load-top");
  top.append(el("span", null, name), el("strong", null, value));
  const bar = el("div", "plan-load-bar");
  const fill = el("span");
  fill.style.width = `${Math.min(Math.round(share * 100), 100)}%`;
  bar.appendChild(fill);
  item.append(top, bar, el("p", "plan-load-note", note));
  return item;
}

const PLAN_DPLUS_FOLD_KEY = "plan-dplus-folded"; // detail of the D+ warning closed
const PLAN_ADVICE_FOLD_KEY = "plan-warnings-folded"; // Warnings reduced to one line

// Choice of the runner for a fold, else `folded`
function planFolded(key, folded = false) {
  try { return (localStorage.getItem(key) ?? (folded ? "1" : "0")) === "1"; } catch { return folded; }
}

function planKeepFolded(key, folded) {
  try { localStorage.setItem(key, folded ? "1" : "0"); } catch { /* not kept */ }
}

// Arrow at the right of the D+ warning: opens or closes its detail
function planDplusFold(detail) {
  const b = el("button", "wk-icon plan-dplus-fold");
  b.type = "button";
  b.appendChild(textIcon("chevron"));
  const show = (folded) => {
    detail.hidden = folded;
    b.title = folded ? "Show the detail" : "Hide the detail";
    b.setAttribute("aria-label", b.title);
    b.setAttribute("aria-expanded", String(!folded));
  };
  show(planFolded(PLAN_DPLUS_FOLD_KEY));
  b.addEventListener("click", () => {
    const folded = !detail.hidden;
    planKeepFolded(PLAN_DPLUS_FOLD_KEY, folded);
    show(folded);
  });
  return b;
}

const planCount = (k, what) => `${k} ${what}${k === 1 ? "" : "s"}`;

const planDplusBubble = () => helpOn(planInfoBubble("Share of what the race asks in the specific phase; 80 % is enough. "
  + "It reads the runs alone: strength has its own part."), "help-strength-dplus");

// Climbing, leg strength and descents against what the race asks
function planDplusLoads(g, short, { circuits, climbs, strength_climbs: machine = 0 }) {
  const equiv = g.equiv_m_week || 0;
  const added = [climbs > machine && `${planCount(climbs - machine, "easy run")} turned into climbing`, machine && `${planCount(machine, "strength workout")} moved to the stair machine`].filter(Boolean);
  const pct = (x) => `${Math.round(x * 100)} %`;
  const row = el("div", "plan-loads");
  row.appendChild(planLoad("Climbing", g.climb, pct(g.climb),
    added.length ? added.join(", ") : short ? "No stairs or treadmill on the days that could climb" : "Covered by your runs", !short));
  row.appendChild(planLoad("Strength", g.strength.weeks / g.strength.of, `${g.strength.weeks} / ${g.strength.of} weeks`,
    circuits ? `${planCount(circuits, "climbing circuit")}${equiv ? `, energy ≈ ${fmtElevation(equiv)} of climbing per week` : ""}` : machine ? "Once a week, on the stair machine when D+ lacks" : "Trail strength once a week"));
  if (g.descent != null) {
    row.appendChild(planLoad("Descents", g.descent, pct(g.descent),
      g.descent < PLAN_DPLUS_OK ? "Only real descents count here" : "Covered by your runs"));
  }
  return row;
}

// Hill weekend offered before the race: added to the Calendar
function planWeekendStep(step, free) {
  const add = el("button", "wk-secondary", "Add to Calendar");
  add.type = "button";
  add.addEventListener("click", async () => {
    add.disabled = true;
    if (await planAddShockWeekend(free)) loadPlan();
    else add.disabled = false;
  });
  step(`Hill weekend on ${planDate(free.start, PLAN_DAY)}: +${fmtElevation(free.gain_m)}`,
    `${free.days} days, ${free.weeks_before} weeks before the race. The most effective, climbs and descents.`, add);
}

// What the runner can do about it: hill weekend, terrain, strength
function planDplusTodo(plan, estimated) {
  const todo = el("div", "plan-dplus-todo");
  todo.appendChild(el("h5", null, "What you can do"));
  const step = (text, note, button) => {
    const line = el("div", "plan-dplus-step");
    const body = el("div");
    body.append(el("strong", null, text), el("span", null, note));
    line.append(body, button);
    todo.appendChild(line);
  };
  const free = (plan.shock_suggestions || [])[0];
  if (free) planWeekendStep(step, free);
  const terrain = el("button", "wk-secondary", "Open Terrain");
  terrain.type = "button";
  terrain.addEventListener("click", () => openTab("tuning", "terrain-card"));
  step(estimated ? "Describe your terrain" : "More days with stairs or a treadmill",
    estimated ? "Stairs, treadmill, hills by weekday: the plan then puts climbs there."
      : "Tick them by weekday: 30 min of climbing is 200 to 360 m of D+.", terrain);
  const next = plan.weeks.flatMap((w) => w.days.flatMap((d) => d.sessions.map((s) => [s, d.date, w.vertical])))
    .find(([s, d]) => s.id === "climbing-circuit" && d >= planLastData.today);
  const open = el("button", "wk-secondary", next ? "Open" : "See the table");
  open.type = "button";
  open.addEventListener("click", () => (next ? planOpenSessionDetail(next[0], next[1]) : openTab("strength", "strength-dplus")));
  if (next) {
    step(`Strength of ${planDate(next[1], PLAN_DAY)}: energy ≈ ${fmtElevation(next[0].equiv_m)}`,
      `For the ${fmtElevation(next[2].gain_m - next[2].placed_m)} your runs lack that week. Less is fine: enter the sets done.`, open);
  } else step("Replace 100 m of D+", "8 min on a stair machine or a 15 % treadmill, 15 min of stairs. 134 squats cost the same energy.", open);
  return todo;
}

// Enough D+: its own panel, no warning
function planRenderCoverage(plan) {
  const box = document.getElementById("plan-coverage");
  const g = plan.urban && plan.urban.gauges;
  box.hidden = !g || g.climb == null || planDplusShort(plan);
  box.replaceChildren();
  if (box.hidden) return;
  const title = el("h4", null, "Enough D+ for this race");
  title.appendChild(planDplusBubble());
  box.appendChild(title);
  if (g.asked_m_week != null) box.appendChild(el("p", "plan-dplus-lead", `In an average ${g.phase || "specific"} week: ${fmtElevation(g.placed_m_week)} for ${fmtElevation(g.asked_m_week)} asked.`));
  box.appendChild(planDplusLoads(g, false, plan.urban));
}

// Too little D+: a row of the Warnings, its detail (loads, what to do) under the arrow
function planDplusRow(plan) {
  const { gauges: g, estimated } = plan.urban;
  const equiv = g.equiv_m_week || 0;
  const known = g.asked_m_week != null;
  const detail = el("div", "plan-dplus is-short");
  const row = adviceRow({
    title: known ? `${fmtElevation(Math.max(g.asked_m_week - g.placed_m_week - equiv, 0))} of D+ missing a week` : "D+ missing",
    text: known ? `In an average ${g.phase || "specific"} week, the race asks for ${fmtElevation(g.asked_m_week)}, ${estimated ? "your recent runs climb" : "your terrain allows"} ${
      fmtElevation(g.placed_m_week)}, strength is worth ≈ ${fmtElevation(equiv)}.` : "",
    action: planDplusFold(detail),
  });
  row.querySelector(".advice-title").appendChild(planDplusBubble());
  detail.append(planDplusLoads(g, true, plan.urban), helpLink("What the plan adds and why", "help-strength-dplus"), planDplusTodo(plan, estimated));
  row.appendChild(detail);
  return row;
}

// Two macrocycles in one plan (app/plan/chain.py): the earlier A race, the transition (races too close: Warnings)
// Season plan (app/plan/chain.py): each race with its own preparation, the transitions between them.
function planRenderSeason(season) {
  const box = document.getElementById("plan-chain");
  box.replaceChildren();
  box.hidden = !season;
  if (!season) return;
  const day = (iso) => planDate(iso, PLAN_DAY);
  const span = (w) => (w[0] === w[1] ? `W${w[0]}` : `W${w[0]}-W${w[1]}`);
  box.appendChild(el("p", "plan-coverage-head", `Season plan: ${season.races.length} races, each with its own preparation`));
  const list = el("ul", "plan-season-list");
  season.races.forEach((r, i) => {
    const what = r.finish_only ? "no preparation (run for the finish, inside the recovery)"
      : `preparation ${span(r.weeks)} (${r.kind === "trail" ? "trail" : "road"})`;
    const item = el("li", r.main ? "plan-season-main" : null, `${r.priority} · ${r.name} (${day(r.date)}): ${what}`);
    // the recovery after the race on the same line (muted), wrapped below only when the card is too narrow
    const t = season.transitions.find((x) => x.after === r.name);
    if (t && i < season.races.length - 1) {
      item.appendChild(el("span", "plan-season-transition",
        ` · then recovery ${span(t.weeks)}: easy running, ${t.shares.map((s) => Math.round(s * 100)).join(" → ")} % of the peak`));
    }
    list.appendChild(item);
  });
  box.appendChild(list);
}

// A plan option named by a warning (strength...): Update › new options of a saved plan, else the plan form box
function planShowOption(option) {
  if (planLastData && planLastData.saved) {
    planUpdateMenu("options"); // plan_edit.js
    document.querySelector(`#plan-update-panel [data-option="${option}"]`)?.focus();
    return;
  }
  const input = document.getElementById(option === "long_run" ? "plan-long" : `plan-${option}`);
  input?.scrollIntoView({ block: "center" });
  input?.focus();
}

function planWarningsSorted(items) {
  const rank = Object.keys(ADVICE_LEVELS); // ui_states.js
  return items.sort((a, b) => rank.indexOf(a.level) - rank.indexOf(b.level));
}

// Every warning of the plan in one list, most urgent first; nothing is applied. Sources: the choices behind the plan
// (app/plan/season_advice.py), the trail safety gates (app/season/safety.py) and, for a plan saved before the
// vertical had its own advice, the coverage alert (app/plan/terrain.py).
function planWarnings(data) {
  const plan = data.plan;
  const items = [...(plan.advice || [])];
  // An independent plan can put a long run or a hill weekend next to a main race.
  // Check the live calendar even when the displayed plan predates this warning.
  const others = data.saved ? data.update_state?.options?.other_races : document.getElementById("plan-others").checked;
  if (others === false && data.race && plan.weeks.length) {
    const ignored = planSeasonBefore(data.race, data.events).filter((e) =>
      e.priority === "A" && e.event_date >= plan.weeks[0].monday);
    if (ignored.length) {
      const races = ignored.map((e) => `${e.name} (${planDate(e.event_date)})`).join(", ");
      items.push({
        level: "warn", title: "Main race outside this plan",
        text: `“Other races” is off. Check workouts around ${races}. The plan ignores taper and recovery for excluded races.`,
        action: { label: "Review Other races", option: "others" },
      });
    }
  }
  (data.safety ? data.safety.gates : []).forEach((g) => items.push({
    level: "alert", title: g.kind === "experience" ? "Race experience missing" : "Too many very long A races",
    text: [g.message, g.suggestion].filter(Boolean).join(" "),
  }));
  if (planDplusShort(plan)) { // its own row, with the free weekend it proposes
    const rest = items.filter((a) => a.topic !== "vertical" && !(a.topic === "shock" && a.title === "Shock weekend missing"));
    return planWarningsSorted([{ level: "warn", dplus: true }, ...rest]);
  }
  const cov = plan.vertical_coverage;
  if (cov && cov.alert && !items.some((a) => a.topic === "vertical")) {
    items.push({ level: "warn", title: "Not enough D+ on your terrain", text: cov.alert, options: cov.substitutes });
  }
  return planWarningsSorted(items);
}

function planAdviceAction(action) {
  const btn = el("button", "wk-secondary advice-action", action.label);
  btn.type = "button";
  btn.addEventListener("click", () => {
    if (action.tab) openTab(action.tab, action.anchor);
    else planShowOption(action.option);
  });
  return btn;
}

// Every warning under one line that opens. Closed, it has the colours of the page: amber draws the eye at each visit for advice
// already read. At first, only a warning to act on (red) opens it; then the choice of the runner is kept.
function planRenderAdvice(data) {
  const box = document.getElementById("plan-advice");
  box.replaceChildren();
  const items = planWarnings(data);
  box.hidden = !items.length;
  if (box.hidden) return;
  const urgent = items.some((a) => a.level === "alert");
  const count = (level, text) => {
    const n = items.filter((a) => a.level === level).length;
    return n ? `${n} ${text}${level === "info" && n > 1 ? "s" : ""}` : null;
  };
  const toggle = el("button", "plan-advice-toggle");
  toggle.type = "button";
  toggle.append("Warnings", el("span", `plan-advice-count${urgent ? " is-urgent" : ""}`,
    [count("alert", "to act on"), count("warn", "to check"), count("info", "note")].filter(Boolean).join(" · ")), textIcon("chevron"));
  const head = el("h4", "plan-advice-head");
  head.appendChild(toggle);
  const body = el("div", "plan-advice-body");
  const show = (folded) => {
    body.hidden = folded;
    toggle.setAttribute("aria-expanded", String(!folded));
    box.classList.toggle("is-warn", !folded && items.some((a) => a.level !== "info"));
  };
  toggle.addEventListener("click", () => {
    planKeepFolded(PLAN_ADVICE_FOLD_KEY, !body.hidden);
    show(!body.hidden);
  });
  show(planFolded(PLAN_ADVICE_FOLD_KEY, !urgent));
  const list = el("div");
  items.forEach((a) => list.appendChild(a.dplus ? planDplusRow(data.plan) : adviceRow({ ...a, action: a.action ? planAdviceAction(a.action) : null })));
  const note = el("p", "plan-safety-note", "Advice only: the plan is built anyway and the decision is yours. ");
  note.appendChild(helpLink("Help", "pp-stage-7"));
  body.append(list, note);
  box.append(head, body);
}

// Trail plan: free weekends proposed as shock weekends (app/plan/terrain.py). Nothing is added without a click;
// an accepted one becomes a dated trip of the Calendar tab, which the plan then places.
function planRenderShockSuggestions(all, skipped = 0) { // skipped: already proposed by the D+ warning
  const suggestions = (all || []).slice(skipped);
  const box = document.getElementById("plan-shock");
  box.replaceChildren();
  box.hidden = !(suggestions && suggestions.length);
  if (box.hidden) return;
  // same rows as the Warnings: a heading, one row per weekend, its action at the right
  const head = el("h4", "plan-advice-head", skipped ? "Other free weekends for hills" : "Suggested shock weekends");
  head.append(el("span", "plan-advice-count", `${suggestions.length} free weekend${suggestions.length === 1 ? "" : "s"}, added only on request`), helpLink("Help", "help-plan-terrain-title"));
  box.appendChild(head);
  const list = el("div", "advice-list");
  box.appendChild(list);
  suggestions.forEach((s) => {
    const add = el("button", "wk-secondary advice-action", "Add to Calendar");
    add.type = "button";
    add.title = "Adds it to Calendar › Shock weekends and mountain trips; the plan places it (saved plan: Update)";
    add.addEventListener("click", async () => {
      add.disabled = true;
      if (await planAddShockWeekend(s)) loadPlan();
      else add.disabled = false;
    });
    const row = adviceRow({
      level: "info", action: add,
      title: `${planDate(s.start, PLAN_DAY)} · ${s.days} days`,
      text: `≈ ${s.hours} h` + (s.gain_m ? ` · D+ ${fmtElevation(s.gain_m)}` : "") + ` · ${s.weeks_before} weeks before ${s.race || "the race"}`,
    });
    const mark = row.querySelector(".advice-mark");
    mark.replaceChildren(textIcon("trail"));
    mark.title = "Free weekend";
    mark.setAttribute("aria-label", "Free weekend");
    row.classList.add("advice-idea");
    list.appendChild(row);
  });
}

async function planAddShockWeekend(s) {
  const current = await fetch("/api/terrain");
  if (!current.ok) return false;
  const { profile } = await current.json();
  const trip = { start: s.start, days: s.days, place: "Shock weekend", gain_m: s.gain_m };
  const res = await fetch("/api/terrain", {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ profile: { ...profile, trips: [...profile.trips, trip] } }),
  });
  if (res.ok) markCoachStale();
  return res.ok;
}

// Race week of a trail plan: mandatory-gear checklist and, for XL-XXL, the medical-clearance prompt
function planRaceWeekChecklist(safety) {
  const rw = safety && safety.race_week;
  const box = el("div", "plan-race-week-check");
  if (!rw) return box;
  box.appendChild(el("p", "plan-race-week-head", "Mandatory gear (generic trail list)"));
  const ul = el("ul", "plan-race-week-list");
  rw.gear.forEach((t) => ul.appendChild(el("li", null, t)));
  box.appendChild(ul);
  box.appendChild(el("p", "plan-safety-note", rw.gear_note));
  if (rw.medical) {
    const m = el("p", "plan-coverage-alert", rw.medical.text);
    m.title = "Heat illness, exercise-associated hyponatremia and acute kidney injury are the usual medical risks of long trail efforts.";
    box.appendChild(m);
  }
  return box;
}
