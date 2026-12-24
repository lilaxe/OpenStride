// Help: search bar. Finds a term in every Help section (titles, key figures, rules, tables, glossary) and says
// where it is explained; a click opens the folded blocks above the passage and scrolls to it.
// French terms of Help > Language also work ("VMA" finds MAS). The index is built at the first use, not at load.
// `el()`: performance.js; `helpReveal()`, `planPipelineInit()`, `planRenderGlossary()`: plan_pipeline.js.

const HELP_SEARCH_MAX = 12;
const HELP_SEARCH_LEAVES = "li, p, tr, .pp-fact, .help-chip, .help-tldr-v, .help-formula, h4";

// Lower case without accents, same length as the text (positions stay valid for the highlight)
function helpSearchNorm(text) {
  return text.replace(/[\u00c0-\u017f]/g, (c) => c.normalize("NFD")[0]).toLowerCase();
}

// Rows [English, French] of Help > Language -> pairs [French spelling, English term]. "A / B" rows are paired
// piece by piece; the text in brackets is a spelling too.
function helpSearchPairs(rows) {
  const pairs = [];
  rows.forEach(([en, fr]) => {
    const ens = en.replace(/\([^)]*\)/g, "").split("/").map((t) => t.trim().replace(/\.$/, "")).filter(Boolean);
    const frs = fr.replace(/\([^)]*\)/g, "").split("/").map((t) => t.trim()).filter(Boolean);
    frs.forEach((f, i) => (ens.length === frs.length ? [ens[i]] : ens).forEach((e) => pairs.push([helpSearchNorm(f), helpSearchNorm(e)])));
    const inside = /\(([^)]*)\)/.exec(fr);
    if (inside) pairs.push([helpSearchNorm(inside[1]), helpSearchNorm(ens[0])]);
  });
  return pairs;
}

// The query itself, then the English terms of the French spellings it begins
function helpSearchQueries(query, pairs) {
  const q = helpSearchNorm(query).trim();
  if (q.length < 2) return [];
  return [...new Set([q, ...pairs.filter(([fr]) => fr.startsWith(q)).map(([, en]) => en)])];
}

// Every word of the query, each at the start of a word ("mas" does not find "thomas")
function helpSearchRegexes(q) {
  return q.split(/\s+/).map((w) => new RegExp(`(?<![a-z0-9])${w.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")}`));
}

// Words of a question that say nothing of its subject
const HELP_SEARCH_STOP = new Set(("a an the i my me it its is am are was be do does did not no to of in on for from with by at and or can how what why "
  + "when where which who should this that there if so too un une le la les l d de du des je j mon ma mes ne pas est suis a au aux en et ou "
  + "comment pourquoi quoi quel quelle quand que qui sur dans pour avec").split(" "));

// Entries closest to a whole question ("I am injured"): a rare word weighs more than a common one, a title more than a
// text; a French word also counts as its English term. Half of the weight of the question at least.
function helpSearchQuestion(query, index) {
  const asked = helpSearchNorm(query).split(/[^a-z0-9+-]+/).filter((w) => w.length > 1 && !HELP_SEARCH_STOP.has(w));
  const words = asked.map((w) => {
    const forms = [w, ...index.pairs.filter(([fr]) => fr === w || fr === w.replace(/s$/, "")).map(([, en]) => en)];
    const stem = (t) => t.replace(/[.*+?^${}()|[\]\\]/g, "\\$&").replace(/(?<=[a-z]{4})(ed|ing|es|e|s)$/, "");
    const re = new RegExp(`(?<![a-z0-9])(?:${forms.map(stem).join("|")})`);
    const known = index.entries.filter((e) => re.test(e.titleNorm) || e.leaves.some((l) => re.test(l.norm))).length;
    return { re, weight: known ? Math.log(1 + index.entries.length / known) : 0, known };
  });
  const total = words.reduce((sum, w) => sum + (w.weight || 2), 0);
  if (!total) return [];
  const hits = [];
  index.entries.forEach((entry) => {
    const inTitle = words.filter((w) => w.re.test(entry.titleNorm));
    let best = { leaf: entry.leaves[0], found: [] };
    entry.leaves.forEach((leaf) => {
      const found = words.filter((w) => w.re.test(leaf.norm));
      if (found.length > best.found.length) best = { leaf, found };
    });
    const covered = [...new Set([...inTitle, ...best.found])].reduce((sum, w) => sum + w.weight, 0);
    if (covered < total / 2) return;
    const score = entry.weight * (covered + inTitle.reduce((sum, w) => sum + w.weight, 0));
    hits.push({ entry, score, words: words.map((w) => w.re), leaf: best.leaf, target: inTitle.length || !best.leaf ? entry.node : best.leaf.node });
  });
  return hits.sort((a, b) => b.score - a.score).slice(0, 5);
}

