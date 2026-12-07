// Colours shared by all charts (loaded before the other scripts): THEME holds the data colours of the
// chosen colour set and the chart surfaces of the chosen theme (applyThemePalette, applyThemeSurface,
// at the end of this file). The initial values below are only placeholders until then. The colours of
// the interface itself are the style.css variables.
//
// Run / ride / hike take three distinct lightnesses in each colour set, so that they stay readable side
// by side in a stack, including with deuteranopia.
const THEME = {
  accent: "#c6f24e",
  blue: "#4db4ec",
  green: "#a6dd5c",
  violet: "#b59cf2",
  amber: "#f0a13a",
  teal: "#3fd0c0",
  red: "#ff5a5f",
  white: "#f2f5f1",
  grey: "#7d8681",
  slate: "#4b544f",
  text: "#a3aba6",
  grid: "rgba(255, 255, 255, 0.06)",
  surface: "#141a17", // opaque background equivalent to a card (outlines between stacked segments)
};

// Run / ride / hike (carried into --sport-* of style.css by applyThemePalette)
const SPORT_COLORS = { run: THEME.green, ride: THEME.blue, hike: THEME.violet, swim: THEME.teal, other: THEME.grey };

// Themes (surfaces) and colour sets: MODES / SETS in colors.js, with all the colours.

// A data colour used for a text: as is on the dark theme, mixed with the ink on paper (readable on the
// light background; same rule as --data-text-mix in style.css)
function themeTextColor(color) {
  return color ? `color-mix(in srgb, ${color} var(--data-text-mix), var(--text))` : "";
}

function themeMode(key) {
  return THEME_MODES[key] ? key : DEFAULT_MODE;
}

// Key → theme colour table, re-read at each access: a table built when a
// script loads would keep the colours of the previous theme. e.g. themedColors({ 1: "green" })[1]
function themedColors(map) {
  const out = {};
  Object.entries(map).forEach(([k, c]) => Object.defineProperty(out, k, { get: () => THEME[c], enumerable: true }));
  return out;
}
function themeKey(key, mode = null) {
  const k = THEME_ALIASES[key] || key;
  const m = mode ? themeMode(mode) : null;
  if (THEMES[k] && (!m || THEMES[k].mode === m)) return k;
  return m ? DEFAULT_THEME_BY_MODE[m] : DEFAULT_THEME;
}

// Theme data colours: updated in place (the charts re-read THEME and
// SPORT_COLORS at each render) and carried into the sport CSS variables.
function applyThemePalette(key) {
  const t = THEMES[themeKey(key)];
  ["green", "blue", "violet", "amber", "red", "teal"].forEach((c) => (THEME[c] = t[c]));
  THEME.accent = t.accent;
  Object.assign(SPORT_COLORS, { run: t.green, ride: t.blue, hike: t.violet, swim: t.teal });
  const root = document.documentElement.style;
  root.setProperty("--sport-run", t.green);
  root.setProperty("--sport-ride", t.blue);
  root.setProperty("--sport-hike", t.violet);
  root.setProperty("--sport-swim", t.teal);
  // data colours for the CSS (plan workout tiles, RPE…): --data-green…
  ["green", "blue", "violet", "amber", "red", "teal"].forEach((c) => root.setProperty(`--data-${c}`, t[c]));
}

// Theme surface: chart text, grid, outlines and tooltip (Chart.js defaults)
function applyThemeSurface(mode) {
  const t = THEME_SURFACES[themeMode(mode)];
  Object.assign(THEME, { text: t.text, grid: t.grid, surface: t.surface, white: t.white, grey: t.grey, slate: t.slate });
  SPORT_COLORS.other = t.grey;
  if (window.Chart) {
    Chart.defaults.color = t.text;
    Chart.defaults.borderColor = t.grid;
    Object.assign(Chart.defaults.plugins.tooltip, {
      backgroundColor: t.tooltipBg, borderColor: t.tooltipBorder, titleColor: t.tooltipText, bodyColor: t.tooltipText, footerColor: t.tooltipText,
    });
  }
}

