// Glossary hints outside Help > Plan: in the text of the other Help sections and of each tab, the first use
// of a glossary term (PLAN_PIPELINE_GLOSSARY) is underlined; hovering it shows the definition (bubble of
// tooltip.js), a click goes to the Glossary. Titles, controls and bubbles are left alone, and the Sources: an underlined name there is a link. Work is done once
// per block, when it is first shown (section opened, tab visited), never at page load.

const TERM_HINT_SKIP = new Set(["help-plan-section", "help-glossary-section", "help-tests-section", "help-sources-section"]);

let termHintRegexes = null;

function termHintApply(root) {
  if (!root || root.dataset.termHints) return;
  root.dataset.termHints = "1";
  const run = () => {
    termHintRegexes = termHintRegexes || planPipelineHintRegexes();
    planPipelineHint(root, termHintRegexes);
  };
  if ("requestIdleCallback" in window) requestIdleCallback(run, { timeout: 1500 });
  else setTimeout(run, 0);
}

document.querySelectorAll("details.help-section").forEach((section) => {
  if (TERM_HINT_SKIP.has(section.id) || section.querySelector("#help-plan-pipeline")) return;
  const hint = () => { if (section.open) { section.removeEventListener("toggle", hint); termHintApply(section); } };
  if (section.open) hint();
  else section.addEventListener("toggle", hint);
});

// Tabs: the Help is handled by its sections above
document.querySelectorAll(".tab-btn").forEach((btn) => {
  const tab = btn.dataset.tab;
  if (tab === "info" || tab === "activities") return; // Database: data only, nothing to define
  btn.addEventListener("click", () => termHintApply(document.getElementById(`tab-${tab}`)));
});
termHintApply(document.getElementById("tab-dashboard"));
