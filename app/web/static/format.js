// Shared number formats, the same in every tab:
//   fmtDuration  length of an outing or a workout: "46 min", "1 h 32" (totals: "57 h 48")
//   fmtClock     race time, chrono, pace: "35:49", "1:21:33" (pace "4:52", never hours)
//   fmtKm        distance of an outing: "9.1 km" (one decimal; 0 → "0 km")
//   fmtElevation elevation gain / loss: "1,240 m" (whole metres, thousands separator)
//   fmtLoss      elevation loss with its source: "1,240 m", "≈ 1,240 m" when estimated from the D+
//   fmtGainLoss  D+ / D- in one cell: "134 / 132 m", "579 / ≈579 m" (estimated D-), "—" without either
//   fmtClimbRate vertical speed: "750 m/h"
//   escHtml      text of a source or a file (activity name...) made safe inside an HTML template

function fmtDuration(seconds) {
  if (seconds == null || !isFinite(seconds)) return "—";
  const m = Math.round(seconds / 60);
  return m < 60 ? `${m} min` : `${Math.floor(m / 60)} h ${String(m % 60).padStart(2, "0")}`;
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
  return `${Number(km.toFixed(digits))} km`;
}

function fmtElevation(m) {
  if (m == null || !isFinite(m)) return "—";
  return `${Math.round(m).toLocaleString("en-GB")} m`;
}

function fmtLoss(m, source) {
  if (m == null || source === "none") return "—";
  return (source === "estimated" ? "≈ " : "") + fmtElevation(m);
}

function fmtGainLoss(gain, loss, source) {
  const n = (m) => Math.round(m).toLocaleString("en-GB");
  if (gain == null && (loss == null || source === "none")) return "—";
  const down = loss == null || source === "none" ? "—" : (source === "estimated" ? "≈" : "") + n(loss);
  return `${gain == null ? "—" : n(gain)} / ${down} m`;
}

// vertical speed: climbing reps of a planned workout, else the average over the outing (D+ per hour of moving)
function fmtClimbRate(metresPerHour) {
  if (metresPerHour == null || !isFinite(metresPerHour)) return "—";
  return `${Math.round(metresPerHour / 10) * 10} m/h`;
}

// { rate, label } of a planned or done outing with D+; null without D+ or time
function climbRateOf(gain, seconds, plannedOnReps = null) {
  if (plannedOnReps) return { rate: plannedOnReps, label: "Climb speed (reps)" };
  return gain && seconds ? { rate: (gain / seconds) * 3600, label: "Climb speed (average)" } : null;
}

function escHtml(text) {
  return String(text ?? "").replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");
}
