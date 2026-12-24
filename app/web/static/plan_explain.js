// Plan tab: "How this plan is computed", the Help › Plan with the values of this plan: same flowchart (plan_pipeline.js),
// then the first two stages, whose figures belong to the runner and to the plan. Rules, assumptions, sources, limits and
// glossary are in the Help alone (index.html, plan_pipeline.js). Values are read from the payload.
// Uses el(), planFmtTime(), planPointsList() from plan.js, called at render time only.

function planExplainNum(x, digits = 1) {
  if (x === null || x === undefined || Number.isNaN(x)) return "—";
  return String(Math.round(x * 10 ** digits) / 10 ** digits);
}

// Tile of Help › Plan: figure, then what it is
function planExplainFact(figure, text) {
  const fact = el("div", "pp-fact");
  fact.append(el("b", null, together(figure)), el("span", null, together(text)));
  return fact;
}

function planExplainFacts(facts) {
  const box = el("div", "pp-facts");
  facts.filter(Boolean).forEach(([figure, text]) => box.appendChild(planExplainFact(figure, text)));
  return box;
}

// phase colours from the theme data colours (re-read at each render: they follow the colour set)
const PLAN_EXPLAIN_PHASE_COLORS = themedColors({ base: "blue", build: "green", specific: "amber", taper: "violet" });

function planExplainPhases(phases) {
  const bar = el("div", "help-phases");
  phases.forEach((p) => {
    const seg = el("span");
    seg.style.flex = p.weeks;
    seg.style.setProperty("--c", PLAN_EXPLAIN_PHASE_COLORS[p.phase] || "var(--text-faint)");
    seg.append(el("strong", null, p.phase[0].toUpperCase() + p.phase.slice(1)), `W${p.from_week}-${p.to_week}`);
    bar.appendChild(seg);
  });
  return bar;
}

// Stage 1 with the figures of this plan
function planExplainMacro({ plan }) {
  const meta = plan.meta || {};
  const n = planExplainNum;
  const unit = meta.volume_unit || "km"; // km-effort for a trail plan
  const tests = (meta.test_races || []).length;
  return planExplainFacts([
    [`${plan.start_km} → ${meta.peak_km ?? plan.peak_km} ${unit}`, "a week, from the start to the peak"],
    meta.longest_effort_km ? [`${n(meta.longest_effort_km)} km-effort`, "the longest long run"]
      : meta.longest_long_run_km && [`${n(meta.longest_long_run_km)} km`, "the longest long run"],
    plan.goal === "marathon" && meta.mp_km_last10w != null && [`${meta.mp_km_last10w} km`, "at marathon pace over the last 10 weeks"],
    plan.goal !== "marathon" && meta.race_pace_km != null && [`${meta.race_pace_km} km`, "at race pace"],
    meta.taper_weeks && [`${meta.taper_weeks} week${meta.taper_weeks > 1 ? "s" : ""}`, "of taper: less volume, same intensity"],
    tests && [`${tests} race${tests > 1 ? "s" : ""}`, "before the goal, as tests"],
  ]);
}

// Volume and longest run before the plan (app.plan.service.start_point); older payloads: the live values.
// trail: the same figures in km-effort (km + D+ / 100)
function planExplainBase(h, trail, recent, plan) {
  const frozen = h.start_weekly_km != null;
  const own = trail || h;
  return {
    frozen, block: own.prior_block, capacity: own.capacity_km ?? plan.capacity_km,
    weekly: trail ? (frozen ? h.start_weekly_effort_km : recent.weekly_effort_km) : (frozen ? h.start_weekly_km : recent.weekly_km),
    longest: trail ? h.start_longest_effort_km ?? trail.longest_recent_run_km
      : h.start_longest_run_km ?? h.longest_recent_run_km ?? plan.longest_recent_run_km,
  };
}

function planExplainCapacity(capacity, block, unit) {
  const n = planExplainNum;
  const best = block ? `, from your best 8 weeks (${n(block.mean_km)}), ${block.weeks_since ?? "?"} weeks ago`
    + `${block.retention ? `, × ${n(block.retention, 2)} after the break` : ""}` : "";
  return capacity && [`${n(capacity)} ${unit}`, `a week of capacity${best}: fast build-up below it`];
}

