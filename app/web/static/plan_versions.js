// Plan tab, saved plan: versions. List (linear history, 20 kept), read-only view of an
// old version with its comparison to the current version (km per week,
// changed workouts), restoring a version (creates a new version, a copy of the old one),
// deleting old versions (one, or all but the current one) and numbering the kept ones again from 1.
// Uses el(), planDate(), planDateTime() (plan.js), planApi(), planPanelClose(),
// planPanelToken(), planFmtDelta() (plan_edit.js), planRun(), planPanelLoading() (plan_loading.js).

const PLAN_CMP_DAY = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];

async function planToggleVersions() {
  const panel = document.getElementById("plan-versions-panel");
  if (!panel.hidden) {
    panel.hidden = true;
    planPanelSeq++; // list being loaded abandoned
    return;
  }
  document.getElementById("plan-update-panel").hidden = true;
  panel.hidden = false;
  await planRenderVersions(panel);
}

async function planRenderVersions(panel) {
  const current = planPanelToken();
  planPanelLoading(panel, "Loading versions…");
  let versions;
  try {
    versions = await planApi("GET", "/versions");
  } catch (e) {
    if (current()) panel.replaceChildren(el("p", "load-note", `Failed: ${e.message}`), planPanelClose(panel));
    return;
  }
  if (!current()) return;
  const title = el("h4", "plan-panel-title", "Version history");
  const info = el("span"); // plan_status.js planInfoBubble: notes of the history
  info.append(
    el("span", "ib-title", "Version history"),
    el("span", "ib-row", "Created at each confirmed update or rollback, and when new runs or the Analysis tab change the plan (automatic, last 5 kept)"),
    el("span", "ib-row", "Restoring creates a new version: nothing is lost"),
    el("span", "ib-row", "Old versions can be deleted (the current version is always kept)"),
    el("span", "ib-note", "Last 20 versions kept."),
  );
  title.appendChild(helpOn(planInfoBubble(info), "pp-updates"));
  panel.replaceChildren(title);
  planSetVersionsCount(versions.length);
  const list = el("ul", "plan-versions");
  versions.forEach((v) => list.appendChild(planVersionItem(panel, v)));
  panel.appendChild(list);
  const actions = el("div", "plan-panel-actions");
  if (versions.length > 1) actions.appendChild(planDeleteOldButton(panel, versions.length - 1));
  actions.appendChild(planPanelClose(panel));
  actions.appendChild(planRenumberButton(panel, versions.length));
  panel.appendChild(actions);
}

// Numbering restarted from 1 (oldest kept version = v1); with "Delete old versions" first, the
// current version becomes v1.
function planRenumberButton(panel, n) {
  const btn = el("button", "wk-secondary", "Reset numbering");
  btn.type = "button";
  btn.title = `Numbers the ${n} kept version${n > 1 ? "s" : ""} again from 1 (oldest = v1); nothing is deleted`;
  btn.addEventListener("click", async () => {
    try {
      await planApi("POST", "/versions/renumber");
      // the plan shown carries the head number (base_version of the next update): reloaded
      await planRun("Renumbering versions…", () => planApi("GET"));
    } catch (e) {
      appAlert(`Failed: ${e.message}`);
    }
    await planRenderVersions(panel);
  });
  return btn;
}

// "Versions (n)" button and the loaded plan kept in step after a deletion.
function planSetVersionsCount(n) {
  if (planLastData && planLastData.saved) planLastData.saved.versions_count = n;
  PLAN_VERSIONS_BTN.textContent = `Versions (${n || 1})`;
}

function planDeleteOldButton(panel, n) {
  const btn = el("button", "wk-secondary", "Delete old versions");
  btn.type = "button";
  btn.title = "Deletes every version except the current one";
  btn.addEventListener("click", async () => {
    if (!(await appConfirm(`Delete the ${n} old version${n > 1 ? "s" : ""}? Only the current version is kept. This cannot be undone.`,
      { title: "Delete old versions", ok: "Delete", danger: true }))) return;
    try {
      await planApi("DELETE", "/versions");
    } catch (e) {
      appAlert(`Failed: ${e.message}`);
    }
    await planRenderVersions(panel);
  });
  return btn;
}

function planDeleteVersionButton(panel, v) {
  const btn = el("button", "wk-secondary", "Delete");
  btn.type = "button";
  btn.title = "Deletes this version from the history (the current version is not affected)";
  btn.addEventListener("click", async () => {
    if (!(await appConfirm(`Delete version ${v.number} (${v.kind} of ${planDateTime(v.created_at)})? This cannot be undone.`,
      { title: `Delete version ${v.number}`, ok: "Delete", danger: true }))) return;
    try {
      await planApi("DELETE", `/versions/${v.id}`);
    } catch (e) {
      appAlert(`Failed: ${e.message}`);
    }
    await planRenderVersions(panel);
  });
  return btn;
}

