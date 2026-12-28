

const ACTIVITY_COLORS = SPORT_COLORS;
const RUN_ACTIVITY_TYPES = new Set(["Run", "TrailRun"]);
const RIDE_ACTIVITY_TYPES = new Set(["Ride", "VirtualRide", "EBikeRide"]);
// hiking and walking (same sport, see app/fitness/activity_types.py)
const HIKE_ACTIVITY_TYPES = new Set(["Hike", "Walk"]);
const SWIM_ACTIVITY_TYPES = new Set(["Swim"]);

function colorForActivity(type) {
  if (RUN_ACTIVITY_TYPES.has(type)) return ACTIVITY_COLORS.run;
  if (RIDE_ACTIVITY_TYPES.has(type)) return ACTIVITY_COLORS.ride;
  if (HIKE_ACTIVITY_TYPES.has(type)) return ACTIVITY_COLORS.hike;
  if (SWIM_ACTIVITY_TYPES.has(type)) return ACTIVITY_COLORS.swim;
  return THEME.grey;
}

// "Other" filter (strength, yoga, HIIT...): no notion of km, only count and time
const isTimeOnlySport = (sport) => sport === "other";

let weeklyChart = null;
let currentSport = "all";
// activities of the period (map + list), by id: target of the clicks on the charts
const recentById = new Map();

function decodePolyline(encoded) {
  if (!encoded) return [];
  let index = 0, lat = 0, lng = 0;
  const coordinates = [];
  while (index < encoded.length) {
    let shift = 0, result = 0, byte;
    do {
      byte = encoded.charCodeAt(index++) - 63;
      result |= (byte & 0x1f) << shift;
      shift += 5;
    } while (byte >= 0x20);
    lat += (result & 1) ? ~(result >> 1) : (result >> 1);

    shift = 0;
    result = 0;
    do {
      byte = encoded.charCodeAt(index++) - 63;
      result |= (byte & 0x1f) << shift;
      shift += 5;
    } while (byte >= 0x20);
    lng += (result & 1) ? ~(result >> 1) : (result >> 1);

    coordinates.push([lat / 1e5, lng / 1e5]);
  }
  return coordinates;
}

// Pace "m:ss" (without unit: in a card, "/km" goes in the small unit)
function paceValue(minPerKm) {
  if (minPerKm == null) return "—";
  const totalSeconds = Math.round(minPerKm * 60);
  return `${Math.floor(totalSeconds / 60)}:${String(totalSeconds % 60).padStart(2, "0")}`;
}

function formatPace(minPerKm) {
  return minPerKm == null ? "—" : `${paceValue(minPerKm)} /km`;
}

function statCard(value, unit, label) {
  return `<div class="stat-card"><span class="stat-value">${value}</span><span class="stat-unit">${unit}</span><span class="stat-label">${label}</span></div>`;
}

const SPORT_SECTION_LABELS = { ride: "Cycling", hike: "Hiking", swim: "Swimming", other: "Other activities" };

function renderSportStats(totals, sport) {
  const t = totals[sport];
  const grid = document.getElementById("stats-sport");
  grid.className = `stat-grid sport-${sport}`;
  document.getElementById("sport-section-label").textContent = SPORT_SECTION_LABELS[sport];
  if (sport === "other") {
    const avgMin = t.count ? Math.round((t.hours * 60) / t.count) : null;
    grid.innerHTML = [
      statCard(t.count, "", "workouts"),
      statCard(formatHours(t.hours), "", "total time"),
      statCard(avgMin ?? "—", "min", "avg duration / workout"),
      ...(t.avg_hr ? [statCard(t.avg_hr, "bpm", "avg HR")] : []),
    ].join("");
    return;
  }
  if (sport === "swim") {
    // swimming pace: time per 100 m
    const per100 = t.km > 0 ? (t.hours * 3600) / (t.km * 10) : null;
    grid.innerHTML = [
      statCard(fmt(t.km * 1000, 0), "m", "distance"),
      statCard(t.count, "", "sessions"),
      statCard(per100 ? formatDuration(per100) : "—", "/100 m", "avg pace"),
      statCard(formatHours(t.hours), "", "time in the water"),
      ...(t.avg_hr ? [statCard(t.avg_hr, "bpm", "avg HR")] : []),
    ].join("");
    return;
  }
  const cards = [
    statCard(t.km, "km", "distance"),
    statCard(t.count, "", "outings"),
    statCard(t.avg_speed_kmh ?? "—", "km/h", "avg speed"),
    statCard(fmt(t.elevation_m, 0), "m", "total elevation gain"),
  ];
  if (sport === "hike") {
    cards.push(statCard(t.avg_elevation_m ?? "—", "m", "avg elevation gain / outing"));
    cards.push(statCard(t.elevation_m && t.hours ? Math.round(t.elevation_m / t.hours) : "—", "m/h", "climbing rate"));
  } else {
    cards.push(statCard(t.hours, "h", "time in the saddle"));
  }
  if (t.avg_hr) cards.push(statCard(t.avg_hr, "bpm", "avg HR"));
  grid.innerHTML = cards.join("");
}

const fmt = (v, digits = 1) => (v == null ? "—" : fmtNumber(v, digits));

const KPI_ICONS = {
  distance: '<path d="M4 7h10a3 3 0 0 1 0 6H8a3 3 0 0 0 0 6h12"/><circle cx="4" cy="7" r="1.5"/><circle cx="20" cy="19" r="1.5"/>',
  activities: '<path d="M3 12h4l3-7 4 14 3-7h4"/>',
  elevation: '<path d="M3 19l6-10 4 6 2-3 6 7z"/>',
  time: '<circle cx="12" cy="13" r="7"/><path d="M12 9v4l2 2M10 3h4"/>',
};

// SVG sparkline of the weekly values (no Chart.js: four per page): full width of the tile, line + light
// area below, stretched horizontally (the stroke keeps its width: vector-effect in overview.css)
function sparkline(values) {
  const w = 100, h = 30;
  if (values.length < 2) return "";
  const max = Math.max(...values, 1e-9);
  const step = w / (values.length - 1);
  const pts = values.map((v, i) => `${(i * step).toFixed(1)} ${(h - 2 - (v / max) * (h - 4)).toFixed(1)}`);
  const line = `M${pts.join("L")}`;
  return `<svg class="kpi-spark" viewBox="0 0 ${w} ${h}" preserveAspectRatio="none" aria-hidden="true">` +
    `<path class="kpi-spark-area" d="${line}L${w} ${h}L0 ${h}Z"/><path class="kpi-spark-line" d="${line}"/></svg>`;
}

// Change vs the previous period (renderTrend): badge on the distance tile, arrow + sign (readable without
// colour); the running pace comparison goes into its tooltip
let kpiTrend = null;

function kpiDeltaBadge() {
  const t = kpiTrend;
  // all sports compared: no badge while a sport is hidden (the distance shown leaves it out)
  if (!t || t.km_change_pct == null || (currentSport === "all" && overviewHiddenSports.size > 0)) return "";
  const v = t.km_change_pct;
  const pace = t.run_pace_change_pct == null ? ""
    : `; running pace ${t.run_pace_change_pct < 0 ? "faster" : "slower"} by ${Math.abs(t.run_pace_change_pct)} %`;
  const cls = v > 0 ? "up" : v < 0 ? "down" : "flat";
  const arrow = v > 0 ? "▲" : v < 0 ? "▼" : "=";
  return `<span class="kpi-delta kpi-delta-${cls}" title="Distance vs the previous period of the same length${pace}">${arrow} ${Math.abs(v)} %</span>`;
}

