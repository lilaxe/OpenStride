// Links from the interface to the passage of the Help that explains it. One attribute, data-help="<id in Help>":
//   - on an ⓘ (.info): its bubble ends with "Read more in Help ▸" (added when the bubble opens);
//   - on any other element: a visible link (helpLink), or a static <a class="help-go"> of index.html.
// Loaded before the scripts that build bubbles; every id is checked by tests/ui/test_help_links.py.

// Opens the Help tab on a passage, its folded blocks open
function helpOpen(id) {
  const target = document.getElementById(id);
  if (!target) return;
  document.querySelectorAll("dialog[open]").forEach((d) => d.close()); // a workout window would stay over the Help
  document.querySelector('.tab-btn[data-tab="info"]').click();
  if (planPipelineSection.contains(target)) planPipelineInit(); // plan_pipeline.js: the flowchart is above the target
  helpReveal(target); // plan_pipeline.js
  // the blocks just opened are laid out: exact position, without crossing the whole page
  requestAnimationFrame(() => requestAnimationFrame(() => target.scrollIntoView({ behavior: "instant", block: "start" })));
}

function helpLink(text, id) {
  const a = document.createElement("a");
  a.className = "help-go";
  a.href = `#${id}`;
  a.dataset.help = id;
  a.textContent = text;
  return a;
}

// Gives an ⓘ its passage of the Help; returns the ⓘ
function helpOn(info, id) {
  info.dataset.help = id;
  return info;
}

["mouseover", "focusin"].forEach((type) => document.addEventListener(type, (e) => {
  const info = e.target.closest && e.target.closest(".info[data-help]");
  const bubble = info && info.querySelector(".info-bubble");
  if (!bubble || bubble.querySelector(":scope > .help-go")) return;
  bubble.appendChild(helpLink("Read more in Help", info.dataset.help));
}, true)); // before tooltip.js, which places the bubble by its size

// Capture: a link inside a <summary> or a sortable header does not fold or sort it
document.addEventListener("click", (e) => {
  const a = e.target.closest && e.target.closest("a.help-go[data-help]");
  if (!a) return;
  e.preventDefault();
  e.stopPropagation();
  a.blur();
  ibUnpin(); // tooltip.js
  helpOpen(a.dataset.help);
}, true);