function planVersionItem(panel, v) {
  const li = el("li", "plan-version" + (v.current ? " plan-version-current" : ""));
  const head = el("div", "plan-version-head");
  head.appendChild(el("strong", null, `v${v.number}`));
  head.appendChild(el("span", "wk-tag wk-tag-muted", v.kind));
  head.appendChild(el("span", "plan-version-date", planDateTime(v.created_at)));
    if (v.has_overrides) head.appendChild(el("span", "wk-tag wk-tag-muted", "schedule changes"));
    if (v.current) head.appendChild(el("span", "wk-tag", "current version"));
  li.appendChild(head);
  if (!v.current) {
    const actions = el("div", "plan-version-actions");
    const view = el("button", "wk-secondary", "View / compare");
    view.type = "button";
    view.title = "Shows this version and its differences with the current version, without modifying anything";
    view.addEventListener("click", () => planViewVersion(panel, v));
    actions.append(view, planRestoreButton(panel, v), planDeleteVersionButton(panel, v));
    li.appendChild(actions);
  }
  li.appendChild(el("div", "plan-version-summary", v.summary));
  return li;
}

function planRestoreButton(panel, v) {
  const btn = el("button", "wk-secondary", "Restore this version");
  btn.type = "button";
  btn.title = "Creates a new version, a copy of this one (nothing is lost)";
  btn.addEventListener("click", async () => {
    if (!(await appConfirm(`A new version (copy of v${v.number}) is created: nothing is lost.`,
      { title: `Restore version ${v.number}`, ok: "Restore" }))) return;
    try {
      const shown = await planRun(`Restoring version ${v.number}…`, () => planApi("POST", `/versions/${v.id}/restore`));
      if (shown) await planRenderVersions(panel);
    } catch (e) {
      appAlert(`Failed: ${e.message}`);
    }
  });
  return btn;
}

// --- Version view and comparison ---------------------------------------------------------------

async function planViewVersion(panel, v) {
  const current = planPanelToken();
  planPanelLoading(panel, `Loading version ${v.number}…`);
  let view;
  try {
    view = await planApi("GET", `/versions/${v.id}`);
  } catch (e) {
    if (current()) panel.replaceChildren(el("p", "load-note", `Failed: ${e.message}`), planBackButton(panel));
    return;
  }
  if (!current()) return;
  const cur = view.current_number;
  panel.replaceChildren();
  const title = el("h4", "plan-panel-title", `Version ${v.number} · ${v.kind} of ${planDateTime(v.created_at)} `);
  title.appendChild(el("span", "wk-tag wk-tag-muted", "read only"));
  panel.appendChild(title);
  panel.appendChild(el("p", "load-note", v.summary));

  const d = view.diff;
  panel.appendChild(el("p", "plan-panel-summary", d.changed
    ? `From v${v.number} to the current version (v${cur}), from this week: ${d.summary}.`
    : `Upcoming weeks identical to the current version (v${cur}).`));
  const facts = [
    ["Biggest week", planFmtDelta(d.peak_km.before, d.peak_km.after, ` ${d.unit}`)],
    ["VDOT", planFmtDelta(planExplainNum(d.vdot.before), planExplainNum(d.vdot.after))],
  ].filter(([, x]) => x);
  if (facts.length) panel.appendChild(el("p", "load-note plan-panel-facts", facts.map(([k, x]) => `${k}: ${x}`).join(" · ")));

  panel.appendChild(planCompareTable(view, v.number, cur));
  panel.appendChild(planVersionWeeks(view));

  const actions = el("div", "plan-panel-actions");
  actions.append(planRestoreButton(panel, v), planDeleteVersionButton(panel, v), planBackButton(panel), planPanelClose(panel));
  panel.appendChild(actions);
}

function planBackButton(panel) {
  const back = el("button", "wk-secondary", "← Version list");
  back.type = "button";
  back.addEventListener("click", () => planRenderVersions(panel));
  return back;
}