function kpiCard({ key, label, icon, value, unit, foot, series }) {
  return `
    <div class="kpi-card" data-kpi="${key}">
      <div class="kpi-head"><span>${label}</span><svg viewBox="0 0 24 24" aria-hidden="true">${KPI_ICONS[icon]}</svg></div>
      <div class="kpi-value-row"><div class="kpi-value">${value}${unit ? `<small>${unit}</small>` : ""}</div>${key === "distance" ? kpiDeltaBadge() : ""}</div>
      <div class="kpi-foot">${foot}</div>
      ${sparkline(series)}
    </div>`;
}

// Four indicators of the period (filtered by sport): the curve follows the last 12 weeks
let lastStats = null; // arguments of the last renderStats: redrawn when a sport is hidden or shown

// Totals of the week without the sports hidden from the weekly chart (overviewHiddenSports),
// from its outings: distance, outings, elevation gain, hours.
function visibleWeek(w) {
  const out = { km: 0, activities: 0, elevation_m: 0, hours: 0 };
  Object.entries(w.sessions || {}).forEach(([k, list]) => {
    if (overviewHiddenSports.has(k)) return;
    list.forEach((x) => {
      out.km += x.km; // every outing counts, like the server total (totals.all.km)
      out.activities += 1;
      out.elevation_m += x.elevation_m || 0;
      out.hours += x.hours;
    });
  });
  return out;
}

function renderStats(totals, consistency, weekly) {
  lastStats = [totals, consistency, weekly];
  const weeks = Math.max(weekly.length, 1);
  const recent = weekly.slice(-12);
  // all sports shown and no sport hidden: server totals; otherwise summed from the visible outings
  const filtered = currentSport === "all" && overviewHiddenSports.size > 0;
  const hoursOf = filtered ? (w) => visibleWeek(w).hours : (w) => Object.values(w.hours).reduce((a, b) => a + b, 0);
  const allOf = filtered ? visibleWeek : (w) => w.all;
  let t = totals.all;
  if (filtered) {
    const sums = weekly.map(visibleWeek).reduce((a, w) => ({ km: a.km + w.km, activities: a.activities + w.activities,
      elevation_m: a.elevation_m + w.elevation_m, moving_time_h: a.moving_time_h + w.hours }),
    { km: 0, activities: 0, elevation_m: 0, moving_time_h: 0 });
    t = { ...t, ...sums };
  }
  const cards = {
    distance: kpiCard({
      key: "distance", label: "Total distance", icon: "distance",
      value: fmt(t.km), unit: "km", foot: `${fmt(t.km / weeks)} km / week`,
      series: recent.map((w) => allOf(w).km),
    }),
    activities: kpiCard({
      key: "activities", label: "Recorded activities", icon: "activities",
      value: fmt(t.activities, 0), unit: "", foot: `${fmt(t.activities / weeks)} activities / week`,
      series: recent.map((w) => allOf(w).activities),
    }),
    elevation: kpiCard({
      key: "elevation", label: "Elevation gain", icon: "elevation",
      value: fmt(t.elevation_m, 0), unit: "m", foot: t.activities ? `${fmt(t.elevation_m / t.activities, 0)} m / activity` : "—",
      series: recent.map((w) => allOf(w).elevation_m),
    }),
    time: kpiCard({
      key: "time", label: "Moving time", icon: "time",
      value: fmt(t.moving_time_h), unit: "h", foot: `${formatHours(t.moving_time_h / weeks)} / week`,
      series: recent.map(hoursOf),
    }),
  };
  // "Other": count and time only; swimming: no elevation gain
  const shown = isTimeOnlySport(currentSport) ? ["activities", "time"]
    : currentSport === "swim" ? ["distance", "activities", "time"]
      : ["distance", "activities", "elevation", "time"];
  const grid = document.getElementById("stats-global");
  grid.innerHTML = shown.map((k) => cards[k]).join("");
  grid.dataset.count = shown.length;

  // Running filter: totals.all is already restricted to running (elevation gain and time come from it)
  const runCards = [
    statCard(paceValue(totals.run.avg_pace_min_km), "/km", "avg pace"),
    statCard(totals.run.avg_hr ?? "—", "bpm", "avg HR"),
    statCard(totals.run.count, "", "runs"),
    statCard(fmt(t.km / weeks), "km", "avg distance / week"),
  ];
  if (consistency) {
    runCards.push(statCard(`${consistency.weeks_with_run}/${consistency.weeks_total}`, "", "weeks with a run"));
  }
  document.getElementById("stats-run").innerHTML = runCards.join("");
}

let sportsDonut = null;

// Multisport balance: share of time per sport (distance does not exist for every sport).
// Ring while the shares stay readable, otherwise (many sports or a very small share) a stacked bar.
const RING_MAX_SPORTS = 3;
const RING_MIN_SHARE_PCT = 5;

