// Plan tab: detail window of a workout (click on a plan workout). On the left what is planned, on the right
// what was run that day; for a quality workout, each planned rep is compared
// with the corresponding watch lap (POST /api/plan/session-detail, app/plan/session_detail.py).
// Uses el(), planDate(), planSteps(), planDuration() (plan.js), planRunTypeTag() (plan_feedback.js).

const PSD_STATUS = {
  ok: ["on pace", "psd-ok"],
  fast: ["too fast", "psd-fast"],
  slow: ["too slow", "psd-slow"],
};

function psdPace(s) {
  if (!s) return "—";
  const r = Math.round(s);
  return `${Math.floor(r / 60)}:${String(r % 60).padStart(2, "0")}`;
}

// Duration of a lap in m:ss (234 s -> "3:54", consistent with the pace of a 1 km lap);
// "42 s" under a minute, "1 h 05" beyond an hour
function psdDuration(s) {
  const r = Math.round(s);
  if (r < 60) return `${r} s`;
  if (r >= 3600) return planDuration(r);
  return `${Math.floor(r / 60)}:${String(r % 60).padStart(2, "0")}`;
}

// Tooltip of the "Done" column: how the reps are identified and judged
function psdHowInfo() {
  const frag = document.createDocumentFragment();
  frag.append(
    el("span", "ib-title", "How the reps are identified"),
    el("span", "ib-row", "Workout started on the watch: the watch's \"effort\" steps"),
    el("span", "ib-row", "Otherwise: the laps clearly faster than the others (at least 8 %; less for VT1 blocks, close to the easy pace)"),
    el("span", "ib-row", "Paces that follow one another without recovery: cut at the planned lengths"),
    el("span", "ib-row", "Rep split by watch auto lap (1 km): counted once, with its total"),
    el("span", "ib-sec", "Comparison with the plan"),
    el("span", "ib-row", "1st rep run ↔ 1st planned rep, and so on"),
    el("span", "ib-row", "On pace: within the planned range, to within 3 s/km"),
    el("span", "ib-note", "Very short laps (under 20 s, accidental press) ignored."),
  );
  return planInfoBubble(frag); // plan_status.js
}

function psdDoneTitle() {
  const h = el("h4", null, "Done ");
  h.appendChild(psdHowInfo());
  return h;
}

function psdTarget(t) {
  if (!t || !t.pace_fast_s) return "";
  const what = t.distance_m ? `${Math.round(t.distance_m)} m` : t.duration_s ? psdDuration(t.duration_s) : "";
  return `${what} @${psdPace(t.pace_fast_s)}-${psdPace(t.pace_slow_s)}`;
}

function psdPlural(n, word) {
  return `${n} ${word}${n > 1 ? "s" : ""}`;
}

// Reps figure of a workout: those on pace, or those run when the plan sets no pace (hill repeats)
function psdReps(sum) {
  return sum.paced ? { n: sum.ok, of: sum.paced, label: "on pace" } : { n: sum.matched, of: sum.planned, label: "done" };
}

function psdSummary(sum) {
  if (!sum) return null;
  if (!sum.planned) {
    return el("p", "status-meta", `${psdPlural(sum.done, "rep")} clearly faster than the rest (laps in bold).`);
  }
  const parts = [`${psdPlural(sum.done, "rep")} detected / ${sum.planned} planned`];
  if (sum.ok) parts.push(`${sum.ok} on pace`);
  if (sum.fast) parts.push(`${sum.fast} too fast`);
  if (sum.slow) parts.push(`${sum.slow} too slow`);
  return el("p", "psd-summary", parts.join(" · "));
}

// Rep split into several laps by the auto lap: its total, compared with the planned rep
function psdRepTotalRow(rep, t) {
  const tr = el("tr", "psd-effort psd-rep-total");
  const status = PSD_STATUS[t.status];
  [
    `R${rep} total`,
    psdDuration(t.duration_s),
    t.distance_m >= 1000 ? `${(t.distance_m / 1000).toFixed(2)} km` : `${Math.round(t.distance_m)} m`,
    psdPace(t.pace_s),
    t.avg_hr ?? "—",
    psdTarget(t.target),
  ].forEach((v) => tr.appendChild(el("td", null, String(v))));
  tr.appendChild(el("td", status ? status[1] : "", status ? status[0] : ""));
  return tr;
}

function psdLapsTable(run) {
  const table = el("table", "psd-laps");
  const head = el("tr");
  // "Planned" and verdict columns only if there are planned reps to compare
  const withPlan = run.laps.some((lap) => lap.target || lap.rep_total);
  ["Lap", "Duration", "Distance", "Pace", "HR", ...(withPlan ? ["Planned", ""] : [])].forEach((h) => head.appendChild(el("th", null, h)));
  table.appendChild(el("thead")).appendChild(head);
  const body = el("tbody");
  run.laps.forEach((lap, i) => {
    const tr = el("tr", lap.effort ? "psd-effort" : "");
    const status = PSD_STATUS[lap.status];
    [
      lap.rep ? `${i + 1} · R${lap.rep}` : String(i + 1),
      psdDuration(lap.duration_s),
      lap.distance_m >= 1000 ? `${(lap.distance_m / 1000).toFixed(2)} km` : `${Math.round(lap.distance_m)} m`,
      psdPace(lap.pace_s),
      lap.avg_hr ?? "—",
      ...(withPlan ? [psdTarget(lap.target)] : []),
    ].forEach((v) => tr.appendChild(el("td", null, String(v))));
    if (withPlan) tr.appendChild(el("td", status ? status[1] : "", status ? status[0] : ""));
    body.appendChild(tr);
    if (lap.rep_total) body.appendChild(psdRepTotalRow(lap.rep, lap.rep_total));
  });
  table.appendChild(body);
  return table;
}

// Figure of the Done column: value over its label, as in the flow cards and the stat tiles
function psdFigure(value, label, cls = "") {
  const f = el("div", `psd-figure ${cls}`);
  f.append(el("strong", null, value), el("span", null, label));
  return f;
}

// "Workout different from the plan", when the detected type is not the planned one (quality run as an easy run, easy
// run turned into intervals...). A long run whose planned blocks were run is read as intervals: no difference.
function psdMismatch(run, s) {
  const rt = run.run_type;
  if (!rt || !rt.kind || !s || rt.kind === s.kind || rt.key === "unknown" || (s.kind === "T" && rt.kind === "R")) return null;
  if (s.kind === "L" && rt.kind === "Q" && run.summary && run.summary.matched) return null;
  const planned = (PLAN_KIND[s.kind] || PLAN_KIND.E).label.toLowerCase();
  return el("p", "psd-mismatch", `Workout different from the plan: ${rt.label} instead of ${planned}.`);
}

// Planned reps, none found in the laps: said as such, not counted as failed
function psdNoRep(sum) {
  return sum && sum.planned && !sum.done
    ? el("p", "psd-note", "No rep recognised in the laps: press Lap at each rep, or follow the exported workout on the watch.") : null;
}

// Repetitions done, all of them or not
function psdRepsFigure(sum) {
  const reps = psdReps(sum);
  const cls = reps.n === reps.of ? "psd-ok" : sum.slow ? "psd-slow" : "";
  return psdFigure(`${reps.n}/${reps.of}`, `Reps ${reps.label} (${sum.done} detected)`, cls);
}

// Trail: D+ / D- done against the session target (V2-3.8); 20 % or more below is shown in amber
function psdVerticalFigures(vertical) {
  return [["gain", "D+"], ["descent", "D−"]].filter(([key]) => vertical[key]).map(([key, label]) => {
    const g = vertical[key];
    return psdFigure(`${fmtElevation(g.done_m)} / ${fmtElevation(g.planned_m)}`, `${label} · plan`, g.short ? "psd-slow" : "psd-ok");
  });
}

