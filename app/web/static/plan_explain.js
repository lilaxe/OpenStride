// Plan tab: collapsible "How is this plan computed?" panel. Only the synthesis of the data considered for
// the user (key figures, level and volume flows, starting point, steps with their inputs / outputs); rules, assumptions, sources, limits and
// glossary are in Help › Plan (index.html, plan_pipeline.js). Plan values are read from the payload.
// Uses el(), planFmtTime() from plan.js, PLAN_PIPELINE_STAGES, planPipelineIo(), planPipelineInit(),
// planPipelineGoto() from plan_pipeline.js (loaded after this file, called at render time only).

function planExplainNum(x, digits = 1) {
  if (x === null || x === undefined || Number.isNaN(x)) return "—";
  return String(Math.round(x * 10 ** digits) / 10 ** digits);
}

// Help-style card: title (+ chip), rows "label + text" (3rd element: "user" = your data bullet).
function planExplainCard(title, items, { chip = null, full = false } = {}) {
  const card = el("div", "help-card" + (full ? " help-card-full" : ""));
  if (title) {
    const h = el("h4", null, title);
    if (chip) h.appendChild(planExplainChip(chip));
    card.appendChild(h);
  }
  const rows = items.filter(Boolean);
  if (rows.length) {
    const ul = el("ul", "plan-explain-list");
    rows.forEach((item) => {
      const [label, text, kind] = Array.isArray(item) ? item : [null, item, null];
      const li = el("li", kind ? `pe-${kind}` : null);
      if (label) li.appendChild(el("strong", null, label + " "));
      li.appendChild(document.createTextNode(text));
      ul.appendChild(li);
    });
    card.appendChild(ul);
  }
  return card;
}

function planExplainChip(kind) {
  return kind === "user"
    ? el("span", "help-chip help-chip-user", "your data")
    : el("span", "help-chip help-chip-warn", "assumption");
}

// "From level to paces" and "from current volume to peak" diagram, with the plan values
// (same chips as the Help › Plan diagram).
function planExplainFlow(data) {
  const { plan } = data;
  const meta = plan.meta || {};
  const lvl = data.level || {};
  const n = planExplainNum;
  const node = (title, sub, key = false) => {
    const s = el("span", "help-node" + (key ? " help-node-key" : ""), title);
    s.appendChild(el("small", null, sub));
    return s;
  };
  const arrow = () => el("span", "help-arrow", "→");
  const wrap = el("div", "plan-explain-flows");
  const levelFlow = el("div", "help-flow");
  levelFlow.setAttribute("aria-label", "From level to paces");
  levelFlow.append(
    node(lvl.source === "entered MAS" ? "Entered MAS" : "Race time + fitness", lvl.race_label || "recent efficiency"), arrow(),
    node(`VDOT ${n(lvl.vdot ?? plan.vdot)}`, "level"), arrow(),
    node(`MAS ${n(lvl.mas ?? plan.mas)} km/h`, "maximal aerobic speed"), arrow(),
    node("Paces", data.target && data.target.seconds ? `→ goal ${planFmtTime(data.target.seconds)}` : "% of MAS"),
  );
  const volumeFlow = el("div", "help-flow");
  volumeFlow.setAttribute("aria-label", "From current volume to peak");
  volumeFlow.append(
    node(`${plan.start_km} km/wk`, "start (recent volume)"), arrow(),
    node(`${meta.peak_km ?? plan.peak_km} km/wk`, "peak"), arrow(),
    node(`taper ${meta.taper_weeks || "—"} wk`, "reduced volume, intensity kept"),
  );
  wrap.append(levelFlow, volumeFlow);
  return wrap;
}

// In brief: key figures of the plan and phase timeline (the detail is in the sections below).
// phase colours from the theme data colours (re-read at each render: they follow the colour set)
const PLAN_EXPLAIN_PHASE_COLORS = themedColors({ base: "blue", build: "green", specific: "amber", taper: "violet" });

