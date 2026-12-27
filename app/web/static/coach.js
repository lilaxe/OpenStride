
const ZONE_LABELS_SHORT = { 1: "Z1 Recovery", 2: "Z2 Endurance", 3: "Z3 Moderate", 4: "Z4 Threshold", 5: "Z5 VO2max" };
const ZONE_COLORS = themedColors({ 1: "slate", 2: "green", 3: "blue", 4: "amber", 5: "red" });

let coachWeeks = 24;
let trainingLoadChart = null;
let combinedLoadChart = null;
let envScatterChart = null;

function renderDistribution(distribution) {
  const box = document.getElementById("coach-distribution");
  if (!distribution.available) {
    box.replaceChildren(el("p", "load-note", distribution.reason === "hr_zones_unavailable"
      ? "Set HR zones to see your intensity distribution." : "Too little HR data for an intensity distribution."));
    return;
  }
  const bar = distribution.by_zone
    .map((z) => `<div class="zone-bar-segment" style="width:${z.pct_time}%;background:${ZONE_COLORS[z.zone]}" title="${ZONE_LABELS_SHORT[z.zone]}: ${z.pct_time}%"></div>`)
    .join("");
  const legend = distribution.by_zone
    // "Z1 21.2%" keeps the legend on one line; zone name on hover
    .map((z) => `<span class="zone-legend-item" title="${ZONE_LABELS_SHORT[z.zone]}: ${z.pct_time}% of the time"><i style="background:${ZONE_COLORS[z.zone]}"></i>Z${z.zone} ${z.pct_time}%</span>`)
    .join("");
  box.innerHTML = `
    <div class="zone-bar">${bar}</div>
    <div class="zone-legend">${legend}</div>
  `;
}

// Calendar weeks (Monday -> Sunday) returned by the analysis: axis = Monday of the
// week, tooltip = exact period (the current week stops today).
const fmtDayMonth = (d) => fmtDate(new Date(d), { day: "2-digit", month: "2-digit" });
const weekAxisLabels = (history) => history.map((w) => fmtDayMonth(w.week_start));
const weekTitle = (w) => (w.current ? `Current week (since ${fmtDayMonth(w.week_start)})` : `Week from ${fmtDayMonth(w.week_start)} to ${fmtDayMonth(w.week_ending)}`);
const weekTooltip = (history) => ({ callbacks: { title: (items) => (items.length ? weekTitle(history[items[0].dataIndex]) : "") } });

function renderTrainingLoad(history, explainerText) {
  const statsBox = document.getElementById("coach-load-stats");
  const ctx = document.getElementById("chart-training-load");
  const live = (explainerText || "").split("Today: ")[1];
  document.getElementById("coach-acwr-explainer").textContent = live ? together(`Today: ${live}`) : ""; // format.js
  if (trainingLoadChart) trainingLoadChart.destroy();
  if (!history.length) {
    statsBox.innerHTML = "<p>Not enough history to compute the training load.</p>";
    return;
  }

  const latest = history[history.length - 1];
  // incomplete current week: the increase is read on the last completed week
  const ramp = [...history].reverse().find((w) => !w.current)?.ramp_pct;
  const cards = [
    statCard(latest.acute_km, "km", latest.current ? "This week" : "Week volume"),
    statCard(latest.ratio ?? "—", "", "ACWR"),
    statCard(latest.monotony ?? "—", "", "Monotony"),
    statCard(ramp != null ? `${ramp > 0 ? "+" : ""}${ramp}` : "—", "%", "Ramp rate"),
  ];
  statsBox.innerHTML = cards.join("");

  const labels = weekAxisLabels(history);

  trainingLoadChart = new Chart(ctx, {
    data: {
      labels,
      datasets: [
        {
          type: "bar",
          label: "Weekly volume (km)",
          data: history.map((w) => w.acute_km),
          backgroundColor: ACTIVITY_COLORS.run,
          yAxisID: "yKm",
        },
        {
          ...chartLineStyle(THEME.amber, history.map((w) => w.ratio), { lastPoint: true }),
          label: "ACWR",
          yAxisID: "yRatio",
          spanGaps: true,
        },
        // usual ACWR range 0.8-1.3: shaded band on the ACWR axis (right), drawn behind the bars, so it
        // does not read as a km threshold of the left axis
        {
          type: "line",
          label: "ACWR usual range (0.8-1.3)",
          data: history.map(() => 0.8),
          borderColor: chartAlpha(THEME.green, 0.35),
          backgroundColor: chartAlpha(THEME.green, 0.4), // not filled: colour of the legend swatch only
          borderWidth: 1,
          pointRadius: 0,
          pointHoverRadius: 0,
          yAxisID: "yRatio",
          order: 10,
        },
        {
          type: "line",
          label: "_zone_haut",
          partOf: 2, // upper limit of the usual range: follows its legend item (theme.js)
          data: history.map(() => 1.3),
          borderColor: chartAlpha(THEME.green, 0.35),
          backgroundColor: chartAlpha(THEME.green, 0.14),
          borderWidth: 1,
          fill: "-1",
          pointRadius: 0,
          pointHoverRadius: 0,
          yAxisID: "yRatio",
          order: 10,
        },
      ],
    },
    options: chartStyleScales({
      responsive: true,
      maintainAspectRatio: false,
      scales: {
        yKm: { position: "left", title: { display: true, text: "km / week", color: THEME.text }, ticks: { color: THEME.text }, grid: { color: THEME.grid } },
        yRatio: { position: "right", title: { display: true, text: "ACWR", color: THEME.text }, ticks: { color: THEME.text }, grid: { display: false } },
        x: { ticks: { color: THEME.text }, grid: { display: false } },
      },
      plugins: {
        legend: {
          position: "bottom",
          labels: { color: THEME.text, filter: (item) => item.text !== "_zone_haut" },
        },
        tooltip: weekTooltip(history),
      },
    }),
  });
}

// Running tolerance (app/fitness/running_tolerance.py): weekly impact load (bars, orange when it reaches
// the tolerance), tolerance (line), run distance (dashed, hidden until its legend item is clicked).
let toleranceChart = null;

function renderRunningTolerance(tol) {
  const chips = document.getElementById("tolerance-today");
  if (toleranceChart) toleranceChart.destroy();
  toleranceChart = null;
  chips.innerHTML = "";
  const weeks = (tol && tol.weeks) || [];
  if (!weeks.length) {
    chips.innerHTML = '<p class="load-note">No run yet.</p>';
    return;
  }
  const last = weeks[weeks.length - 1];
  const margin = Math.round((last.tolerance_km - last.impact_km) * 10) / 10;
  chips.append(
    heatChip(`${last.tolerance_km} km`, "Tolerance", "Impact load the legs are used to, for this week"),
    heatChip(`${last.impact_km} km`, last.current ? "Impact this week" : "Impact", `Run distance: ${last.distance_km} km`),
    heatChip(`${margin > 0 ? "+" : ""}${margin} km`, "Margin", "Tolerance − impact load of the week"),
  );
  if (last.over) chips.lastChild.classList.add("form-productive");

  const over = THEME.amber;
  toleranceChart = new Chart(document.getElementById("chart-running-tolerance"), {
    data: {
      labels: weekAxisLabels(weeks),
      datasets: [
        { type: "bar", label: "Impact load", data: weeks.map((w) => w.impact_km),
          backgroundColor: weeks.map((w) => (w.over ? over : THEME.blue)), order: 2 },
        { ...chartLineStyle(THEME.text, weeks.map((w) => w.tolerance_km), { lastPoint: true }), label: "Tolerance", order: 1 },
        { type: "line", label: "Run distance", data: weeks.map((w) => w.distance_km), borderColor: THEME.grey,
          borderDash: [4, 4], borderWidth: 1.5, pointRadius: 0, hidden: true, order: 0 },
      ],
    },
    options: chartStyleScales({
      responsive: true,
      maintainAspectRatio: false,
      scales: {
        y: { beginAtZero: true, title: { display: true, text: "km / week", color: THEME.text }, ticks: { color: THEME.text }, grid: { color: THEME.grid } },
        x: { ticks: { color: THEME.text }, grid: { display: false } },
      },
      plugins: {
        legend: { position: "bottom", labels: { color: THEME.text } },
        tooltip: { callbacks: {
          ...weekTooltip(weeks).callbacks,
          afterBody: (items) => (items.length && weeks[items[0].dataIndex].over ? "Impact ≥ tolerance: proceed with care" : ""),
        } },
      },
    }),
  });
}