// Figures of a run; t: its comparison with the planned workout s
function psdRunFigures(run, s, t, sum) {
  const figures = el("div", "psd-figures");
  const add = (...args) => figures.appendChild(psdFigure(...args));
  add(`${String(run.distance_km)} km`, t ? `Distance · plan ${t.planned_km} km` : "Distance");
  if (t && t.km_effort) add(String(t.km_effort.done), `Km-effort · plan ${t.km_effort.planned}`); // trail week
  add(planDuration(run.moving_time_s || 0), "Moving time");
  add(run.average_heartrate ? String(Math.round(run.average_heartrate)) : "—", "Avg HR");
  if (sum && sum.planned && sum.done) figures.appendChild(psdRepsFigure(sum));
  if (t && t.at_pace) add(`${t.at_pace.done_km}/${t.at_pace.planned_km} km`, "Km at pace");
  const climbed = climbRateOf(run.gain_m, run.moving_time_s);
  if (climbed && s && s.gain_m) add(fmtClimbRate(climbed.rate), "Climb speed (average)");
  if (t && t.vertical) figures.append(...psdVerticalFigures(t.vertical));
  if (t && t.pace_delta_s != null && s.kind === "Q") add(`${psdSign(t.pace_delta_s)} s/km`, "Pace vs plan");
  return figures;
}

// One run of the day: name and type; key figures in an aligned grid (distance, time, HR, reps, km at
// pace, pace gap); the verdict against the plan with how it is judged in its bubble; laps folded.
function psdRun(run, s) {
  const box = el("div", "psd-run-box");
  const head = el("div", "psd-run");
  head.appendChild(el("strong", "psd-run-name", run.name || "Run"));
  if (run.run_type) head.appendChild(planRunTypeTag(run.run_type));
  box.appendChild(head);
  const mismatch = psdMismatch(run, s);
  if (mismatch) box.appendChild(mismatch);
  const t = s && s.tracking && s.tracking.run_id === run.id ? s.tracking : null;
  const sum = run.laps_available ? run.summary : null;
  box.appendChild(psdRunFigures(run, s, t, sum));
  const verdict = t ? psdVerdict(s, t) : null;
  if (verdict) box.appendChild(verdict);
  if (!run.laps_available) {
    box.appendChild(el("p", "psd-note", "Laps unavailable (source without an original file, or download failed: try again later)."));
    return box;
  }
  if (sum && !sum.planned) box.appendChild(el("p", "psd-note", `${psdPlural(sum.done, "rep")} clearly faster than the rest (laps in bold).`));
  const laps = el("details", "psd-laps-box");
  laps.appendChild(el("summary", null, `Lap detail (${run.laps.length})`));
  laps.appendChild(psdLapsTable(run));
  box.appendChild(laps);
  return box;
}

// Verdict of a done workout against the plan (plan.js planTrackingParts): status line, how it is judged in its bubble
function psdVerdict(s, t) {
  if (t.status !== "done" && t.status !== "partial") return null;
  const { more, why } = planTrackingParts(s, t); // plan.js
  const line = el("p", `psd-verdict plan-track-${t.status}`, t.status === "done" ? "✓ Done as planned" : "½ Partly done");
  const frag = document.createDocumentFragment();
  frag.append(el("span", "ib-row", why), ...more.map((m) => el("span", "ib-note", m)));
  line.appendChild(planInfoBubble(frag)); // plan_status.js
  return line;
}

// "Bike alternatives" setting (Tuning tab, app/plan/plan_settings.py); tuning.js updates it on change
let psdBikeAlternatives = true;
fetch("/api/plan/bike-alternatives").then((r) => r.json()).then((d) => { psdBikeAlternatives = d.enabled; }).catch(() => {});

// Collapsible alternative (bike, running version, mix) in the "Planned" column
function psdAlternative(label, alt, cls = "") {
  const sub = el("details", `plan-alt ${cls}`);
  sub.appendChild(el("summary", "wk-sub", `${label} · ${alt.total_text}`));
  const title = el("div", "plan-alt-title", alt.name);
  if (alt.description) title.title = alt.description;
  sub.appendChild(title);
  sub.appendChild(planSteps(alt.steps));
  return sub;
}

// Selection criterion (app/plan/sessions.py selection), next to the estimated time / distance:
// "Work 7 / 6.9 km"; its bubble shows how the week's quality volume leads to this target.
const PSD_METRIC_SHORT = { "Work km": "Work", "Km at marathon pace": "At MP", "Km at race pace": "At race pace", "Total km": "Total",
  "Km-effort": "Long run" };
const psdMetricUnit = (sel) => (sel.metric === "Km-effort" ? "km-effort" : "km");
const PSD_METRIC_TEXT = {
  "Km at marathon pace": "Km run at marathon pace, against the target of the week.",
  "Km at race pace": "Km run at the goal's race pace, against the target of the week.",
  "Distance": "Distance of the long run.",
  "Total km": "Total distance of the workout.",
};

// Quality workouts of the week holding `date` (plan shown), and the week
function psdWeekQualities(date) {
  const weeks = (planLastData && planLastData.plan && planLastData.plan.weeks) || [];
  const week = weeks.find((w) => w.days.some((d) => d.date === date));
  if (!week) return { week: null, list: [] };
  return { week, list: week.days.flatMap((d) => d.sessions.filter((x) => x.kind === "Q").map((x) => ({ date: d.date, s: x }))) };
}

// Km of work of a plan workout: carried by the workout, else from its export blocks (older plans)
function psdWorkKm(s) {
  if (s.work_km != null) return s.work_km;
  const easy = ["easy", "easy_low", "aerobic", "recovery"]; // = app/fitness/laps.py EASY_INTENSITIES
  const km = (s.fit || []).reduce((a, b) => {
    if (b.label === "Warm-up" || b.label === "Cool-down" || easy.includes(b.intensity)) return a;
    const n = (b.reps || 1) * (b.sets || 1);
    const mid = b.pace_fast_s ? (b.pace_fast_s + b.pace_slow_s) / 2 : null;
    const m = b.distance_m || (b.duration_s && mid ? (b.duration_s / mid) * 1000 : 0);
    return a + n * m;
  }, 0) / 1000;
  return Math.round(km * 10) / 10;
}

const psdPct = (x) => `${Math.round(x * 100)} %`;

// Work target of a quality: target size (share of the week) -> work target (share of work) -> closest workout
function psdWorkTarget(frag, sel, week, own) {
  const byUser = sel.rules.some((r) => r.includes("by you"));
  const size = week && week.planned_effort_km != null ? "km-effort" : "km"; // trail week: its climb counts
  const weekShare = week && week.target_km ? ` (${psdPct(sel.size_km / week.target_km)} of ${week.target_km} ${size} week)` : "";
  frag.append(
    el("span", "ib-row", `Target size: ${sel.size_km} ${size}${weekShare}`),
    el("span", "ib-row", `× ${psdPct(sel.share)} ${sel.category || "category"} = ${sel.target} km work`),
    el("span", "ib-row", `→ ${byUser ? "chosen by you" : "closest"}: ${own ? `${own.s.name}, ` : ""}${sel.value} km work${own ? ` (${own.s.total_km} km total)` : ""}`),
  );
}