function planExplainBrief(data) {
  const { plan } = data;
  const meta = plan.meta || {};
  const n = planExplainNum;
  const box = el("div", "plan-explain-brief");
  const chips = el("div", "help-chips");
  [
    `${plan.start_km} → ${meta.peak_km ?? plan.peak_km} km/wk`,
    meta.longest_long_run_km ? `max long run ${n(meta.longest_long_run_km)} km` : null,
    plan.goal === "marathon" && meta.mp_km_last10w != null ? `${meta.mp_km_last10w} km at MP (last 10 wk)` : null,
    plan.goal !== "marathon" && meta.race_pace_km != null ? `${meta.race_pace_km} km at race pace` : null,
    meta.taper_weeks ? `taper ${meta.taper_weeks} wk` : null,
    (meta.test_races || []).length ? `${meta.test_races.length} test race${meta.test_races.length > 1 ? "s" : ""}` : null,
  ].filter(Boolean).forEach((t) => chips.appendChild(el("span", "help-chip", t)));
  box.appendChild(chips);
  const phases = meta.phases || [];
  if (phases.length) {
    const bar = el("div", "plan-explain-phases");
    phases.forEach((p) => {
      const seg = el("span");
      seg.style.flex = p.weeks;
      seg.style.setProperty("--c", PLAN_EXPLAIN_PHASE_COLORS[p.phase] || "var(--text-faint)");
      seg.title = `${p.phase}: W${p.from_week}-W${p.to_week}`;
      seg.append(el("strong", null, p.phase), document.createTextNode(`W${p.from_week}-${p.to_week}`));
      bar.appendChild(seg);
    });
    box.appendChild(bar);
  }
  return box;
}

function planExplainInputs(data) {
  const { plan, history, fitness, recent, target } = data;
  const h = history || {};
  const block = h.prior_block;
  const n = planExplainNum;
  // volume and longest run before the plan (app.plan.service.start_point); older payloads: the live values
  const frozen = h.start_weekly_km != null;
  const items = [["Recent volume", `${n(frozen ? h.start_weekly_km : recent.weekly_km)} km/wk over the ` +
    `${frozen ? "4 weeks before the plan" : "last 4 weeks"} → plan starts at ${plan.start_km} km`, "user"]];
  const capacity = h.capacity_km ?? plan.capacity_km;
  if (capacity) {
    items.push(["Recoverable capacity", `${n(capacity)} km/wk` +
      (block ? `, from your best block (${n(block.mean_km)} km/wk over 8 wk, ${block.weeks_since ?? "?"} wk ago` +
        `${block.retention ? `, × ${n(block.retention, 2)} after the break` : ""})` : "") +
      ": fast build-up below it", "user"]);
  }
  const longest = h.start_longest_run_km ?? h.longest_recent_run_km ?? plan.longest_recent_run_km;
  items.push([h.start_longest_run_km != null ? "Longest run (30 d before the plan)" : "Longest run (30 d)",
    `${n(longest)} km: starting point of the long runs`, "user"]);
  const lvl = data.level;
  if (lvl) {
    items.push(["Level", `VDOT ${n(lvl.vdot)} = MAS ${n(lvl.mas)} km/h ` +
      `(${lvl.source === "entered MAS" ? "entered by you" : "from your race times and recent efficiency"})`, "user"]);
    if (lvl.race_share_pct != null) {
      items.push(["Level confidence", `${lvl.race_share_pct} % race time, ${100 - lvl.race_share_pct} % corrected by ${lvl.n_runs || 0} recent ` +
        "easy runs. A race time counts in full for 12 wk, ~1/3 at 6 months, ~1/10 at 1 year", "assume"]);
    }
  } else {
    items.push(["Easy run level", `VDOT ${n(plan.vdot)} (MAS ${n(plan.mas)} km/h)`, "user"]);
  }
  if (fitness && fitness.vdot) {
    items.push(["Recent speed", fitness.speed_vdot
      ? `VDOT ${n(fitness.speed_vdot)}: starting point of the quality workouts`
      : "no recent fast effort: quality starts at the most cautious level", "user"]);
  }
  if (target && target.seconds) {
    const end = plan.endurance_end ? ` at ${n(Math.round(plan.endurance_end * 1000) / 10)} % of MAS` : "";
    items.push(["Target time", `${planFmtTime(target.seconds)}${target.vdot ? ` (target MAS ${n(plan.target_mas)} km/h)` : ""}: ` +
      `run${end} at the end of the prep; quality paces rise towards it, no faster than a plausible progression`, "user"]);
  }
  const ramp = plan.pace_ramp;
  if (ramp && ramp.plausible_vdot != null && ramp.gap_vdot > 0) {
    items.push(["Gap to close", `plausible VDOT on race day ${n(ramp.plausible_vdot)} for ${n(ramp.target_vdot)} targeted: ` +
      "quality calibrated on the plausible progression" +
      (ramp.dose > 0 && plan.level_vdot ? "; more race pace in short blocks" : ""), "assume"]);
  }
  if (plan.endurance_now != null) {
    const e = data.endurance || {};
    items.push(["Starting endurance", `${n(Math.round(plan.endurance_now * 1000) / 10)} % of MAS sustainable over the distance ` +
      `(${e.source === "set" ? "set by you" : "predicted"}): starting race pace, and peak volume raised if the gap is large`,
      e.source === "set" ? "user" : "assume"]);
  }
  return planExplainCard(null, items.filter((it) => it[2] === "user"), { full: true });
}

