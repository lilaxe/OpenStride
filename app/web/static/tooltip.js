// Tooltips for the whole application: the `title` attribute of a hovered element is replaced by
// a custom bubble in the pop-up style (solid background, readable over the glass cards), shown
// immediately (the native bubble waits ~1 s and inherits the system transparency under
// Windows / WebView). Delegation on the document: also works for elements recreated at
// each render, and for a `title` changed during hover (sync counter...).
// Rich bubble: an element with the class `tip-rich` and a `tipBuild()` property (function returning
// a node: rows, sections) gets that content instead of a plain text (tipSetRich). Inside a `tip-under` block (chart), the
// bubble stays under the block (above it without room), so that the marks next to the element remain visible to compare.

const TIP_OFFSET = 14;

let tipBox = null;
let tipTarget = null;

function tipEnsureBox() {
  if (!tipBox) {
    tipBox = document.createElement("div");
    tipBox.className = "app-tip";
    tipBox.hidden = true;
    document.body.appendChild(tipBox);
  }
  return tipBox;
}

function tipMove(e) {
  const box = tipEnsureBox();
  const { innerWidth: w, innerHeight: h } = window;
  const r = box.getBoundingClientRect();
  let x = e.clientX + TIP_OFFSET;
  const under = tipTarget?.closest(".tip-under")?.getBoundingClientRect();
  let y = under ? under.bottom + 6 : e.clientY + TIP_OFFSET;
  if (x + r.width > w - 8) x = Math.max(8, e.clientX - r.width - TIP_OFFSET);
  if (y + r.height > h - 8) y = Math.max(8, under ? under.top - r.height - 6 : e.clientY - r.height - TIP_OFFSET);
  box.style.left = `${x}px`;
  box.style.top = `${y}px`;
}

// native bubble removed, text kept for the custom bubble (title "": no more bubble)
function tipAdopt(target) {
  if (target.hasAttribute("title")) {
    target.dataset.tip = target.getAttribute("title");
    target.removeAttribute("title");
  }
}

// Rich content on hover of `target` (build: () => Node), or none (build null)
function tipSetRich(target, build) {
  target.tipBuild = build || null;
  target.classList.toggle("tip-rich", Boolean(build));
}

// Content of `target` changed while its bubble is open (counter updated every second): redrawn in
// place. Text in data-tip rather than title: a title rewritten under a still mouse lets the native
// Windows bubble appear over this one (flicker).
function tipRefresh(target) {
  if (tipTarget !== target) return;
  const box = tipEnsureBox();
  const rich = target.classList.contains("tip-rich") && target.tipBuild;
  box.classList.toggle("app-tip-rich", Boolean(rich));
  if (rich) box.replaceChildren(target.tipBuild());
  else box.textContent = target.dataset.tip || "";
  box.hidden = !box.textContent; // no more content (sync finished): bubble closed
}

document.addEventListener("mouseover", (e) => {
  const target = e.target.closest && e.target.closest("[title], [data-tip], .tip-rich");
  if (!target || target.closest(".info-bubble")) return;
  tipAdopt(target);
  const box = tipEnsureBox();
  const rich = target.classList.contains("tip-rich") && target.tipBuild;
  if (!target.dataset.tip && !rich) {
    if (tipTarget && !tipTarget.contains(target)) {
      tipTarget = null;
      box.hidden = true;
    }
    return;
  }
  tipTarget = target;
  // modal window open (top layer): the bubble must be in it to appear above
  const host = target.closest("dialog[open]") || document.body;
  if (box.parentNode !== host) host.appendChild(box);
  box.classList.toggle("app-tip-rich", Boolean(rich));
  if (rich) box.replaceChildren(target.tipBuild());
  else box.textContent = target.dataset.tip;
  box.hidden = false;
  tipMove(e);
});

document.addEventListener("mousemove", (e) => {
  if (!tipTarget) return;
  if (tipTarget.hasAttribute("title")) { // title rewritten during hover
    tipAdopt(tipTarget);
    tipEnsureBox().textContent = tipTarget.dataset.tip;
    tipEnsureBox().hidden = !tipTarget.dataset.tip;
  }
  tipMove(e);
});