// Quality: its work target, then the qualities of the week
function psdWorkRows(frag, sel, date) {
  const { week, list } = date ? psdWeekQualities(date) : { week: null, list: [] };
  const r1 = (x) => Math.round(x * 10) / 10;
  const own = list.find((x) => x.date === date);
  if (sel.size_km != null && sel.share) {
    psdWorkTarget(frag, sel, week, own);
  } else if (own && own.s.total_km) {
    // no target recorded (workout chosen by hand in an earlier version of the plan): its own share of work
    frag.append(el("span", "ib-row", `This workout: ${sel.value} km work / ${own.s.total_km} km (${psdPct(sel.value / own.s.total_km)})`));
  }
  if (list.length > 1) {
    const total = r1(list.reduce((a, { s: q }) => a + (q.total_km || 0), 0));
    frag.append(el("span", "ib-row", "Week qualities: " + list.map(({ date: d, s: q }, k) =>
      `Q${k + 1} ${q.total_km} km${d === date ? " (this one)" : ""}`).join(" / ") + ` = ${total} km`));
  }
}

// Long run: its share of the week, the format, the progression from the previous long run (trail: in km-effort)
function psdLongRows(frag, sel, date, unit) {
  const size = (x) => Math.round((x.total_km + (unit === "km" ? 0 : (x.gain_m || 0) / 100)) * 10) / 10;
  const weeks = (planLastData && planLastData.plan && planLastData.plan.weeks) || [];
  const k = weeks.findIndex((w) => w.days.some((d) => d.date === date));
  const week = weeks[k];
  const longOf = (w) => w && w.days.flatMap((d) => d.sessions).find((x) => x.kind === "L");
  const own = longOf(week);
  const prev = k > 0 ? longOf(weeks[k - 1]) : null;
  const base = week && (week.target_km || week.planned_km);
  frag.append(el("span", "ib-row", (unit === "km" || !own ? `${sel.metric}: ${sel.value}` : `${fmtKm(own.total_km)} + ${fmtElevation(own.gain_m || 0)} D+ = ${sel.value}`)
    + ` ${unit}${base ? ` (${Math.round((sel.value / base) * 100)} % of ${base} ${unit} week)` : ""}`));
  if (own && own.name) frag.append(el("span", "ib-row", `Format: ${own.name}`));
  if (prev && prev.total_km) {
    const d = Math.round((sel.value - size(prev)) * 10) / 10;
    frag.append(el("span", "ib-row", `Previous: ${size(prev)} ${unit} (${d > 0 ? "+" : d < 0 ? "−" : "±"}${Math.abs(d)})`));
  }
}

function psdSelectionInfo(sel, date) {
  const frag = document.createDocumentFragment();
  const short = PSD_METRIC_SHORT[sel.metric] || sel.metric;
  const unit = psdMetricUnit(sel);
  frag.append(el("span", "ib-title", `${short} ${sel.value} ${unit}${sel.target != null ? ` / target ${sel.target} ${unit}` : ""}`));
  if (sel.metric === "Work km") {
    psdWorkRows(frag, sel, date);
  } else if ((sel.metric === "Distance" || sel.metric === "Km-effort") && date) {
    psdLongRows(frag, sel, date, unit);
  } else {
    frag.append(el("span", "ib-row", PSD_METRIC_TEXT[sel.metric] || sel.metric));
  }
  const rules = sel.rules.filter((r) => !r.startsWith("quality budget of the week"));
  if (rules.length) frag.append(el("span", "ib-sec", "Picked because"), ...rules.map((r) => el("span", "ib-row", r)));
  if (sel.metric === "Work km") frag.append(el("span", "ib-note", "Work: km of the reps (no warm-up, recoveries, cool-down)."));
  return frag;
}

// Selection of a workout; quality workouts of older plans (no selection recorded): work km from
// their export blocks, no target
function psdSelectionOf(s) {
  if (s.selection) return s.selection;
  if (s.kind === "L" && s.total_km) return { metric: "Distance", value: s.total_km, target: null, rules: [] };
  if (s.kind !== "Q") return null;
  const work = psdWorkKm(s);
  return work ? { metric: "Work km", value: work, target: null, rules: [] } : null;
}

function psdMetric(sel, date = null, sep = " · ") {
  const short = PSD_METRIC_SHORT[sel.metric] || sel.metric;
  const target = sel.target != null ? ` / ${sel.target} ${psdMetricUnit(sel)}` : "";
  const span = el("span", "psd-metric", `${sep}${short} ${sel.value} ${psdMetricUnit(sel)}${target}`);
  const info = helpOn(planInfoBubble(psdSelectionInfo(sel, date)), "pp-stage-4"); // plan_status.js
  info.classList.add("psd-ib-wide");
  // wide bubble placed on the screen (position: fixed) next to its icon: it never makes the dialog
  // scroll; above the icon when the room below is short, shifted left at the right edge
  const fit = () => {
    const bubble = info.querySelector(".info-bubble");
    if (!bubble) return;
    const icon = info.getBoundingClientRect();
    Object.assign(bubble.style, { position: "fixed", left: "0px", top: "0px", bottom: "auto", right: "auto" });
    const b = bubble.getBoundingClientRect();
    const left = Math.max(8, Math.min(icon.left, window.innerWidth - b.width - 16));
    const below = window.innerHeight - icon.bottom - 8;
    const top = below >= b.height + 6 ? icon.bottom + 6 : Math.max(8, icon.top - b.height - 6);
    // a filtered / transformed ancestor (the dialog) holds fixed elements: its origin is b.left / b.top
    Object.assign(bubble.style, { left: `${left - b.left}px`, top: `${top - b.top}px` });
  };
  info.addEventListener("mouseenter", fit);
  info.addEventListener("focus", fit);
  span.appendChild(info);
  return span;
}

// "Alternatives" (app/plan/alternatives.py): workouts of a similar size the planned one can be swapped
// for; a tile per alternative (title / subtitle, unfolded for the detail) and its Swap button.
function psdAlternatives(s, date) {
  const box = el("details", "plan-alts");
  box.appendChild(el("summary", "plan-alts-summary", `Alternatives (${s.alternatives.length})`));
  const today = planLastData && planLastData.today;
  const swappable = Boolean(planSavedId() && date && today && date >= today);
  s.alternatives.forEach((a) => box.appendChild(psdAlternativeTile(a, date, swappable, s.extra)));
  if (!swappable) {
    box.appendChild(el("p", "status-meta", planSavedId() ? "Past day: no swap." : "Save the plan to swap a workout."));
  }
  return box;
}

// "5-3-1 fartlek (half / 10 km / 3000 m)" -> ["5-3-1 fartlek", "half / 10 km / 3000 m"]: the bracket goes to the subtitle
function psdNameParts(name) {
  const i = name.indexOf(" (");
  return i > 0 && name.endsWith(")") ? [name.slice(0, i), name.slice(i + 2, -1)] : [name, ""];
}

// Change that puts the alternative `a` in place of the main workout of a day, or of its extra workout `extra` (index).
// A workout moved here stays moved: "Restore" gives back the planned workout, still on this day.
function psdSwapBody(a, date, extra = null) {
  const now = extra != null ? planExtras(date)[extra] : (planDayByDate(date)?.edit || {}).override; // plan_edit.js
  const place = {};
  ["from", "like"].forEach((k) => { if (now && now[k]) place[k] = now[k]; });
  if (extra != null) {
    const value = { ...(a.original ? { kind: now.kind } : a.swap), ...place };
    return { extra: { [date]: planExtras(date).map((v, k) => (k === extra ? value : v)) } };
  }
  return { set: { [date]: a.original ? (Object.keys(place).length ? { kind: now.kind, ...place } : null) : { ...a.swap, ...place } } };
}