// Fitness / fatigue (/api/fitness/form): CTL, ATL as lines, TSB as bars, estimated VO2max (right axis)
let formChart = null;

async function loadFormCurve(vo2) {
  let data;
  try {
    data = await (await fetch(`/api/fitness/form?weeks=${coachWeeks}`)).json();
  } catch (e) {
    return;
  }
  const today = document.getElementById("form-today");
  if (formChart) formChart.destroy();
  formChart = null;
  if (!data.available) {
    today.textContent = "No activity in this period.";
    return;
  }
  const t = data.today;
  const sign = (v) => `${v > 0 ? "+" : ""}${String(v)}`;
  today.innerHTML = "";
  // compact figures at the top right of the tile; the detail on hover
  [["Fitness", String(t.ctl), `${sign(t.ctl_change_28d)} in 4 weeks`],
    ["Fatigue", String(t.atl), "average of the last 7 days"],
    ["Form", sign(t.tsb), `${t.label}: ${t.text}.`]].forEach(([name, v, detail], k) => {
    const card = heatChip(v, name);
    if (k === 2) card.classList.add(`form-${t.state}`);
    card.title = detail;
    today.appendChild(card);
  });

  const s = data.series;
  const vo2ByDate = {};
  ((vo2 && vo2.series) || []).forEach((p) => { if (p.vo2max != null) vo2ByDate[p.week_ending.slice(0, 10)] = p.vo2max; });
  const tsbColor = (v, ctl) => (ctl && v / ctl < -0.3 ? THEME.red : v < 0 ? THEME.amber : THEME.green);
  formChart = new Chart(document.getElementById("chart-form"), {
    data: {
      labels: s.map((p) => fmtDate(new Date(`${p.date}T00:00:00`), { day: "2-digit", month: "2-digit" })),
      datasets: [
        { type: "bar", label: "Form (TSB)", data: s.map((p) => p.tsb), backgroundColor: s.map((p) => tsbColor(p.tsb, p.ctl) + "99"), yAxisID: "y", order: 3, maxBarThickness: 6 },
        // Fitness: the reference line (solid, thick); Fatigue thinner; VO2max on demand (legend click), its
        // own curve being in Analysis: four series by default made CTL / ATL hard to read
        { ...chartLineStyle(THEME.white, s.map((p) => p.ctl), { width: 2.5, lastPoint: true }), label: "Fitness (CTL)", yAxisID: "y", order: 0 },
        { ...chartLineStyle(THEME.amber, s.map((p) => p.atl), { lastPoint: true, width: 1.5 }), label: "Fatigue (ATL)", yAxisID: "y", order: 2 },
        { ...chartLineStyle(THEME.blue, s.map((p) => vo2ByDate[p.date] ?? null), { lastPoint: true, width: 1.5 }), label: "VO2max Daniels", borderDash: [4, 4], spanGaps: true, yAxisID: "yVo2", order: 1, hidden: true },
      ],
    },
    options: chartStyleScales({
      responsive: true,
      maintainAspectRatio: false,
      interaction: { mode: "index", intersect: false },
      scales: {
        x: { ticks: { color: THEME.text, maxTicksLimit: 10, maxRotation: 0 }, grid: { display: false } },
        y: { title: { display: true, text: "load / day (smoothed)", color: THEME.text }, ticks: { color: THEME.text }, grid: { color: THEME.grid } },
        yVo2: { display: "auto", position: "right", title: { display: true, text: "VO2max", color: THEME.text }, ticks: { color: THEME.text }, grid: { display: false } },
      },
      plugins: { legend: { position: "bottom", labels: { color: THEME.text, boxWidth: 12 } } },
    }),
  });
}

function renderCombinedLoad(history, hrGap) {
  const ctx = document.getElementById("chart-combined-load");
  if (combinedLoadChart) combinedLoadChart.destroy();
  combinedLoadChart = null;
  setHrGapNote("combined-load-note", hrGap);
  if (!history.length || !history.some((w) => w.total_load > 0)) return;

  const labels = weekAxisLabels(history);

  combinedLoadChart = new Chart(ctx, {
    data: {
      labels,
      datasets: [
        { type: "bar", label: "Running load", data: history.map((w) => w.run_load), backgroundColor: ACTIVITY_COLORS.run, yAxisID: "yLoad", stack: "load" },
        { type: "bar", label: "Cycling load", data: history.map((w) => w.ride_load), backgroundColor: ACTIVITY_COLORS.ride, yAxisID: "yLoad", stack: "load" },
        { type: "bar", label: "Hiking load", data: history.map((w) => w.hike_load || 0), backgroundColor: ACTIVITY_COLORS.hike, yAxisID: "yLoad", stack: "load" },
        { ...chartLineStyle(THEME.white, history.map((w) => w.ratio), { lastPoint: true }), label: "Overall load ratio (acute/chronic)", yAxisID: "yRatio", spanGaps: true },
      ],
    },
    options: chartStyleScales({
      responsive: true,
      maintainAspectRatio: false,
      scales: {
        yLoad: { position: "left", stacked: true, title: { display: true, text: "load (HR/zone points)", color: THEME.text }, ticks: { color: THEME.text }, grid: { color: THEME.grid } },
        yRatio: { position: "right", title: { display: true, text: "ratio", color: THEME.text }, ticks: { color: THEME.text }, grid: { display: false } },
        x: { ticks: { color: THEME.text }, grid: { display: false } },
      },
      plugins: { legend: { position: "bottom", labels: { color: THEME.text } }, tooltip: weekTooltip(history) },
    }),
  });
}

const STATUS_COLORS = themedColors({
  productive: "green",
  peaking: "violet",
  maintenance: "blue",
  recovery: "teal",
  detraining: "grey",
  unproductive: "amber",
  overreaching: "red",
});
const VO2_TREND_TXT = { up: "rising", down: "falling", stable: "stable", unknown: "unknown trend" };
let vo2Chart = null;

// The oldest activities may have no HR: say so rather than
// leaving an empty chart without explanation.
function setHrGapNote(id, gap) {
  const note = document.getElementById(id);
  note.hidden = !gap;
  const fmt = (d) => fmtDate(new Date(d));
  note.textContent = gap
    ? `No heart rate in the data from ${fmt(gap.from)} to ${fmt(gap.to)} (${gap.weeks} wk): period cannot be computed.`
    : "";
}

