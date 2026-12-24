// The Plan tab without a browser: runs the real plan_edit.js / plan_session.js on a small fake document and answers
// with the requests the page would send. One JSON line in: { plan, act }, one JSON line out.
// Acts: drag { from, what: main | strength | extra, index, to, choice }, edit / add { day, kind, workout_id, km, minutes },
// restore / restore_strength { day }, delete { day, index }, swap { day, index, name }, week { monday, field, value },
// runs { monday, runs }, pattern { monday }, reset.
const fs = require("fs");
const path = require("path");
const vm = require("vm");

const STATIC = process.argv[2];

class Node {
  constructor(tag, cls = "", text) {
    Object.assign(this, { tag, className: cls || "", textContent: text ?? "", children: [], on: {}, dataset: {}, style: {}, hidden: false, title: "", value: "" });
    const node = this;
    this.classList = {
      add: (...c) => { node.className = [...new Set([...node.className.split(" ").filter(Boolean), ...c])].join(" "); },
      remove: (...c) => { node.className = node.className.split(" ").filter((x) => x && !c.includes(x)).join(" "); },
      contains: (c) => node.className.split(" ").includes(c),
      toggle: (c, on) => (on ? node.classList.add(c) : node.classList.remove(c)),
    };
  }
  appendChild(n) { this.children.push(n); return n; }
  append(...ns) { ns.forEach((n) => this.children.push(n)); }
  replaceChildren(...ns) { this.children = ns; }
  setAttribute(k, v) { this[k] = v; }
  addEventListener(type, fn) { (this.on[type] ||= []).push(fn); }
  contains() { return false; }
  remove() {}
  focus() {}
  close() {}
  scrollIntoView() {}
  all() { return this.children.flatMap((c) => (c instanceof Node ? [c, ...c.all()] : [])); }
  querySelectorAll(sel) {
    const last = sel.split(" ").pop();
    return this.all().filter((n) => (last.startsWith(".") ? n.classList.contains(last.slice(1)) : n.tag === last));
  }
  querySelector(sel) { return this.querySelectorAll(sel)[0] || null; }
  fire(type, extra = {}) {
    const e = { prevented: false, preventDefault() { this.prevented = true; }, stopPropagation() {}, dataTransfer: { setData() {} }, ...extra };
    const done = (this.on[type] || []).map((fn) => fn(e));
    return { heard: done.length > 0, prevented: e.prevented, done: Promise.all(done) };
  }
}

let requests = [];
let messages = [];
const ctx = {
  console, URLSearchParams, setTimeout, fetch: async () => ({ ok: true, json: async () => ({}) }),
  document: { querySelectorAll: () => [], querySelector: () => null, getElementById: () => new Node("div"), createElement: (t) => new Node(t), addEventListener() {} },
  localStorage: { getItem: () => null, setItem() {} },
  PLAN_VERSIONS_BTN: new Node("button"), PLAN_ADJUST_LEVELS: [],
  el: (tag, cls, text) => new Node(tag, cls, text),
  signIcon: (name) => new Node("svg", "", name),
  planDate: (d) => String(d),
  planFillSelect: (select, options, value) => {
    select.options = options.map(([v]) => v);
    select.value = value !== undefined && select.options.includes(value) ? value : select.options[0];
  },
  appConfirm: async () => true, appAlert: (t) => messages.push(t),
  planRender() {}, planSavedId: () => 1, planLastData: null,
  planRun: (label, fn) => fn(),
};
vm.createContext(ctx);
for (const file of ["plan_sports.js", "plan_edit.js", "plan_session.js"]) vm.runInContext(fs.readFileSync(path.join(STATIC, file), "utf8"), ctx, { filename: file });
Object.assign(ctx, {
  planApi: async (method, suffix = "", body = undefined) => { requests.push({ method, suffix, body }); return {}; },
  psdWorkoutSteps: () => new Node("div"),
  psdMetric: () => new Node("div"),
  planLibrary: async () => ctx.library,
});

const dayOf = (date) => ctx.planDayByDate(date);

// The cell of a day as planRenderWeeks builds it, decorated by the real code
function cellOf(date) {
  const day = dayOf(date);
  const cell = new Node("div", "plan-day");
  cell.appendChild(new Node("div", "plan-day-head"));
  const els = day.sessions.map(() => new Node("div", "plan-session"));
  els.forEach((e) => cell.appendChild(e));
  ctx.planEditDecorateDay(cell, day, ctx.planLastData, els);
  return { day, cell, els };
}