function psdAlternativeTile(a, date, swappable, extra = null) {
  const tile = el("details", "plan-alt-tile");
  const head = el("summary", "plan-alt-head");
  const [title, sub] = psdNameParts(a.name);
  const text = el("div", "plan-alt-text");
  text.append(el("span", "plan-alt-label", a.label), el("strong", "plan-alt-name", title));
  if (sub) text.appendChild(el("span", "plan-alt-sub", sub));
  const total = el("span", "plan-alt-total", a.total_text);
  if (a.selection) total.appendChild(psdMetric(a.selection, date));
  text.appendChild(total);
  head.appendChild(text);
  if (swappable) {
    const swap = el("button", "wk-secondary plan-alt-swap", a.original ? "Restore" : "Swap");
    swap.type = "button";
    swap.title = a.original ? "Back to the planned workout" : "Put this workout in place of the planned one";
    swap.addEventListener("click", (e) => {
      e.preventDefault(); // the click does not fold / unfold the tile
      e.stopPropagation();
      document.getElementById("plan-session-dialog").close();
      planRun("Swapping the workout…", () => planApi("POST", "/overrides", psdSwapBody(a, date, extra))) // plan_edit.js
        .catch((err) => appAlert(`Swap refused: ${err.message}`));
    });
    head.appendChild(swap);
  }
  tile.appendChild(head);
  tile.appendChild(psdWorkoutSteps(a));
  if (a.description) tile.appendChild(el("p", "psd-desc", a.description));
  return tile;
}

// Workout flow (app/plan/sessions.py flow), as on a watch: a card per step (colour of its type),
// the reps and sets in a framed "N ×" block. A plan stored before the flow existed: the flow is rebuilt
// from the watch export blocks (`fit`, recoveries without distance); failing that, the short steps.
// One line per step: colour mark, name, time, estimated distance, target pace (columns aligned)
function psdFlowNode(n) {
  if (n.type === "repeat") {
    const box = el("div", "psd-repeat");
    const last = n.children[n.children.length - 1];
    const skip = n.children.length > 1 && last.type === "recovery" ? " · last recovery skipped" : "";
    const head = el("div", "psd-repeat-head", `${n.times}×`);
    if (skip) head.appendChild(el("span", "psd-repeat-note", skip));
    box.appendChild(head);
    n.children.forEach((c) => box.appendChild(psdFlowNode(c)));
    return box;
  }
  const row = el("div", `psd-step psd-step-${n.shade || n.type}`);
  const name = el("span", "psd-step-title", n.title);
  if (n.intensity && n.intensity !== n.title && n.type !== "work") name.appendChild(el("span", "psd-step-sub", ` · ${n.intensity}`));
  row.append(
    name,
    el("span", "psd-step-time", psdDuration(n.time_s)),
    el("span", "psd-step-km", n.km == null ? "" : n.km >= 1 ? `${n.km.toFixed(2)} km` : `${Math.round(n.km * 1000)} m`),
    el("span", "psd-step-pace", n.pace ? `${psdPace(n.pace[0])}-${psdPace(n.pace[1])}` : ""),
  );
  return row;
}

// Two shades of the work colour: the reps slower than the fastest pace of the workout by more than
// 3 % (5-3-1 fartlek: half marathon / 10 km / 3000 m pace) take the lighter one ("work2").
const PSD_WORK2_RATIO = 1.03;

function psdShadeWork(steps) {
  const paces = steps.filter((n) => n.type === "work" && n.pace).map((n) => (Array.isArray(n.pace) ? (n.pace[0] + n.pace[1]) / 2 : n.pace));
  if (!paces.length) return steps;
  const fastest = Math.min(...paces);
  steps.forEach((n) => {
    const p = Array.isArray(n.pace) ? (n.pace[0] + n.pace[1]) / 2 : n.pace;
    if (n.type === "work" && p && p > fastest * PSD_WORK2_RATIO) n.shade = "work2";
  });
  return steps;
}

// Steps in order, repeats unrolled (histogram)
function psdFlatSteps(nodes, out = []) {
  nodes.forEach((n) => {
    if (n.type !== "repeat") { out.push(n); return; }
    for (let i = 0; i < n.times; i += 1) {
      const kids = i === n.times - 1 && n.children.length > 1 && n.children[n.children.length - 1].type === "recovery"
        ? n.children.slice(0, -1) : n.children; // last recovery skipped
      psdFlatSteps(kids, out);
    }
  });
  return out;
}

// Histogram of the workout, as on a watch: one bar per step, width = duration, height = speed
// (middle of the target pace range, or estimated distance / time for a recovery), colour of its type.
// Planned workout as a pace chart (same scales as the review chart): one bar per step, width = time,
// height = pace; pace scale on the right, time ticks below.
function psdHistogram(nodes) {
  const steps = psdShadeWork(psdFlatSteps(nodes).filter((n) => n.time_s > 0).map((n) => ({ ...n })));
  if (steps.length < 2) return null;
  const items = steps.map((n) => ({
    type: n.type, shade: n.shade, s: n.time_s,
    pace: n.pace ? (n.pace[0] + n.pace[1]) / 2 : n.km && n.time_s ? n.time_s / n.km : null,
    tip: `${n.title} · ${psdDuration(n.time_s)}${n.pace ? ` · ${psdPace(n.pace[0])}-${psdPace(n.pace[1])} /km` : ""}`,
  }));
  return psdPaceChart([{ items }], items);
}

const PSD_RECOVERY_NAMES = { jog: "Recovery (jog)", walk: "Recovery (walk)", static: "Recovery (standing)" };

// Flow from the export blocks (old plan): distance of a timed rep at the middle of its pace range.
function psdFlowFromFit(fit) {
  const step = (type, title, b, seconds, metres) => {
    const mid = b && b.pace_fast_s ? (b.pace_fast_s + b.pace_slow_s) / 2 : null;
    const time = seconds ?? (metres && mid ? (metres / 1000) * mid : 0);
    const km = metres ? metres / 1000 : mid && seconds ? seconds / mid : null;
    return { type, title, time_s: time, km, pace: b && b.pace_fast_s && type !== "recovery" ? [b.pace_fast_s, b.pace_slow_s] : null };
  };
  return fit.map((b) => {
    if (b.label === "Warm-up" || b.label === "Cool-down") {
      return step(b.label === "Warm-up" ? "warmup" : "cooldown", b.label, b, b.duration_s, b.distance_m);
    }
    if (b.intensity === "recovery") return step("recovery", PSD_RECOVERY_NAMES[b.recovery_kind || "jog"] || "Recovery", null, b.duration_s, b.distance_m);
    if (b.intensity === "easy") return step("easy", b.label || "Easy", b, b.duration_s, b.distance_m);
    let node = step("work", b.label || "Effort", b, b.duration_s, b.distance_m);
    if ((b.reps || 1) > 1) {
      const children = [node];
      if (b.recovery_s || b.recovery_m) {
        children.push(step("recovery", PSD_RECOVERY_NAMES[b.recovery_kind || "jog"] || "Recovery", null, b.recovery_s, b.recovery_m));
      }
      node = { type: "repeat", times: b.reps, children };
    }
    if ((b.sets || 1) > 1) {
      const children = [node];
      if (b.set_recovery_s) children.push(step("recovery", "Recovery between sets (jog)", null, b.set_recovery_s, null));
      node = { type: "repeat", times: b.sets, children };
    }
    return node;
  });
}

function psdWorkoutSteps(w) {
  const flow = w.flow && w.flow.length ? w.flow : w.fit && w.fit.length ? psdFlowFromFit(w.fit) : null;
  if (!flow) return planSteps(w.steps || []); // plan.js
  const box = el("div", "psd-flow");
  const leaves = (nodes) => nodes.flatMap((n) => (n.type === "repeat" ? leaves(n.children) : [n]));
  flow.forEach((n) => delete n.shade);
  psdShadeWork(leaves(flow)); // shades on the step lines too
  const hist = psdHistogram(flow);
  if (hist) box.appendChild(hist);
  flow.forEach((n) => box.appendChild(psdFlowNode(n)));
  return box;
}