if (window.Chart) {
  Chart.defaults.locale = "en-GB"; // 1,400 and 0.6 on every axis and tooltip, as in the rest of the interface
  Chart.defaults.font.family = getComputedStyle(document.documentElement).fontFamily;
  // legends: round dots everywhere (same as the HTML legends of the Overview)
  Object.assign(Chart.defaults.plugins.legend.labels, { usePointStyle: true, pointStyle: "circle", boxWidth: 8, boxHeight: 8 });
  Chart.defaults.plugins.legend.position = "bottom"; // under the chart, on every tab
  // hidden series: label and dot greyed out instead of the default strike-through
  const baseLegendLabels = Chart.defaults.plugins.legend.labels.generateLabels;
  Chart.defaults.plugins.legend.labels.generateLabels = (chart) =>
    baseLegendLabels(chart).map((item) =>
      item.hidden ? { ...item, hidden: false, fontColor: chartAlpha(THEME.text, 0.4), fillStyle: chartAlpha(THEME.grey, 0.5), strokeStyle: chartAlpha(THEME.grey, 0.5) } : item);
  // clickable legend: hand cursor, and the hovered series stays sharp while the others fade
  Chart.defaults.plugins.legend.onHover = (e, item, legend) => {
    const chart = legend.chart;
    chart.canvas.style.cursor = "pointer";
    if (item.datasetIndex == null || chart.$legendFocus === item.datasetIndex) return;
    chart.$legendFocus = item.datasetIndex;
    chart.draw();
  };
  Chart.defaults.plugins.legend.onLeave = (e, item, legend) => {
    const chart = legend.chart;
    chart.canvas.style.cursor = "";
    if (chart.$legendFocus == null) return;
    chart.$legendFocus = null;
    chart.draw();
  };
  // a dataset with partOf: i (no legend item of its own, e.g. a zone's second limit) follows dataset i
  const legendFollows = (chart, index, main) => index === main || chart.data.datasets[index]?.partOf === main;
  const baseLegendClick = Chart.defaults.plugins.legend.onClick;
  Chart.defaults.plugins.legend.onClick = function (e, item, legend) {
    baseLegendClick.call(this, e, item, legend);
    const chart = legend.chart;
    if (item.datasetIndex == null) return;
    const visible = chart.isDatasetVisible(item.datasetIndex);
    chart.data.datasets.forEach((ds, i) => { if (ds.partOf === item.datasetIndex) chart.setDatasetVisibility(i, visible); });
    chart.update();
  };
  const dimmed = (chart, index) => chart.$legendFocus != null && !legendFollows(chart, index, chart.$legendFocus);
  Chart.register({
    id: "legendFocus",
    beforeDatasetDraw(chart, args) {
      if (!dimmed(chart, args.index)) return;
      chart.ctx.save();
      chart.ctx.globalAlpha = 0.2;
    },
    afterDatasetDraw(chart, args) {
      if (dimmed(chart, args.index)) chart.ctx.restore();
    },
  });
  Chart.defaults.plugins.tooltip.borderWidth = 1;
  Chart.defaults.plugins.tooltip.padding = 10;
  Chart.defaults.plugins.tooltip.cornerRadius = 12;
  // thin bars with rounded ends, curves with straight segments
  Chart.defaults.elements.bar.borderRadius = 6;
  Chart.defaults.datasets.bar.maxBarThickness = 18;
  Chart.defaults.elements.line.tension = 0; // straight segments: no smoothing between measured points
}

try {
  const mode = themeMode(localStorage.getItem("theme-mode"));
  applyThemeSurface(mode);
  applyThemePalette(themeKey(localStorage.getItem(MODES[mode].store), mode));
} catch (e) {
  applyThemeSurface(DEFAULT_MODE);
  applyThemePalette(DEFAULT_THEME);
}
