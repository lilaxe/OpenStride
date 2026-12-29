// History of a predicted time (window opened by a click on a time of "Today's prediction", dashboard.js): estimated time as a
// solid line, fast and cautious dashed, over the period of the tab, on the days of the VO2max curve (coach.js).

const PH_STEPS = [5, 10, 20, 30, 60, 120, 300, 600, 1200, 1800, 3600]; // seconds between two lines of the grid
const PH_LINES = [["low_s", "Fast"], ["mid_s", "Estimated"], ["high_s", "Cautious"]]; // order of the table
const phDay = (iso) => fmtDate(new Date(`${iso}T00:00:00`)); // local day
let phChart = null;
let phRequest = 0;

async function phOpen(key) {
  const dialog = document.getElementById("prediction-dialog");
  const note = document.getElementById("ph-note");
  const id = ++phRequest;
  phClear();
  note.textContent = "Loading…";
  if (!dialog.open) dialog.showModal();
  let data = null;
  try {
    const res = await fetch(`/api/fitness/prediction/history?weeks=${coachWeeks}`);
    if (res.ok) data = await res.json();
  } catch (e) { /* server stopped: said below */ }
  if (id !== phRequest || !dialog.open) return; // closed or asked again in the meantime
  note.textContent = data ? "" : "History unavailable. Close this window and try again.";
  if (data) phShow(data, key);
}

function phClear() {
  if (phChart) phChart.destroy();
  phChart = null;
  document.getElementById("ph-distances").replaceChildren();
}

// Buttons of the distances, the chosen one drawn
function phShow(data, key) {
  phClear();
  document.getElementById("ph-distances").replaceChildren(...data.races.map((r) => {
    const button = el("button", `mode-btn${r.key === key ? " active" : ""}`, r.label);
    button.type = "button";
    button.setAttribute("aria-pressed", String(r.key === key));
    button.addEventListener("click", () => {
      phShow(data, r.key);
      document.querySelector("#ph-distances .active").focus();
    });
    return button;
  }));
  phDraw(data.dates, data.races.find((r) => r.key === key));
}

function phDraw(dates, race) {
  const range = chartNiceRange(PH_LINES.flatMap(([k]) => race[k]), 2, PH_STEPS);
  const line = ([k, label]) => {
    const main = k === "mid_s";
    const style = chartLineStyle(main ? THEME.green : THEME.text, race[k],
      { fill: main, lastPoint: main, isolatedPoints: true, width: main ? 2 : 1.5 });
    return { ...style, label, spanGaps: false, ...(main ? {} : { borderDash: [4, 4] }) };
  };
  const canvas = document.getElementById("chart-prediction");
  const first = race.mid_s.findIndex((s) => s != null); // the period may start before the first known level
  canvas.setAttribute("aria-label", `${race.label}: ${fmtClock(race.mid_s.at(-1))} estimated today, ${fmtClock(race.mid_s[first])} on ${phDay(dates[first])}`);
  phChart = new Chart(canvas, {
    data: { labels: chartWeekLabels(dates), datasets: PH_LINES.map(line) },
    options: chartStyleScales({
      responsive: true,
      maintainAspectRatio: false,
      interaction: { mode: "index", intersect: false },
      scales: {
        x: { ticks: { color: THEME.text, maxTicksLimit: 8, maxRotation: 0 }, grid: { display: false } },
        // faster = higher, as every pace chart
        y: { reverse: true, min: range.min, max: range.max, ticks: { color: THEME.text, stepSize: range.step, callback: (v) => fmtClock(v) }, grid: { color: THEME.grid } },
      },
      plugins: {
        legend: { display: false },
        tooltip: { callbacks: {
          title: ([item]) => phDay(dates[item.dataIndex]),
          label: (c) => `${c.dataset.label} ${fmtClock(c.raw)} (${fmtClock(c.raw / race.distance_km)}/km)`,
        } },
      },
    }),
  });
}

document.getElementById("prediction-dialog").addEventListener("close", phClear);
document.getElementById("prediction-dialog").addEventListener("click", (e) => { if (e.target === e.currentTarget && e.detail < 2) e.currentTarget.close(); });
document.getElementById("ph-close").addEventListener("click", () => document.getElementById("prediction-dialog").close());