// Volume per week (km, km-effort for a trail): this version / current version (past weeks: frozen, not compared).
function planCompareTable(view, number, cur) {
  const { plan, today, diff } = view;
  const monday = new Date(`${today}T00:00:00`);
  monday.setDate(monday.getDate() - ((monday.getDay() + 6) % 7));
  const currentMonday = `${monday.getFullYear()}-${String(monday.getMonth() + 1).padStart(2, "0")}-${String(monday.getDate()).padStart(2, "0")}`;
  const changed = Object.fromEntries(diff.weeks.map((w) => [w.monday, w]));
  const rows = plan.weeks.map((w) => {
    const c = changed[w.monday];
    const future = w.monday >= currentMonday;
    const volume = planWeekVolume(w); // plan.js
    return { index: w.index, monday: w.monday, phase: w.phase, before: volume,
      after: !future ? null : c ? c.after_km : volume, sessions: c ? c.sessions_changed : 0, future,
      diff: future && c ? c : null };
  });
  diff.weeks.filter((w) => w.before_km == null).forEach((w) => rows.push(
    { index: w.index, monday: w.monday, phase: w.phase, before: null, after: w.after_km, sessions: 0, future: true, diff: w }));
  const max = Math.max(1, ...rows.flatMap((r) => [r.before || 0, r.after || 0]));

  const wrap = el("div", "plan-diff-wrap plan-cmp-wrap");
  const table = el("table", "plan-diff plan-cmp");
  const head = el("tr");
  head.append(el("th", null, "Week"), el("th", null, "Phase"), planDiffHead(`v${number}`, diff.unit), planDiffHead(`v${cur}`, "current"),
    el("th", "plan-cmp-bars"), planDiffHead("Changed", "workouts"));
  table.appendChild(head);
  rows.forEach((r) => {
    const tr = el("tr", r.future ? null : "plan-cmp-past");
    const delta = r.before != null && r.after != null ? r.after - r.before : 0;
    tr.appendChild(el("td", null, `W${r.index} · ${planDate(r.monday, { day: "2-digit", month: "2-digit" })}`));
    tr.appendChild(el("td", null, r.phase));
    tr.appendChild(el("td", null, r.before ?? "—"));
    tr.appendChild(el("td", delta < 0 ? "plan-diff-down" : delta > 0 ? "plan-diff-up" : null,
      r.future ? (r.after ?? "—") : "past"));
    const bars = el("td", "plan-cmp-bars");
    bars.appendChild(planCmpBar(r.before, max, "plan-cmp-old"));
    if (r.future) bars.appendChild(planCmpBar(r.after, max, "plan-cmp-new"));
    tr.appendChild(bars);
    tr.appendChild(el("td", null, r.sessions || ""));
    table.appendChild(tr);
    if (r.diff) planDiffRowToggle(tr, r.diff, 6);
  });
  wrap.appendChild(table);
  return wrap;
}

// column head on two lines: the table fits the narrowest card (~390 px)
function planDiffHead(text, small) {
  const th = el("th", null, text);
  th.appendChild(el("small", null, small));
  return th;
}

function planCmpBar(km, max, cls) {
  const bar = el("span", `plan-cmp-bar ${cls}`);
  bar.style.width = `${Math.round(((km || 0) / max) * 100)}%`;
  return bar;
}

// Workouts of this version, week by week (collapsed).
function planVersionWeeks(view) {
  const box = el("details", "plan-cmp-weeks");
  box.appendChild(el("summary", null, "Workouts of this version, week by week"));
  view.plan.weeks.forEach((w) => {
    const week = el("details", "plan-cmp-week");
    week.appendChild(el("summary", null,
      `W${w.index} · ${planDate(w.monday, { day: "2-digit", month: "2-digit" })} · ${w.phase_label} · ${planVolumeText(w)}`));
    const ul = el("ul");
    w.days.forEach((d, i) => d.sessions.forEach((s) => {
      const kind = PLAN_KIND[s.kind] || PLAN_KIND.E;
      ul.appendChild(el("li", null, `${PLAN_CMP_DAY[i]} ${planDate(d.date, { day: "numeric" })} · ${kind.label} · ${s.name}` +
        (s.total_text ? ` (${s.total_text})` : "")));
    }));
    week.appendChild(ul);
    box.appendChild(week);
  });
  return box;
}

// --- Detail of a changed week (update preview and version comparison) ---------------------------

function planDiffSessionText(x) {
  const kind = PLAN_KIND[x.kind] || PLAN_KIND.E;
  const size = planDiffSize(x);
  return `${kind.label} · ${x.name || "—"}${size ? ` (${size})` : ""}`; // number and unit kept together
}

