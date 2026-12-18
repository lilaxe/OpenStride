// Health tab: daily health data from the watch (/api/health), period of the shared
// slider. One point per day up to 12 weeks, one average per week beyond.
// One scale per chart (no dual axis): resting HR and HRV each have their own.

const HEALTH = themedColors({ blue: "blue" }); // re-read at each render (theme)
// Sleep stages: order validated (CVD) on the card background, blue never next to violet
const SLEEP_STAGES = [
  ["deep_h", "Deep", "blue"],
  ["light_h", "Light", "amber"],
  ["rem_h", "REM", "green"],
  ["awake_h", "Awake", "violet"],
];
const HEALTH_GOAL_COLOR = THEME.white;

const healthCharts = {};
let healthRequestId = 0;

// Short date (Monday of the week in weekly view, the title states the granularity);
// the current, incomplete day is marked.
function healthLabel(iso, today) {
  if (iso === today) return "today";
  return new Date(`${iso}T00:00:00`).toLocaleDateString("en-GB", { day: "2-digit", month: "2-digit" });
}

function healthNum(v, unit = "") {
  if (v == null) return "—";
  return `${v.toLocaleString("en-GB")}${unit ? ` ${unit}` : ""}`;
}

// Difference vs previous period, with arrow and word: never colour alone.
function healthChange(m) {
  if (m.change_pct == null) return "";
  const sign = m.change_pct > 0 ? "+" : "";
  const arrow = m.change_pct > 0 ? "▲" : m.change_pct < 0 ? "▼" : "=";
  let cls = "";
  if (m.better && Math.abs(m.change_pct) >= 2) {
    const good = (m.change_pct > 0) === (m.better === "up");
    cls = good ? "health-better" : "health-worse";
  }
  return `<span class="health-change ${cls}">${arrow} ${sign}${m.change_pct.toLocaleString("en-GB")} %</span>`;
}

function renderHealthStats(data) {
  document.getElementById("health-stats").innerHTML = data.summary
    .filter((m) => m.value != null)
    .map((m) => `<div class="stat-card"><span class="health-value"><span class="stat-value">${m.value.toLocaleString("en-GB")}</span>` +
      `<span class="stat-unit">${m.unit}</span></span><span class="stat-label" title="${m.label}">${m.label}</span>${healthChange(m)}</div>`)
    .join("");
  const g = data.steps_goal_days;
  const goal = g.total ? ` · step goal ${g.reached} / ${g.total} days` : "";
  const note = document.getElementById("health-note");
  note.textContent = `${data.days_measured} / ${data.days_total} days measured${goal}`;
  note.title = "▲ ▼: change vs the previous period of the same length (today excluded for steps, calories, intensity)";
}

// Shared options: tooltip over the whole hovered point (index mode), legend if >= 2 series.
function healthOptions(unit, { legend = false, stacked = false, min, ticks = 10 } = {}) {
  return chartStyleScales({
    responsive: true,
    maintainAspectRatio: false,
    interaction: { mode: "index", intersect: false },
    plugins: {
      legend: { display: legend, labels: { color: CHART_TEXT_COLOR, boxWidth: 12 } },
    tooltip: { callbacks: { label: (item) => (item.raw == null ? null : `${item.dataset.label}: ${healthNum(item.raw, unit)}`) } },
    },
    scales: {
      x: { stacked, ticks: { color: CHART_TEXT_COLOR, maxRotation: 0, autoSkip: true, maxTicksLimit: ticks }, grid: { display: false } },
      y: { stacked, min, ticks: { color: CHART_TEXT_COLOR }, grid: { color: CHART_GRID_COLOR }, title: { display: true, text: unit, color: CHART_TEXT_COLOR } },
    },
  });
}

function healthChart(id, config) {
  if (healthCharts[id]) healthCharts[id].destroy();
  healthCharts[id] = new Chart(document.getElementById(id), config);
}

// Line in the shared style (chart_style.js); style = { fill, lastPoint, width }
const healthLine = (label, data, color, extra = {}, style = {}) => ({
  ...chartLineStyle(color, data, style), label, spanGaps: false, ...extra,
});
const HEALTH_MAIN = { fill: true, lastPoint: true }; // main curve of a chart