// Energy, carbohydrate burnt and to take during the run (app/workouts/nutrition.py); `q`: steps of a planned workout,
// or distance, time and D+. The weight, asked once, is kept with the settings of the Analysis tab.
function psdFuel(q) {
  const box = el("details", "psd-fold psd-fuel");
  const title = el("summary", null, "Nutrition");
  box.hidden = true; // until the estimate is there
  const span = (r, unit) => `${r[0] === r[1] ? r[0] : `${r[0]}–${r[1]}`} ${unit}`;
  const load = async () => {
    let data;
    try {
      const res = await fetch("/api/fitness/nutrition", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(q) });
      if (!res.ok) return;
      data = await res.json();
    } catch {
      return; // the workout stays readable without it
    }
    const e = data.estimate;
    if (!e) return;
    const figures = el("div", "psd-figures");
    if (e.kcal != null) figures.append(psdFigure(`≈ ${e.kcal.toLocaleString("en-US")} kcal`, "energy"), psdFigure(`≈ ${e.carbs_g} g`, "carbohydrate burnt"));
    else figures.append(psdWeightField(load));
    figures.append(e.intake ? psdFigure(span(e.intake.per_h, "g/h"), `carbohydrate to take (${span(e.intake.total_g, "g")})`)
      : psdFigure("None needed", "carbohydrate to take, under 70 min"));
    const how = document.createDocumentFragment();
    how.append(el("span", "ib-title", "Estimate"), el("span", "ib-row", "Energy: distance, time, D+ and your weight"),
      el("span", "ib-row", "Carbohydrate burnt: its share grows with the pace"), el("span", "ib-row", "To take: by the length of the run"));
    figures.append(helpOn(planInfoBubble(how), "help-fuel")); // help_links.js
    title.textContent = e.kcal != null ? `Nutrition (≈ ${e.kcal.toLocaleString("en-US")} kcal)` : "Nutrition";
    box.replaceChildren(title, figures);
    box.hidden = false;
  };
  load();
  return box;
}

function psdWeightField(done) {
  const label = el("label", "psd-weight", "Your weight ");
  const input = el("input");
  Object.assign(input, { type: "number", min: 30, max: 200, step: 0.5, placeholder: "kg" });
  input.setAttribute("aria-label", "Body weight (kg)");
  const note = el("span", null, "to estimate the energy");
  input.addEventListener("change", async () => {
    try {
      await physioPut({ weight_kg: Number(input.value) || null }); // physio.js
      done();
    } catch {
      note.textContent = "30 to 200 kg";
    }
  });
  label.append(input, note);
  return label;
}

// What the estimate needs from a planned workout: null when it is not a run
function psdFuelQuery(s) {
  if (!["E", "Q", "L", "T", "R"].includes(s.kind)) return null;
  const target = s.kind === "R" && planLastData && planLastData.target ? planLastData.target.seconds : null;
  const gain = s.gain_m || (s.kind === "R" && planLastData && planLastData.race && planLastData.race.elevation_gain_m) || 0;
  return { blocks: s.fit || [], km: s.total_km || s.race_km || null, seconds: s.total_s || target, gain_m: gain };
}

// Climbing circuit of a trail week that lacks D+: how much of the lack it is worth, exercises to swap for the same
// D+, and the climbing that would cover what is left (app/strength/vertical.py, app/plan/urban.py)
function psdCircuit(s, date) {
  const box = el("div", "psd-circuit");
  const week = planLastData && planLastData.plan.weeks.find((w) => w.days.some((d) => d.date === date));
  const split = week && planDplusSplit(week); // plan.js
  const missing = split ? week.dplus.planned.missing_m : 0;
  if (split) box.appendChild(split);
  const sets = psdSetsOpen(s, date) ? psdSets(s, date) : null; // on its day or later: sets really done
  const table = el("table", "info-table psd-circuit-table");
  const head = el("tr");
  ["Exercise", "Dose", ...(sets ? ["Sets done"] : []), "Energy\u00a0≈", "Similar energy"].forEach((t) => head.appendChild(el("th", null, t)));
  const thead = el("thead");
  thead.appendChild(head);
  const body = el("tbody");
  s.steps.forEach((x, i) => {
    const tr = el("tr");
    tr.append(el("td", null, x.label), el("td", null, x.text));
    if (sets) tr.appendChild(el("td")).append(sets.inputs[i], ` / ${x.sets}`);
    tr.appendChild(el("td", null, x.note.replace("≈ ", "")));
    const swaps = el("td", null, x.swaps && x.swaps.length ? "" : "—");
    (x.swaps || []).forEach((t) => swaps.appendChild(el("div", null, t)));
    tr.appendChild(swaps);
    body.appendChild(tr);
  });
  table.append(thead, body);
  box.appendChild(table);
  if (sets) box.appendChild(sets.note);
  if (missing >= 50) psdClimbLeft(missing).then((line) => line && box.appendChild(line));
  return box;
}

// Circuit whose sets can be entered: its day has come (a plan saved before this field has no number of sets)
const psdSetsOpen = (s, date) => Boolean(date && planLastData && date <= planLastData.today && s.steps.every((x) => x.sets));

const psdLogEntry = (s, date) => {
  const day = planLastData && planLastData.plan.weeks.flatMap((w) => w.days).find((d) => d.date === date);
  return (day && planStrengthEntry(day, s)) || null; // plan_feedback.js
};