let helpSearchIndex = null;

function helpSearchText(node) {
  const parts = node.matches("tr, .pp-fact") ? [...node.children].map((c) => c.textContent) : [node.textContent];
  return parts.map((t) => t.replace(/\u00ad/g, "").replace(/\s+/g, " ").trim()).filter(Boolean).join(" · ");
}

// Heading a passage belongs to: its card, else the sub-heading before it, else its plan stage, else the section
function helpSearchBlock(leaf, section) {
  const card = leaf.closest(".help-card");
  if (card) return { node: card, title: card.querySelector("h4") };
  const stop = leaf.closest(".pp-stage") || section;
  for (let n = leaf; n && n !== stop; n = n.parentElement) {
    for (let p = n; p; p = p.previousElementSibling) if (p.matches(".help-sub")) return { node: p, title: p };
  }
  return { node: stop, title: stop.querySelector(stop === section ? ".help-title" : "summary") };
}

// Title of a stage without its number and its small caption
function helpSearchTitle(node) {
  const copy = node.cloneNode(true);
  copy.querySelectorAll("small, .pp-num, .help-updated").forEach((n) => n.remove());
  return helpSearchText(copy);
}

function helpSearchBuild() {
  planPipelineInit();
  planRenderGlossary();
  const blocks = new Map();
  const rows = [];
  document.querySelectorAll(".help-page > .help-section").forEach((section) => {
    const name = section.querySelector(".help-title").textContent.trim();
    const single = section.id === "help-glossary-section" || name === "Language"; // one result per row
    const leaves = section.id === "help-tests-section" ? ".tests-family h5" : single ? "tbody tr" : HELP_SEARCH_LEAVES;
    const add = (node, title, path) => {
      if (!blocks.has(node)) blocks.set(node, { node, title, path, leaves: [], weight: 1 });
      return blocks.get(node);
    };
    if (!single) add(section, name, "").leaves.push({ node: section, text: helpSearchText(section.querySelector(".help-tag") || section.querySelector(".help-title")) });
    section.querySelectorAll(".pp-stage").forEach((stage) => add(stage, helpSearchTitle(stage.querySelector("summary")), name));
    section.querySelectorAll(leaves).forEach((leaf) => {
      const text = helpSearchText(leaf);
      if (!text || leaf.matches(".pp-example-note")) return;
      if (single) {
        const cells = [...leaf.children].map((c) => c.textContent.trim());
        if (name === "Language") rows.push(cells);
        const entry = add(leaf, name === "Language" ? `${cells[0]} = ${cells[1]}` : cells[0], name);
        entry.weight = name === "Language" ? 0.4 : 0.95;
        entry.leaves.push({ node: leaf, text: name === "Language" ? cells[2] || "" : cells[1] });
        return;
      }
      const { node, title } = helpSearchBlock(leaf, section);
      const stage = leaf.closest(".pp-stage");
      const path = node === section ? "" : stage && stage !== node ? `${name} › ${helpSearchTitle(stage.querySelector("summary"))}` : name;
      const entry = add(node, title ? helpSearchTitle(title) : name, path);
      if (name === "Sources" || name === "Tests") entry.weight = 0.4;
      if (section.id === "help-howto-section") entry.weight = 1.3; // the answer to a question first
      if (leaf !== title) entry.leaves.push({ node: leaf, text, key: leaf.matches(".pp-fact") });
    });
  });
  const entries = [...blocks.values()].map((b) => ({ ...b, titleNorm: helpSearchNorm(b.title),
    leaves: b.leaves.map((l) => ({ ...l, norm: helpSearchNorm(l.text) })) }));
  return { entries, pairs: helpSearchPairs(rows) };
}