function renderSports(cross, totals) {
  const box = document.getElementById("coach-sports");
  const donutBox = document.querySelector(".donut-box");
  const barBox = document.getElementById("sports-bar-box");
  document.getElementById("donut-count").textContent = fmt(totals.all.activities, 0);
  document.getElementById("bar-count").textContent = fmt(totals.all.activities, 0);
  if (sportsDonut) sportsDonut.destroy();
  sportsDonut = null;
  const keys = cross.available ? Object.keys(cross.sports).filter((k) => cross.sports[k].count > 0) : [];
  if (!keys.length) {
    box.innerHTML = '<p class="load-note">No activity in this period.</p>';
    donutBox.hidden = true;
    barBox.hidden = true;
    return;
  }
  const hours = keys.map((k) => cross.sports[k].hours);
  const totalH = hours.reduce((a, b) => a + b, 0) || 1;
  const pct = hours.map((v) => Math.round((v / totalH) * 1000) / 10);

  box.innerHTML = keys
    .map((k, i) => {
      const sp = cross.sports[k];
      const trend = sp.hours_change_pct;
      const trendTxt = trend == null ? "" : ` · time ${trend > 0 ? "+" : ""}${trend} % vs prev.`;
      const details = [
        `${sp.count} outing${sp.count > 1 ? "s" : ""}`,
        sp.km && k !== "other" ? `${fmt(sp.km)} km` : null,
        sp.elevation_m ? `${fmt(sp.elevation_m, 0)} m elev.` : null,
      ].filter(Boolean).join(" · ");
      // one key figure under the sport (distance, or outings), the trend as an arrow; the rest on hover
      const key = sp.km && k !== "other" ? `${fmt(sp.km, 0)} km` : `${sp.count} outing${sp.count > 1 ? "s" : ""}`;
      const arrow = trend == null || trend === 0 ? "" : ` · <span class="trend-${trend > 0 ? "up" : "down"}">${trend > 0 ? "▲" : "▼"} ${Math.abs(trend)} %</span>`;
      return `
        <div class="sport-row${overviewHiddenSports.has(k) ? " sport-off" : ""}" data-sport="${k}" role="button" tabindex="0"
          title="${details}${trendTxt}\nClick: hide from / show in the weekly chart">
          <i style="background:${ACTIVITY_COLORS[k]}"></i>
          <span>${sp.label}</span>
          <span class="sport-km">${formatHours(sp.hours)}</span>
          <span class="sport-pct" style="color:${themeTextColor(ACTIVITY_COLORS[k])}">${fmt(pct[i])} %</span>
          <span class="sport-trend">${key}${arrow}</span>
        </div>`;
    })
    .join("");
  box.querySelectorAll(".sport-row[data-sport]").forEach((row) => {
    row.addEventListener("click", () => overviewToggleSport(row.dataset.sport));
    row.addEventListener("keydown", (e) => {
      if (e.key === "Enter" || e.key === " ") { e.preventDefault(); overviewToggleSport(row.dataset.sport); }
    });
  });

  const asRing = keys.length <= RING_MAX_SPORTS && Math.min(...pct) >= RING_MIN_SHARE_PCT;
  donutBox.hidden = !asRing;
  barBox.hidden = asRing;
  if (!asRing) {
    document.getElementById("sports-bar").innerHTML = keys
      .map((k, i) => `<span style="flex:${Math.max(hours[i], totalH * 0.015)};background:${ACTIVITY_COLORS[k]}"
        title="${cross.sports[k].label}: ${formatHours(hours[i])} (${fmt(pct[i])} %)"></span>`)
      .join("");
    return;
  }

  sportsDonut = new Chart(document.getElementById("sports-donut"), {
    type: "doughnut",
    data: {
      labels: keys.map((k) => cross.sports[k].label),
      datasets: [{
        data: hours,
        backgroundColor: keys.map((k) => ACTIVITY_COLORS[k]),
        borderColor: THEME.surface,
        borderWidth: 3,
        borderRadius: 8,
        spacing: 2,
      }],
    },
    options: {
      cutout: "78%",
      responsive: true,
      maintainAspectRatio: false,
      plugins: {
        legend: { display: false },
        tooltip: { callbacks: { label: (c) => ` ${formatHours(c.parsed)} (${fmt(pct[c.dataIndex])} %)` } },
      },
    },
  });
}

function renderTrend(trend) {
  kpiTrend = trend;
  const row = document.querySelector('#stats-global [data-kpi="distance"] .kpi-value-row');
  if (row) {
    row.querySelector(".kpi-delta")?.remove();
    row.insertAdjacentHTML("beforeend", kpiDeltaBadge());
  }
}

function applySportVisibility(sport) {
  // the multisport balance only makes sense with "All sports"; a chosen sport
  // shows its detail instead (pace, HR, speed…) under the indicators
  const all = !sport || sport === "all";
  document.getElementById("global-section").hidden = !all;
  document.getElementById("run-section").hidden = sport !== "run";
  document.getElementById("sport-section").hidden = !["ride", "hike", "swim", "other"].includes(sport);
  // "Other": weekly chart in time only (no km)
  const metric = document.getElementById("weekly-metric");
  metric.hidden = isTimeOnlySport(sport);
  if (isTimeOnlySport(sport)) metric.value = "hours";
}

// Separators between the outings of the same bar: each sport segment is split again according to
// the outings of the week (weekly[i].sessions[sport], `sessionField` field).
// Drawing of the stacked bars: each outing becomes a rounded block, separated from its neighbour
// by a regular gap (wider between two sports). Chart.js keeps its elements
// for hover, click and tooltip; only the rendering is replaced.
const SESSION_GAP = 2;
const SPORT_GAP = 4;
const OUTER_RADIUS = 6;
const INNER_RADIUS = 2.5;

const sessionSeparators = {
  id: "sessionSeparators",
  beforeDatasetDraw(chart) {
    return !chart.options.plugins.sessionSeparators?.weekly;
  },
  afterDatasetsDraw(chart, _args, opts) {
    const { weekly, field } = opts;
    if (!weekly) return;
    const { ctx } = chart;
    const visible = chart.data.datasets
      .map((ds, di) => ({ ds, meta: chart.getDatasetMeta(di) }))
      .filter(({ meta }) => !meta.hidden);
    const count = visible[0]?.meta.data.length ?? 0;
    ctx.save();
    for (let i = 0; i < count; i++) {
      // blocks from bottom to top: [bottom, top, colour, gap above]
      const blocks = [];
      let x = 0;
      let width = 0;
      visible.forEach(({ ds, meta }) => {
        const bar = meta.data[i];
        const p = bar.getProps(["x", "y", "base", "width"], true);
        if (!(p.base - p.y > 0.5)) return;
        x = p.x;
        width = p.width;
        const color = bar.options.backgroundColor;
        const sessions = (ds.sportKey && weekly[i]?.sessions?.[ds.sportKey]) || [];
        const total = sessions.reduce((a, s) => a + s[field], 0);
        let bottom = p.base;
        if (sessions.length > 1 && total > 0) {
          let cum = 0;
          sessions.forEach((s) => {
            cum += s[field];
            const top = p.base - (p.base - p.y) * (cum / total);
            blocks.push({ bottom, top, color, gap: SESSION_GAP });
            bottom = top;
          });
        } else {
          blocks.push({ bottom, top: p.y, color, gap: SESSION_GAP });
        }
        blocks[blocks.length - 1].gap = SPORT_GAP;
      });
      blocks.forEach((b, k) => {
        const first = k === 0;
        const last = k === blocks.length - 1;
        const below = first ? 0 : blocks[k - 1].gap / 2;
        const above = last ? 0 : b.gap / 2;
        let bottom = b.bottom - below;
        let top = b.top + above;
        // block too thin: keep a visible 2 px slice rather than losing it
        if (bottom - top < 2) top = bottom - 2;
        const h = bottom - top;
        const rTop = Math.min(last ? OUTER_RADIUS : INNER_RADIUS, width / 2, h / 2);
        const rBot = Math.min(first ? OUTER_RADIUS : INNER_RADIUS, width / 2, h / 2);
        ctx.fillStyle = b.color;
        ctx.beginPath();
        ctx.roundRect(x - width / 2, top, width, h, [rTop, rTop, rBot, rBot]);
        ctx.fill();
      });
    }
    ctx.restore();
  },
};

// Tooltip that follows the cursor: Chart.js recomputes it at each movement, so it
// changes outing when moving from one slice to another of the same bar.
if (window.Chart?.Tooltip) Chart.Tooltip.positioners.cursor = (_elements, eventPosition) => eventPosition;

// Outing located at height `py` (pixels) in the sport slice of a bar
// (same proportional split as the separators).
function sessionAt(chart, weekly, field, datasetIndex, index, py) {
  const ds = chart.data.datasets[datasetIndex];
  const sessions = weekly[index]?.sessions?.[ds.sportKey] || [];
  const total = sessions.reduce((a, s) => a + s[field], 0);
  if (!sessions.length || total <= 0) return null;
  const bar = chart.getDatasetMeta(datasetIndex).data[index];
  const { y, base } = bar.getProps(["y", "base"], true);
  const frac = base === y || py == null ? 0 : (base - py) / (base - y);
  let cum = 0;
  return sessions.find((s) => (cum += s[field]) / total >= frac) || sessions[sessions.length - 1];
}