// Part of a strength workout done, in the strength log. part: { done_pct, done_sets }, null when nothing was done.
// -> the entry of the log (null: none left), undefined when it could not be saved
async function psdLogSave(s, date, entry, part) {
  if (!part && !entry) return null;
  const url = `/api/strength/log${entry ? `/${entry.id}` : ""}`;
  const minutes = Math.round((s.total_s || 0) / 60) || null;
  const res = await fetch(url, part
    ? { method: entry ? "PUT" : "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify(entry ? part : { date, name: s.name, session_id: s.id, minutes, ...part }) }
    : { method: "DELETE" }).catch(() => null);
  if (!res || !res.ok) return undefined;
  const saved = await res.json();
  loadPlan();
  return part ? saved : null;
}

// One field per exercise of the circuit; the part done follows from their energy, and the D+ of the week with it
function psdSets(s, date) {
  let entry = psdLogEntry(s, date);
  let saving = Promise.resolve();
  const known = entry && (entry.done_sets || Object.fromEntries(s.steps.map((x) => [x.id, Math.round((x.sets * (entry.done_pct ?? 100)) / 100)])));
  const note = el("p", "psd-circuit-left", entry ? `Done: ${entry.done_pct ?? 100} %.` : "Not done yet: enter the sets of each exercise.");
  note.setAttribute("role", "status");
  const save = async () => {
    const done = Object.fromEntries(s.steps.map((x, i) => [x.id, Math.min(x.sets, Math.max(0, Math.floor(Number(inputs[i].value) || 0)))]));
    const full = s.steps.reduce((sum, x) => sum + x.equiv_m, 0);
    const share = Math.round((100 * s.steps.reduce((sum, x) => sum + (x.equiv_m * done[x.id]) / x.sets, 0)) / full);
    const none = !Object.values(done).some(Boolean) && entry?.activity_id == null;
    const saved = await psdLogSave(s, date, entry, none ? null : { done_pct: share, done_sets: done });
    if (saved !== undefined) entry = saved;
    note.textContent = saved === undefined ? "Not saved." : saved ? `Done: ${saved.done_pct ?? 100} %. Saved.` : "Not done.";
  };
  const inputs = s.steps.map((x) => {
    const input = el("input");
    Object.assign(input, { type: "number", min: 0, max: x.sets, step: 1, placeholder: "0", ariaLabel: `${x.label}: sets done` });
    if (known) input.value = known[x.id] ?? 0;
    input.addEventListener("change", () => { saving = saving.then(save); }); // one after the other: the first one creates the entry
    return input;
  });
  return { inputs, note };
}

// "What is left": minutes of climbing with the means of Tuning › Terrain, or with each of them when none is ticked
async function psdClimbLeft(metres) {
  const res = await fetch("/api/terrain").catch(() => null);
  if (!res || !res.ok) return null;
  const all = (await res.json()).climb_means;
  const mine = all.filter((m) => m.available);
  const line = el("p", "psd-circuit-left");
  line.append(el("strong", null, `Still ${fmtElevation(metres)}: `),
    `${(mine.length ? mine : all).map((m) => `${fmtDuration((metres / m.rate_m_h) * 3600)} of ${m.label}`).join(", or ")}. For comparison only. Do not add this on top of the plan. `,
    helpLink("How it is computed", "help-strength-dplus")); // help_links.js
  return line;
}

// Part of a strength workout really done: all, 3/4, half, 1/4
const STRENGTH_PARTS = [[100, "All of it"], [75, "Three quarters"], [50, "Half"], [25, "A quarter"]];

function strengthPartSelect(pct, metres, onChange, doneMetres = null) {
  const select = el("select", "ad-category");
  select.setAttribute("aria-label", "Part done");
  const known = STRENGTH_PARTS.some(([v]) => v === pct) ? STRENGTH_PARTS : [...STRENGTH_PARTS, [pct, pct ? `${pct} %` : "Not done"]];
  known.forEach(([v, label]) => {
    const m = v === pct && doneMetres != null ? doneMetres : (metres * v) / 100;
    select.appendChild(new Option(m ? `${label} (≈ ${fmtElevation(m)})` : label, v, false, v === pct));
  });
  select.addEventListener("change", () => onChange(Number(select.value), select));
  return select;
}

// Part done of a planned strength workout, from its day on; the sets of a circuit are in its table (psdSets)
function psdStrengthPart(s, date) {
  if (!date || !planLastData) return null;
  if (date > planLastData.today) return el("p", "status-meta", `What you did: enter it here from ${planDate(date)}.`);
  if (s.id === "climbing-circuit" && psdSetsOpen(s, date)) return null;
  let entry = psdLogEntry(s, date);
  const row = el("label", "ad-category-row", "Part done ");
  const note = el("span", "status-meta");
  row.append(strengthPartSelect(entry ? entry.done_pct ?? 100 : 0, s.equiv_m, async (pct, select) => {
    select.disabled = true;
    const saved = await psdLogSave(s, date, entry, pct ? { done_pct: pct } : null);
    select.disabled = false;
    if (saved !== undefined) entry = saved;
    note.textContent = saved !== undefined ? "Saved." : "Not saved.";
  }), note);
  return row;
}

// D+, D− and climbing speed planned, or the climbing the strength is worth
function psdClimbFigures(s) {
  const figures = el("div", "psd-figures");
  if (s.gain_m) {
    figures.append(psdFigure(fmtElevation(s.gain_m), "D+"));
    if (s.descent_m) figures.append(psdFigure(fmtElevation(s.descent_m), "D−"));
    const climb = climbRateOf(s.gain_m, s.total_s, s.climb_m_h);
    if (climb) figures.append(psdFigure(fmtClimbRate(climb.rate), climb.label));
  } else if (s.equiv_m && s.id !== "climbing-circuit") figures.append(psdFigure(`≈ ${fmtElevation(s.equiv_m)}`, "D+ equivalent"));
  return figures;
}

const psdFilled = (list) => Boolean(list && list.length);

function psdPlanned(s, date) {
  const planned = el("section", "psd-col");
  const head = el("h4", "psd-planned-head", "Planned");
  if (s.total_text) {
    const total = el("span", "psd-planned-total", s.total_text);
    const sel = psdSelectionOf(s);
    if (sel) total.appendChild(psdMetric(sel, date));
    head.appendChild(total);
  }
  planned.appendChild(head);
  const figures = psdClimbFigures(s);
  if (figures.children.length) planned.appendChild(figures);
  const part = s.kind === "S" && psdStrengthPart(s, date);
  if (part) planned.appendChild(part);
  if (s.id === "climbing-circuit") planned.appendChild(psdCircuit(s, date));
  else if ([s.flow, s.fit, s.steps].some(psdFilled)) planned.appendChild(psdWorkoutSteps(s));
  if (s.description) planned.appendChild(el("p", "psd-desc", s.description));
  const fuel = psdFuelQuery(s);
  if (fuel) planned.appendChild(psdFuel(fuel));
  if (s.bike && psdBikeAlternatives) planned.appendChild(psdAlternative("Bike alternative", s.bike));
  else if (s.run) planned.appendChild(psdAlternative("Running version", s.run));
  if (psdFilled(s.alternatives)) planned.appendChild(psdAlternatives(s, date));
  if (["E", "Q", "L"].includes(s.kind) && psdFilled(s.fit)) {
    const exp = el("div", "plan-session-export");
    exp.appendChild(fitExportButton(s.name, s.fit, date)); // workouts.js
    planned.appendChild(exp);
  }
  return planned;
}

// Detail window of a workout: planned; for a running workout of a past day (or of
// today), done alongside, reps compared with the watch laps.
async function planOpenSessionDetail(s, date) {
  const dialog = document.getElementById("plan-session-dialog");
  const body = document.getElementById("psd-body");
  const title = document.getElementById("psd-title");
  const kind = (PLAN_KIND[s.kind] || PLAN_KIND.E).label;
  const day = date ? planDate(date, { weekday: "long", day: "2-digit", month: "2-digit" }) : "";
  title.textContent = `${kind} · ${s.name}` + (day ? ` · ${day}` : "");
  dialog.querySelector(".psd-close").onclick = () => dialog.close();
  dialog.onclick = (e) => { if (e.target === dialog) dialog.close(); }; // click outside the window
  dialog.classList.remove("psd-review");
  const today = planLastData && planLastData.today;
  const compare = date && today && date <= today && ["E", "Q", "L", "T"].includes(s.kind);
  if (!compare) {
    body.replaceChildren(psdPlanned(s, date));
    dialog.classList.add("psd-single");
    if (!dialog.open) dialog.showModal();
    return;
  }
  dialog.classList.remove("psd-single");
  body.replaceChildren(el("p", "status-meta", "Loading watch laps…"));
  if (!dialog.open) dialog.showModal();
  let data;
  try {
    const res = await fetch("/api/plan/session-detail", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ date, blocks: s.fit || [] }),
    });
    if (!res.ok) throw new Error(`the server responded ${res.status}`);
    data = await res.json();
  } catch (e) {
    body.replaceChildren(psdPlanned(s, date), el("p", "status-meta", `Loading failed: ${e.message}`));
    dialog.classList.add("psd-single");
    return;
  }
  if (!data.runs.length) {
    body.replaceChildren(psdPlanned(s, date), el("p", "psd-note", date === today ? "No run yet today."
      : planLastData.plan.weeks.some((w) => w.days.some((d) => d.date === date && d.before_plan)) ? "Day before the plan was created: not counted." : "No run that day: workout missed."));
    dialog.classList.add("psd-single");
    return;
  }
  // review of a done workout: one column (key figures, planned vs done chart, phases, verdict)
  const t = s.tracking;
  const run = data.runs.find((r) => t && r.id === t.run_id) || data.runs[0];
  dialog.classList.add("psd-review");
  title.textContent = `${kind} · ${s.name}`;
  body.replaceChildren(psdReview(s, date, run, data.runs.filter((r) => r !== run)));
}

