// Custom date picker, in the theme colours, for all <input type="date">: the browser's
// native calendar cannot be styled. The field remains a real date input (keyboard
// entry, ISO value, min / max); only the calendar that opens on click is replaced.
// The selection fires the input and change events, like the native calendar.

const DP_WEEKDAYS = ["Mo", "Tu", "We", "Th", "Fr", "Sa", "Su"];
let dpInput = null; // field being edited
let dpView = null; // { y, m } displayed month (m: 0-11)
const dpPop = document.createElement("div");
dpPop.className = "dp-pop";
dpPop.hidden = true;
dpPop.setAttribute("role", "dialog");
  dpPop.setAttribute("aria-label", "Choose a date");
document.body.appendChild(dpPop);

function dpIso(y, m, d) {
  return `${y}-${String(m + 1).padStart(2, "0")}-${String(d).padStart(2, "0")}`;
}

function dpButton(cls, content, onClick, label) { // content: text or icon
  const b = document.createElement("button");
  b.type = "button";
  b.className = cls;
  b.append(content);
  if (label) b.setAttribute("aria-label", label);
  b.addEventListener("click", (e) => {
    e.stopPropagation();
    onClick();
  });
  return b;
}

function dpSet(iso) {
  dpInput.value = iso;
  dpInput.dispatchEvent(new Event("input", { bubbles: true }));
  dpInput.dispatchEvent(new Event("change", { bubbles: true }));
  dpClose();
}

function dpShift(months) {
  const d = new Date(dpView.y, dpView.m + months, 1);
  dpView = { y: d.getFullYear(), m: d.getMonth() };
  dpRender();
}

function dpRender() {
  const { y, m } = dpView;
  const min = dpInput.min || "";
  const max = dpInput.max || "";
  const now = new Date();
  const todayIso = dpIso(now.getFullYear(), now.getMonth(), now.getDate());
  dpPop.replaceChildren();

  const head = document.createElement("div");
  head.className = "dp-head";
  const title = document.createElement("strong");
  title.textContent = fmtDate(new Date(y, m, 1), { month: "long", year: "numeric" });
  head.append(
    dpButton("dp-nav", signIcon("first"), () => dpShift(-12), "Previous year"),
    dpButton("dp-nav", signIcon("before"), () => dpShift(-1), "Previous month"),
    title,
    dpButton("dp-nav", signIcon("after"), () => dpShift(1), "Next month"),
    dpButton("dp-nav", signIcon("last"), () => dpShift(12), "Next year"),
  );
  dpPop.appendChild(head);

  const grid = document.createElement("div");
  grid.className = "dp-grid";
  DP_WEEKDAYS.forEach((d) => {
    const w = document.createElement("span");
    w.className = "dp-wd";
    w.textContent = d;
    grid.appendChild(w);
  });
  // 6 weeks displayed, from the Monday preceding the 1st of the month
  const first = new Date(y, m, 1);
  const start = new Date(y, m, 1 - ((first.getDay() + 6) % 7));
  for (let i = 0; i < 42; i++) {
    const d = new Date(start.getFullYear(), start.getMonth(), start.getDate() + i);
    const iso = dpIso(d.getFullYear(), d.getMonth(), d.getDate());
    const cls = ["dp-day"];
    if (d.getMonth() !== m) cls.push("out");
    if (iso === todayIso) cls.push("today");
    if (iso === dpInput.value) cls.push("sel");
    const b = dpButton(cls.join(" "), String(d.getDate()), () => dpSet(iso));
    b.disabled = (min && iso < min) || (max && iso > max);
    b.title = fmtDate(d, { weekday: "long", day: "numeric", month: "long", year: "numeric" });
    grid.appendChild(b);
  }
  dpPop.appendChild(grid);

  const foot = document.createElement("div");
  foot.className = "dp-foot";
  const todayBtn = dpButton("dp-link", "Today", () => dpSet(todayIso));
  todayBtn.disabled = (min && todayIso < min) || (max && todayIso > max);
  foot.append(dpButton("dp-link", "Clear", () => dpSet("")), todayBtn);
  dpPop.appendChild(foot);
}

function dpPlace() {
  const r = dpInput.getBoundingClientRect();
  const h = dpPop.offsetHeight;
  const w = dpPop.offsetWidth;
  const below = r.bottom + 6 + h <= window.innerHeight;
  dpPop.style.top = `${below ? r.bottom + 6 : Math.max(8, r.top - h - 6)}px`;
  dpPop.style.left = `${Math.min(Math.max(8, r.left), window.innerWidth - w - 8)}px`;
}

function dpOpen(input) {
  dpInput = input;
  const base = input.value ? new Date(input.value + "T00:00") : new Date();
  dpView = { y: base.getFullYear(), m: base.getMonth() };
  dpPop.hidden = false;
  dpRender();
  dpPlace();
}

function dpClose() {
  dpPop.hidden = true;
  dpInput = null;
}

// delegation: also works for date fields created later
document.addEventListener("click", (e) => {
  const input = e.target.closest && e.target.closest('input[type="date"]');
  if (input && !input.disabled && !input.readOnly) {
    e.preventDefault(); // no native calendar
    if (dpInput === input && !dpPop.hidden) dpClose();
    else dpOpen(input);
    return;
  }
  if (!dpPop.hidden && !dpPop.contains(e.target)) dpClose();
});
document.addEventListener("keydown", (e) => {
  if (e.key === "Escape" && !dpPop.hidden) {
    const input = dpInput;
    dpClose();
    input.focus();
  }
});
window.addEventListener("resize", () => !dpPop.hidden && dpPlace());
document.addEventListener("scroll", () => !dpPop.hidden && dpPlace(), true);