// Click on a bar: highlights the outing under the cursor
function sessionClickHandler(weekly, field) {
  return (evt, _elements, chart) => {
    const [hit] = chart.getElementsAtEventForMode(evt, "nearest", { intersect: true }, true);
    if (!hit) return;
    const picked = sessionAt(chart, weekly, field, hit.datasetIndex, hit.index, evt.y);
    if (picked) focusActivity(picked.id);
  };
}

// Hover: hand cursor + height remembered for the tooltip (called before the tooltip)
function pointerOnBars(evt, elements, chart) {
  evt.native.target.style.cursor = elements.length ? "pointer" : "default";
  chart.$hoverY = evt.y;
}

// Single-outing tooltip: date + name as title, sport and value below
function sessionTooltip(weekly, field, format) {
  const picked = (c) => sessionAt(c.chart, weekly, field, c.datasetIndex, c.dataIndex, c.chart.$hoverY);
  return {
    position: "cursor",
    callbacks: {
      title: (items) => {
        const s = items[0] && picked(items[0]);
        if (!s) return items[0]?.label ?? "";
        const day = fmtDate(new Date(s.date), { weekday: "long", day: "2-digit", month: "2-digit" });
        return [s.name ?? "", day];
      },
      label: (c) => {
        const s = picked(c);
        const sport = c.dataset.label.replace(/ \((km|h)\)$/, "");
        return `${sport}: ${s ? format(s) : format({ [field]: c.parsed.y })}`;
      },
    },
  };
}

// total time in hours: "57 h 48" (format.js)
function formatHours(h) {
  return fmtDuration(h * 3600);
}

// Dotted line of the weekly average, drawn under the bars
const averageLine = {
  id: "averageLine",
  beforeDatasetsDraw(chart, _args, opts) {
    if (opts.value == null) return;
    const { ctx, chartArea, scales } = chart;
    const y = Math.round(scales.y.getPixelForValue(opts.value)) + 0.5;
    ctx.save();
    ctx.strokeStyle = chartAlpha(THEME.white, 0.35); // theme ink (chart_style.js)
    ctx.setLineDash([4, 4]);
    ctx.beginPath();
    ctx.moveTo(chartArea.left, y);
    ctx.lineTo(chartArea.right, y);
    ctx.stroke();
    ctx.restore();
  },
};

const WEEKLY_METRICS = {
  km: {
    title: "Weekly distance",
    unit: "in km",
    value: (w, k) => (k === "other" ? 0 : w[k].km),
    format: (v) => `${fmt(v)} km`,
    session: (s) => `${fmt(s.km)} km`,
  },
  hours: {
    title: "Weekly activity time",
    unit: "in hours",
    value: (w, k) => w.hours[k],
    format: (v) => formatHours(v),
    session: (s) => formatHours(s.hours),
  },
};

let lastWeekly = [];
let weeklyMetric = "km";

// --- Zoom on a range: click and drag on the histogram -----------------------------------------
// The chosen range replaces the slider period (which always starts from today) for all
// the Overview summaries; "Reset range" (next to the slider) or the slider goes back to it.
let overviewRange = null; // { start, end } ISO dates included, or null

function overviewRangeQuery() {
  return overviewRange ? `&start=${overviewRange.start}&end=${overviewRange.end}` : "";
}

function overviewSetRange(range) {
  overviewRange = range;
  document.getElementById("range-reset").hidden = !range;
  loadSummary(currentWeeks);
  loadRecent(currentWeeks);
}

// week slider moved: back to the period since today (reloaded by the caller)
function overviewClearRange() {
  overviewRange = null;
  document.getElementById("range-reset").hidden = true;
}

document.getElementById("range-reset").addEventListener("click", () => overviewSetRange(null));

function isoPlusDays(iso, days) {
  const d = new Date(`${iso}T00:00:00`);
  d.setDate(d.getDate() + days);
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
}

// bar (week) index under abscissa x, bounded to the chart
function weekIndexAt(chart, x) {
  const n = chart.data.labels.length;
  const i = Math.round(chart.scales.x.getValueForPixel(x));
  return Math.max(0, Math.min(n - 1, Number.isFinite(i) ? i : 0));
}

const rangeSelect = {
  id: "rangeSelect",
  afterEvent(chart, args) {
    const e = args.event;
    const drag = chart.$rangeDrag;
    if (e.type === "mousedown") {
      chart.$rangeDrag = { from: weekIndexAt(chart, e.x), to: weekIndexAt(chart, e.x) };
    } else if (e.type === "mousemove" && drag) {
      const to = weekIndexAt(chart, e.x);
      if (to !== drag.to) {
        drag.to = to;
        args.changed = true; // redraws the selection veil
      }
    } else if ((e.type === "mouseup" || e.type === "mouseout") && drag) {
      chart.$rangeDrag = null;
      args.changed = true;
      if (drag.from === drag.to) return; // simple click: handled by onClick (highlighted outing)
      chart.$suppressClick = true;
      const weekly = chart.options.plugins.rangeSelect.weekly;
      const a = Math.min(drag.from, drag.to);
      const b = Math.max(drag.from, drag.to);
      overviewSetRange({ start: weekly[a].week_start, end: isoPlusDays(weekly[b].week_start, 6) });
    }
  },
  beforeDatasetsDraw(chart) {
    const drag = chart.$rangeDrag;
    if (!drag || drag.from === drag.to) return;
    const x = chart.scales.x;
    const half = chart.data.labels.length > 1 ? Math.abs(x.getPixelForValue(1) - x.getPixelForValue(0)) / 2 : 20;
    const left = x.getPixelForValue(Math.min(drag.from, drag.to)) - half;
    const right = x.getPixelForValue(Math.max(drag.from, drag.to)) + half;
    const { top, bottom } = chart.chartArea;
    const { ctx } = chart;
    const accent = getComputedStyle(document.documentElement).getPropertyValue("--accent-rgb").trim() || "198, 242, 78";
    ctx.save();
    ctx.fillStyle = `rgba(${accent}, 0.12)`;
    ctx.strokeStyle = `rgba(${accent}, 0.6)`;
    ctx.lineWidth = 1;
    ctx.fillRect(left, top, right - left, bottom - top);
    ctx.strokeRect(left + 0.5, top + 0.5, right - left - 1, bottom - top - 1);
    ctx.restore();
  },
};

// Sports hidden from the weekly chart (click on a sport of the legend or of the Distribution card):
// excluded from the bars, the weekly average and this week's total; kept between sessions.
const HIDDEN_SPORTS_KEY = "overviewHiddenSports";
let overviewHiddenSports = new Set((() => {
  try { return JSON.parse(localStorage.getItem(HIDDEN_SPORTS_KEY) || "[]"); } catch { return []; }
})());

