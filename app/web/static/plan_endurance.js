// "Estimated endurance capability" field of the new plan: share of MAS sustainable today over the race
// distance (app/fitness/endurance.py). Predicted by the server from the last weeks
// (volume, longest run, HR drift: same value as the Analysis tab); set by hand, it serves as the plan basis: starting race
// pace (current MAS × this share) and volume dosage. Set by hand, it stays as set once
// the plan is saved; otherwise the saved plan follows it.

let planEnduranceManual = ""; // "": predicted value; otherwise set % ("78.5")

function planEnduranceValue() {
  return planEnduranceManual;
}

function planEnduranceSet(value) {
  planEnduranceManual = value ? String(value) : "";
}

function planRenderEndurance(data) {
  const box = document.getElementById("plan-endurance-box");
  const e = data.endurance;
  const pct = (v) => String(Math.round(v * 1000) / 10);
  box.hidden = !e;
  // titles name the race distance: "Actual endurance capacity (for 42K)"
  const goal = { "5k": "5K", "10k": "10K", half: "21K", marathon: "42K" }[data.plan && data.plan.goal];
  const of = goal ? ` (for ${goal})` : "";
  document.getElementById("plan-endurance-title").textContent = `Actual endurance capacity${of}`;
  document.getElementById("plan-race-pct-title").textContent = `Targeted endurance capacity${of}`;
  document.getElementById("plan-race-pct").placeholder = e ? `auto (${pct(e.end_default)})` : "auto";
  if (!e) return;
  // a field like the others: empty = predicted value, shown as "auto (78.5)"
  const input = document.getElementById("plan-endurance");
  input.min = pct(e.min);
  input.max = pct(e.max);
  input.placeholder = `auto (${pct(e.predicted)})`;
  if (document.activeElement !== input) input.value = e.source === "set" ? pct(e.value) : "";
  box.title = [
    `Share of your MAS you could hold today over the distance. Target at the end of the plan: ${planPct(e.end)}` +
      (e.end_custom ? ` (set, ${planPct(e.end_default)} by default).` : "."),
    `Prediction ${planPct(e.predicted)}: ${e.factors.join("; ")}.`,
    "Empty: predicted value. The lower it is, the slower the race pace starts (current MAS × this share, up to the target pace in the specific block) and the more the target volume is raised.",
  ].join("\n");
}

function planEnduranceBind() {
  const input = document.getElementById("plan-endurance");
  input.addEventListener("change", () => {
    const v = input.value.trim();
    const n = parseFloat(v);
    planEnduranceSet(v && Number.isFinite(n) ? Math.min(+input.max || 100, Math.max(+input.min || 0, n)) : "");
    planSavePrefs();
    loadPlan();
  });
}