// Consecutive weeks with the same status grouped: [{ key, label, weeks: [...] }]
function statusRuns(history) {
  const runs = [];
  history.forEach((w) => {
    const last = runs[runs.length - 1];
    if (last && last.key === w.key) last.weeks.push(w);
    else runs.push({ key: w.key, label: w.label, weeks: [w] });
  });
  return runs;
}

// Timeline of the slider period: one block per run of weeks with the same status, width
// proportional to its duration; the status on hover.
function renderStatusTimeline(history) {
  history = history || [];
  const box = document.getElementById("status-timeline");
  box.replaceChildren();
  const fmt = (d) => fmtDate(new Date(d), { day: "2-digit", month: "2-digit", year: "numeric" });
  statusRuns(history).forEach((run) => {
    const seg = document.createElement("span");
    seg.className = "status-seg";
    seg.style.flexGrow = run.weeks.length;
    seg.style.background = run.key ? STATUS_COLORS[run.key] : "var(--card-border)";
    const first = run.weeks[0];
    const last = run.weeks[run.weeks.length - 1];
    // hover: the status alone (its period as context), no figures
    seg.title = run.weeks.length === 1
      ? `${run.label} · ${weekTitle(first)}`
      : `${run.label} · ${fmt(first.week_start)} → ${fmt(last.week_ending)}`;
    box.appendChild(seg);
  });
  document.getElementById("status-timeline-start").textContent = history.length ? fmt(history[0].week_start) : "";
  document.getElementById("status-timeline-span").textContent = history.length ? `${history.length} week${history.length > 1 ? "s" : ""}` : "";
}

function renderTrainingStatus(status, vo2, hrGap) {
  const label = document.getElementById("status-label");
  if (status && status.available) {
    label.textContent = status.label;
    label.style.color = themeTextColor(STATUS_COLORS[status.key]);
    document.getElementById("status-desc").textContent = status.description;
    document.getElementById("status-meta").textContent = `Load ratio ${status.load_ratio} · VO2max ${VO2_TREND_TXT[status.vo2_trend]}`;
    // the two lines are hidden (style.css) and given on hover of the status, to air the tile
    label.title = status.description;
  } else {
    label.textContent = "No status";
    label.style.color = "";
    label.title = "Not enough recent cardio load data.";
    document.getElementById("status-desc").textContent = "Not enough recent cardio load data.";
    document.getElementById("status-meta").textContent = "";
  }

  renderVo2Tile(vo2, hrGap);
}

const VO2_SNAPSHOT_KEY = "vo2-sources-last"; // values seen at the last display (comparison)

const vo2Num = (x, d = 1) => (x == null ? "?" : String(Math.round(x * 10 ** d) / 10 ** d));

// What made the MAS change since the last display
function vo2Change(prev, now, fromRuns) {
  const n = vo2Num;
  const why = [];
  if (!fromRuns && (prev.race_label !== now.race_label || prev.race !== now.race)) why.push(`reference race time ${prev.race_label || "?"} → ${now.race_label || "?"}`);
  if (!fromRuns && prev.aero !== now.aero) why.push(`aerobic efficiency VDOT ${n(prev.aero)} → ${n(now.aero)}`);
  if (!fromRuns && prev.share !== now.share) why.push(`race weight ${prev.share} → ${now.share} %`);
  if ((prev.test || "") !== now.test) why.push(now.test ? "MAS test" : "MAS test removed or too old");
  if (prev.calib !== now.calib) why.push(`calibration ${n(prev.calib)} → ${n(now.calib)} %`);
  const when = fmtDate(new Date(prev.at), { day: "2-digit", month: "2-digit" });
  return ` Since ${when}: MAS ${n(prev.mas)} → ${n(now.mas)} km/h` + (why.length ? ` (${why.join("; ")})` : "") + ".";
}

// Resting HR of the week, the figure of Profile; each run is read with the one of its own week
function restingHrNote(runs) {
  const bpm = `${runs.hr_rest_week} bpm`;
  if (runs.hr_rest_source === "profile") return `Resting HR ${bpm} (fixed in Profile)`;
  if (runs.hr_rest_source === "config" && !runs.hr_rest_week_watch) return `Resting HR ${bpm} (default)`;
  const missed = (runs.runs_used ?? runs.recent_samples) - runs.hr_rest_measured;
  const fallback = missed ? ` (default ${runs.hr_rest_default} bpm for ${missed})` : "";
  return `Resting HR this week ${bpm} (${runs.hr_rest_week_watch ? "watch, 7-day median" : "default"}). Each run uses its own week${fallback}`;
}

// Latest MAS test (app/fitness/mas_test.py) and what is left of its correction
function masTestNote(test) {
  const day = fmtDate(new Date(test.date), { day: "2-digit", month: "2-digit" });
  const before = test.estimated_mas ? `, ${vo2Num(test.estimated_mas)} without it` : "";
  return `${test.label} of ${day}: MAS ${vo2Num(test.mas)} km/h${before} (effect ${test.weight_pct} %)`;
}

// Where the MAS comes from today: MAS test, last runs, or race and efficiency
function vo2SourceRows(src) {
  const n = vo2Num;
  const pace = (s) => (s ? `${Math.floor(s / 60)}:${String(Math.round(s % 60)).padStart(2, "0")}/km` : "?");
  const test = src.mas_test ? [masTestNote(src.mas_test)] : [];
  if (src.runs) {
    return [...test, `Last ${src.runs.runs_used} runs, ${fmtDate(new Date(src.runs.from))} to ${fmtDate(new Date(src.runs.to))}`,
      `${src.mas_test ? "Corrected by the test" : "Before calibration"} · MAS ${n(src.runs.mas)} km/h, range ${n(src.runs.mas_low)} to ${n(src.runs.mas_high)}`,
      `Max HR ${src.runs.hr_max} · ${restingHrNote(src.runs)}`];
  }
  if (test.length && !src.race_label) return test;
  const raceDate = src.race_date ? fmtDate(new Date(src.race_date)) : "?";
  const share = src.race_share_pct;
  return [...test, `Race: ${src.race_label || "?"} of ${raceDate} (VDOT ${n(src.race_vdot)}) · weight ${share ?? "?"} %`,
    src.aerobic_vdot
      ? `Efficiency: ${pace(src.pace_at_ref_hr_now_s)} at ${src.ref_hr} bpm (VDOT ${n(src.aerobic_vdot)}) · weight ${share != null ? 100 - share : "?"} %`
      : "Efficiency: not enough comparable easy runs"];
}