function overviewToggleSport(key) {
  if (overviewHiddenSports.has(key)) overviewHiddenSports.delete(key);
  else overviewHiddenSports.add(key);
  localStorage.setItem(HIDDEN_SPORTS_KEY, JSON.stringify([...overviewHiddenSports]));
  document.querySelectorAll("#coach-sports .sport-row[data-sport]").forEach((row) => {
    row.classList.toggle("sport-off", overviewHiddenSports.has(row.dataset.sport));
  });
  if (lastWeekly) renderChart();
  if (lastStats) renderStats(...lastStats);
}

function renderChart(weekly = lastWeekly, metric = weeklyMetric) {
  lastWeekly = weekly;
  weeklyMetric = metric;
  const m = WEEKLY_METRICS[metric];
  const labels = weekly.map((w) => fmtDate(new Date(w.week_start), { day: "2-digit", month: "2-digit" }));
  const series = [
    { key: "run", label: "Running", color: ACTIVITY_COLORS.run },
    { key: "ride", label: "Cycling", color: ACTIVITY_COLORS.ride },
    { key: "hike", label: "Hiking", color: ACTIVITY_COLORS.hike },
    { key: "swim", label: "Swimming", color: ACTIVITY_COLORS.swim },
    { key: "other", label: "Other sports", color: THEME.grey },
  ];
  const present = series
    .map((s) => ({ label: s.label, data: weekly.map((w) => m.value(w, s.key)), backgroundColor: s.color, sportKey: s.key }))
    .filter((d) => d.data.some((v) => v > 0));
  const datasets = present.filter((d) => !overviewHiddenSports.has(d.sportKey));
  const shown = series.filter((s) => !overviewHiddenSports.has(s.key));

  const totals = weekly.map((w) => shown.reduce((a, s) => a + m.value(w, s.key), 0));
  const avg = weekly.length ? totals.reduce((a, b) => a + b, 0) / weekly.length : null;

  document.getElementById("weekly-subtitle").textContent =
    `${m.title} · ${overviewRange ? `range of ${weekly.length} week${weekly.length > 1 ? "s" : ""}` : `${currentWeeks} weeks`}`;
  const legend = document.getElementById("weekly-legend");
  legend.innerHTML =
    present.map((d) => `<button type="button" class="legend-toggle${overviewHiddenSports.has(d.sportKey) ? " legend-off" : ""}" data-sport="${d.sportKey}"
      title="Click: ${overviewHiddenSports.has(d.sportKey) ? "show in" : "hide from"} the chart and the average"><i style="background:${d.backgroundColor}"></i>${d.label}</button>`).join("") +
    `<span class="legend-unit">${m.unit}</span>`;
  legend.querySelectorAll(".legend-toggle").forEach((b) => b.addEventListener("click", () => overviewToggleSport(b.dataset.sport)));
  const without = present.filter((d) => overviewHiddenSports.has(d.sportKey)).map((d) => d.label.toLowerCase());
  document.getElementById("weekly-average").textContent = avg == null ? ""
    : `Average: ${m.format(avg)} / week${without.length ? ` (without ${without.join(", ")})` : ""}`;
  document.getElementById("weekly-current").innerHTML = totals.length
    ? `${overviewRange ? "Last week" : "This week"}: <strong>${m.format(totals[totals.length - 1])}</strong>`
    : "";

  if (weeklyChart) weeklyChart.destroy();
  const onSessionClick = sessionClickHandler(weekly, metric);
  weeklyChart = new Chart(document.getElementById("weekly-chart"), {
    type: "bar",
    data: { labels, datasets },
    plugins: [sessionSeparators, averageLine, rangeSelect],
    options: {
      responsive: true,
      maintainAspectRatio: false,
      // mousedown / mouseup as well: drag to choose a range (rangeSelect)
      events: ["mousedown", "mousemove", "mouseup", "mouseout", "click", "touchstart", "touchmove"],
      onClick: (evt, elements, chart) => {
        if (chart.$suppressClick) { // end of a drag: no highlighted outing
          chart.$suppressClick = false;
          return;
        }
        onSessionClick(evt, elements, chart);
      },
      onHover: pointerOnBars,
      datasets: { bar: { maxBarThickness: 20, categoryPercentage: 0.68 } },
      scales: {
        y: {
          stacked: true,
          beginAtZero: true,
          border: { display: false },
          ticks: { color: THEME.text, maxTicksLimit: 5 },
          grid: { color: THEME.grid },
        },
        x: {
          stacked: true,
          border: { display: false },
          ticks: { color: THEME.text, maxRotation: 0, autoSkipPadding: 18 },
          grid: { display: false },
        },
      },
      plugins: {
        legend: { display: false },
        averageLine: { value: avg },
        sessionSeparators: { weekly, field: metric },
        rangeSelect: { weekly },
        tooltip: sessionTooltip(weekly, metric, m.session),
      },
    },
  });
}

document.getElementById("weekly-metric").addEventListener("change", (e) => renderChart(lastWeekly, e.target.value));

let currentWeeks = 24;

let summaryRequestId = 0;

async function loadSummary(weeks) {
  currentWeeks = weeks;
  const id = ++summaryRequestId;
  const res = await fetch(`/api/fitness/summary?weeks=${weeks}&sport=${currentSport}${overviewRangeQuery()}`);
  const data = await res.json();
  if (id !== summaryRequestId) return; // period or sport changed in the meantime: stale response
  renderStats(data.totals, data.consistency, data.weekly);
  renderSports(data.cross_training, data.totals);
  if (["ride", "hike", "swim", "other"].includes(currentSport)) renderSportStats(data.totals, currentSport);
  renderTrend(data.trend);
  renderChart(data.weekly, isTimeOnlySport(currentSport) ? "hours" : weeklyMetric);
  renderPeriod(data);
}

// Date range of the period
function renderPeriod(data) {
  // dates in figures (constant length): the period bar does not move with the slider
  const num = { day: "2-digit", month: "2-digit", year: "numeric" };
  const start = fmtDate(new Date(data.period_start), num);
  const end = fmtDate(new Date(data.period_end), num);
  document.getElementById("period-range").textContent = `${start} → ${end}`;
  // same dates next to the week pill of the other tabs (slider period; not a histogram range)
  if (!data.range) document.querySelectorAll(".shared-period-range").forEach((e) => { e.textContent = `${start} → ${end}`; });
}

function setMapMessage(text) {
  const el = document.getElementById("map-message");
  if (!el) return;
  el.textContent = text || "";
  el.hidden = !text;
}

// Enlarged map (ui_states.js)
function mapSetExpanded(on) {
  setEnlarged(document.querySelector(".map-card"), document.getElementById("map-expand-btn"), on, "the map");
  requestAnimationFrame(() => { if (map3d) map3d.resize(); }); // map3d.js
}

document.getElementById("map-expand-btn")?.addEventListener("click", () =>
  mapSetExpanded(!document.querySelector(".map-card").classList.contains("is-enlarged")));
document.addEventListener("keydown", (e) => {
  if (e.key === "Escape" && document.querySelector(".map-card.is-enlarged")) mapSetExpanded(false);
});

// hikes drawn as a mountain, as in the filters above the map (icons.js)
const SPORT_ICONS = { run: ICON_PATHS.run, ride: ICON_PATHS.ride, hike: ICON_PATHS.trail, swim: ICON_PATHS.swim,
  other: '<circle cx="12" cy="12" r="7"/><path d="M12 8v4l3 2"/>' };
