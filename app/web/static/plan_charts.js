// Plan tab: charts of the weeks (volume by intensity, D+), their scale, legends and the click that opens a week (called by
// plan.js).

// Y scale kept while the same plan is shown (planChartScaleKey): a change of setting (intensity, runs per
// week...) moves the bars on fixed axes, the scale only grows when a week no longer fits
let planChartYMax = null;
let planChartScaleKey = null;

function planChartScale(plan, datasets) {
  const key = planLastData && planLastData.saved ? `saved-${planLastData.saved.id}` : `new-${plan.goal}`;
  const bars = datasets.filter((d) => d.type === "bar");
  const top = Math.max(0, ...plan.weeks.map((_, i) => bars.reduce((a, d) => a + (Number(d.data[i]) || 0), 0)),
    ...plan.weeks.map((w) => Number(planWeekDone(w)) || 0));
  const stepOf = (v) => [5, 10, 20, 25, 50].find((s) => v / s <= 7) || 100;
  const needed = Math.ceil((top * 1.05) / stepOf(top)) * stepOf(top);
  planChartYMax = key === planChartScaleKey && planChartYMax ? Math.max(planChartYMax, needed) : needed;
  planChartScaleKey = key;
  return { max: planChartYMax, step: stepOf(planChartYMax) };
}

// Weekly chart. Re-rendered in place (Chart.js update): after a change of setting the bars move from
// their previous height instead of growing again from zero, so that what changed can be seen.
// A click on a bar goes to its week; on a family of a single workout (a threshold workout, the long
// run...), the workout's detail opens too.
// A week is over once all its days are past: its bars are lighter
function planWeekOver(w) {
  return w.days.every((d) => d.past);
}

// Bar colour of a week (hex colour + alpha): dimmed in a recovery week (`recovery` alpha), lighter once the week
// is over (recovery weeks lighter still)
function planWeekBar(color, w, recovery = "66") {
  if (planWeekOver(w)) return color + (w.recovery_week ? "38" : "73");
  return color + (w.recovery_week ? recovery : "");
}

// Done figure of the weeks: a dot on the value, dotted line from one week to the next. Current week: from its first
// run, a hollow dot (figure so far, not a shortfall)
function planDoneLine(label, values, plan) {
  const over = plan.weeks.map(planWeekOver);
  return {
    type: "line", label, data: values.map((v, k) => (over[k] || v > 0 ? v : null)), spanGaps: false,
    borderColor: THEME.white, borderWidth: 1.5, borderDash: [4, 4], pointRadius: 4, pointHoverRadius: 5, pointBorderWidth: 1.5,
    pointBackgroundColor: over.map((o) => (o ? THEME.white : THEME.surface)),
    pointBorderColor: over.map((o) => (o ? THEME.surface : THEME.white)),
    clip: 6, // a dot at 0 is not cut in half
    order: -1, // drawn over the bars (Chart.js draws higher orders first)
  };
}

// D+ of a trail week in three parts (app/plan/dplus.py): runs, strength (energy equivalent), missing
const PLAN_DPLUS_PARTS = [
  ["runs_m", "Runs", () => planBarColor()],
  ["strength_m", "Strength (energy ≈)", () => PLAN_KIND.S.color],
  ["missing_m", "Missing", () => THEME.text], // hollow: not covered
];

function planDplusText(parts) {
  return `runs ${fmtElevation(parts.runs_m)}, strength ≈ ${fmtElevation(parts.strength_m)}, missing ${fmtElevation(parts.missing_m)}`;
}

// Pale theme colours: a reminder in the week, not its subject
const planDplusPale = (key) => (key === "runs_m" ? `color-mix(in srgb, ${THEME.green} 50%, ${THEME.surface})`
  : `color-mix(in srgb, ${PLAN_KIND.S.color} 50%, ${THEME.surface})`);