// Minutes for whole minutes ("15 min"), m:ss otherwise (rep cut at 6:23)
function psdMin(sec) {
  const r = Math.round(sec);
  return r % 60 === 0 ? `${r / 60} min` : psdDuration(r);
}

function psdKm(m) {
  return m >= 1000 ? `${(m / 1000).toFixed(2)} km` : `${Math.round(m)} m`;
}

const PSD_PHASE_STATUS = {
  ok: ["✓ OK", "psd-ok"], fast: ["Too fast", "psd-fast"], slow: ["Too slow", "psd-slow"],
  short: ["Cut short", "psd-fast"], missed: ["Missed", "psd-slow"],
};

const psdSign = (x) => (x > 0 ? "+" : x < 0 ? "−" : "") + Math.abs(x);

// Figures of the run against the planned workout
function psdKpis(s, run, t, sum) {
  const kpis = el("div", "psd-kpis");
  const kpi = (value, unit, line) => {
    const k = el("div", "psd-kpi");
    const v = el("div", "psd-kpi-value", value);
    if (unit) v.appendChild(el("span", "psd-kpi-unit", ` ${unit}`));
    k.append(v, el("div", "psd-kpi-label", line));
    kpis.appendChild(k);
  };
  const reps = sum && sum.planned && sum.done ? psdReps(sum) : null;
  if (reps) kpi(`${reps.n}/${reps.of}`, "", `Reps ${reps.label}`);
  else kpi(run.average_heartrate ? String(Math.round(run.average_heartrate)) : "—", "bpm", "Avg HR");
  kpi(planDuration(run.moving_time_s || 0), "", s.total_s ? `vs ${planDuration(s.total_s)} planned` : "Moving time");
  kpi(String(run.distance_km), "km", s.total_km ? `vs ${s.total_km} km planned` : "Distance");
  const avg = run.distance_km && run.moving_time_s ? run.moving_time_s / run.distance_km : null;
  const plannedAvg = s.total_s && s.total_km && !s.climb && !(reps && !sum.paced) ? s.total_s / s.total_km : null;
  kpi(avg ? psdPace(avg) : "—", "/km", plannedAvg ? `avg pace · vs ${psdPace(plannedAvg)} planned` : "avg pace");
  if (t && t.pace_delta_s != null) {
    kpi(psdSign(t.pace_delta_s), "s/km", s.kind === "Q" ? "pace of the reps vs target" : "pace vs plan");
  }
  return kpis;
}

// Planned against done, phase by phase
function psdReviewPhases(box, s, date, run) {
  const ph = run.phases;
  // labels of the chart rows: planned time / distance and selection criterion, done time / distance
  const plannedLabel = el("div", "psd-cmp-label");
  plannedLabel.append(el("strong", null, "Planned"), el("span", null, s.total_text || ""));
  const sel = psdSelectionOf(s);
  if (sel) plannedLabel.appendChild(psdMetric(sel, date, ""));
  const doneLabel = el("div", "psd-cmp-label");
  doneLabel.append(el("strong", null, "Done"), el("span", null, `${planDuration(run.moving_time_s || 0)} · ${run.distance_km} km`));
  box.appendChild(psdCompareChart(ph, plannedLabel, doneLabel));
  box.appendChild(psdPhaseTable(ph.phases));
}

// No phases (steady run, long run): planned time / distance and the selection on one line
function psdReviewLine(box, s, date) {
  const sel = psdSelectionOf(s);
  const line = el("p", "psd-selection");
  line.append(el("strong", null, "Planned "), document.createTextNode(together(s.total_text || "")));
  if (sel) line.appendChild(psdMetric(sel, date));
  box.appendChild(line);
}

function psdLapFold(run) {
  if (!run.laps_available) return el("p", "psd-note", "Laps unavailable (source without an original file, or download failed: try again later).");
  const laps = el("details", "psd-fold");
  laps.appendChild(el("summary", null, `Lap detail (${run.laps.length})`));
  laps.appendChild(psdLapsTable(run));
  return laps;
}

// Review of a done workout: subtitle, 4 key figures, planned vs done chart and phases (quality
// workout with its laps), verdict, then folded: km by km laps, other runs of the day.
function psdReview(s, date, run, others) {
  const box = el("div", "psd-review-body");
  const kind = (PLAN_KIND[s.kind] || PLAN_KIND.E).label;
  box.appendChild(el("p", "psd-subtitle", `${planDate(date, { weekday: "long", day: "2-digit", month: "2-digit" })} · ${kind} workout · ${run.name || "Run"}`));
  const t = s.tracking && s.tracking.run_id === run.id ? s.tracking : null;
  const sum = run.laps_available ? run.summary : null;
  box.appendChild(psdKpis(s, run, t, sum));
  box.append(...[psdMismatch(run, s), psdNoRep(sum)].filter(Boolean));
  if (run.phases) psdReviewPhases(box, s, date, run);
  else psdReviewLine(box, s, date);
  if (t && (t.status === "done" || t.status === "partial")) box.appendChild(psdBanner(s, t, sum, run.phases));
  box.appendChild(psdLapFold(run));
  if (run.distance_km && run.moving_time_s) box.appendChild(psdFuel({ km: run.distance_km, seconds: run.moving_time_s, gain_m: run.gain_m || 0 }));
  if (others.length) {
    const more = el("details", "psd-fold");
    more.appendChild(el("summary", null, `Other runs that day (${others.length})`));
    others.forEach((r) => more.appendChild(psdRun(r, s)));
    box.appendChild(more);
  }
  return box;
}

// Planned vs done on one time axis: a row each, bar width = duration, height = pace (faster = higher),
// colour of the phase; pace scale on the right, times of the phase changes below.
function psdCompareChart(ph, plannedLabel = null, doneLabel = null) {
  const planned = ph.phases.map((p) => ({ type: p.type, s: p.planned.duration_s,
    pace: p.planned.pace_fast_s ? (p.planned.pace_fast_s + p.planned.pace_slow_s) / 2 : null }));
  const done = ph.segments.map((x) => ({ type: x.type, s: x.duration_s, pace: x.pace_s }));
  psdShadeWork(planned);
  const fastest = Math.min(...planned.filter((x) => x.type === "work" && x.pace).map((x) => x.pace));
  done.forEach((x) => { if (x.type === "work" && x.pace && x.pace > fastest * PSD_WORK2_RATIO * 1.02) x.type = "work2"; });
  return psdPaceChart([
    { label: plannedLabel || el("span", "psd-cmp-label", "Planned"), items: planned },
    { label: doneLabel || el("span", "psd-cmp-label", "Done"), items: done },
  ], done);
}