function sportKeyOf(type) {
  if (RUN_ACTIVITY_TYPES.has(type)) return "run";
  if (RIDE_ACTIVITY_TYPES.has(type)) return "ride";
  if (HIKE_ACTIVITY_TYPES.has(type)) return "hike";
  if (SWIM_ACTIVITY_TYPES.has(type)) return "swim";
  return "other";
}

function renderRecentList(activities) {
  const ul = document.getElementById("recent-list");
  ul.innerHTML = "";
  for (const a of activities) {
    const key = sportKeyOf(a.type);
    const li = document.createElement("li");
    li.dataset.id = a.id;
    li.addEventListener("click", () => focusActivity(a.id, true));
    li.addEventListener("dblclick", () => openActivityDetail(a.id)); // activity_detail.js
    li.title = "Show its track on the map";
    const when = a.start_date_local
      ? fmtDate(new Date(a.start_date_local), { day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit" })
      : "";
    const weather = a.weather ? weatherHtml(a.weather, "°") : "—"; // icons.js
    const facts = [when, fmtDuration(a.moving_time_s), a.elevation_m ? `+${fmtElevation(a.elevation_m)}` : ""];
    li.innerHTML = `
      <div class="recent-activity">
        <span class="sport-icon" style="--sport-color:${colorForActivity(a.type)}"><svg viewBox="0 0 24 24" aria-hidden="true">${SPORT_ICONS[key]}</svg></span>
        <span class="recent-text">
          <span class="recent-name">${escHtml(a.name)}${a.strength ? ' <span class="strength-badge" title="Tagged as strength: in the strength log and the plan">Strength</span>' : ""}</span>
          <span class="recent-meta">${facts.filter(Boolean).join(" · ")}</span>
        </span>
      </div>
      <span class="recent-num recent-dist">${key === "other" ? "—" : key === "swim" ? `${fmt(a.distance_km * 1000, 0)} m` : fmtKm(a.distance_km)}</span>
      <span class="recent-num recent-weather${a.weather ? "" : " is-none"}" title="Weather at start">${weather}</span>
      ${a.summary_polyline ? `<button type="button" class="recent-open recent-play" title="Flyover: play the activity on the map" aria-label="Flyover of ${escHtml(a.name)}">${sportIcon("play", "")}</button>` : "<span></span>"}
      <button type="button" class="recent-open recent-detail" title="Activity detail" aria-label="Detail of ${escHtml(a.name)}"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M9 6l6 6-6 6"/></svg></button>
    `;
    const play = li.querySelector(".recent-play");
    play?.addEventListener("click", (e) => { e.stopPropagation(); flyStart(a); }); // flyover.js
    play?.addEventListener("dblclick", (e) => e.stopPropagation());
    const open = li.querySelector(".recent-detail");
    open.addEventListener("click", (e) => { e.stopPropagation(); openActivityDetail(a.id); });
    open.addEventListener("dblclick", (e) => e.stopPropagation());
    ul.appendChild(li);
  }
}

// "See all": Database tab
document.getElementById("recent-all").addEventListener("click", () => {
  document.querySelector('.tab-btn[data-tab="activities"]').click();
});

let recentRequestId = 0;

async function loadRecent(weeks) {
  const id = ++recentRequestId;
  let data;
  try {
    const res = await fetch(`/api/fitness/recent?weeks=${weeks}&sport=${currentSport}${overviewRangeQuery()}`);
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    data = await res.json();
  } catch (e) {
    if (id === recentRequestId) setMapMessage(`Unable to load the map activities (${e.message}).`);
    return;
  }
  if (id !== recentRequestId) return; // period or sport changed in the meantime: stale response
  setMapMessage("");
  clearActivityFocus();
  recentById.clear();
  data.activities.forEach((a) => recentById.set(a.id, a));
  document.getElementById("recent-count").textContent = `${data.count} in this period`;
  renderRecentList(data.activities);
  map3dSetActivities(data.activities); // map3d.js
}

// Average speed of an outing by sport: running pace (/km), swimming pace (/100 m), otherwise km/h.
// Returns {label, value}, or null without distance / time. Shared with activity_detail.js.
function activitySpeed(type, distanceKm, movingS) {
  if (!(distanceKm > 0 && movingS > 0)) return null;
  if (RUN_ACTIVITY_TYPES.has(type)) return { label: "Avg pace", value: `${formatDuration(movingS / distanceKm)} /km` };
  if (SWIM_ACTIVITY_TYPES.has(type)) return { label: "Avg pace", value: `${formatDuration(movingS / (distanceKm * 10))} /100 m` };
  return { label: "Avg speed", value: `${(distanceKm / (movingS / 3600)).toFixed(1)} km/h` };
}

// Empty state of the outing card: it keeps its height, so that the list below never shifts
// under the cursor (a double-click must land on the row of the first click)
const ACTIVITY_FOCUS_HINT = "Click an activity to show only its track on the map · › for its detail";

function showActivityFocusHint() {
  const panel = document.getElementById("activity-focus");
  panel.classList.add("is-empty");
  panel.replaceChildren(el("span", null, ACTIVITY_FOCUS_HINT)); // el(): performance.js
  panel.ondblclick = null;
  panel.title = "";
}

// Highlighted outing: card above the list, zoomed track, list row highlighted.
// `fromList`: click in the list itself, which then stays exactly where it is (no scroll).
function focusActivity(id, fromList = false) {
  const a = recentById.get(id);
  if (!a) return;
  const panel = document.getElementById("activity-focus");
  panel.classList.remove("is-empty");
  const date = a.start_date_local
    ? fmtDate(new Date(a.start_date_local), { weekday: "long", day: "2-digit", month: "2-digit", year: "numeric" })
    : "";
  const speed = activitySpeed(a.type, a.distance_km, a.moving_time_s)?.value ?? null;
  const facts = [
    fmtKm(a.distance_km),
    fmtDuration(a.moving_time_s),
    speed,
    a.average_heartrate ? `${Math.round(a.average_heartrate)} bpm` : null,
    a.elevation_m ? `D+ ${fmtElevation(a.elevation_m)}` : null,
    a.elevation_m && a.elevation_loss_m != null && a.elevation_loss_source !== "none"
      ? `D− ${fmtLoss(a.elevation_loss_m, a.elevation_loss_source)}` : null,
    a.weather ? weatherHtml(a.weather) : null,
  ].filter(Boolean);
  panel.style.setProperty("--focus-color", colorForActivity(a.type));
  panel.innerHTML = `
    <div>
      <strong>${escHtml(a.name)}</strong>
      <span class="activity-focus-date">${date}</span>
    </div>
    <div class="activity-focus-facts">${facts.map((f) => `<span>${f}</span>`).join("")}</div>
    ${a.summary_polyline ? `<button type="button" class="link-btn activity-focus-play" title="Flyover: play the activity on the map">${sportIcon("play")} Flyover</button>` : ""}
    <button type="button" class="link-btn activity-focus-open">Detail <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M9 6l6 6-6 6"/></svg></button>
    <button type="button" class="activity-focus-close" aria-label="Close">×</button>`;
  panel.querySelector(".activity-focus-close").addEventListener("click", clearActivityFocus);
  panel.querySelector(".activity-focus-play")?.addEventListener("click", () => flyStart(a)); // flyover.js
  panel.querySelector(".activity-focus-open").addEventListener("click", () => openActivityDetail(id));
  if (strengthTaggable(a)) panel.querySelector(".activity-focus-facts").after(strengthTagToggle(a));
  // double-click on the card: activity detail (activity_detail.js); property, not
  // addEventListener: the card is reused from one activity to the next
  panel.ondblclick = (e) => { if (!e.target.closest("button")) openActivityDetail(id); };

  document.querySelectorAll("#recent-list li").forEach((li) => {
    const on = Number(li.dataset.id) === id;
    li.classList.toggle("selected", on);
    if (on) li.style.setProperty("--focus-color", colorForActivity(a.type));
    // selection made elsewhere (map, chart): bring its row into view; never for a click in the list
    if (on && !fromList) li.parentElement.scrollTop = li.offsetTop - li.parentElement.offsetTop - 8;
  });

  // a single track stays on the map, with its usual style (no highlight): the others are removed
  setMapMessage(map3dFocus(id) ? "" : "No GPS track for this activity.");
  if (!fromList) panel.scrollIntoView({ behavior: "smooth", block: "nearest" });
}

// Strength tag of an activity (not a run nor a ride: the plan already tracks those): it goes into the
// strength log (Strength tab) and shows as done strength on its day of the plan.
function strengthTaggable(a) {
  return !RUN_ACTIVITY_TYPES.has(a.type) && !RIDE_ACTIVITY_TYPES.has(a.type);
}

function strengthTagToggle(a) {
  const block = el("div", "strength-tag");
  const label = el("label", "strength-tag-toggle");
  label.title = "Strength workout: added to the strength log (Strength tab) and shown as done strength in the plan";
  const box = el("input");
  box.type = "checkbox";
  box.checked = Boolean(a.strength);
  label.append(box, document.createTextNode(" Strength"));
  const detail = el("span", "strength-tag-detail");
  block.append(label, detail);
  block.addEventListener("dblclick", (e) => e.stopPropagation()); // not the detail window
  const url = `/api/strength/activities/${a.id}`;
  const put = async (body) => {
    const res = await fetch(url, { method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    return res.json();
  };

  // which workout of the plan it was, and the part done: known only for a tagged activity
  const showDetail = async () => {
    detail.replaceChildren();
    if (!a.strength) return;
    const res = await fetch(url).catch(() => null);
    if (!res || !res.ok || !a.strength) return;
    const { entry, planned } = await res.json();
    if (!entry || !planned.length) return;
    const day = planned.filter((p) => p.date === entry.date);
    let current = entry.session_id || (day.length ? day.reduce((x, y) => (y.equiv_m > x.equiv_m ? y : x)).session_id : "other");
    if (!planned.some((p) => p.session_id === current)) current = "other";
    let pct = entry.done_pct ?? 100;
    const save = async () => {
      try {
        await put({ strength: true, session_id: current, done_pct: pct });
        entry.done_equiv_m = null; // a percentage selection replaces the sets
        draw();
        if (planLastData) loadPlan();
      } catch (e) {
        setMapMessage(`Strength workout not saved (${e.message}).`);
      }
    };
    const draw = () => {
      const which = el("select", "ad-category");
      which.setAttribute("aria-label", "Workout of the plan");
      planned.forEach((p) => which.appendChild(new Option(p.name, p.session_id, false, p.session_id === current)));
      which.appendChild(new Option("Another workout", "other", false, current === "other"));
      which.addEventListener("change", () => { // the part starts again at all of it
        current = which.value;
        pct = 100;
        save();
      });
      detail.replaceChildren(which);
      const workout = planned.find((p) => p.session_id === current);
      if (workout) detail.appendChild(strengthPartSelect(pct, workout.equiv_m, (v) => { pct = v; save(); }, entry.done_equiv_m));
    };
    draw();
  };

  box.addEventListener("change", async () => {
    box.disabled = true;
    try {
      const change = { strength: box.checked };
      if (box.checked) {
        const res = await fetch(url);
        if (!res.ok) throw new Error(`HTTP ${res.status}`);
        const { manual, entry } = await res.json();
        if (!entry && manual?.length) {
          for (const log of manual) {
            const link = await appConfirm(`Already logged on ${log.date}: ${log.name}. Link this activity and keep the sets?`,
              { title: "Same strength workout?", ok: "Link", cancel: "Cancel", other: "Different workout" });
            if (!link) { box.checked = false; return; }
            if (link === true) { change.entry_id = log.id; break; }
          }
          if (!change.entry_id) Object.assign(change, { session_id: "other", done_pct: 100 });
        }
      }
      a.strength = (await put(change)).strength;
      const row = document.querySelector(`#recent-list li[data-id="${a.id}"] .recent-name`);
      if (row) {
        row.querySelector(".strength-badge")?.remove();
        if (a.strength) row.insertAdjacentHTML("beforeend", ' <span class="strength-badge" title="Tagged as strength: in the strength log and the plan">Strength</span>');
      }
      showDetail();
      if (planLastData) loadPlan();
    } catch (e) {
      box.checked = Boolean(a.strength);
      setMapMessage(`Strength tag not saved (${e.message}).`);
    } finally {
      box.disabled = false;
    }
  });
  showDetail();
  return block;
}

function clearActivityFocus() {
  if (document.getElementById("activity-focus")) showActivityFocusHint();
  document.querySelectorAll("#recent-list li.selected").forEach((li) => li.classList.remove("selected"));
  setMapMessage("");
  map3dFocus(null); // all the tracks come back
}

// pace and race times: chrono format (format.js)
function formatDuration(totalSeconds) {
  return fmtClock(totalSeconds);
}

function recordCard(title, rec, mode) {
  if (!rec) return statCard("—", "", title);
  const date = rec.date ? fmtDate(new Date(rec.date)) : "";
  let value, unit;
  if (mode === "elevation") { value = rec.elevation_m; unit = "m elev."; }
  else if (mode === "time") { value = formatHours(rec.moving_time_s / 3600); unit = ""; }
  else { value = Number(rec.distance_km.toFixed(1)); unit = "km"; }
  return recordCardHtml(value, unit, title, `${date} — ${rec.name ?? ""}`);
}

// Record tile: value, unit and title; date and details on hover (lighter grid)
const recordAttr = (t) => String(t).replace(/&/g, "&amp;").replace(/"/g, "&quot;").replace(/</g, "&lt;");
function recordCardHtml(value, unit, title, details) {
  return `<div class="stat-card" title="${recordAttr(details)}"><span class="stat-value">${value}</span><span class="stat-unit">${unit}</span><span class="stat-label">${title}</span></div>`;
}

function renderRecords(data) {
  const cards = Object.entries(data.bests).map(([label, b]) => {
    const short = `Best ${label.replace(/\s*\(.*\)$/, "").replace(/^Half marathon$/i, "Half")}`; // "Best Half": one line
    if (!b) return recordCardHtml("—", "", short, `Best ${label}`);
    const date = fmtDate(new Date(b.date));
    const tag = b.exact ? "exact time" : "estimated (avg pace)";
    return recordCardHtml(formatDuration(b.moving_time_s), formatPace(b.pace_min_km), short, `Best ${label} · ${date} — ${tag}`);
  });
  document.getElementById("records-bests").innerHTML = cards.join("");
  document.getElementById("records-note").textContent =
    "Times over the exact distance (best sliding window when the stream is cached, otherwise average pace of a run of a similar distance). Road only, excluding trail and very hilly runs.";

  // Riegel projection from the most recent record, collapsed (optional topic)
  const box = document.getElementById("prediction-box");
  box.className = "prediction-box";
  if (!data.prediction) {
    box.textContent = "No record less than a year old to project the other distances.";
  } else {
    const p = data.prediction;
    const date = fmtDate(new Date(p.source_date));
    const rows = p.races.map((r) =>
      `<tr><td>${r.label}</td><td><strong>${formatDuration(r.predicted_seconds)}</strong></td><td>${formatPace(r.predicted_pace_min_km)}</td></tr>`).join("");
    box.innerHTML = `<details class="prediction-details"><summary>Projection (Riegel) from your ${p.source_label} of ${date} ` +
      `(${formatDuration(p.source_time_s)})</summary><table class="prediction-table"><tbody>${rows}</tbody></table>` +
      `<p class="load-note">T₂ = T₁ × (D₂ ÷ D₁)^1.06: an assumption, optimistic for the marathon in amateurs with little endurance.</p></details>`;
  }

  const html = ["run", "trail", "ride", "hike"].map((key) => {
    const b = data.sports[key];
    if (!b || !b.count) return "";
    const cards = [
      recordCard("Longest outing", b.longest_distance, "distance"),
      recordCard("Biggest elevation gain", b.most_elevation, "elevation"),
      recordCard("Longest duration", b.longest_time, "time"),
    ].join("");
    return `<div class="records-sport"><h3 class="section-label sport-heading">${sportIcon(key)}${b.label} <span class="recent-count">(${b.count} outings, ${b.total_km} km in total)</span></h3><div class="stat-grid">${cards}</div></div>`;
  }).join("");
  document.getElementById("records-sports").innerHTML = html;
}

async function loadRecords() {
  const res = await fetch("/api/fitness/records");
  const data = await res.json();
  renderRecords(data);
  loadRacePrediction();
}

// Today's prediction (/api/fitness/prediction): fast / estimated / cautious range per distance
const predictionPct = (x) => `${String(Math.round(x * 1000) / 10)} %`;

// One distance: label cell, then time and pace (small font) of each column; `titles`: text on hover of the columns. A click
// on a time shows its curve (prediction_history.js); by keyboard, on the estimated one
function predictionRow(r, titles) {
  const limited = r.corrections.length > 0;
  const tr = document.createElement("tr");
  const name = el("td");
  name.append(el("span", limited ? "race-prediction-corrected" : "", r.label));
  name.title = `${predictionPct(r.fraction)} of MAS` + (limited ? `\nLimited by: ${r.corrections.join("; ")}` : "");
  tr.append(name, ...[r.low_s, r.mid_s, r.high_s].map((t, i) => {
    const td = el("td", i === 1 ? "race-prediction-mid" : "");
    const time = el("button", "race-prediction-time", fmtClock(t)); // h:mm:ss (format.js)
    time.type = "button";
    time.title = `${titles[i]}\nClick: history of this time`;
    time.tabIndex = i === 1 ? 0 : -1;
    time.append(el("span", "race-prediction-pace", ` (${fmtClock(t / r.distance_km)}/km)`));
    time.addEventListener("click", () => phOpen(r.key));
    td.append(time);
    return td;
  }));
  return tr;
}

// The user's own numbers in the information bubble, before its closing note
function predictionBubble(nodes) {
  const anchor = document.getElementById("race-prediction-anchor");
  anchor.parentNode.querySelectorAll("[data-dyn]").forEach((n) => n.remove());
  nodes.forEach((n) => { n.dataset.dyn = "1"; anchor.parentNode.insertBefore(n, anchor); });
}

async function loadRacePrediction() {
  const box = document.getElementById("race-prediction");
  let data;
  try {
    data = await (await fetch("/api/fitness/prediction")).json();
  } catch (e) {
    box.hidden = true;
    return;
  }
  box.hidden = !data.available;
  if (!data.available) return;
  const runs = data.runs; // null: level of a reference race (not enough heart rate data)
  const ago = runs && (runs.idle_days === 0 ? "today" : runs.idle_days === 1 ? "yesterday" : `${runs.idle_days} days ago`);
  document.getElementById("race-prediction-info").textContent = runs
    ? `${runs.runs_used} runs, last one ${ago} · confidence ${data.confidence}` : `from ${data.reference || data.method}`;
  document.getElementById("race-prediction-body").replaceChildren(...data.races.map((r) => predictionRow(r,
    runs ? [data.mas_high, data.mas, data.mas_low].map((m) => `MAS ${m.toFixed(1)} km/h`) : ["upper bound", "estimated", "lower bound"])));
  predictionBubble([
    el("span", "ib-sec", "Your numbers"),
    el("span", "ib-row", `MAS ${data.mas.toFixed(1)} km/h` + (runs ? `, range ${data.mas_low.toFixed(1)} to ${data.mas_high.toFixed(1)}` : "")
      + ` · ${data.weekly_km.toLocaleString("en-GB")} km/wk · long run ${Math.round(data.longest_km || 0)} km`),
    ...(data.mas_test ? [el("span", "ib-row", masTestNote(data.mas_test))] : []),
    ...(runs ? [
      el("span", "ib-row", `Max HR ${runs.hr_max} bpm · ${restingHrNote(runs)}`),
      ...(runs.faster_effort ? [el("span", "ib-row", "A recent effort was faster than expected. See Analysis › MAS.")] : []),
      el("span", "ib-row", runs.drift_pct === null
        ? `HR drift: ${runs.long_runs} steady long run${runs.long_runs === 1 ? "" : "s"}, 3 needed`
        : `HR drift of your long runs: ${runs.drift_pct.toFixed(1)} % (${runs.long_runs} runs)`),
      ...(runs.loss_pct ? [el("span", "ib-row", `No run for ${runs.idle_days} days: estimate lowered by ${runs.loss_pct} %`)] : []),
    ] : []),
    ...data.races.map((r) => el("span", "ib-row",
      `${r.label}: ${predictionPct(r.fraction)} of MAS` + (r.corrections.length ? " (endurance still limiting, *)" : ""))),
  ]);
}

// Week slider: shared by all tabs, handled in coach.js (setSharedWeeks).

document.querySelectorAll("#sport-filter button").forEach((btn) => {
  btn.addEventListener("click", () => {
    currentSport = btn.dataset.sport;
    document.querySelectorAll("#sport-filter button").forEach((b) => b.classList.toggle("active", b === btn));
    applySportVisibility(currentSport);
    loadSummary(currentWeeks);
    loadRecent(currentWeeks);
  });
});

(async () => {
  applySportVisibility(currentSport);
  await loadSummary(currentWeeks);
  await loadRecent(currentWeeks);
  await loadRecords();
})();