// Typing errors (letter missing, added, replaced or two letters swapped) between two words
function helpSearchDistance(a, b) {
  const d = Array.from({ length: a.length + 1 }, (_, i) => [i, ...Array(b.length).fill(0)]);
  for (let j = 1; j <= b.length; j++) d[0][j] = j;
  for (let i = 1; i <= a.length; i++) {
    for (let j = 1; j <= b.length; j++) {
      d[i][j] = Math.min(d[i - 1][j] + 1, d[i][j - 1] + 1, d[i - 1][j - 1] + (a[i - 1] === b[j - 1] ? 0 : 1));
      if (i > 1 && j > 1 && a[i - 1] === b[j - 2] && a[i - 2] === b[j - 1]) d[i][j] = Math.min(d[i][j], d[i - 2][j - 2] + 1);
    }
  }
  return d[a.length][b.length];
}

// Query with each unknown word replaced by the closest word of the Help (English or French), null if none is close:
// one error from 4 letters, two from 7. A word being typed is also compared with the start of the longer words.
function helpSearchCorrect(query) {
  const index = helpSearchIndex;
  if (!index.words) {
    index.words = new Map();
    const count = (text) => (text.match(/[a-z0-9]{3,}/g) || []).forEach((w) => index.words.set(w, (index.words.get(w) || 0) + 1));
    index.entries.forEach((e) => { count(e.titleNorm); e.leaves.forEach((l) => count(l.norm)); });
    index.pairs.forEach(([fr]) => count(fr));
  }
  const words = helpSearchNorm(query).trim().split(/\s+/).map((q) => {
    const known = [...index.words.keys()].some((w) => w.startsWith(q));
    if (known) return q;
    const allowed = q.length >= 7 ? 2 : q.length >= 4 ? 1 : 0;
    let best = null;
    index.words.forEach((n, w) => {
      if (w.length < q.length - allowed) return;
      const whole = helpSearchDistance(q, w);
      const start = w.length > q.length ? Math.min(helpSearchDistance(q, w.slice(0, q.length)), helpSearchDistance(q, w.slice(0, q.length + 1))) + 0.5 : Infinity;
      const gap = Math.min(whole, start);
      if (Math.floor(gap) <= allowed && (!best || gap < best.gap || (gap === best.gap && n > best.n))) best = { w, gap, n };
    });
    return best && best.w;
  });
  const fixed = words.every(Boolean) ? words.join(" ") : null;
  return fixed === helpSearchNorm(query).trim() ? null : fixed;
}

// Best passages: a title match first, then the key figures, then the number of passages
function helpSearchFind(query) {
  helpSearchIndex = helpSearchIndex || helpSearchBuild();
  const found = new Map();
  helpSearchQueries(query, helpSearchIndex.pairs).forEach((q) => {
    const words = helpSearchRegexes(q);
    helpSearchIndex.entries.forEach((entry) => {
      const inTitle = words.every((re) => re.test(entry.titleNorm));
      const hits = entry.leaves.filter((l) => words.every((re) => re.test(l.norm) || re.test(entry.titleNorm)) && words.some((re) => re.test(l.norm)));
      if (!inTitle && !hits.length) return;
      const score = entry.weight * ((inTitle ? 100 : 0) + (inTitle && entry.titleNorm.startsWith(q) ? 30 : 0)
        + (hits.some((l) => l.key) ? 30 : 0) + Math.min(hits.length, 4) * 8);
      const leaf = hits.find((l) => l.key) || hits[0] || entry.leaves[0];
      const old = found.get(entry);
      if (!old || old.score < score) found.set(entry, { entry, score, words, leaf, target: inTitle || !leaf ? entry.node : leaf.node });
    });
  });
  return [...found.values()].sort((a, b) => b.score - a.score);
}

