// Tooltips for the whole application: the `title` attribute of a hovered element is replaced by
// a custom bubble in the pop-up style (solid background, readable over the glass cards), shown
// immediately (the native bubble waits ~1 s and inherits the system transparency under
// Windows / WebView). Delegation on the document: also works for elements recreated at
// each render, and for a `title` changed during hover (sync counter...).
// Rich bubble: an element with the class `tip-rich` and a `tipBuild()` property (function returning
// a node: rows, sections) gets that content instead of a plain text (tipSetRich).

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
  let y = e.clientY + TIP_OFFSET;
  if (x + r.width > w - 8) x = Math.max(8, e.clientX - r.width - TIP_OFFSET);
  if (y + r.height > h - 8) y = Math.max(8, e.clientY - r.height - TIP_OFFSET);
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
  const area = { left: 0, top: 0, right: window.innerWidth, bottom: window.innerHeight };
  if (!dialog) return area;
  const r = dialog.getBoundingClientRect();
  const left = r.left + dialog.clientLeft;
  const top = r.top + dialog.clientTop;
  return { left: Math.max(area.left, left), top: Math.max(area.top, top),
    right: Math.min(area.right, left + dialog.clientWidth), bottom: Math.min(area.bottom, top + dialog.clientHeight) }; // scroll bars left out
}

// ⓘ bubbles (.info): opened to the left when they would overflow the right edge of the
// visible area, upwards when they would overflow the bottom and there is more room above. Their width follows
// the content (style.css): when neither side has room for it, the bubble opens on the wider side,
// narrowed to it.
function tipPlaceInfo(info) {
  const bubble = info.querySelector(".info-bubble");
  if (!bubble || info.classList.contains("psd-ib-wide")) return; // placed by its own code (plan_session.js)
  info.classList.remove("info-flip", "info-up");
  bubble.style.maxWidth = "";
  const area = tipArea(info);
  const anchor = info.getBoundingClientRect();
  let r = bubble.getBoundingClientRect();
  if (r.right > area.right - 8) {
    info.classList.add("info-flip");
    r = bubble.getBoundingClientRect();
    if (r.left < area.left + 8) {
      const right = area.right - 8 - anchor.left;
      const left = anchor.right - area.left - 8;
      if (right >= left) info.classList.remove("info-flip");
      bubble.style.maxWidth = `${Math.max(right, left)}px`;
      r = bubble.getBoundingClientRect();
    }
  }
  if (r.bottom > area.bottom - 8 && anchor.top - area.top > area.bottom - anchor.bottom) info.classList.add("info-up");
}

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
  ibPinned.classList.remove("ib-pinned");
  ibPinned = null;
}

document.documentElement.dataset.ib = ibLevel();

["mouseover", "focusin"].forEach((type) => document.addEventListener(type, (e) => {
  const info = e.target.closest && e.target.closest(".info");
  if (!info || (e.relatedTarget && info.contains(e.relatedTarget))) return;
  const bubble = info.querySelector(".info-bubble");
  if (bubble && !info.classList.contains("ib-pinned")) ibSplit(bubble);
  tipPlaceInfo(info);
}));

// click on the ⓘ or its "Details" line: pinned / unpinned; click elsewhere: unpinned. Inside the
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
  if (info.classList.contains("ib-pinned")) ibUnpin();
  else if (info.querySelector(".ib-foot")) ibPin(info);
  else ibUnpin();
});

document.addEventListener("keydown", (e) => {
  if (e.key === "Escape") {
    ibUnpin();
    return;
  }
  const info = e.target.classList && e.target.classList.contains("info") ? e.target : null;
  if (!info || (e.key !== "Enter" && e.key !== " ")) return;
  e.preventDefault();
  if (info.classList.contains("ib-pinned")) ibUnpin();
  else if (info.querySelector(".ib-foot")) ibPin(info);
});