// Level of the runner and recent speed: one or two facts
function planExplainLevel(data) {
  const { plan, fitness } = data;
  const n = planExplainNum;
  const lvl = data.level || { vdot: plan.vdot, mas: plan.mas };
  const source = lvl.source === "entered MAS" ? "entered by you"
    : lvl.race_label ? "from your race times and recent efficiency" : lvl.source ? `read on your ${lvl.source}: pace and heart rate` : "from your easy runs";
  const speed = fitness && fitness.vdot;
  return [
    [`VDOT ${n(lvl.vdot)}`, `your level, a MAS of ${n(lvl.mas)} km/h, ${source}${speed && fitness.runs ? "; recent speed included" : ""}`],
    speed && !fitness.runs && (fitness.speed_vdot ? [`VDOT ${n(fitness.speed_vdot)}`, "recent speed: where the quality workouts start"]
      : ["No fast effort", "recently: quality workouts start at the most cautious level"]),
  ];
}

// Target time and share of MAS held, when they are set
function planExplainTarget({ plan, target, endurance }) {
  const n = planExplainNum;
  const pct = (x) => n(Math.round(x * 1000) / 10);
  const end = plan.endurance_end ? ` at ${pct(plan.endurance_end)} % of MAS` : "";
  return [
    target && target.seconds && [planFmtTime(target.seconds), `target time${target.vdot ? ` (MAS of ${n(plan.target_mas)} km/h)` : ""}, run${end} ` +
      "at the end; the paces rise towards it, no faster than a plausible progression"],
    plan.endurance_now != null && (endurance || {}).source === "set" && [`${pct(plan.endurance_now)} %`,
      "of MAS held over the distance, set by you: the first race pace"],
  ];
}

// Stage 0 with your data
function planExplainStart(data) {
  const { plan, recent } = data;
  const h = data.history || {};
  const trail = (plan.meta || {}).volume_unit === "km-effort" && h.effort;
  const unit = trail ? "km-effort" : "km";
  const n = planExplainNum;
  const { frozen, weekly, block, capacity, longest } = planExplainBase(h, trail, recent, plan);
  return planExplainFacts([
    [`${n(weekly)} ${unit}`, `a week over the ${frozen ? "4 weeks before the plan" : "last 4 weeks"}: it starts at ${plan.start_km} ${unit}`],
    planExplainCapacity(capacity, block, unit),
    [`${n(longest)} ${unit}`, `longest run of the 30 days${h.start_longest_run_km != null ? " before the plan" : ""}: where the long runs start`],
    ...planExplainLevel(data),
    ...planExplainTarget(data),
  ]);
}

// "See help" button (top right of the tile): opens the Help tab on Plan › How the plan is computed
// (rules, assumptions, sources, limits, glossary)
function planExplainHelpLink() {
  const a = el("button", "wk-secondary plan-explain-help", "See help");
  a.type = "button";
  a.title = "Complete explanations: rules, assumptions, sources, limits, glossary";
  a.addEventListener("click", (e) => {
    e.preventDefault(); // inside the <summary>: does not fold / unfold the tile
    e.stopPropagation();
    helpOpen("help-plan-pipeline-title");
  });
  return a;
}

function planRenderExplain(data) {
  const box = document.getElementById("plan-explain");
  const wasOpen = box.querySelector("details")?.open || false;
  box.replaceChildren();
  box.hidden = !data.plan || data.plan.maintenance;
  if (box.hidden) return;
  // own tile under "Week by week", collapsed by default
  const details = el("details", "plan-explain");
  details.open = wasOpen;
  const summary = el("summary", "plan-explain-summary", "How this plan is computed");
  summary.appendChild(planExplainHelpLink());
  const chart = el("div", "pp");
  planRenderPipeline(chart, { trail: (data.plan.meta || {}).volume_unit === "km-effort", open: helpOpen }); // plan_pipeline.js
  details.append(summary, planPointsList(data.plan), chart); // plan.js: key points of this plan
  // title, question and tiles of a stage of the Help, with the values of this plan
  const stage = (num, title, sub, question, id, ...content) => {
    const s = el("section", "plan-explain-section");
    const h = el("h4", "plan-explain-head");
    h.append(el("span", "pp-num", num), title, el("small", null, sub), helpLink("All the rules", id));
    s.append(h, el("p", "pp-q", question), ...content);
    details.appendChild(s);
  };
  stage("0", "Your starting point", "what the plan knew before stage 1", "What did the plan know about you before it started?", "pp-start", planExplainStart(data));
  stage("1", "Macro phases", "phases and volume of this plan", "How many weeks of each phase, and how does the weekly volume rise?", "pp-stage-1",
    planExplainPhases((data.plan.meta || {}).phases || []), planExplainMacro(data));
  box.appendChild(details);
}