// Where each value comes from (MAS, VDOT, VO2max): detailed tooltips and message under the tile,
// with what has changed since the last display and why (VDOT component concerned).
function renderVo2Sources(vo2) {
  const n = vo2Num;
  const src = vo2.level_source;
  const box = document.getElementById("vo2-sources");
  const hr = document.getElementById("vo2-hr-source");
  const check = document.getElementById("vo2-check");
  hr.replaceChildren();
  check.textContent = "";
  const daniels = document.getElementById("vo2-daniels-info");
  const masInfo = document.getElementById("vo2-vdot-info");
  daniels.textContent = "";
  masInfo.textContent = "";
  if (vo2.available) infoRows(daniels, "Last 28 days", [`${vo2.recent_samples} runs · max HR ${vo2.hr_max}`, restingHrNote(vo2)]);
  if (!src) {
    box.textContent = "MAS unavailable: not enough runs with heart rate, and no race.";
    return;
  }
  infoRows(masInfo, "Today", vo2SourceRows(src));
  // comparison with the last display (local storage, optional)
  const now = { vdot: src.vdot, raw: src.raw_vdot, race: src.race_vdot, race_label: src.race_label, aero: src.aerobic_vdot,
    share: src.race_share_pct, test: src.mas_test ? `${src.mas_test.date} ${src.mas_test.mas}` : "", calib: src.calibration_pct, vo2: vo2.current, mas: vo2.mas, at: new Date().toISOString() };
  let prev = null;
  try {
    prev = JSON.parse(localStorage.getItem(VO2_SNAPSHOT_KEY));
  } catch (e) { /* storage unavailable: no comparison */ }
  const change = prev && (prev.vdot !== now.vdot || prev.vo2 !== now.vo2) ? vo2Change(prev, now, Boolean(src.runs)) : "";
  if (!prev || change) {
    try {
      localStorage.setItem(VO2_SNAPSHOT_KEY, JSON.stringify(now));
    } catch (e) { /* idem */ }
  }
  box.textContent = `MAS ${n(vo2.mas)} km/h = VDOT ${n(src.vdot)}, data confidence ${src.confidence}` +
    `${src.calibration_pct ? ` (calibration ${src.calibration_pct > 0 ? "+" : ""}${n(src.calibration_pct)} %)` : ""}.` + change;
  if (src.mas_test) check.textContent = `${masTestNote(src.mas_test)}. Calibration applied at ${100 - src.mas_test.weight_pct} %.`;
  if (src.runs) {
    const profile = el("button", "wk-secondary", "Check HR");
    profile.type = "button";
    profile.addEventListener("click", () => openTab("tuning", "profile-card"));
    const text = el("span", "vo2-hr-text");
    text.append(el("span", null, "An inaccurate resting HR can skew your MAS estimate."), el("span", null, `${restingHrNote(src.runs)}.`));
    hr.append(text, profile);
    if (src.runs.previous_model) check.textContent = "Your calibration uses the older MAS estimate. Save 0 to use the current one.";
    const effort = src.runs.faster_effort;
    if (effort) {
      check.textContent += ` On ${fmtDate(new Date(effort.date))} you ran ${Number(effort.km.toFixed(1))} km in ${fmtClock(effort.seconds)}, faster than ${fmtClock(effort.fast_s)} at the upper MAS estimate before calibration. Check GPS and HR. Paces unchanged.`;
    }
  }
}

// "Estimated VO2max" tile alone: refreshed separately after a calibration change (physio.js)
function renderVo2Tile(vo2, hrGap) {
  const value = document.getElementById("vo2-value");
  const meta = document.getElementById("vo2-meta");
  const details = document.getElementById("vo2-info-details");
  details.textContent = "";
  const hasMas = Boolean(vo2?.level_source && vo2.mas);
  // the list of races only serves without enough heart rate data (level of a reference race, or none)
  document.getElementById("races-tile").hidden = !!(vo2 && vo2.level_source && vo2.level_source.runs);
  document.getElementById("vo2-mas-fig").hidden = !hasMas;
  document.getElementById("vo2-vdot-fig").hidden = !(hasMas && vo2.level_source);
  document.getElementById("vo2-leger-fig").hidden = !hasMas;
  if (hasMas) {
    document.getElementById("vo2-mas").innerHTML = `${vo2.mas}<small> km/h</small>`;
    document.getElementById("vo2-vdot").textContent = String(vo2.level_source.vdot);
    document.getElementById("vo2-leger").innerHTML = `${vo2.leger}<small> ml/kg/min</small>`;
  }
  value.innerHTML = vo2?.available ? `${vo2.current}<small> ml/kg/min</small>` : "—";
  meta.textContent = vo2?.available ? "" : vo2?.reason === "hr_max_unknown" ? "Set max HR in Tuning › Profile." : "Too few recent easy runs for Daniels VO2max.";
  renderVo2Sources(vo2 || {});

  if (hrGap !== undefined) setHrGapNote("vo2-note", hrGap); // refresh alone: note kept
  lastVo2 = vo2;
  drawVo2Chart();
}

// Curve of the MAS / VO2max tile: one of the four figures, chosen by clicking it (kept, localStorage
// "vo2-curve"). Daniels: 28-d median of the HR / pace estimate; MAS, VDOT, Léger: reference level of each
// week (app.fitness.level.level_history), today's calibration applied to the whole curve.
const VO2_CURVES = {
  mas: { key: "mas", name: "MAS", unit: " km/h", title: "MAS (last runs)", color: () => THEME.green, pad: 0.2 },
  vdot: { key: "vdot", name: "VDOT", unit: "", title: "VDOT (last runs)", color: () => THEME.violet, pad: 1 },
  daniels: { key: "vo2max", name: "Daniels VO2max", unit: "", title: "Daniels VO2max (28-d median)", color: () => THEME.blue, pad: 2 },
  leger: { key: "leger", name: "Léger VO2max", unit: "", title: "Léger VO2max (3.5 × MAS)", color: () => THEME.teal, pad: 1 },
};
let lastVo2 = null;

function vo2CurveKey() {
  const k = localStorage.getItem("vo2-curve");
  return VO2_CURVES[k] ? k : "daniels";
}

function drawVo2Chart() {
  if (vo2Chart) vo2Chart.destroy();
  vo2Chart = null;
  const vo2 = lastVo2;
  const has = (k) => vo2 && vo2.series && vo2.series.some((p) => p[VO2_CURVES[k].key] != null);
  let key = vo2CurveKey();
  if (!has(key)) key = "daniels"; // no reference level: the HR / pace curve
  document.querySelectorAll(".status-tile-vo2 .vo2-fig[data-curve]").forEach((f) => {
    f.classList.toggle("is-curve", f.dataset.curve === key);
    f.setAttribute("aria-pressed", String(f.dataset.curve === key));
  });
  if (!has(key)) return;
  const curve = VO2_CURVES[key];
  const data = vo2.series.map((p) => p[curve.key]);
  // Y axis: min / max of the curve ± pad, rounded to a regular step (chart_style.js)
  const yr = chartNiceRange(data, curve.pad);
  vo2Chart = new Chart(document.getElementById("chart-vo2"), {
    data: {
      // beyond 6 months, the year removes the ambiguity of a day/month date
      labels: vo2.series.map((p) => fmtDate(new Date(p.week_ending), vo2.series.length > 26 ? { month: "2-digit", year: "2-digit" } : { day: "2-digit", month: "2-digit" })),
      datasets: [{ ...chartLineStyle(curve.color(), data, { fill: true, lastPoint: true }), spanGaps: true }],
    },
    options: chartStyleScales({
      responsive: true,
      maintainAspectRatio: false,
      interaction: { mode: "index", intersect: false },
      scales: {
        x: { ticks: { color: THEME.text, maxTicksLimit: 4, maxRotation: 0 }, grid: { display: false } },
        y: { min: yr.min, max: yr.max, ticks: { color: THEME.text, stepSize: yr.step }, grid: { color: THEME.grid } },
      },
      plugins: {
        legend: { display: false },
        title: { display: true, text: `${curve.title} · click a figure to switch`, align: "start", color: THEME.text, font: { size: 11, weight: "500" }, padding: { top: 0, bottom: 6 } },
        tooltip: { callbacks: { label: (c) => `${curve.name} ${c.raw}${curve.unit}` } },
      },
    }),
  });
}

