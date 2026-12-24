// Plan tab: interruption mode (2.0.0, V2-5.5; app/plan/interruption.py). A break without running (injury, illness,
// other): the runs become cross-training of the activities tolerated, the volume restarts on a ramp, and the update
// preview shows the goal decision before anything is applied. Saved on "Save"; the plans change at their next update.
// Uses el(), planDate(), loadPlan(), planLastData from plan.js.
let planInterruptionState = null; // { interruption, causes, modes: [{key, label, climbs}] }

const PLAN_INTERRUPTION_NOTES = {
  keep: "The category minimum is reachable before the taper.",
  finish: "Conservative pacing, at least 15 % margin on the cut-off.",
  finish_or_shorter: "Finish goal (conservative pacing, at least 15 % margin on the cut-off), or the shorter course of the same event.",
  shorter: "The shorter course of the same event, or a later race.",
};

async function planLoadInterruption() {
  const res = await fetch("/api/plan/interruption");
  if (!res.ok) return;
  planInterruptionState = await res.json();
  planFillInterruption();
}

function planFillInterruption() {
  const st = planInterruptionState;
  const it = st.interruption;
  const cause = document.getElementById("int-cause");
  if (!cause.options.length) {
    st.causes.forEach((c) => cause.appendChild(new Option(c.charAt(0).toUpperCase() + c.slice(1), c)));
  }
  const box = document.getElementById("int-modes");
  box.replaceChildren();
  st.modes.forEach((m) => {
    const label = el("label", "plan-check");
    const input = el("input");
    Object.assign(input, { type: "checkbox", value: m.key, checked: Boolean(it && it.allowed.includes(m.key)) });
    label.append(input, ` ${m.label}`);
    if (m.climbs) label.title = "Counts in the vertical channel (D+)";
    box.appendChild(label);
  });
  document.getElementById("int-start").value = it ? it.start : "";
  document.getElementById("int-end").value = it && it.end ? it.end : "";
  document.getElementById("int-days").value = (it && it.expected_days) || "";
  planSyncExpectedDays();
  cause.value = it ? it.cause : "injury";
  document.getElementById("int-clear").hidden = !it;
  const fmt = (iso) => planDate(iso, { day: "2-digit", month: "2-digit" });
  document.getElementById("plan-interruption-status").textContent = it
    ? `${it.cause} · from ${fmt(it.start)}${it.end ? ` to ${fmt(it.end)}` : it.expected_days ? `, about ${it.expected_days} days` : " (open-ended)"}`
    : "none declared";
  if (it) document.getElementById("plan-interruption-box").open = true;
}

async function planSendInterruption(method, body) {
  const msg = document.getElementById("int-error");
  const res = await fetch("/api/plan/interruption", {
    method,
    headers: body ? { "Content-Type": "application/json" } : undefined,
    body: body ? JSON.stringify(body) : undefined,
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({}));
    msg.textContent = `Not saved: ${err.detail || res.status}`;
    msg.hidden = false;
    return;
  }
  msg.hidden = true;
  planInterruptionState = await res.json();
  planFillInterruption();
  await loadPlan(); // the draft plan follows at once; a saved plan flags the pending update
  const pending = document.getElementById("int-pending");
  if (!pending.hidden) pending.scrollIntoView({ behavior: "smooth", block: "nearest" }); // the notice of the tab pushed it down
}

// "Expected days" only applies to an open-ended break
function planSyncExpectedDays() {
  document.getElementById("int-days-box").hidden = Boolean(document.getElementById("int-end").value);
}
document.getElementById("int-end").addEventListener("change", planSyncExpectedDays);

// Decision text (goal proposal) of a plan payload `interruption` block, used by the card and the update preview.
function planInterruptionDecision(block) {
  const box = el("div", "plan-interruption-decision");
  const d = block.decision;
  box.appendChild(el("p", "plan-interruption-line", `Interruption from ${planDate(block.start, { day: "2-digit", month: "2-digit" })} to `
    + `${planDate(block.end, { day: "2-digit", month: "2-digit" })}${block.open_ended ? ` (open-ended: ${block.declared.expected_days || 14} days from today, extended at each update)` : ""}: `
    + `cross-training instead of runs, then ${block.ramp.weeks} weeks of return from ${Math.round(block.ramp.start_share * 100)} % of the volume`
    + `${block.easy_days ? `, the first ${block.easy_days} days without fast running` : ""}.`));
  if (!d) return box;
  const head = el("p", "plan-interruption-line");
  head.append(el("strong", null, `Goal: ${d.title}. `), document.createTextNode(PLAN_INTERRUPTION_NOTES[d.outcome]));
  box.appendChild(head);
  const f = d.facts;
  box.appendChild(el("p", "load-note", `D−${f.days_to_race} at the start, break of ${f.break_days} days, taper ${f.taper_days} days; `
    + `category ${f.category} asks ${f.minimum.hours_per_week} h/week for ${f.minimum.weeks} weeks (about ${f.weeks_at_minimum} reachable) `
    + `and a week at 50 % of the race D+ (${f.vertical_ready ? "reachable" : "out of reach"}); ${f.prior_weeks || 0} week(s) at that volume already run before the break. A proposal: the goal stays yours to change in Calendar.`));
  return box;
}

// A saved plan has the break at its next update only: said where it is entered, the notice of the tab being far above.
function planInterruptionPending(saved) {
  const box = document.getElementById("int-pending");
  const change = saved && saved.interruption_change;
  box.hidden = !change;
  if (!change) return;
  const update = el("button", "plan-action-btn", "Update…");
  update.type = "button";
  update.addEventListener("click", () => {
    planUpdateMenu("runs"); // plan_edit.js: panel at the top of the tab
    document.getElementById("plan-update-panel").scrollIntoView({ behavior: "smooth", block: "center" });
  });
  const declared = planInterruptionState && planInterruptionState.interruption;
  box.replaceChildren(el("span", null, declared ? "Saved, not in the plan yet." : "Cleared, still in the plan."), update);
}

function planRenderInterruption(data) {
  planInterruptionPending(data.saved);
  const box = document.getElementById("int-decision");
  const block = data.plan && data.plan.interruption;
  box.hidden = !block;
  if (block) box.replaceChildren(...planInterruptionDecision(block).childNodes);
}

document.getElementById("plan-interruption-form").addEventListener("submit", (e) => {
  e.preventDefault();
  const allowed = [...document.querySelectorAll("#int-modes input:checked")].map((i) => i.value);
  planSendInterruption("PUT", {
    start: document.getElementById("int-start").value,
    end: document.getElementById("int-end").value || null,
    expected_days: document.getElementById("int-end").value ? null : Number(document.getElementById("int-days").value) || null,
    cause: document.getElementById("int-cause").value,
    allowed,
  });
});
document.getElementById("int-clear").addEventListener("click", () => planSendInterruption("DELETE"));
planLoadInterruption();
