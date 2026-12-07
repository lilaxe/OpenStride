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