// click, scroll or window left: bubble closed (no orphan bubble)
["mousedown", "scroll", "blur"].forEach((type) => window.addEventListener(type, () => {
  if (!tipTarget) return;
  tipTarget = null;
  tipEnsureBox().hidden = true;
}, true));

document.addEventListener("mouseout", (e) => {
  if (!tipTarget || (e.relatedTarget && tipTarget.contains(e.relatedTarget))) return;
  tipTarget = null;
  tipEnsureBox().hidden = true;
});

// Visible area around an element: the window, or the modal window it is in (it cuts what overflows)
function tipArea(node) {
  const dialog = node.closest("dialog[open]");
  const area = { left: 0, top: 0, right: document.documentElement.clientWidth, bottom: window.innerHeight }; // scroll bar left out
  if (!dialog) return area;
  const r = dialog.getBoundingClientRect();
  const left = r.left + dialog.clientLeft;
  const top = r.top + dialog.clientTop;
  return { left: Math.max(area.left, left), top: Math.max(area.top, top),
    right: Math.min(area.right, left + dialog.clientWidth), bottom: Math.min(area.bottom, top + dialog.clientHeight) }; // scroll bars left out
}

// ⓘ bubbles (.info): under the icon, above it when there is more room there; shifted to stay in the content area
// (the sidebar stays readable), and scrolling inside when neither side has room for the whole text. Fixed position: a
// block that scrolls does not cut them, and a window does not get longer.
const IB_GAP = 5; // between icon and bubble; the hover zone covers it (style.css .info:hover::after)
const IB_EDGE = 8;

function tipPlaceInfo(info) {
  const bubble = info.querySelector(".info-bubble");
  if (!bubble) return;
  const scrolled = bubble.scrollTop;
  Object.assign(bubble.style, { position: "fixed", left: "0px", right: "auto", top: "0px", bottom: "auto", maxWidth: "", maxHeight: "" });
  const area = tipArea(info);
  const main = info.closest("dialog") ? null : info.closest("main");
  if (main) area.left = Math.max(area.left, main.getBoundingClientRect().left);
  for (let p = info.parentElement; p && p !== main; p = p.parentElement) { // scroll cue (mask): cuts even a fixed bubble
    if (getComputedStyle(p).maskImage !== "none") area.right = Math.min(area.right, p.getBoundingClientRect().right);
  }
  const wide = area.right - area.left - 2 * IB_EDGE;
  if (bubble.getBoundingClientRect().width > wide) bubble.style.maxWidth = `${wide}px`;
  const anchor = info.getBoundingClientRect();
  const { width, height } = bubble.getBoundingClientRect();
  if (!width) return; // not displayed
  const below = area.bottom - anchor.bottom - IB_GAP - IB_EDGE;
  const above = anchor.top - area.top - IB_GAP - IB_EDGE;
  const up = height > below && above > below;
  if (height > Math.max(below, above)) bubble.style.maxHeight = `${Math.max(below, above)}px`;
  if (up) Object.assign(bubble.style, { top: "auto", bottom: "0px" });
  // a filtered ancestor (card, window) holds fixed elements: offsets from where 0 is
  const zero = bubble.getBoundingClientRect();
  bubble.style.left = `${Math.max(area.left + IB_EDGE, Math.min(anchor.left, area.right - IB_EDGE - width)) - zero.left}px`;
  if (up) bubble.style.bottom = `${zero.bottom - (anchor.top - IB_GAP)}px`;
  else bubble.style.top = `${anchor.bottom + IB_GAP - zero.top}px`;
  bubble.scrollTop = scrolled;
}

// Open bubble, if any: it follows its icon when the page or a block scrolls
const ibOpen = () => ibPinned || document.querySelector(".info:hover") || document.activeElement?.closest?.(".info");
["scroll", "resize"].forEach((type) => window.addEventListener(type, (e) => {
  const info = ibOpen();
  if (info && !(e.target.closest && e.target.closest(".info-bubble"))) tipPlaceInfo(info);
}, true));