// click (or Enter / Space) on a figure of the tile: its curve; not on its ⓘ (help bubble)
document.querySelectorAll(".status-tile-vo2 .vo2-fig[data-curve]").forEach((fig) => {
  fig.tabIndex = 0;
  fig.setAttribute("role", "button");
  fig.title = "Show this curve";
  const pick = () => { localStorage.setItem("vo2-curve", fig.dataset.curve); drawVo2Chart(); };
  fig.addEventListener("click", (e) => { if (!e.target.closest(".info")) pick(); });
  fig.addEventListener("keydown", (e) => {
    if ((e.key === "Enter" || e.key === " ") && e.target === fig) { e.preventDefault(); pick(); }
  });
});

// Dynamic detail of an info bubble: section title then one line per item.
function infoRows(box, title, rows) {
  box.replaceChildren();
  const sec = document.createElement("span");
  sec.className = "ib-sec";
  sec.textContent = title;
  box.appendChild(sec);
  rows.forEach((text) => {
    const row = document.createElement("span");
    row.className = "ib-row";
    row.textContent = text;
    box.appendChild(row);
  });
}

const READINESS_COLORS = themedColors({ ready: "green", moderate: "amber", rest: "red" });

function renderReadiness(r) {
  const label = document.getElementById("readiness-label");
  const desc = document.getElementById("readiness-desc");
  const meta = document.getElementById("readiness-meta");
  const details = document.getElementById("readiness-info-details");
  details.textContent = "";
  if (r && r.available) {
    label.textContent = `${r.score}/100 · ${r.label}`;
    label.style.color = themeTextColor(READINESS_COLORS[r.level]);
    // advice and night values in the ⓘ bubble, not on the tile
    desc.textContent = "";
    meta.textContent = "";
    infoRows(details, r.is_today ? "Last night" : "Last night (no data yet today)",
      [r.advice, ...r.components.map((c) => `${c.label} ${c.value} → ${c.score}/100`)]);
  } else {
    label.textContent = ""; // no chip without a score
    label.style.color = "";
    desc.textContent = "No recent sleep / HRV data (Garmin watch).";
    meta.textContent = "";
  }
  const box = document.getElementById("readiness-timeline");
  box.replaceChildren();
  ((r && r.history) || []).forEach((d) => {
    const seg = document.createElement("span");
    seg.className = "status-seg";
    seg.style.background = d.level ? READINESS_COLORS[d.level] : "var(--card-border)";
    seg.title = `${fmtDate(new Date(d.date))}: ${d.score != null ? `${d.score}/100` : "no data"}`;
    box.appendChild(seg);
  });
}

// Continuous scale blue (min temperature) -> red (max temperature).
// Temperature scale from the theme colours: cold = data blue, hot = data red, through the data amber
// (the colour set decides the hues, not a fixed rainbow)
function tempColor(t, minT, maxT) {
  const f = maxT > minT ? (t - minT) / (maxT - minT) : 0.5;
  const hex = (c) => [1, 3, 5].map((i) => parseInt(c.slice(i, i + 2), 16));
  const [a, b, g] = f < 0.5 ? [THEME.blue, THEME.amber, f * 2] : [THEME.amber, THEME.red, f * 2 - 1];
  const ca = hex(a), cb = hex(b);
  return `rgb(${ca.map((v, i) => Math.round(v + (cb[i] - v) * g)).join(", ")})`;
}

// Easy runs and temperature (app/fitness/footing_heat.py): "pace at equal HR" reading (s/km)
// or "HR at equal pace" (bpm), same efficiency difference per easy run.
let heatData = null;
let heatView = "pace";
let heatDriftChart = null;
const HEAT_VIEWS = {
  pace: { key: "pace_delta_s", unit: "s/km", axis: "s/km at equal HR (+: slower)", perC: "pace_s_per_c" },
  hr: { key: "hr_delta_bpm", unit: "bpm", axis: "bpm at equal pace (+: higher)", perC: "hr_bpm_per_c" },
};

// compact figure "name value" (Load tiles, top right); detail = hover text
function heatChip(value, label, detail = "") {
  const chip = document.createElement("span");
  chip.className = "form-chip";
  const span = document.createElement("span");
  span.textContent = label;
  const strong = document.createElement("strong");
  strong.textContent = value;
  chip.append(span, strong);
  if (detail) chip.title = detail;
  return chip;
}

function heatNum(x, digits = 1) {
  const v = Math.round(x * 10 ** digits) / 10 ** digits;
  return `${v > 0 ? "+" : ""}${String(v)}`;
}

// weather of older runs fetched in the background: the curve is drawn again once it is complete
const HEAT_POLL_MS = 4000;
const HEAT_POLL_MAX = 60;
let heatPoll = 0;

async function followHeatWeather() {
  const id = ++heatPoll;
  document.getElementById("coach-environment").textContent += " Weather of older runs being fetched.";
  for (let i = 0; i < HEAT_POLL_MAX; i++) {
    await new Promise((resolve) => setTimeout(resolve, HEAT_POLL_MS));
    if (id !== heatPoll) return;
    const data = await fetch("/api/fitness/environment").then((r) => (r.ok ? r.json() : null)).catch(() => null);
    if (id !== heatPoll) return;
    if (data && !data.filling) return renderEnvironment(data.environment);
  }
}

