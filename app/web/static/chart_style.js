// Shared curve style (Chart.js): smoothed line, gradient under the curve, last point
// marked, dotted grid without axis border, regular ticks. Used by the
// Analysis (VO2max), Load and Health tabs.

// "#rrggbb" -> "rgba(r,g,b,a)" ; toute autre valeur (transparent, rgba…) est rendue telle quelle
function chartAlpha(color, alpha) {
  const m = /^#([0-9a-f]{6})$/i.exec(color || "");
  if (!m) return color;
  const n = parseInt(m[1], 16);
  return `rgba(${(n >> 16) & 255},${(n >> 8) & 255},${n & 255},${alpha})`;
}

// Fill under the curve: line colour at the top, transparent at the bottom
function chartAreaGradient(color, alpha = 0.33) {
  return (ctx) => {
    const area = ctx.chart.chartArea;
    if (!area) return chartAlpha(color, alpha / 2);
    const g = ctx.chart.ctx.createLinearGradient(0, area.top, 0, area.bottom);
    g.addColorStop(0, chartAlpha(color, alpha));
    g.addColorStop(1, chartAlpha(color, 0));
    return g;
  };
}

// Mark the last value (today) or isolated values that have no line to either side.
function chartLineStyle(color, data, { fill = false, lastPoint = false, isolatedPoints = false, width = 2 } = {}) {
  const lastIdx = lastPoint ? data.map((v) => v != null).lastIndexOf(true) : -1;
  const pointRadius = ({ dataIndex: i }) => {
    if (i === lastIdx) return 3.5;
    return isolatedPoints && data[i] != null && data[i - 1] == null && data[i + 1] == null ? 3 : 0;
  };
  return {
    type: "line",
    data,
    borderColor: color,
    backgroundColor: fill ? chartAreaGradient(color) : color,
    fill: fill ? "start" : false,
    borderWidth: width,
    tension: 0.35,
    pointRadius: lastPoint || isolatedPoints ? pointRadius : 0,
    pointBackgroundColor: color,
    pointHoverRadius: 4,
  };
}

// Axes: dotted grid, without axis line or tick marks, 10 px ticks.
// Touches neither the colours, nor the bounds, nor the hidden grids of the axes.
function chartStyleScales(options) {
  Object.values(options.scales || {}).forEach((axis) => {
    axis.border = { display: false, dash: [3, 4], ...(axis.border || {}) };
    axis.grid = { drawTicks: false, ...(axis.grid || {}) };
    axis.ticks = { padding: 6, ...(axis.ticks || {}), font: { size: 10, ...((axis.ticks || {}).font || {}) } };
  });
  return options;
}

// Labels of a weekly curve ("2026-12-28", read as a local day); beyond 6 months, the year removes the ambiguity of a day/month date
function chartWeekLabels(dates) {
  const format = dates.length > 26 ? { month: "2-digit", year: "2-digit" } : { day: "2-digit", month: "2-digit" };
  return dates.map((d) => fmtDate(new Date(`${d}T00:00:00`), format));
}

// Regular bounds: min − pad / max + pad rounded to one of `steps`, 0.2, 0.5, 1, 2, 5, 10… (4 intervals at most)
const CHART_STEPS = [0.2, 0.5, 1, 2, 5, 10, 20, 50, 100, 200];
function chartNiceRange(values, pad = 2, steps = CHART_STEPS) {
  const v = values.filter((x) => x != null);
  if (!v.length) return {};
  const lo = Math.min(...v) - pad, hi = Math.max(...v) + pad;
  const step = steps.find((st) => Math.ceil(hi / st) - Math.floor(lo / st) <= 4) || steps.at(-1);
  return { min: Math.floor(lo / step) * step, max: Math.ceil(hi / step) * step, step };
}