// Text cut around the first match, the matches marked
function helpSearchMark(text, words, max = 130) {
  const norm = helpSearchNorm(text);
  const first = Math.min(...words.map((re) => { const m = re.exec(norm); return m ? m.index : Infinity; }));
  let start = first === Infinity || first < 60 ? 0 : text.indexOf(" ", first - 50) + 1;
  if (start > first) start = first;
  const end = Math.min(text.length, start + max);
  const out = document.createDocumentFragment();
  if (start) out.append("… ");
  let at = start;
  while (at < end) {
    const next = words.map((re) => { const m = new RegExp(re.source, "g"); m.lastIndex = at; return m.exec(norm); })
      .filter((m) => m && m.index < end).sort((a, b) => a.index - b.index)[0];
    if (!next) break;
    out.append(text.slice(at, next.index), el("mark", null, text.slice(next.index, next.index + next[0].length)));
    at = next.index + next[0].length;
  }
  out.append(text.slice(at, Math.max(at, end)));
  if (end < text.length) out.append(" …");
  return out;
}

(function initHelpSearch() {
  const input = document.getElementById("help-search");
  const list = document.getElementById("help-search-results");
  if (!input || !list) return;

  const go = (hit) => {
    list.hidden = true;
    helpReveal(hit.target);
    hit.target.classList.add("pp-flash");
    setTimeout(() => hit.target.classList.remove("pp-flash"), 1600);
  };
  const render = () => {
    const query = input.value.trim();
    list.hidden = query.length < 2;
    if (list.hidden) return;
    let hits = helpSearchFind(query);
    if (/\s/.test(query)) { // a question: the passages closest to it first
      const close = helpSearchQuestion(query, helpSearchIndex);
      hits = [...close, ...hits.filter((h) => !close.some((c) => c.entry === h.entry))];
    }
    const fixed = hits.length ? null : helpSearchCorrect(query);
    if (fixed) hits = helpSearchFind(fixed);
    const shown = fixed && hits.length ? `Nothing on "${query}": results for "${fixed}". ` : "";
    list.replaceChildren(el("p", "help-search-count", hits.length
      ? `${shown}${hits.length} place${hits.length > 1 ? "s" : ""} in the Help${hits.length > HELP_SEARCH_MAX ? `, the ${HELP_SEARCH_MAX} closest shown` : ""}`
      : `Nothing on "${query}". Try a shorter word, or its English term (Help › Language).`));
    hits.slice(0, HELP_SEARCH_MAX).forEach((hit) => {
      const b = el("button", "help-search-hit");
      b.type = "button";
      const head = el("span", "help-search-head");
      const title = el("strong");
      title.append(helpSearchMark(hit.entry.title, hit.words));
      head.append(title);
      if (hit.entry.path) head.append(el("span", "help-search-path", hit.entry.path));
      b.append(head);
      if (hit.leaf && hit.leaf.text) {
        const text = el("span", "help-search-text");
        text.append(helpSearchMark(hit.leaf.text, hit.words));
        b.append(text);
      }
      b.addEventListener("click", () => go(hit));
      list.append(b);
    });
  };
  input.addEventListener("input", render);
  input.addEventListener("focus", render);
  // arrows move through the results, Enter opens the first one, Esc closes the list
  input.closest(".help-search").addEventListener("keydown", (e) => {
    const hits = [...list.querySelectorAll(".help-search-hit")];
    if (e.key === "Escape") {
      list.hidden = true;
    } else if (e.key === "Enter" && e.target === input && !list.hidden && hits.length) {
      e.preventDefault();
      hits[0].click();
    } else if ((e.key === "ArrowDown" || e.key === "ArrowUp") && !list.hidden && hits.length) {
      e.preventDefault();
      const i = hits.indexOf(document.activeElement) + (e.key === "ArrowDown" ? 1 : -1);
      if (i < 0) input.focus();
      else hits[Math.min(i, hits.length - 1)].focus();
    }
  });
  document.addEventListener("click", (e) => { if (!e.target.closest(".help-search")) list.hidden = true; });
})();