// The three parts as a bar with its figures: planned, then done once the week has started. `titled`: with the target of
// the week, already in the header of a week row
function planDplusSplit(w, titled = true) {
  const d = w.dplus;
  if (!d || !d.planned) return null;
  const box = el("div", "plan-dplus-split");
  const bubble = helpOn(planInfoBubble("Runs: D+ your terrain allows, then climbed. "
    + "Strength: climbing that costs the same energy, for the part done. Missing: what is left of the target."), "help-strength-dplus");
  if (titled) {
    const title = el("div", "plan-dplus-split-title", "D+ of the week ");
    title.append(el("strong", null, fmtElevation(d.asked_m)), bubble);
    box.appendChild(title);
  }
  [["Planned", d.planned], ["Done", d.done]].forEach(([name, parts]) => {
    if (!parts) return;
    const row = el("div", "plan-dplus-row");
    const bar = el("div", "plan-load-bar");
    const total = Math.max(d.asked_m, parts.runs_m + parts.strength_m);
    PLAN_DPLUS_PARTS.slice(0, 2).forEach(([key]) => {
      const part = el("span");
      part.style.width = `${(parts[key] / total) * 100}%`;
      part.style.background = planDplusPale(key);
      bar.appendChild(part);
    });
    const figures = el("span", "plan-dplus-figures");
    PLAN_DPLUS_PARTS.forEach(([key, label, color]) => {
      const item = planLegendItem(key === "missing_m" ? color() : planDplusPale(key), `${label === "Missing" ? "missing" : label === "Runs" ? "runs" : "strength ≈"} `, key === "missing_m" ? "plan-legend-hollow" : "");
      item.appendChild(el("strong", null, fmtElevation(parts[key])));
      figures.appendChild(item);
    });
    const label = el("span", "plan-dplus-name", name);
    if (!titled && parts === d.planned) label.appendChild(bubble);
    row.append(label, bar, figures);
    box.appendChild(row);
  });
  return box;
}

// Trail plan: weekly D+ target in its three parts (stacked bars) against the D+ climbed (dots), under the volume chart;
// hidden without D+ targets
let planVerticalChart = null;

function planRenderVerticalChart(plan) {
  const box = document.getElementById("plan-vertical-box");
  const show = plan.weeks.some((w) => w.vertical && w.vertical.gain_m);
  box.hidden = !show;
  if (planVerticalChart) planVerticalChart.destroy();
  planVerticalChart = null;
  if (!show) return;
  // terrain unknown: the whole target is asked from the runs
  const parts = plan.weeks.map((w) => (w.dplus && w.dplus.planned) || { runs_m: w.vertical ? w.vertical.gain_m : 0, strength_m: 0, missing_m: 0 });
  const done = plan.weeks.map((w) => (w.dplus && w.dplus.done ? w.dplus.done.runs_m : w.vertical_done ? w.vertical_done.gain_m : null));
  const top = Math.max(...parts.map((p) => p.runs_m + p.strength_m + p.missing_m), ...done.map((v) => v || 0), 1);
  const step = [100, 250, 500, 1000, 2000].find((s) => top / s <= 5) || 2000;
  const shown = PLAN_DPLUS_PARTS.filter(([key]) => parts.some((p) => p[key]));
  planVerticalChart = new Chart(document.getElementById("chart-plan-vertical"), {
    type: "bar",
    data: {
      labels: plan.weeks.map((w) => `W${w.index}`),
      datasets: [
        ...shown.map(([key, label, color]) => ({ type: "bar", label, data: parts.map((p) => p[key]), stack: "target",
          ...(key === "missing_m" ? { backgroundColor: "transparent", borderColor: color(), borderWidth: 1 }
            : { backgroundColor: plan.weeks.map((w) => planWeekBar(color(), w)) }) })),
        planDoneLine("Climbed", done, plan),
      ],
    },
    options: chartStyleScales({
      responsive: true,
      maintainAspectRatio: false,
      plugins: {
        legend: { display: false },
        tooltip: { mode: "index", callbacks: {
          label: (item) => `${item.dataset.label}: ${fmtElevation(item.raw)}`,
          footer: ([item]) => {
            const d = item && plan.weeks[item.dataIndex].dplus;
            return d && d.done ? `Done: ${planDplusText(d.done)}` : "";
          },
        } },
      },
      scales: {
        x: { type: "category", stacked: true, ticks: { color: THEME.text }, grid: { color: THEME.grid } },
        y: { stacked: true, min: 0, max: Math.ceil(top / step) * step, ticks: { color: THEME.text, stepSize: step },
          grid: { color: THEME.grid }, title: { display: true, text: "m D+", color: THEME.text },
          afterFit: (axis) => { axis.width = 52; } }, // same axis width as the volume chart: weeks aligned
      },
    }),
  });
  document.getElementById("plan-vertical-legend").replaceChildren(
    ...shown.map(([key, label, color]) => planLegendItem(color(), label, key === "missing_m" ? "plan-legend-hollow" : "")),
    planLegendItem(THEME.white, "dots = D+ climbed (hollow: week under way)", "plan-legend-dots"));
}

// Race(s) a week ends with (not in its planned volume), stacked on its bar: km, plus D+ / 100 in a trail week
function planWeekRaceKm(w) {
  const climb = (x) => (w.planned_effort_km != null ? (x.race_gain_m || 0) / 100 : 0);
  return w.days.flatMap((d) => d.sessions || []).reduce((a, x) => a + (x.kind === "R" && x.race_km ? x.race_km + climb(x) : 0), 0);
}