const click = async (node) => { if (!node) return false; await node.fire("click").done; return true; };

const ACTS = {
  async drag({ from, what, index, to, choice }) {
    const src = cellOf(from), dst = cellOf(to);
    const i = what === "main" ? ctx.planMainIndex(src.day)
      : src.day.sessions.findIndex((s) => (what === "extra" ? s.extra === index : s.kind === (what === "sport" ? "O" : "S") && s.extra == null));
    if (i < 0 || !src.els[i].draggable || !src.els[i].fire("dragstart").heard) return { available: false };
    if (!dst.cell.fire("dragover").prevented) { src.els[i].fire("dragend"); return { available: false }; }
    await dst.cell.fire("drop").done;
    src.els[i].fire("dragend");
    const buttons = dst.cell.querySelectorAll(".plan-drop-menu").flatMap((m) => m.querySelectorAll("button"));
    const button = buttons.find((b) => b.textContent === choice);
    if (buttons.length && !button) return { available: true, choices: buttons.map((b) => b.textContent) };
    await click(button);
    return { available: true, chosen: button ? choice : null };
  },
  async edit(act, add = false) {
    const { day, cell } = cellOf(act.day);
    if (!cell.querySelectorAll("button").some((b) => b.children.some((c) => c.textContent === (add ? "plus" : "pencil")))) return { available: false };
    await ctx.planOpenEditor(cell, day, ctx.planLastData, { add });
    const form = cell.querySelector(".plan-editor");
    const [kind, workout] = form.querySelectorAll("select");
    const [km, minutes] = form.querySelectorAll("input");
    if (act.button) return { available: await click(form.querySelectorAll("button").find((b) => b.textContent === act.button)) };
    if (act.kind !== undefined) { // undefined: "Apply" on the editor as it opens
      if (!kind.options.includes(act.kind)) return { available: false };
      kind.value = act.kind;
      kind.fire("change");
      workout.value = act.workout_id || "";
      km.value = act.km ? String(act.km) : "";
      minutes.value = act.minutes ? String(act.minutes) : "";
    }
    await form.fire("submit").done;
    return { available: true, sent: { kind: kind.value, workout_id: workout.value, km: km.value, minutes: minutes.value } };
  },
  add: (act) => ACTS.edit(act, true),
  async delete({ day, index }) {
    const { els } = cellOf(day);
    return { available: await click(els[index] && els[index].querySelector(".plan-extra-del")) };
  },
  async swap({ day, name }) {
    const s = dayOf(day).sessions.find((x) => (x.alternatives || []).some((a) => a.name === name));
    if (!s || day < ctx.planLastData.today) return { available: false };
    const a = s.alternatives.find((x) => x.name === name);
    return { available: await click(ctx.psdAlternativeTile(a, day, true, s.extra).querySelector(".plan-alt-swap")) };
  },
  async week({ monday, field, value }) {
    const w = ctx.planLastData.plan.weeks.find((x) => x.monday === monday);
    const box = new Node("div");
    if (field === "runs") ctx.planRunsControl(box, w, ctx.planLastData);
    else ctx.planWeekSettingsControl(box, w, ctx.planLastData);
    const select = box.querySelectorAll("select")[field === "recovery" ? 1 : 0];
    if (!select || !select.options.includes(value)) return { available: false };
    select.value = value;
    await select.fire("change").done;
    return { available: true };
  },
  async pattern({ monday }) {
    const box = new Node("div");
    ctx.planPatternButton(box, ctx.planLastData.plan.weeks.find((x) => x.monday === monday), ctx.planLastData);
    return { available: await click(box.querySelector("button")) };
  },
  async reset() { await ctx.planResetOverrides(); return { available: true }; },
};

async function answer(line) {
  const { plan, act, library } = JSON.parse(line);
  requests = [];
  messages = [];
  ctx.planLastData = plan;
  ctx.library = library || [];
  vm.runInContext("planEditing = true; planDrag = null;", ctx);
  let out;
  try {
    out = await ACTS[act.do](act);
  } catch (e) {
    out = { available: true, error: String(e.stack || e) };
  }
  process.stdout.write(JSON.stringify({ ...out, requests, messages }) + "\n");
}

let queue = Promise.resolve();
require("readline").createInterface({ input: process.stdin }).on("line", (line) => { queue = queue.then(() => answer(line)); });