function renderEnvironment(env) {
  heatData = env;
  const note = document.getElementById("coach-environment");
  const figures = document.getElementById("heat-figures");
  const canvas = document.getElementById("chart-env-scatter");
  const driftCanvas = document.getElementById("chart-heat-drift");
  if (envScatterChart) envScatterChart.destroy();
  if (heatDriftChart) heatDriftChart.destroy();
  envScatterChart = heatDriftChart = null;
  const ok = Boolean(env && env.available);
  canvas.parentElement.hidden = !ok;
  driftCanvas.parentElement.hidden = !ok;
  figures.replaceChildren();
  if (!ok) {
    note.textContent = (env && env.reason) || "Not enough easy runs with HR and weather.";
    return;
  }
  const view = HEAT_VIEWS[heatView];

  // key figures: neutral zone, heat (and cold) penalty, cardiac drift
  const z = env.neutral;
  figures.append(heatChip(`${z.from_c}-${z.to_c} °C`, "Neutral", "Neutral zone: no measurable effect of temperature"));
  figures.append(env.heat
    ? heatChip(`${heatNum(env.heat[view.perC])} ${view.unit}/°C`, `> ${z.to_c} °C`, `Change per °C above ${z.to_c} °C`)
    : heatChip("—", `> ${z.to_c} °C`, `Not enough easy runs above ${z.to_c} °C`));
  if (env.cold) figures.append(heatChip(`${heatNum(env.cold[view.perC])} ${view.unit}/°C`, `< ${z.from_c} °C`, `Change per °C below ${z.from_c} °C`));
  const hot = env.bins.filter((b) => b.from_c >= z.to_c && b.drift_pct != null);
  if (env.neutral_drift_pct != null && hot.length) {
    const last = hot[hot.length - 1];
    figures.append(heatChip(`${heatNum(env.neutral_drift_pct)} → ${heatNum(last.drift_pct)} %`, "Drift",
      `Cardiac drift: neutral zone → ${last.from_c}-${last.to_c} °C`));
  }
  note.textContent = `${env.n} easy runs over ${Math.round(env.weeks / 52)} years (typical easy run ${formatPace(env.pace_ref_s_km / 60)}, ` +
    `HR ${env.hr_typical}); ${env.excluded_hilly} discarded as too hilly. Difference of each easy run from your fitness over the surrounding 6 weeks.`;

  const temps = env.runs.map((r) => r.temp_c);
  const minT = Math.min(...temps), maxT = Math.max(...temps);
  const mid = (b) => (b.from_c + b.to_c) / 2;
  // Y scale based on 5-95 % of easy runs: a few atypical runs do not squash it
  const ys = env.runs.map((r) => r[view.key]).sort((a, b) => a - b);
  const q = (p) => ys[Math.min(ys.length - 1, Math.floor(p * ys.length))];
  const span = Math.max(Math.abs(q(0.05)), Math.abs(q(0.95)), heatView === "pace" ? 10 : 3) * 1.5;
  const yStep = [1, 2, 5, 10, 15, 20, 25, 50].find((st) => span / st <= 3) || 100; // 3 ticks each side at most
  const yMax = Math.ceil(span / yStep) * yStep;
  envScatterChart = new Chart(canvas, {
    type: "scatter",
    data: {
      datasets: [
        {
          label: "Median per 5 °C bin",
          type: "line",
          data: env.bins.map((b) => ({ x: mid(b), y: b[view.key], n: b.n })),
          borderColor: THEME.text,
          backgroundColor: THEME.text,
          borderWidth: 2,
          pointRadius: 4,
          tension: 0.3,
          order: 0,
        },
        {
          label: "Easy runs",
          data: env.runs.map((r) => ({ x: r.temp_c, y: r[view.key], name: r.name, date: r.date, km: r.distance_km })),
          backgroundColor: env.runs.map((r) => tempColor(r.temp_c, minT, maxT)),
          borderColor: "transparent",
          pointRadius: 4,
          pointHoverRadius: 6,
          order: 1,
        },
      ],
    },
    options: chartStyleScales({
      responsive: true,
      maintainAspectRatio: false,
      scales: {
        x: { type: "linear", title: { display: true, text: "Temperature at start (°C)", color: THEME.text },
          ticks: { color: THEME.text }, grid: { color: THEME.grid } },
        // symmetric bounds rounded to a regular step (±60, not ±61)
        y: { min: -yMax, max: yMax, title: { display: true, text: view.axis, color: THEME.text },
          ticks: { color: THEME.text, stepSize: yStep }, grid: { color: THEME.grid } },
      },
      plugins: {
        legend: { display: false },
        tooltip: { callbacks: { label: (c) => c.raw.name !== undefined
          ? `${fmtDate(new Date(c.raw.date))} — ${c.raw.name} (${c.raw.km} km): ${c.raw.x} °C, ${heatNum(c.raw.y)} ${view.unit}`
          : `Bin ${c.raw.x - 2.5}-${c.raw.x + 2.5} °C (${c.raw.n} easy runs): ${heatNum(c.raw.y)} ${view.unit}` } },
      },
    }),
  });

  const driftBins = env.bins.filter((b) => b.drift_pct != null);
  heatDriftChart = new Chart(driftCanvas, {
    type: "bar",
    data: {
      labels: driftBins.map((b) => `${b.from_c}-${b.to_c} °C`),
      datasets: [{
        label: "Median cardiac drift (%)",
        data: driftBins.map((b) => b.drift_pct),
        backgroundColor: driftBins.map((b) => tempColor(mid(b), minT, maxT)),
        borderRadius: 4,
      }],
    },
    options: chartStyleScales({
      responsive: true,
      maintainAspectRatio: false,
      scales: {
        x: { ticks: { color: THEME.text }, grid: { display: false } },
        y: { title: { display: true, text: "Cardiac drift (%)", color: THEME.text },
          ticks: { color: THEME.text }, grid: { color: THEME.grid } },
      },
      plugins: {
        legend: { display: false },
        tooltip: { callbacks: { label: (c) => `${heatNum(c.raw)} % (${driftBins[c.dataIndex].drift_n} easy runs)` } },
      },
    }),
  });
}

document.querySelectorAll("[data-heat-view]").forEach((btn) => {
  btn.addEventListener("click", () => {
    heatView = btn.dataset.heatView;
    document.querySelectorAll("[data-heat-view]").forEach((b) => b.classList.toggle("active", b === btn));
    if (heatData) renderEnvironment(heatData);
  });
});

const AI_REASONS = {
  ollama_unreachable: "Ollama is not running: rule-based summary only.",
  no_model_selected: "No local model selected: choose one in the Model menu (rule-based summary only).",
  model_missing: "Local model not downloaded: rule-based summary only.",
  timeout: "The local model took too long to respond.",
  invalid_response: "Unusable model response.",
  unsourced_numbers: "Text rejected: the model quoted numbers absent from the data.",
  not_generated: "No AI analysis yet for this period.",
};

let aiRequestId = 0;

// Button at the end of the status line: restarts a generation without going through the server cache
function appendAIRefreshButton(status, label, weeks) {
  const btn = document.createElement("button");
  btn.type = "button";
  btn.className = "wk-secondary coach-ai-retry";
  btn.textContent = label;
  btn.title = `New analysis over ${weeks} week${weeks > 1 ? "s" : ""}`;
  btn.addEventListener("click", () => loadCoachAI(true));
  status.appendChild(document.createTextNode(" "));
  status.appendChild(btn);
}

// Model texts injected via textContent (never innerHTML): it is content, not HTML.
// `refresh`: ignores the server-side cached analysis (Refresh / Retry button).
// `cachedOnly`: tab display: the cached analysis only, the model is never
// started without a click ("Run AI analysis" button).
async function loadCoachAI(refresh = false, cachedOnly = false) {
  const box = document.getElementById("coach-ai");
  const status = document.getElementById("coach-ai-status");
  const text = document.getElementById("coach-ai-text");
  const list = document.getElementById("coach-ai-priorities");
  const advice = document.getElementById("coach-ai-advice");
  const myId = ++aiRequestId;  // the week slider may restart: stale responses are ignored
  const weeks = coachWeeks;  // period of THIS request (coachWeeks may change while waiting)

  box.hidden = false;
  box.querySelector(".empty-state")?.remove();
  status.textContent = cachedOnly ? "" : "Analysis in progress (local model, a few seconds to a minute)";
  status.classList.toggle("thinking", !cachedOnly);
  text.textContent = "";
  list.replaceChildren();
  advice.textContent = "";

  // visible counter: the analysis (up to 3 attempts) may finish after chat answers
  const t0 = Date.now();
  const tick = setInterval(() => {
    if (cachedOnly || myId !== aiRequestId) return clearInterval(tick);
    status.textContent = `Analysis in progress (local model, up to 3 attempts): ${Math.round((Date.now() - t0) / 1000)} s`;
  }, 1000);
  let data;
  try {
    const res = await fetch(`/api/fitness/coach/ai?weeks=${weeks}${refresh ? "&refresh=true" : ""}${cachedOnly ? "&cached_only=true" : ""}`);
    data = await res.json();
  } catch {
    data = { available: false, reason: "invalid_response" };
  } finally {
    clearInterval(tick);
  }
  if (myId !== aiRequestId) return;
  status.classList.remove("thinking");

  if (!data.available) {
    const tries = data.attempts > 1 ? ` (${data.attempts} attempts)` : "";
    const numbers = data.numbers && data.numbers.length ? ` Numbers involved: ${data.numbers.join(", ")}.` : "";
    status.textContent = (AI_REASONS[data.reason] || "AI analysis unavailable.") + tries + numbers +
      (data.hint ? ` (${data.hint})` : "");
    if (data.reason === "not_generated") {
      // illustrated empty state: one sentence and the action (ui_states.js)
      status.textContent = "";
      const btn = el("button", "wk-secondary coach-ai-retry", "Run AI analysis");
      btn.type = "button";
      btn.addEventListener("click", () => loadCoachAI(true));
      status.after(emptyState({ icon: "spark", title: "No AI analysis yet",
        text: `Local model, over the last ${weeks} week${weeks > 1 ? "s" : ""}.`, action: btn }));
    } else if (["unsourced_numbers", "invalid_response", "timeout"].includes(data.reason)) {
      appendAIRefreshButton(status, "Retry", weeks);
    }
    return;
  }
  status.textContent = `Model ${data.model} · ${weeks} wk${data.cached ? " · cached" : ""}` +
    (data.attempts > 1 ? ` · ${data.attempts} attempts (unsourced numbers corrected)` : "");
  appendAIRefreshButton(status, "Refresh", weeks);
  text.textContent = data.analysis;
  data.priorities.forEach((p) => {
    const li = document.createElement("li");
    li.textContent = p;
    list.appendChild(li);
  });
  advice.textContent = data.weekly_advice;
}

