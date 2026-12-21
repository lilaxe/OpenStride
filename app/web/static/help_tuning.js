// Help: values changed in the Tuning tab are shown next to the default quoted in the text.
//  - [data-tune="<parameter>"] (+ data-goal, data-fmt): the default stays, "updated: X" follows it;
//  - .help-range[data-zone]: outline of the updated pace zone over the bar, and its range in the label.
// Applied each time the Help is opened. `el()` is defined in performance.js (loaded before).

const HELP_TUNE_FORMATS = {
  pct: (v) => `${Math.round(v * 1000) / 10} %`, // 0.12 -> 12 %
  over: (v) => `${Math.round((v - 1) * 1000) / 10} %`, // 1.12 -> 12 %
  weeks: (v) => `${v} weeks`,
  km: (v) => `${v} km`,
  less: (v) => `−${Math.round((1 - v) * 1000) / 10} %`, // 0.8 -> −20 %
  gh: (v) => `${v} g`,
};

function helpTuneValue(param, goal) {
  return goal ? [param.value[goal], param.default[goal]] : [param.value, param.default];
}

function helpTuningApply(tuning) {
  const byKey = Object.fromEntries(tuning.params.map((p) => [p.key, p]));
  document.querySelectorAll(".help-updated").forEach((node) => node.remove());
  document.querySelectorAll("[data-tune]").forEach((node) => {
    const param = byKey[node.dataset.tune];
    if (!param) return;
    node.title = `Adjustable in Tuning: ${param.label}`;
    const [value, def] = helpTuneValue(param, node.dataset.goal);
    if (value === def) return;
    const format = HELP_TUNE_FORMATS[node.dataset.fmt] || String;
    const badge = el("span", "help-updated", `updated: ${format(value)}`);
    badge.title = `Default ${format(def)}, changed in Tuning`;
    node.after(badge);
  });
  const zones = Object.fromEntries(tuning.zones.zones.map((z) => [z.key, z]));
  document.querySelectorAll(".help-range[data-zone]").forEach((row) => {
    const zone = zones[row.dataset.zone];
    const label = row.querySelector("b");
    row.classList.remove("is-tuned");
    label.querySelectorAll(".help-updated").forEach((node) => node.remove());
    if (!zone) return;
    const changed = zone.value.some((v, i) => Math.round(v * 10000) !== Math.round(zone.default[i] * 10000));
    if (!changed) return;
    const [lo, hi] = zone.value.map((v) => Math.round(v * 1000) / 10);
    row.style.setProperty("--a2", lo);
    row.style.setProperty("--b2", hi);
    row.classList.add("is-tuned");
    label.append(el("span", "help-updated", `updated: ${lo}-${hi}`));
  });
}

async function helpTuningRefresh() {
  try {
    const res = await fetch("/api/tuning");
    if (res.ok) helpTuningApply(await res.json());
  } catch (err) { /* offline: the defaults stay */ }
}

document.querySelector('.tab-btn[data-tab="info"]').addEventListener("click", helpTuningRefresh);
if (document.getElementById("tab-info") && !document.getElementById("tab-info").hidden) helpTuningRefresh();