// Rows of bars on a shared pace scale (right column) and time axis (ticks below): items
// {type, shade, s, pace, tip}; time ticks at the start, end of the warm-up, start of the
// cool-down and end of `tickItems`. Rows without a label: no label column.
function psdPaceChart(rows, tickItems) {
  const all = rows.flatMap((r) => r.items);
  const paces = all.map((x) => x.pace).filter(Boolean);
  const fast = (paces.length ? Math.min(...paces) : 300) - 5;
  const slow = (paces.length ? Math.min(Math.max(...paces), fast + 120) : 420) + 5;
  const total = Math.max(...rows.map((r) => r.items.reduce((a, x) => a + x.s, 0)));
  const height = (pace) => (pace ? Math.max(0.12, Math.min(1, (slow - pace) / (slow - fast))) : 0.12);
  const gap = all.length > 60 ? 0 : 1;
  const bars = (items) => {
    const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
    svg.setAttribute("viewBox", "0 0 1000 100");
    svg.setAttribute("preserveAspectRatio", "none");
    svg.setAttribute("class", "psd-hist psd-cmp-row");
    let x = 0;
    items.forEach((it) => {
      const w = (it.s / total) * 1000;
      const h = height(it.pace) * 100;
      const r = document.createElementNS("http://www.w3.org/2000/svg", "rect");
      r.setAttribute("x", String(x + gap));
      r.setAttribute("y", String(100 - h));
      r.setAttribute("width", String(Math.max(w - 2 * gap, 0.8)));
      r.setAttribute("height", String(h));
      r.setAttribute("class", `psd-hist-${it.shade || it.type}`);
      const tip = document.createElementNS("http://www.w3.org/2000/svg", "title");
      tip.textContent = it.tip || `${psdMin(it.s)}${it.pace ? ` · ${psdPace(it.pace)} /km` : ""}`;
      r.appendChild(tip);
      svg.appendChild(r);
      x += w;
    });
    return svg;
  };
  const labelled = rows.some((r) => r.label);
  const chart = el("div", labelled ? "psd-cmp" : "psd-cmp psd-cmp-single");
  rows.forEach((r, k) => {
    if (labelled) chart.appendChild(r.label || el("span"));
    chart.appendChild(bars(r.items));
    if (k === 0) {
      const axis = el("div", "psd-cmp-paces");
      axis.style.gridRow = `1 / span ${rows.length}`;
      axis.append(el("span", null, psdPace(fast + 5)), el("span", null, psdPace((fast + slow) / 2)), el("span", null, `${psdPace(slow - 5)}+`));
      chart.appendChild(axis);
    }
  });
  const ticks = el("div", "psd-cmp-ticks");
  let at = 0;
  const marks = new Set([0]);
  tickItems.forEach((x, k) => {
    if (x.type === "warmup" && (tickItems[k + 1] || {}).type !== "warmup") marks.add(at + x.s);
    if (x.type === "cooldown" && (tickItems[k - 1] || {}).type !== "cooldown") marks.add(at);
    at += x.s;
  });
  marks.add(at);
  // a mark closer than 12 % of the width to the previous one is dropped (the end mark is kept):
  // "41 min51 min" overlapping in a narrow card
  const sorted = [...marks].sort((p, q) => p - q);
  const kept = sorted.filter((m, k) => k === 0 || k === sorted.length - 1 || (m - sorted[k - 1]) / total >= 0.12
    && (sorted[sorted.length - 1] - m) / total >= 0.12);
  kept.forEach((m) => {
    const tick = el("span", null, `${Math.round(m / 60)} min`);
    tick.style.left = `${(m / total) * 100}%`;
    ticks.appendChild(tick);
  });
  if (labelled) chart.appendChild(el("span"));
  chart.appendChild(ticks);
  return chart;
}

function psdPhaseTable(phases) {
  const table = el("table", "psd-phases");
  const head = el("tr");
  ["Phase", "Planned", "Done", "Status"].forEach((h) => head.appendChild(el("th", null, h)));
  table.appendChild(el("thead")).appendChild(head);
  const tbody = el("tbody");
  const shades = psdShadeWork(phases.map((p) => ({ type: p.type,
    pace: p.planned.pace_fast_s ? (p.planned.pace_fast_s + p.planned.pace_slow_s) / 2 : null })));
  phases.forEach((p, k) => {
    const tr = el("tr", `psd-phase-${p.type}`);
    const name = el("td", "psd-phase-name");
    name.append(el("i", `psd-dot psd-hist-${shades[k].shade || p.type}`), document.createTextNode(p.rep ? `${p.label} – rep ${p.rep}` : p.label));
    const pl = p.planned;
    const plText = [pl.duration_s ? psdMin(pl.duration_s) : null, pl.distance_m ? psdKm(pl.distance_m) : null,
      pl.pace_fast_s && p.type === "work" ? `@${psdPace(pl.pace_fast_s)}-${psdPace(pl.pace_slow_s)}` : null].filter(Boolean).join(" · ");
    const d = p.done;
    const doneText = d ? [psdMin(d.duration_s), psdKm(d.distance_m), d.pace_s && p.type !== "recovery" ? `${psdPace(d.pace_s)} /km` : null].filter(Boolean).join(" · ") : "—";
    const st = PSD_PHASE_STATUS[p.status];
    tr.append(name, el("td", null, plText), el("td", null, doneText), el("td", st ? st[1] : "psd-muted", st ? st[0] : "—"));
    tbody.appendChild(tr);
  });
  table.appendChild(tbody);
  return table;
}

// Verdict banner: status, one sentence from the figures; how it is judged in the bubble
function psdBanner(s, t, sum, ph) {
  const banner = el("div", `psd-banner psd-banner-${t.status}`);
  const head = el("div", "psd-banner-title", t.status === "done" ? "✓ Done as planned" : "½ Partly done");
  const { why } = planTrackingParts(s, t); // plan.js
  const info = planInfoBubble(el("span", "ib-row", why)); // plan_status.js
  info.classList.add("info-up"); // the banner is near the bottom of the window: the bubble opens above
  head.appendChild(info);
  const parts = [];
  if (sum && sum.planned && sum.done) {
    const reps = psdReps(sum);
    const off = [sum.fast ? `${sum.fast} too fast` : null, sum.slow ? `${sum.slow} too slow` : null].filter(Boolean).join(", ");
    parts.push(`${reps.n} of ${reps.of} reps ${reps.label}${off ? ` (${off})` : ""}`);
  }
  if (t.at_pace) parts.push(`${t.at_pace.done_km} of ${t.at_pace.planned_km} km at pace`);
  if (t.pace_delta_s != null) {
    const v = Math.abs(t.pace_delta_s);
    parts.push(t.pace_delta_s === 0 ? "on the target pace" : `pace ${v} s/km ${t.pace_delta_s > 0 ? "slower" : "faster"} than the target`);
  }
  (ph ? ph.phases : []).filter((p) => p.type === "work" && (p.status === "short" || p.status === "missed")).forEach((p) => {
    parts.push(p.status === "missed" ? `rep ${p.rep} missed` : `rep ${p.rep} cut short (${psdMin(p.done.duration_s)} of ${psdMin(p.planned.duration_s)})`);
  });
  if (t.moved_days) parts.push(t.moved_days < 0 ? "run a day early" : "run a day late");
  banner.append(head, el("div", "psd-banner-text", parts.length ? `${parts.join(" · ")}.` : ""));
  return banner;
}

// "Done" tile: compared with the workout planned for the day, otherwise the run(s) alone.
async function planOpenRunDetail(date, planned) {
  if (planned && planned.steps && planned.steps.length) {
    planOpenSessionDetail(planned, date);
    return;
  }
  const dialog = document.getElementById("plan-session-dialog");
  const body = document.getElementById("psd-body");
  document.getElementById("psd-title").textContent =
    `Run of ${planDate(date, { weekday: "long", day: "2-digit", month: "2-digit" })}`;
  dialog.querySelector(".psd-close").onclick = () => dialog.close();
  dialog.onclick = (e) => { if (e.target === dialog) dialog.close(); };
  dialog.classList.add("psd-single");
  body.replaceChildren(el("p", "status-meta", "Loading watch laps…"));
  if (!dialog.open) dialog.showModal();
  const done = el("section", "psd-col");
  done.appendChild(psdDoneTitle());
  done.appendChild(el("p", "status-meta", "No running workout planned that day."));
  try {
    const res = await fetch("/api/plan/session-detail", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ date, blocks: [] }),
    });
    if (!res.ok) throw new Error(`the server responded ${res.status}`);
    (await res.json()).runs.forEach((run) => done.appendChild(psdRun(run, null)));
  } catch (e) {
    done.appendChild(el("p", "status-meta", `Loading failed: ${e.message}`));
  }
  body.replaceChildren(done);
}
