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
    el("span", "ib-row", "Otherwise: the laps clearly faster than the others (at least 8 %)"),
    el("span", "ib-row", "A rep split by the watch's auto lap (every 1 km) counts once, with its total"),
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

function psdRun(run, s) {
  const box = el("div", "psd-run-box");
  const head = el("p", "psd-run");
  head.appendChild(el("strong", null, run.name || "Run"));
  head.appendChild(document.createTextNode(` · ${String(run.distance_km)} km · ${planDuration(run.moving_time_s || 0)}` +
    (run.average_heartrate ? ` · HR ${Math.round(run.average_heartrate)}` : "")));
  if (run.run_type) head.appendChild(planRunTypeTag(run.run_type));
  box.appendChild(head);
  // detected type different from the plan (quality run as an easy run, easy run turned into intervals...)
  const rt = run.run_type;
  if (rt && rt.kind && s && rt.kind !== s.kind && rt.key !== "unknown" && !(s.kind === "T" && rt.kind === "R")) {
    const planned = (PLAN_KIND[s.kind] || PLAN_KIND.E).label.toLowerCase();
    box.appendChild(el("p", "psd-mismatch", `Workout different from the plan: ${rt.label} instead of ${planned}.`));
  }
  if (!run.laps_available) {
    box.appendChild(el("p", "status-meta", "Laps unavailable (source without an original file, or download failed: try again later)."));
    return box;
  }
  const sum = psdSummary(run.summary);
  if (sum) box.appendChild(sum);
  box.appendChild(psdLapsTable(run));
  return box;
}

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

function psdPlanned(s, date) {
  const planned = el("section", "psd-col");
  planned.appendChild(el("h4", null, "Planned"));
  if (s.total_text) planned.appendChild(el("p", "status-meta", s.total_text));
  if (s.steps && s.steps.length) planned.appendChild(planSteps(s.steps));
  if (s.description) planned.appendChild(el("p", "psd-desc", s.description));
  const alt = s.bike || s.run;
  if (alt) planned.appendChild(psdAlternative(s.bike ? "Bike alternative" : "Running version", alt));
  if (s.mix) planned.appendChild(psdAlternative("Mix alternative", s.mix, "plan-alt-mix"));
  if (["E", "Q", "L"].includes(s.kind) && s.fit && s.fit.length) {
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
  const kind = (PLAN_KIND[s.kind] || PLAN_KIND.E).label;
  document.getElementById("psd-title").textContent =
    `${kind} · ${s.name}` + (date ? ` · ${planDate(date, { weekday: "long", day: "2-digit", month: "2-digit" })}` : "");
  dialog.querySelector(".psd-close").onclick = () => dialog.close();
  dialog.onclick = (e) => { if (e.target === dialog) dialog.close(); }; // click outside the window
  const planned = psdPlanned(s, date);
  const today = planLastData && planLastData.today;
  const compare = date && today && date <= today && ["E", "Q", "L", "T"].includes(s.kind);
  if (!compare) {
    body.replaceChildren(planned);
    dialog.classList.add("psd-single");
    if (!dialog.open) dialog.showModal();
    return;
  }
  dialog.classList.remove("psd-single");
  body.replaceChildren(el("p", "status-meta", "Loading watch laps…"));
  if (!dialog.open) dialog.showModal();

  const done = el("section", "psd-col");
  done.appendChild(psdDoneTitle());
  try {
    const res = await fetch("/api/plan/session-detail", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ date, blocks: s.fit || [] }),
    });
    if (!res.ok) throw new Error(`the server responded ${res.status}`);
    const data = await res.json();
    if (!data.runs.length) done.appendChild(el("p", "status-meta", date === today ? "No run yet today." : "No run that day: workout missed."));
    data.runs.forEach((run) => done.appendChild(psdRun(run, s)));
  } catch (e) {
    done.appendChild(el("p", "status-meta", `Loading failed: ${e.message}`));
  }
  const grid = el("div", "psd-grid");
  grid.append(planned, done);
  body.replaceChildren(grid);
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