// Chat over the page; same button or Esc to close
function coachExpand(on) {
  setEnlarged(document.querySelector(".coach-tile"), document.getElementById("coach-expand"), on, "the chat"); // ui_states.js
  scrollChatToEnd();
}

document.getElementById("coach-expand").addEventListener("click", (e) => coachExpand(e.currentTarget.getAttribute("aria-pressed") !== "true"));
document.addEventListener("keydown", (e) => {
  if (e.key === "Escape" && !document.querySelector("dialog[open]") && document.querySelector(".coach-tile.is-enlarged")) coachExpand(false);
});

// --- Chat with the local coach: response streamed as raw text, rendered via textContent ---
const chatHistory = [];
let chatBusy = false;

function scrollChatToEnd() {
  const win = document.getElementById("coach-window");
  win.scrollTop = win.scrollHeight;
}

function addChatBubble(role, text) {
  const log = document.getElementById("coach-chat-log");
  const div = document.createElement("div");
  div.className = `chat-msg chat-${role}`;
  div.textContent = text;
  log.appendChild(div);
  scrollChatToEnd();
  return div;
}

async function sendChat(question) {
  chatBusy = true;
  const send = document.getElementById("coach-chat-send");
  send.disabled = true;

  chatHistory.push({ role: "user", content: question });
  addChatBubble("user", question);
  const bubble = addChatBubble("assistant", "Thinking");
  bubble.classList.add("thinking");

  let reply = "";
  try {
    const res = await fetch("/api/fitness/coach/chat", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ weeks: coachWeeks, messages: chatHistory }),
    });
    if (!res.ok) {
      const err = await res.json().catch(() => ({}));
      bubble.textContent = (AI_REASONS[err.reason] || "Chat unavailable.") + (err.hint ? ` (${err.hint})` : "");
      chatHistory.pop();  // question not processed: not kept in the context
      return;
    }
    const reader = res.body.getReader();
    const decoder = new TextDecoder();
    for (;;) {
      const { done, value } = await reader.read();
      if (done) break;
      reply += decoder.decode(value, { stream: true });
      if (reply) bubble.classList.remove("thinking");
      bubble.textContent = reply || bubble.textContent;
      scrollChatToEnd();
    }
    chatHistory.push({ role: "assistant", content: reply });
  } catch {
    bubble.textContent = "Connection error with the coach.";
    chatHistory.pop();
  } finally {
    bubble.classList.remove("thinking");
    chatBusy = false;
    send.disabled = false;
  }
}

document.getElementById("coach-chat-form").addEventListener("submit", (e) => {
  e.preventDefault();
  const input = document.getElementById("coach-chat-input");
  const question = input.value.trim();
  if (!question || chatBusy) return;
  input.value = "";
  sendChat(question);
});

// Coach goal: determines its guidance and the workouts it may suggest
async function loadCoachModes() {
  const res = await fetch("/api/goals");
  return (await res.json()).modes;
}

function renderCoachMode(modes, current) {
  const select = document.getElementById("coach-mode-select");
  // the goal name only (the description on hover of the option): native lists (macOS) show
  // every text of the option on one line
  select.replaceChildren(...modes.map((m) => {
    const o = new Option(m.label, m.key);
    o.title = m.description;
    return o;
  }));
  select.value = current;
  select.dataset.current = current;
}

// Ollama model choice (GET / PUT /api/fitness/coach/llm): any model installed locally
async function loadLlmModels(fallback) {
  const select = document.getElementById("coach-model-select");
  let info = { model: fallback, models: null };
  try {
    info = await (await fetch("/api/fitness/coach/llm")).json();
  } catch (e) {
    /* server unavailable: the current model only */
  }
  const names = (info.models || []).map((m) => m.name);
  if (!names.length) {
    // Ollama unreachable or nothing installed: no model name shown (not the configured default)
    select.replaceChildren(new Option("No model", ""));
    select.value = "";
    select.dataset.current = "";
    select.disabled = true;
    select.title = info.models ? "No Ollama model installed (ollama pull <model>)" : "Ollama unreachable: start it to choose a model";
    return;
  }
  if (info.model && !names.includes(info.model)) names.unshift(info.model);  // current model, not installed
  select.replaceChildren(
    ...(info.model ? [] : [new Option("Choose a model…", "")]),
    ...names.map((n) => {
      const m = (info.models || []).find((x) => x.name === n);
      return new Option(m ? `${n} (${m.size_gb} GB)` : n, n);
    }),
  );
  select.value = info.model || "";
  select.dataset.current = select.value;
  select.disabled = !info.models;  // Ollama unreachable
  select.title = info.models ? "Ollama model used by the analysis and the chat (any model installed with ollama pull)"
    : "Ollama unreachable: start it to choose another model";
}

document.getElementById("coach-model-select").addEventListener("change", async (e) => {
  const select = e.target;
  const res = await fetch("/api/fitness/coach/llm", {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ model: select.value }),
  }).catch(() => null);
  if (!res || !res.ok) {
    select.value = select.dataset.current;
    return;
  }
  select.dataset.current = select.value;
  markCoachStale();
  loadCoach();  // another model: the analysis is regenerated on request (separate cache)
});

// "Suggestions with bike": coach setting (GET / PUT /api/fitness/coach/settings)
async function loadCoachSettings() {
  try {
    const res = await fetch("/api/fitness/coach/settings");
    document.getElementById("coach-bike").checked = Boolean((await res.json()).bike);
  } catch (e) {
    /* setting unavailable: box unticked */
  }
}
loadCoachSettings();

document.getElementById("coach-bike").addEventListener("change", async (e) => {
  const box = e.target;
  const res = await fetch("/api/fitness/coach/settings", {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ bike: box.checked }),
  }).catch(() => null);
  if (!res || !res.ok) {
    box.checked = !box.checked;
    return;
  }
  markCoachStale();
  loadCoach(); // new analysis with or without cycling
});

