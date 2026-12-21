// Plan tab: intensity distribution (app/plan/intensity.py, payload plan.meta.intensity).
// - card on the key figures row (100 % bar, % per family, km and marathon pace guide on hover);
// - bars of the weekly chart stacked by family;
// - "Intensity distribution" section of the "How this plan is computed" panel.
// Colours: those of the Analysis tab zones (Z2 green, Z3 blue, Z4 amber, Z5 red).
// Text sources: research notes, marathon sub-3 (elite coaches and science Q2, French literature:
// Denis Riche) and half marathon / 10 km (methods and science: distribution of quality workouts per phase, inference from the notes).
// Uses el() and THEME.

const PLAN_INTENSITY = {
  easy: { label: "Endurance", get color() { return THEME.green; }, hint: "easy runs, long runs, warm-ups, recoveries" },
  race: { label: "Race pace", get color() { return THEME.blue; }, hint: "pace of the goal race (marathon: also MP − 6 s/km, fartlek)" },
  threshold: { label: "Threshold", get color() { return THEME.amber; }, hint: "sub-threshold, threshold, other paces between easy and race pace" },
  speed: { label: "MAS / speed", get color() { return THEME.red; }, hint: "paces faster than race pace, VO2max, repetitions, hills" },
};

function planIntensityNum(v) {
  return String(v);
}

// Reading of the figures for the marathon: share of MAS and of threshold held at marathon pace.
function planIntensityMarathonNote(mix) {
  if (!mix.mp_pct_mas) return "";
  const who = mix.mp_from_target ? "of the target time" : "of your current level";
  return `Marathon pace ${who}: ${planIntensityNum(mix.mp_kmh)} km/h, i.e. ${mix.mp_pct_mas} % of MAS ` +
    `(${planIntensityNum(mix.mp_mas)} km/h) and ${mix.mp_pct_threshold} % of threshold speed.`;
}

// Card on the key figures row: 100 % bar per family, % in the legend, km on hover.
function planRenderIntensity(plan) {
  const box = document.getElementById("plan-intensity");
  const mix = plan.meta && plan.meta.intensity;
  box.replaceChildren();
  box.hidden = !mix || !mix.total_km;
  if (box.hidden) return;
  const groups = mix.groups.filter((g) => g.km > 0);
  box.title = [`${mix.total_km} km of running planned.`, planIntensityMarathonNote(mix)].filter(Boolean).join(" ");
  box.appendChild(el("span", "plan-intensity-title", "Intensity distribution"));
  const bar = el("div", "zone-bar plan-intensity-bar");
  bar.setAttribute("role", "img");
  bar.setAttribute("aria-label", groups.map((g) => `${PLAN_INTENSITY[g.key].label} ${planIntensityNum(g.pct)} %`).join(", "));
  groups.forEach((g) => {
    const seg = el("div", "zone-bar-segment");
    seg.style.width = `${g.pct}%`;
    seg.style.background = PLAN_INTENSITY[g.key].color;
    seg.title = `${PLAN_INTENSITY[g.key].label}: ${g.km} km (${planIntensityNum(g.pct)} %) — ${PLAN_INTENSITY[g.key].hint}`;
    bar.appendChild(seg);
  });
  box.appendChild(bar);
  const legend = el("div", "plan-intensity-legend");
  groups.forEach((g) => {
    const item = el("span", "plan-intensity-item");
    item.title = `${g.km} km — ${PLAN_INTENSITY[g.key].hint}`;
    const sw = el("i");
    sw.style.background = PLAN_INTENSITY[g.key].color;
    item.appendChild(sw);
    item.appendChild(el("span", null, PLAN_INTENSITY[g.key].label));
    item.appendChild(el("strong", null, `${planIntensityNum(g.pct)} %`));
    legend.appendChild(item);
  });
  box.appendChild(legend);
}

// Stacked datasets of the weekly chart; null if the payload has no distribution.
function planIntensityDatasets(plan) {
  const mix = plan.meta && plan.meta.intensity;
  if (!mix || !mix.weeks || mix.weeks.length !== plan.weeks.length) return null;
  return Object.entries(PLAN_INTENSITY).map(([key, g]) => ({
    type: "bar",
    key, // family: the dates of its workouts are in mix.weeks[i].dates[key] (click on a bar, plan.js)
    label: g.label,
    data: mix.weeks.map((w) => w[key]),
    backgroundColor: plan.weeks.map((w) => planWeekBar(g.color, w, "88")), // plan.js
    borderColor: THEME.surface,
    borderWidth: { top: 1 },
    stack: "km",
  }));
}
