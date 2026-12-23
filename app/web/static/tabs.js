// Tabs: panel display, page title, lazy loading
// of the open tab's data.

// Tab prerequisite: tooltip of its button in the sidebar (no badge under the page title)
const TAB_PREREQUISITES = {
  health: "Garmin API sync required",
  plan: "Trail / Triathlon not yet supported",
  tuning: "Advanced users",
};
document.querySelectorAll(".tab-btn").forEach((btn) => {
  if (TAB_PREREQUISITES[btn.dataset.tab]) btn.title = TAB_PREREQUISITES[btn.dataset.tab];
});

// Limitation shown at the top right, under the theme button
const TAB_HEADER_NOTES = {};

let currentTab = "dashboard";

function renderPageSubtitle(tab) {
  // no subtitle nor hover text on the page title (the tab name says it); prerequisites: tab button tooltip
  const el = document.getElementById("page-subtitle");
  el.replaceChildren();
  el.hidden = true;
  const note = document.getElementById("header-note");
  note.textContent = TAB_HEADER_NOTES[tab] ?? "";
  note.hidden = !TAB_HEADER_NOTES[tab];
}

// Opens a tab and, when given, scrolls to a card of it (links from other tabs: "Open Terrain"...). Tuning lays
// its cards out once its data is read and may hide them by a search or filter: it reveals the card itself.
function openTab(tab, anchorId, goal = null) {
  document.querySelector(`.tab-btn[data-tab="${tab}"]`).click();
  if (!anchorId) return;
  if (tab === "tuning" && typeof tnReveal === "function") tnReveal(anchorId, goal);
  else document.getElementById(anchorId)?.scrollIntoView({ block: "start" });
}

function showTabHeader(btn) {
  const name = btn.textContent.trim();
  document.getElementById("app-title").textContent = name;
  renderPageSubtitle(btn.dataset.tab);
}

document.querySelectorAll(".tab-btn").forEach((btn) => {
  btn.addEventListener("click", () => {
    document.querySelectorAll(".tab-btn").forEach((b) => b.classList.toggle("active", b === btn));
    const tab = btn.dataset.tab;
    currentTab = tab;
    showTabHeader(btn);
    window.scrollTo({ top: 0 });
    document.querySelectorAll(".tab-panel").forEach((p) => {
      p.hidden = p.id !== `tab-${tab}`;
    });
    if (tab === "dashboard" && typeof map !== "undefined" && map) {
      setTimeout(() => map.invalidateSize(), 0);
    }
    if (tab === "performance" && typeof loadPerformance === "function") {
      loadPerformance();
    }
    if (tab === "workouts" && typeof loadWorkouts === "function") {
      loadWorkouts();
    }
    if (tab === "plan" && typeof loadPlan === "function") {
      loadPlan();
    }
    if (tab === "strength" && typeof loadStrength === "function") {
      loadStrength();
    }
    if (tab === "tuning" && typeof loadTuning === "function") {
      loadTuning();
    }
    if (tab === "health" && typeof loadHealth === "function") {
      loadHealth();
    }
    if ((tab === "coach" || tab === "load") && typeof loadCoach === "function") {
      loadCoach();
    }
  });
});

// "Refresh tab" button: reloads the data of the open tab, with
// an icon that spins as long as the server has not responded (some tabs take several
// seconds: you can see they are updating), then a tick (or a cross on failure).
const TAB_RELOADERS = {
  dashboard: () => Promise.all([loadSummary(currentWeeks), loadRecent(currentWeeks), loadRecords()]),
  coach: () => { markCoachStale(); return loadCoach(); },
  load: () => { markCoachStale(); return loadCoach(); },
  health: () => loadHealth(),
  plan: () => loadPlan(),
  workouts: () => loadWorkouts(),
  strength: () => loadStrength(),
  tuning: () => loadTuning(),
  performance: () => loadPerformance(),
  activities: () => loadActivities(),
};

function updateRefreshButton() {
  document.getElementById("tab-refresh-btn").hidden = !TAB_RELOADERS[currentTab];
}

document.getElementById("tab-refresh-btn").addEventListener("click", async (e) => {
  const btn = e.currentTarget;
  const reload = TAB_RELOADERS[currentTab];
  if (!reload || btn.classList.contains("is-busy")) return;
  btn.classList.remove("is-done", "is-error");
  btn.classList.add("is-busy");
  btn.disabled = true;
  let ok = true;
  try {
    await reload();
  } catch (err) {
    ok = false;
  }
  btn.classList.remove("is-busy");
  btn.disabled = false;
  btn.classList.add(ok ? "is-done" : "is-error");
  setTimeout(() => btn.classList.remove("is-done", "is-error"), 1500);
});

document.querySelectorAll(".tab-btn").forEach((btn) => btn.addEventListener("click", updateRefreshButton));

// Direct link to a tab: /#coach, /#plan… (also used to come back to the open tab after a theme change)
const linkedTab = document.querySelector(`.tab-btn[data-tab="${location.hash.slice(1)}"]`);
if (linkedTab) linkedTab.click();
else showTabHeader(document.querySelector(".tab-btn.active"));
updateRefreshButton();