document.getElementById("coach-mode-select").addEventListener("change", async (e) => {
  const select = e.target;
  const res = await fetch("/api/goals/mode", {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ mode: select.value }),
  }).catch(() => null);
  if (!res || !res.ok) {
    select.value = select.dataset.current;  // choice not saved: display unchanged
    return;
  }
  markCoachStale();
  loadCoach();
});

// Chat instructions (ⓘ bubble): loaded when the bubble is opened, again after each recomputation
let chatPromptRequestId = 0;
let chatPromptStale = true;

async function loadChatPrompt() {
  if (!chatPromptStale) return;
  chatPromptStale = false;
  const box = document.getElementById("coach-prompt-text");
  const myId = ++chatPromptRequestId;  // a slow response must not overwrite a more recent one
  let text;
  try {
    const res = await fetch(`/api/fitness/coach/prompt?weeks=${coachWeeks}`);
    text = (await res.json()).prompt;
  } catch {
    text = "Instructions unavailable.";
    chatPromptStale = true;
  }
  if (myId !== chatPromptRequestId) return;
  box.textContent = text;
  const info = document.getElementById("coach-prompt-info");
  if (typeof tipPlaceInfo === "function") tipPlaceInfo(info); // tooltip.js: the bubble size has changed
}

["mouseover", "focusin"].forEach((type) => document.getElementById("coach-prompt-info").addEventListener(type, loadChatPrompt));

// Period for which Analysis / Load are displayed. Coming back to the tab recomputes
// nothing (the AI analysis stays displayed, a generation in progress continues): only a change
// of period or markCoachStale() (sync, mode, races) restarts the computation.
let coachLoadedWeeks = null;
let coachRequestId = 0;

function markCoachStale() {
  coachLoadedWeeks = null;
}

async function loadCoach() {
  if (coachLoadedWeeks === coachWeeks) return;
  coachLoadedWeeks = coachWeeks;
  const id = ++coachRequestId;
  const unavailable = document.getElementById("coach-unavailable");
  const content = document.getElementById("coach-content");
  let data;
  try {
    const res = await fetch(`/api/fitness/coach?weeks=${coachWeeks}`);
    if (!res.ok) throw new Error(`analysis unavailable (${res.status})`);
    data = await res.json();
  } catch (err) {
    if (id !== coachRequestId) return;
    coachLoadedWeeks = null;  // retried at the next display
    throw err;
  }
  if (id !== coachRequestId) return; // slider moved in the meantime: stale response

  unavailable.hidden = Boolean(data.hr_zones?.length);
  content.hidden = false;

  renderCoachMode(await loadCoachModes(), data.goal ? data.goal.mode : "");
  loadLlmModels(data.llm_model);
  renderTrainingStatus(data.training_status, data.vo2max, data.hr_gap);
  physioRender(data); // physio.js: max HR, zones, VO2max calibration
  renderStatusTimeline(data.training_status_history);
  renderDistribution(data.distribution);
  renderTrainingLoad(data.training_load_history, data.acwr_explainer);
  renderRunningTolerance(data.running_tolerance);
  renderCombinedLoad(data.combined_load_history, data.hr_gap);
  loadFormCurve(data.vo2max);
  renderReadiness(data.readiness);
  loadDetectedRaces(); // detected_races.js
  loadRacePrediction(); // dashboard.js: today's prediction tile, above the chat
  renderEnvironment(data.environment);
  if (data.environment_filling) followHeatWeather();
  loadCoachAI(false, true); // cache only: the model only starts on click
  chatPromptStale = true; // reloaded the next time the bubble is opened
}

// Week slider shared by all tabs (Overview, Analysis, Load): a single value,
// the three sliders stay aligned. Overview reloaded at each change (fast); Analysis /
// Load only if the tab is displayed (otherwise at the next display, see tabs.js) because
// the analysis restarts the local model.
const WEEKS_SLIDERS = [
  ["weeks-slider", "weeks-value"],
  ["coach-weeks-slider", "coach-weeks-value"],
  ["load-weeks-slider", "load-weeks-value"],
  ["health-weeks-slider", "health-weeks-value"],
];
let weeksDebounce = null;

// Longest period of the sliders: from the oldest activity to this week (/api/fitness/history-weeks).
// Called at start and after each sync; a period longer than the history is brought back to it.
// Period wanted before it was cut to a short history (24 weeks by default, or the user's choice): given
// back as soon as the history grows (import or sync of older activities), without a restart.
let weeksWanted = null;

async function loadHistoryWeeks() {
  let max = 0;
  try {
    max = (await (await fetch("/api/fitness/history-weeks")).json()).weeks;
  } catch (e) {
    return; /* server unavailable: the sliders keep their bounds */
  }
  if (!(max >= 1)) return;
  WEEKS_SLIDERS.forEach(([slider]) => {
    document.getElementById(slider).max = max;
  });
  if (currentWeeks > max) {
    const wanted = weeksWanted ?? currentWeeks;
    setSharedWeeks(max);
    weeksWanted = wanted;
  } else if (weeksWanted && currentWeeks < weeksWanted && max > currentWeeks) {
    // given back after a sync / import: the caller (refreshAllTabs) reloads the tabs, the range chosen
    // on the Overview histogram stays
    showSharedWeeks(Math.min(weeksWanted, max));
    if (max >= weeksWanted) weeksWanted = null;
  }
}
loadHistoryWeeks();

// Period shown by every slider, without reloading anything
function showSharedWeeks(weeks) {
  coachWeeks = weeks;
  currentWeeks = weeks;
  const txt = `${weeks} week${weeks > 1 ? "s" : ""}`;
  WEEKS_SLIDERS.forEach(([slider, label]) => {
    document.getElementById(slider).value = weeks;
    document.getElementById(label).textContent = txt;
  });
}

function setSharedWeeks(weeks) {
  weeksWanted = null; // a period chosen (slider) or restored: nothing more to give back
  showSharedWeeks(weeks);
  // slider moved: the range chosen on the Overview histogram is abandoned (dashboard.js)
  if (typeof overviewClearRange === "function") overviewClearRange();
  clearTimeout(weeksDebounce);
  weeksDebounce = setTimeout(() => {
    loadSummary(weeks);
    loadRecent(weeks);
    const visible = (id) => !document.getElementById(id).hidden;
    if (visible("tab-coach") || visible("tab-load")) loadCoach();
    if (visible("tab-health")) loadHealth();
  }, 200);
}

WEEKS_SLIDERS.forEach(([slider]) => {
  const input = document.getElementById(slider);
  input.addEventListener("input", (e) => setSharedWeeks(parseInt(e.target.value, 10)));
  // − / + around the slider: one week per click, for a precise value
  const step = (delta, hint) => {
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "weeks-step";
    btn.appendChild(signIcon(delta < 0 ? "minus" : "plus"));
    btn.title = hint;
    btn.setAttribute("aria-label", hint);
    btn.addEventListener("click", () => {
      const v = Math.min(+input.max, Math.max(+input.min, parseInt(input.value, 10) + delta));
      if (v !== parseInt(input.value, 10)) setSharedWeeks(v);
    });
    return btn;
  };
  input.before(step(-1, "One week less"));
  input.after(step(1, "One week more"));
});
