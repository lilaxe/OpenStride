// Shared number formats, the same in every tab:
//   fmtDuration  length of an outing or a workout: "46 min", "1 h 32" (totals: "57 h 48")
//   fmtClock     race time, chrono, pace: "35:49", "1:21:33" (pace "4:52", never hours)
//   fmtKm        distance of an outing: "9.1 km" (one decimal; 0 → "0 km")
//   fmtElevation elevation gain / loss: "1,240 m" (whole metres, thousands separator)
//   fmtLoss      elevation loss with its source: "1,240 m", "≈ 1,240 m" when estimated from the D+
//   fmtGainLoss  D+ / D- in one cell: "134 / 132 m", "579 / ≈579 m" (estimated D-), "—" without either
//   fmtClimbRate vertical speed: "750 m/h"
//   fmtNumber    "1,240", "12.5": thousands separator, one decimal at most unless told otherwise
//   fmtDate      date: "24/12/2026", or with the options of Intl.DateTimeFormat
//   together     any text, its numbers kept on the line of their unit
//   escHtml      text of a source or a file (activity name...) made safe inside an HTML template

// A line is never cut between a number and its unit or its repetitions: "46 min", "1 h 32", "4 × 2 km", "D+ 430 m". It
// may be after a slash, a second × or the dash between two times: "18 / 19.5 km", "3 × 9 × 30 s", "8 h 35 – 12 h 17" in
// one piece are too long for a narrow day column or tile.
// Used by the formats below and by el() (performance.js); same rule on the printed plan (app/plan/print_page.py).
const TOGETHER = /(?<=\d) (?=(?:km|min|m|s|h|bpm|kg|g|mm|kcal)(?![\p{L}])|[%×°/])|(?<=(?<!× \d+ )×|≈|D[+−]|RPE|\d h) (?=[\d≈(])|(?<=\d) (?=– ?\d)|(?<=\d –)(?<!h[ \u00a0]\d\d –) (?=\d)/gu;
const together = (text) => String(text).replace(TOGETHER, "\u00a0").replace(/(?<=\d\u00a0–)(?=\u00a0\d)/g, "\u2060"); // word joiner: no cut after the dash of a range

// The formatter of each kind of number and date is kept: building it takes fifty times longer than writing one
const NUMBER_FORMATS = [];
function fmtNumber(v, digits = 1) {
  NUMBER_FORMATS[digits] ??= new Intl.NumberFormat("en-GB", { maximumFractionDigits: digits });
  return NUMBER_FORMATS[digits].format(digits ? v : Math.round(v) || 0); // || 0: no "-0"
}

const DATE_FORMATS = new Map();
function fmtDate(date, options) {
  if (!isFinite(date)) return "—";
  const kind = options ? JSON.stringify(options) : "";
  if (!DATE_FORMATS.has(kind)) DATE_FORMATS.set(kind, new Intl.DateTimeFormat("en-GB", options));
  return DATE_FORMATS.get(kind).format(date);
}

function fmtDuration(seconds) {
  if (seconds == null || !isFinite(seconds)) return "—";
  const m = Math.round(seconds / 60);
  return together(m < 60 ? `${m} min` : `${Math.floor(m / 60)} h ${String(m % 60).padStart(2, "0")}`);
}

function fmtClock(seconds) {
  if (seconds == null || !isFinite(seconds)) return "—";
  const s = Math.round(seconds); // rounding on the total: 239.7 s gives "4:00", not "3:60"
  const h = Math.floor(s / 3600);
  const mm = String(Math.floor((s % 3600) / 60)).padStart(h ? 2 : 1, "0");
  const ss = String(s % 60).padStart(2, "0");
  return h ? `${h}:${mm}:${ss}` : `${mm}:${ss}`;
}

function fmtKm(km, digits = 1) {
  if (km == null || !isFinite(km)) return "—";
  return `${Number(km.toFixed(digits))}\u00a0km`;
}

function fmtElevation(m) {
  if (m == null || !isFinite(m)) return "—";
  return `${fmtNumber(m, 0)}\u00a0m`;
}

function fmtLoss(m, source) {
  if (m == null || source === "none") return "—";
  return (source === "estimated" ? "≈\u00a0" : "") + fmtElevation(m);
}

function fmtGainLoss(gain, loss, source) {
  const n = (m) => fmtNumber(m, 0);
  if (gain == null && (loss == null || source === "none")) return "—";
  const down = loss == null || source === "none" ? "—" : (source === "estimated" ? "≈" : "") + n(loss);
  return `${gain == null ? "—" : n(gain)} / ${down} m`.replace(/ /g, "\u00a0");
}

// vertical speed: climbing reps of a planned workout, else the average over the outing (D+ per hour of moving)
function fmtClimbRate(metresPerHour) {
  if (metresPerHour == null || !isFinite(metresPerHour)) return "—";
  return `${Math.round(metresPerHour / 10) * 10}\u00a0m/h`;
}

// { rate, label } of a planned or done outing with D+; null without D+ or time
function climbRateOf(gain, seconds, plannedOnReps = null) {
  if (plannedOnReps) return { rate: plannedOnReps, label: "Climb speed (reps)" };
  return gain && seconds ? { rate: (gain / seconds) * 3600, label: "Climb speed (average)" } : null;
}

function escHtml(text) {
  return String(text ?? "").replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");
}