function renderHealthCharts(data) {
  const s = data.series;
  const labels = s.map((p) => healthLabel(p.date, data.today));
  const bar = { borderRadius: 4, borderSkipped: "start", maxBarThickness: 18 };

  healthChart("health-steps-chart", {
    type: "bar",
    data: {
      labels,
      datasets: [
        { label: "Steps", data: s.map((p) => p.steps), backgroundColor: HEALTH.blue, ...bar },
        healthLine("Goal", s.map((p) => p.steps_goal), HEALTH_GOAL_COLOR, { borderDash: [4, 4], borderWidth: 1.5 }),
      ],
    },
    options: (() => {
      const o = healthOptions("steps", { legend: true });
      // legend swatch drawn as the series: a bar for the steps, a line for the goal (not two same dots)
      o.plugins.legend.labels.generateLabels = (chart) => Chart.defaults.plugins.legend.labels.generateLabels(chart)
        .map((l) => (l.datasetIndex === 1 ? { ...l, pointStyle: "line", lineDash: [4, 4], lineWidth: 2, strokeStyle: HEALTH_GOAL_COLOR } : { ...l, pointStyle: "rect" }));
      o.plugins.legend.labels.usePointStyle = true;
      return o;
    })(),
  });

  const sleepOptions = healthOptions("h", { legend: true, stacked: true });
  sleepOptions.plugins.tooltip.callbacks.footer = (items) => {
    const p = s[items[0].dataIndex];
    const total = SLEEP_STAGES.slice(0, 3).reduce((t, [k]) => t + (p[k] || 0), 0);
    return total ? `Sleep ${total.toFixed(1)} h${p.sleep_score != null ? ` · score ${p.sleep_score}/100` : ""}` : "";
  };
  healthChart("health-sleep-chart", {
    type: "bar",
    data: {
      labels,
      datasets: SLEEP_STAGES.map(([k, label, c]) => ({
        label, data: s.map((p) => p[k]), backgroundColor: THEME[c], borderColor: THEME.surface, borderWidth: { top: 2 }, ...bar,
      })),
    },
    options: sleepOptions,
  });

  healthChart("health-rhr-chart", {
    type: "line",
    data: { labels, datasets: [healthLine("Resting HR", s.map((p) => p.resting_hr), HEALTH.blue, {}, HEALTH_MAIN)] },
    options: (() => {
      // at least 8 bpm shown: a 1 bpm day-to-day variation does not look like a large swing
      const o = healthOptions("bpm", { ticks: 6 });
      const v = s.map((p) => p.resting_hr).filter((x) => x != null);
      if (v.length) {
        const mid = (Math.min(...v) + Math.max(...v)) / 2, half = Math.max(4, (Math.max(...v) - Math.min(...v)) / 2 + 1);
        o.scales.y.min = Math.floor(mid - half);
        o.scales.y.max = Math.ceil(mid + half);
      }
      return o;
    })(),
  });

  // Garmin "balanced" zone: band between its lower and upper bounds, overnight HRV on top
  healthChart("health-hrv-chart", {
    type: "line",
    data: {
      labels,
      datasets: [
        healthLine("Overnight HRV", s.map((p) => p.hrv), HEALTH.blue, { order: 0 }, { lastPoint: true }),
        healthLine("Balanced zone (upper)", s.map((p) => p.hrv_high), "transparent", { order: 1, pointHoverRadius: 0 }),
        healthLine("Balanced zone", s.map((p) => p.hrv_low), "transparent", {
          order: 1, pointHoverRadius: 0, fill: "-1", backgroundColor: chartAlpha(THEME.green, 0.18), borderColor: "transparent", // theme green band
          pointBackgroundColor: chartAlpha(THEME.green, 0.45), // legend swatch (points themselves are not drawn)
        }),
      ],
    },
    options: (() => {
      const o = healthOptions("ms", { legend: true, ticks: 6 });
      o.plugins.legend.labels.filter = (item) => item.text !== "Balanced zone (upper)";
      o.plugins.tooltip.callbacks.label = (item) => {
        if (item.datasetIndex !== 0 || item.raw == null) return null;
        const p = s[item.dataIndex];
        const zone = p.hrv_low != null ? ` (zone ${p.hrv_low}–${p.hrv_high})` : "";
      return `HRV: ${item.raw} ms${zone}`;
      };
      return o;
    })(),
  });

  healthChart("health-bb-chart", {
    type: "bar",
    data: {
      labels,
      datasets: [{
        label: "Body Battery (min–max)",
        data: s.map((p) => (p.body_battery_max == null ? null : [p.body_battery_min ?? p.body_battery_max, p.body_battery_max])),
        backgroundColor: HEALTH.blue, borderRadius: 4, borderSkipped: false, maxBarThickness: 18,
      }],
    },
    options: (() => {
      const o = healthOptions("/100", { min: 0, ticks: 6 });
      o.scales.y.max = 100;
    o.plugins.tooltip.callbacks.label = (item) => (item.raw ? `Body Battery: ${item.raw[0]} → ${item.raw[1]}` : null);
      return o;
    })(),
  });

  healthChart("health-stress-chart", {
    type: "line",
    data: { labels, datasets: [healthLine("Average stress", s.map((p) => p.stress), HEALTH.blue, {}, HEALTH_MAIN)] },
    options: healthOptions("/100", { min: 0, ticks: 6 }),
  });
}

