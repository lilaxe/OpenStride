// Shared interface states: illustrated empty state (icon, one sentence, optional action) and loading
// skeletons (grey blocks in the shape of the content, replaced by the first render).

const EMPTY_ICONS = {
  spark: '<path d="M12 3l1.8 4.9L19 9.5l-4.6 2.6L13 17l-1-4.9L7 10.5l4.6-1.7z"/><path d="M5 17l.8 2 2 .8-2 .8L5 23l-.8-2-2-.8 2-.8z"/>',
  dumbbell: '<path d="M6 7v10M3 9v6M18 7v10M21 9v6M6 12h12"/>',
  chart: '<path d="M4 20V10M10 20V4M16 20v-7M22 20H2"/>',
  moon: '<path d="M20 14.5A8 8 0 019.5 4a8 8 0 1010.5 10.5z"/>',
};

function emptyState({ icon = "chart", title, text = "", action = null }) {
  const box = document.createElement("div");
  box.className = "empty-state";
  box.innerHTML = `<svg viewBox="0 0 24 24" aria-hidden="true">${EMPTY_ICONS[icon] || EMPTY_ICONS.chart}</svg>`;
  const strong = document.createElement("strong");
  strong.textContent = title;
  box.appendChild(strong);
  if (text) {
    const p = document.createElement("span");
    p.textContent = text;
    box.appendChild(p);
  }
  if (action) box.appendChild(action);
  return box;
}

// n skeleton blocks of a class (the containers are filled at the first render, which removes them)
function skeletons(container, n, cls) {
  if (!container || container.children.length) return;
  for (let i = 0; i < n; i += 1) {
    const s = document.createElement("div");
    s.className = `skeleton ${cls}`;
    s.setAttribute("aria-hidden", "true");
    container.appendChild(s);
  }
}

skeletons(document.getElementById("stats-global"), 4, "skeleton-kpi");
skeletons(document.getElementById("coach-sports"), 4, "skeleton-row");
skeletons(document.getElementById("recent-list"), 5, "skeleton-row");

// Scroll cue of lists that scroll inside their card (latest activities, reference races, workout
// library, strength templates, races, database): edge faded while content is hidden above / below,
// so a row cut at the bottom reads as "more below" rather than as a layout fault (style.css .scroll-cue).
const SCROLL_CUE_LISTS = [".recent-list", ".detected-races", ".wk-list", ".st-templates", ".table-scroll"];

function scrollCueUpdate(box) {
  const below = box.scrollHeight - box.clientHeight - box.scrollTop > 2;
  box.classList.toggle("scroll-more-below", below);
  box.classList.toggle("scroll-more-above", box.scrollTop > 2);
}

function scrollCueInit() {
  const resize = new ResizeObserver((entries) => entries.forEach((e) => scrollCueUpdate(e.target)));
  document.querySelectorAll(SCROLL_CUE_LISTS.join(",")).forEach((box) => {
    box.classList.add("scroll-cue");
    box.addEventListener("scroll", () => scrollCueUpdate(box), { passive: true });
    resize.observe(box);
    new MutationObserver(() => scrollCueUpdate(box)).observe(box, { childList: true, subtree: true });
    scrollCueUpdate(box);
  });
}

if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", scrollCueInit);
else scrollCueInit();

// Warning or note (Plan and Calendar): neutral text, only the mark carries the level: "alert" red, "warn" amber,
// "info" muted
const ADVICE_LEVELS = {
  alert: { cls: "advice-alert", ico: "!", label: "To act on" },
  warn: { cls: "advice-warn", ico: "!", label: "To check" },
  info: { cls: "advice-info", ico: "i", label: "Note" },
};

// One row: mark, title and why; `action` (a link or button, optional) at the right; `options`: ways to fix it, folded
function adviceRow({ title, text, level = "warn", action = null, options = [] }) {
  const lv = ADVICE_LEVELS[level] || ADVICE_LEVELS.info;
  const make = (tag, cls, content) => {
    const node = document.createElement(tag);
    if (cls) node.className = cls;
    if (content) node.textContent = content;
    return node;
  };
  const row = make("div", `advice-row ${lv.cls}`);
  const mark = make("span", "advice-mark", lv.ico);
  mark.setAttribute("role", "img");
  mark.setAttribute("aria-label", lv.label);
  mark.title = lv.label;
  const body = make("div", "advice-body");
  if (title) body.appendChild(make("strong", "advice-title", title));
  if (text) body.appendChild(make("span", "advice-text", text));
  if (options.length) {
    const more = make("details", "advice-options");
    const list = make("ol");
    options.forEach((o) => list.appendChild(make("li", null, o)));
    more.append(make("summary", null, `${options.length} way${options.length === 1 ? "" : "s"} to fix it`), list);
    body.appendChild(more);
  }
  row.append(mark, body);
  if (action) row.appendChild(action);
  return row;
}