// ⓘ bubbles in two levels. Hover shows the essentials: title, lead and the first rows. A click on the ⓘ
// (or on "Details") pins the bubble open with everything: sections, formulas, notes. The personal
// values written live into a bubble (.info-live, .info-bubble-details, [data-ib-keep]) always show. Setting
// "Info bubbles › Full" (settings.js) shows everything on hover, as before.
const IB_KEEP = 4; // lead / rows / formula shown on hover after the title
const IB_MIN_HIDDEN = 2; // fewer hidden items: all shown (the "Details" line would take as much room)
const IB_LEVEL_KEY = "info-bubbles";

let ibPinned = null;

function ibLevel() {
  try {
    return localStorage.getItem(IB_LEVEL_KEY) === "full" ? "full" : "short";
  } catch (e) {
    return "short";
  }
}

function ibSetLevel(level) {
  try {
    localStorage.setItem(IB_LEVEL_KEY, level);
  } catch (e) { /* storage unavailable: kept for this session only */ }
  document.documentElement.dataset.ib = level;
}

// Marks the second-level items of a structured bubble (.ib-title first) with .ib-more and adds the
// "Details" line; recomputed at each opening (content rewritten by the tab scripts).
function ibSplit(bubble) {
  bubble.querySelector(":scope > .ib-foot")?.remove();
  const items = [...bubble.children];
  items.forEach((c) => c.classList.remove("ib-more"));
  if (!items.length || !items[0].classList.contains("ib-title")) return;
  let kept = 0;
  let pastSection = false;
  const more = items.slice(1).filter((c) => {
    if (c.hidden || !c.textContent.trim()) return false;
    if (c.matches(".info-live, .info-bubble-details, [data-ib-keep], .help-go")) return false;
    if (c.classList.contains("ib-sec")) pastSection = true;
    if (pastSection || c.classList.contains("ib-note")) return true;
    kept += 1;
    return kept > IB_KEEP;
  });
  if (more.length < IB_MIN_HIDDEN) return;
  more.forEach((c) => c.classList.add("ib-more"));
  const foot = el("span", "ib-foot");
  foot.setAttribute("role", "button");
  bubble.insertBefore(foot, bubble.querySelector(":scope > .help-go")); // the Help link (help_links.js) stays last
}

function ibPin(info) {
  if (ibPinned && ibPinned !== info) ibPinned.classList.remove("ib-pinned");
  ibPinned = info;
  if (info) {
    info.classList.add("ib-pinned");
    tipPlaceInfo(info);
  }
}

function ibUnpin() {
  if (!ibPinned) return;
  const info = ibPinned;
  info.classList.remove("ib-pinned");
  ibPinned = null;
  tipPlaceInfo(info); // still under the mouse: smaller
}

document.documentElement.dataset.ib = ibLevel();

["mouseover", "focusin"].forEach((type) => document.addEventListener(type, (e) => {
  const info = e.target.closest && e.target.closest(".info");
  if (!info || (e.relatedTarget && info.contains(e.relatedTarget))) return;
  info.classList.remove("ib-closed");
  const bubble = info.querySelector(".info-bubble");
  if (bubble && !info.classList.contains("ib-pinned")) ibSplit(bubble);
  tipPlaceInfo(info);
}));

// click on the ⓘ or its "Details" line: pinned / unpinned; click elsewhere, Escape: closed. Inside the
// bubble the click does nothing else (text can be selected). The ⓘ click does not reach its parent
// (a <summary> would open or close its section).
document.addEventListener("click", (e) => {
  const info = e.target.closest && e.target.closest(".info");
  if (!info) {
    ibUnpin();
    return;
  }
  const inBubble = e.target.closest(".info-bubble");
  if (inBubble && !e.target.closest(".ib-foot")) return;
  e.preventDefault();
  info.classList.remove("ib-closed");
  if (info.classList.contains("ib-pinned")) ibUnpin();
  else if (info.querySelector(".ib-foot")) ibPin(info);
  else ibUnpin();
});

document.addEventListener("keydown", (e) => {
  if (e.key === "Escape") { // closed until the mouse or the focus comes back
    ibOpen()?.classList.add("ib-closed");
    ibUnpin();
    return;
  }
  const info = e.target.classList && e.target.classList.contains("info") ? e.target : null;
  if (!info || (e.key !== "Enter" && e.key !== " ")) return;
  e.preventDefault();
  if (info.classList.contains("ib-pinned")) ibUnpin();
  else if (info.querySelector(".ib-foot")) ibPin(info);
});