async function loadHealth() {
  const id = ++healthRequestId;
  const res = await fetch(`/api/health?weeks=${currentWeeks}`);
  const data = await res.json();
  if (id !== healthRequestId) return; // slider moved in the meantime: stale response
  const available = data.available;
  document.getElementById("health-unavailable").hidden = available;
  document.getElementById("health-content").hidden = !available;
  if (!available) return;
  const unit = data.granularity === "week" ? "weekly average" : "per day";
  document.querySelectorAll(".health-granularity").forEach((e) => (e.textContent = `(${unit})`));
  renderHealthStats(data);
  renderHealthCharts(data);
  loadHealthLoad(id);
}

// Load and recovery (/api/health/load, app/health/load_recovery.py): nights after a
// hard vs easy day, HRV and load ratio per week (two charts, one scale each).
async function loadHealthLoad(id) {
  const box = document.getElementById("health-load");
  let data;
  try {
    data = await (await fetch(`/api/health/load?weeks=${currentWeeks}`)).json();
  } catch (e) {
    box.hidden = true;
    return;
  }
  if (id !== healthRequestId) return;
  box.hidden = !data.available;
  if (!data.available) return;
  // period in the title; the night counts behind the comparison on hover
  const span = document.getElementById("health-load-span");
  span.textContent = `(${data.weeks} weeks)`;
  const c = data.comparison || {};
  document.getElementById("health-load-stats").innerHTML = (c.metrics || []).map((m) => {
    const cls = Math.abs(m.diff_pct || 0) < 3 ? "" : m.worse ? "health-worse" : "health-better";
    const sign = m.diff > 0 ? "+" : "";
    return `<div class="stat-card"><span class="health-value"><span class="stat-value">${m.after_hard.toLocaleString("en-GB")}</span>` +
      `<span class="stat-unit">${m.unit}</span></span><span class="stat-label">${m.label} after a hard day</span>` +
      // gap only; the comparison sentence on hover
      `<span class="health-change ${cls}" title="${sign}${m.diff.toLocaleString("en-GB")} vs ${m.after_easy.toLocaleString("en-GB")} after an easy day">` +
      `${m.diff > 0 ? "▲" : m.diff < 0 ? "▼" : "="} ${sign}${m.diff.toLocaleString("en-GB")} vs easy day</span></div>`;
  }).join("");
  span.title = c.available ? `${c.nights_hard} nights after a hard day, ${c.nights_easy} after an easy or rest day`
    : "Not enough measured nights to compare";
  const labels = data.trend.map((w) => new Date(`${w.week}T00:00:00`).toLocaleDateString("en-GB", { day: "2-digit", month: "2-digit" }));
  healthChart("health-load-hrv-chart", {
    type: "line",
    data: { labels, datasets: [healthLine("HRV", data.trend.map((w) => w.hrv), HEALTH.blue, { spanGaps: true }, HEALTH_MAIN)] },
    options: healthOptions("ms"),
  });
  const acwrColor = (v) => (v == null ? THEME.grey : v > 1.5 ? THEME.red : v > 1.3 ? THEME.amber : v < 0.8 ? THEME.grey : THEME.green);
  healthChart("health-load-acwr-chart", {
    type: "bar",
    data: { labels, datasets: [{ label: "Ratio", data: data.trend.map((w) => w.acwr),
      backgroundColor: data.trend.map((w) => acwrColor(w.acwr)), borderRadius: 4, maxBarThickness: 18 }] },
    options: healthOptions("ratio", { min: 0 }),
  });
}