// Steps of the computation as a small flow: one box per stage with its inputs / outputs (same data as the
// Help › Plan flowchart, PLAN_PIPELINE_STAGES in plan_pipeline.js); a click opens the stage block in Help.
function planExplainSteps() {
  const flow = el("div", "plan-explain-steps");
  PLAN_PIPELINE_STAGES.forEach((stage, i) => {
    if (i) flow.appendChild(el("span", "help-arrow", "→"));
    const box = el("button", "pe-step");
    box.type = "button";
    box.title = "Open this stage in Help › Plan";
    const head = el("span", "pe-step-head");
    head.append(el("span", "pp-num", String(i + 1)), el("strong", null, stage.name));
    box.append(head, planPipelineIo(stage));
    box.addEventListener("click", () => planExplainOpenHelp(`pp-stage-${i + 1}`));
    flow.appendChild(box);
  });
  return flow;
}

// Help tab, Plan section open, scrolled to `id` (a stage block, or the title of the section)
function planExplainOpenHelp(id) {
  const btn = document.querySelector('.tab-btn[data-tab="info"]');
  if (btn) btn.click();
  const title = document.getElementById("help-plan-pipeline-title");
  const section = title && title.closest("details.help-section");
  if (section) section.open = true; // builds the flowchart (plan_pipeline.js, on toggle)
  if (id && typeof planPipelineInit === "function") {
    planPipelineInit();
    planPipelineGoto(id);
  } else if (title) {
    title.scrollIntoView({ behavior: "smooth", block: "start" });
  }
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
    planExplainOpenHelp(null);
  });
  return a;
}

function planRenderExplain(data) {
  const box = document.getElementById("plan-explain");
  const wasOpen = box.querySelector("details")?.open || false;
  box.replaceChildren();
  box.hidden = !data.plan || data.plan.maintenance;
  if (box.hidden) return;
  // own tile under "Week by week", collapsed by default; four sections
  const details = el("details", "plan-explain");
  details.open = wasOpen;
  const summary = el("summary", "plan-explain-summary", "How is this plan computed?");
  summary.appendChild(planExplainHelpLink());
  details.appendChild(summary);
  const section = (title, ...content) => {
    const s = el("section", "plan-explain-section");
    s.appendChild(el("h4", "plan-explain-head", title));
    s.append(...content);
    details.appendChild(s);
  };
  section("General info", planPointsList(data.plan)); // plan.js: key points of this plan
  section("Structure", planExplainBrief(data), planExplainFlow(data));
  section("Your starting point", planExplainInputs(data));
  section("Steps: inputs → outputs", planExplainSteps());
  box.appendChild(details);
}