// Climb of the workouts of a trail week, as km-effort: stacked on the km of its bar, in stripes of the endurance colour
// (the same runs, but no km)
const PLAN_CLIMB_LABEL = "D+ (100 m = 1 km)";
function planStripes(color) {
  const tile = document.createElement("canvas");
  tile.width = tile.height = 6;
  const g = tile.getContext("2d");
  g.strokeStyle = color;
  g.lineWidth = 2;
  g.beginPath();
  [[-1, 7, 7, -1], [-1, 1, 1, -1], [5, 7, 7, 5]].forEach(([x1, y1, x2, y2]) => { g.moveTo(x1, y1); g.lineTo(x2, y2); });
  g.stroke();
  return g.createPattern(tile, "repeat");
}

function planClimbDataset(plan) {
  if (planVolumeUnit(plan) === "km") return [];
  return [{ type: "bar", label: PLAN_CLIMB_LABEL, stack: "km",
    data: plan.weeks.map((w) => (w.planned_effort_km > w.planned_km ? w.planned_effort_km - w.planned_km : null)),
    backgroundColor: plan.weeks.map((w) => planStripes(planWeekBar(PLAN_INTENSITY.easy.color, w, "88"))),
    borderColor: THEME.surface, borderWidth: { top: 1 } }];
}

function planRenderChart(plan) {
  const ctx = document.getElementById("chart-plan");
  planChartPlan = plan;
  const labels = plan.weeks.map((w) => `W${w.index}`);
  const stacked = planIntensityDatasets(plan); // plan_intensity.js: bars per intensity
  const raceKm = plan.weeks.map((w) => planWeekRaceKm(w) || null);
  const unit = planVolumeUnit(plan);
  const datasets = [
    ...(stacked || [{
      type: "bar",
      label: "Planned running (km)",
      data: plan.weeks.map((w) => w.planned_km),
      backgroundColor: plan.weeks.map((w) => planWeekBar(planBarColor(), w)),
      stack: "km",
    }]),
    ...planClimbDataset(plan),
    // the race on top of its week's bar (same stack), neutral grey: dark on a light theme, light on a dark one
    { type: "bar", label: "Race", data: raceKm, backgroundColor: plan.weeks.map((w) => planWeekBar(THEME.text, w, "")), borderColor: THEME.surface,
      borderWidth: { top: 1 }, borderSkipped: "start", stack: "km" }, // drawn like the intensity segments
    { ...planDoneLine(`Done (${unit})`, plan.weeks.map(planWeekDone), plan), stack: "done" }, // not stacked on the bars
  ];
  const same = planChart && planChart.canvas === ctx && planChart.data.datasets.length === datasets.length
    && planChart.data.datasets.every((d, k) => d.label === datasets[k].label);
  const yMax = planChartScale(plan, datasets);
  if (same) {
    planChart.data.labels = labels;
    datasets.forEach((d, k) => Object.assign(planChart.data.datasets[k], d));
    planChart.options.scales.y.max = yMax.max;
    planChart.options.scales.y.ticks.stepSize = yMax.step;
    planChart.options.scales.y.title.text = unit;
    // colours of the theme on screen (it changes without a new page, accent.js)
    ["x", "y"].forEach((k) => {
      planChart.options.scales[k].ticks.color = THEME.text;
      planChart.options.scales[k].grid.color = THEME.grid;
    });
    planChart.options.scales.y.title.color = THEME.text;
    planChart.update();
    return;
  }
  if (planChart) planChart.destroy();
  planChart = new Chart(ctx, {
    type: "bar",
    data: { labels, datasets },
    options: chartStyleScales({
      responsive: true,
      maintainAspectRatio: false,
      onClick: (evt) => planChartClick(evt),
      onHover: (evt, items) => { evt.native.target.style.cursor = items.length ? "pointer" : ""; },
      plugins: {
        legend: { display: false },
        tooltip: {
          mode: "index",
          filter: (item) => item.raw !== null && item.raw !== 0,
          callbacks: {
            title: (items) => {
              const w = planChartPlan.weeks[items[0].dataIndex];
              return `W${w.index} · ${w.phase}${w.recovery_week ? " (recovery)" : ""} · ${planVolumeText(w)} · ${w.planned_time}`;
            },
            label: (item) => planChartLabel(item, planChartPlan.weeks[item.dataIndex]),
            footer: () => "Click: go to the week",
          },
        },
      },
      scales: {
        x: { type: "category", stacked: true, ticks: { color: THEME.text }, grid: { color: THEME.grid } },
        y: { stacked: true, min: 0, max: yMax.max, ticks: { color: THEME.text, stepSize: yMax.step }, grid: { color: THEME.grid },
          title: { display: true, text: unit, color: THEME.text }, afterFit: (axis) => { axis.width = 52; } }, // fixed width: the plot does not shift
      },
    }),
  });
}

