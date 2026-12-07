// Plan tab: waiting for the server. Each request that redisplays the plan goes through planRun():
// indicator (dot + elapsed time), previous content greyed out rather than erased, action
// buttons disabled; only the response to the LAST request is displayed (changing plan or
// setting during a computation abandons the old one). Plan menu and settings remain
// usable so that you can change your mind during a computation.
// Uses el() (performance.js) and planRender() (plan.js), called after loading.

const PLAN_BUSY_SLOW_S = 3; // beyond: elapsed time shown
// buttons disabled during a request (the menu and settings remain active)
const PLAN_BUSY_BUTTONS = "#plan-delete-all-btn, #plan-saved-box button, #plan-versions-btn, #plan-save-box button, .plan-panel button, #plan-edit-bar button, #plan-weeks button, #plan-adjust-box button";

let planRequestId = 0;
let planBusyTimer = null;

// Visible indicator + greyed-out content. Without a plan already displayed: skeleton instead.
function planBusyShow(label) {
  const tab = document.getElementById("tab-plan");
  tab.classList.add("plan-busy");
  const box = document.getElementById("plan-loading");
  const text = document.getElementById("plan-loading-text");
  box.hidden = false;
  const started = Date.now();
  const tick = () => {
    const s = Math.round((Date.now() - started) / 1000);
    text.textContent = s >= PLAN_BUSY_SLOW_S ? `${label} ${s} s` : label;
  };
  tick();
  clearInterval(planBusyTimer);
  planBusyTimer = setInterval(tick, 1000);
  document.querySelectorAll(PLAN_BUSY_BUTTONS).forEach((b) => {
    if (!b.disabled) {
      b.disabled = true;
      b.dataset.busy = "1";
    }
  });
  if (!planLastData) planSkeleton();
}

function planBusyHide() {
  document.getElementById("tab-plan").classList.remove("plan-busy");
  document.getElementById("plan-loading").hidden = true;
  clearInterval(planBusyTimer);
  planBusyTimer = null;
  document.querySelectorAll("#tab-plan [data-busy]").forEach((b) => {
    b.disabled = false;
    delete b.dataset.busy;
  });
}

// First load: placeholders for the figures and the chart, while waiting for the computation.
function planSkeleton() {
  document.getElementById("plan-empty").hidden = true;
  const summary = document.getElementById("plan-summary");
  summary.hidden = false;
  summary.replaceChildren(...[0, 1, 2, 3, 4].map(() => el("div", "stat-card plan-skeleton")));
  document.querySelector(".plan-chart-box").hidden = false;
  document.querySelector(".plan-chart-box").classList.add("plan-skeleton");
}

// Request that returns a plan to display (`task`: async function returning the payload).
// Returns the payload, or null if a more recent request replaced it in the meantime; an
// error is only raised for the most recent request.
async function planRun(label, task) {
  const id = ++planRequestId;
  planBusyShow(label);
  let data;
  try {
    data = await task();
  } catch (e) {
    if (id !== planRequestId) return null;
    planBusyHide();
    throw e;
  }
  if (id !== planRequestId) return null;
  planBusyHide(); // before rendering: it recomputes the state of some buttons itself
  document.querySelector(".plan-chart-box").classList.remove("plan-skeleton");
  if (data) planRender(data);
  return data;
}

// Waiting line in a panel (update preview, versions).
function planPanelLoading(panel, text) {
  const p = el("p", "plan-panel-loading");
  p.appendChild(el("span", "plan-spinner"));
  p.appendChild(document.createTextNode(text));
  panel.replaceChildren(p);
}