// why a day counts as changed when both sides read the same: library variant or volume rounding
function planDiffHiddenChange(day) {
  const show = (list) => list.map(planDiffSessionText).join(" | ");
  if (!day.changed || show(day.before) !== show(day.after)) return null;
  const ids = day.before.map((x, i) => [x.id, day.after[i] && day.after[i].id]).filter(([a, b]) => a !== b);
  if (ids.length) return `same name: other variant of the workout library (${ids.map(([a, b]) => `${a || "—"} → ${b || "—"}`).join(", ")})`;
  return "same name: volume changed by less than the displayed rounding";
}

const planDiffDay = (iso) => `${PLAN_CMP_DAY[(new Date(`${iso}T00:00:00`).getDay() + 6) % 7]} ${planDate(iso, { day: "numeric" })}`;

const planDiffSize = (x) => [x.text || (x.km ? `${x.km} km` : ""), x.gain_m && `${x.gain_m} m D+`].filter(Boolean).join(", ").replace(/ (km|min)/g, "\u00a0$1");

// What changes on a day, in a line: "Trail long run 10.5 km → 14 km", "Easy run → Climbing: stairs"
function planDiffWords(day) {
  const key = (x) => `${x.name}|${planDiffSize(x)}`;
  const only = (list, others) => list.filter((x) => !others.some((o) => key(o) === key(x)));
  const [before, after] = [only(day.before, day.after), only(day.after, day.before)];
  const names = (list) => list.map((x) => x.name || "—").join(" + ");
  if (!before.length && !after.length) return "another variant of the same workout";
  if (!before.length) return `+ ${names(after)}`;
  if (!after.length) return `${names(before)} removed`;
  if (before.length > 1 || after.length > 1) return `${names(before)} → ${names(after)}`;
  const [a, b] = [before[0].name || "—", after[0].name || "—"];
  if (a === b) return `${a}, ${planDiffSize(before[0])} → ${planDiffSize(after[0])}`;
  const [from, to] = [a.split(" "), b.split(" ")];
  let same = 0;
  while (same < Math.min(from.length, to.length) - 1 && from[same] === to[same]) same += 1;
  return same > 1 ? `${from.slice(0, same).join(" ")} ${from.slice(same).join(" ")} → ${to.slice(same).join(" ")}` : `${a} → ${b}`;
}

// changed days of a week, before / after; the others are named
function planDiffWeekDetail(w) {
  const box = el("div", "plan-diff-detail");
  const days = w.days || [];
  if (!days.length) {
    box.appendChild(el("p", "load-note", "No day-by-day detail for this week (version saved before this detail existed)."));
    return box;
  }
  const changed = days.filter((d) => d.changed);
  if (changed.length) {
    const grid = el("table", "plan-diff-days");
    const head = el("tr");
    ["Day", "Before", "After"].forEach((h) => head.appendChild(el("th", null, h)));
    grid.appendChild(head);
    changed.forEach((d) => {
      const tr = el("tr");
      tr.appendChild(el("td", null, planDiffDay(d.date)));
      [d.before, d.after].forEach((list) => {
        const td = el("td");
        if (!list.length) td.appendChild(el("span", "plan-diff-rest", "Rest"));
        list.forEach((x) => td.appendChild(el("div", null, planDiffSessionText(x))));
        tr.appendChild(td);
      });
      grid.appendChild(tr);
      const hidden = planDiffHiddenChange(d);
      if (hidden) {
        const note = el("tr", "plan-diff-day-note");
        note.appendChild(el("td"));
        const td = el("td", null, hidden);
        td.colSpan = 2;
        note.appendChild(td);
        grid.appendChild(note);
      }
    });
    box.appendChild(grid);
  }
  const same = days.filter((d) => !d.changed && (d.before.length || d.after.length)).map((d) => planDiffDay(d.date));
  if (same.length) box.appendChild(el("p", "plan-diff-same", `Same workouts on ${same.join(", ")}.`));
  return box;
}

// a week row opens / closes its detail row below it (click or Enter)
function planDiffRowToggle(tr, w, ncols) {
  tr.classList.add("plan-diff-row-open-able");
  tr.tabIndex = 0;
  tr.title = "Show the workouts of this week, before / after";
  let detail = null;
  const toggle = () => {
    if (detail) {
      detail.remove();
      detail = null;
      tr.classList.remove("is-open");
      return;
    }
    detail = el("tr", "plan-diff-detail-row");
    const td = el("td");
    td.colSpan = ncols;
    td.appendChild(planDiffWeekDetail(w));
    detail.appendChild(td);
    tr.after(detail);
    tr.classList.add("is-open");
  };
  tr.addEventListener("click", toggle);
  tr.addEventListener("keydown", (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); toggle(); } });
}