// "Race: 75 km-effort", "Easy: 32 km"
function planChartLabel(item, week) {
  const label = item.dataset.label;
  if (label === PLAN_CLIMB_LABEL) return `D+: ${fmtElevation(item.raw * 100)} = ${planIntensityNum(Math.round(item.raw))} km-effort`;
  const unit = /km/.test(label) ? "" : label === "Race" && week.planned_effort_km != null ? " km-effort" : " km";
  return `${label}: ${planIntensityNum(Math.round(item.raw * 10) / 10)}${unit}`;
}

function planChartClick(evt) {
  const hit = planChart.getElementsAtEventForMode(evt, "nearest", { intersect: true }, true)[0]
    || planChart.getElementsAtEventForMode(evt, "index", { intersect: false }, true)[0];
  if (!hit) return;
  const plan = planChartPlan;
  const key = planChart.data.datasets[hit.datasetIndex].key;
  const mix = plan.meta && plan.meta.intensity;
  const dates = key && mix && mix.weeks[hit.index] && mix.weeks[hit.index].dates ? mix.weeks[hit.index].dates[key] || [] : [];
  planGoToWeek(plan.weeks[hit.index], dates.length === 1 ? dates[0] : null, key);
}

// Opens and scrolls to a week of the plan; `date`: also opens the detail of its workout of the family `key`
// (endurance: the long run; the others: the quality workout or test race)
function planGoToWeek(week, date, key) {
  const box = document.getElementById("plan-weeks");
  const node = [...box.querySelectorAll("details.plan-week")].find((x) => x.dataset.monday === week.monday);
  if (!node) return;
  node.open = true;
  node.scrollIntoView({ behavior: "smooth", block: "start" });
  if (!date) return;
  const day = week.days.find((d) => d.date === date);
  const kinds = key === "easy" ? ["L"] : ["Q", "T", "L"];
  const s = day && day.sessions.find((x) => kinds.includes(x.kind));
  if (s) setTimeout(() => planOpenSessionDetail(s, date), 450); // plan_session.js, after the scroll
}

function planLegendItem(color, label, extraClass = "") {
  const item = el("span", `zone-legend-item ${extraClass}`);
  const swatch = el("i");
  swatch.style.background = color;
  if (extraClass) { // dotted line with a dot, stripes: drawn like the series (style.css)
    swatch.style.background = "";
    swatch.style.color = color;
  }
  item.appendChild(swatch);
  item.appendChild(document.createTextNode(label));
  return item;
}

// Phases of the plan in order with their weeks ("base W1-W4 → build W5-W8 → ..."): consecutive weeks of the same
// phase make one block (a season plan lists the phases of each preparation)
function planPhaseBlocks(plan) {
  const blocks = [];
  plan.weeks.forEach((w) => {
    const last = blocks[blocks.length - 1];
    if (last && last.phase === w.phase) last.to = w.index;
    else blocks.push({ phase: w.phase, from: w.index, to: w.index });
  });
  return blocks.map((b) => `${b.phase} ${b.from === b.to ? `W${b.from}` : `W${b.from}-W${b.to}`}`).join(" → ");
}

// "Phases: base W1-W4 → ..." on a line of its own (the maintenance hint for a plan without a race)
function planPhaseLine(plan) {
  const line = el("span", "plan-phase-blocks");
  line.append(el("span", "plan-legend-title", "Phases: "), plan.maintenance ? PLAN_MAINTENANCE_HINT : planPhaseBlocks(plan));
  return line;
}

function planRenderLegends(plan) {
  const phases = document.getElementById("plan-phase-legend");
  phases.replaceChildren(
    Object.assign(planPhaseLine(plan), { title: plan.maintenance ? ""
      : Object.entries(PLAN_PHASE_HINTS).map(([p, h]) => `${p}: ${h}`).join("\n") }),
    ...(planIntensityDatasets(plan)
      ? Object.values(PLAN_INTENSITY).map((g) => planLegendItem(g.color, g.label))
      : [planLegendItem(planBarColor(), "planned km")]),
    ...(planVolumeUnit(plan) === "km" ? [] : [planLegendItem(PLAN_INTENSITY.easy.color, PLAN_CLIMB_LABEL, "plan-legend-stripes")]),
    ...(plan.weeks.some((w) => planWeekRaceKm(w)) ? [planLegendItem(THEME.text, "race")] : []),
    ...(plan.weeks.some((w) => planWeekOver(w) || w.done_km > 0)
      ? [planLegendItem(THEME.white, `dots = ${planVolumeUnit(plan)} actually run (hollow: week under way)`, "plan-legend-dots")] : []),
    el("span", null, "dimmed colours = recovery week"),
    ...(plan.bike_easy || plan.hours_per_week ? [el("span", null, "bars = running km (the week's time includes cycling and strength)")] : []),
  );
}
