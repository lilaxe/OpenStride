// Settings of the interface: gear at the top right (same bubble as the themes, accent.js). One entry of
// SETTINGS = one line: a choice (`value` reads it, `choose` keeps it) or an action (`button`, `run`).

const VERSION_CHECK_KEY = "version-check";

function versionCheckOn() {
  try {
    return localStorage.getItem(VERSION_CHECK_KEY) !== "off";
  } catch (e) {
    return true;
  }
}

// Bytes kept on this computer ({ maps, roads, database }), read when the bubble opens; null: not known yet
let storage = null;
const fmtBytes = (n) => (n >= 1e9 ? `${fmtNumber(n / 1e9)} GB` : `${fmtNumber(n / 1e6, n && n < 1e6 ? 1 : 0)} MB`);
const storageSize = (...keys) => (storage && keys[0] ? ` (${fmtBytes(keys.reduce((sum, k) => sum + storage[k], 0))})` : "");

async function storageLoad(method = "GET", path = "/api/storage") {
  const res = await fetch(path, { method }).catch(() => null);
  if (!res?.ok) return false;
  storage = await res.json();
  settingsRender();
  return true;
}

async function clearMaps() {
  const before = storage?.maps;
  if (!await appConfirm(`The map and relief images already seen are deleted${storageSize("maps")}. They download again when a map shows them: without connection, maps stay empty until then. The paths and roads downloaded, your tracks and activities stay.`,
    { title: "Clear the saved maps", ok: "Clear", danger: true })) return;
  const done = await storageLoad("DELETE", "/api/storage/maps");
  appAlert(done && before != null ? `${fmtBytes(before - storage.maps)} freed.` : "Maps not cleared: try again.", { title: "Saved maps" });
}

const SETTINGS = [
  { title: "Info bubbles (ⓘ)", options: [["short", "Short"], ["full", "Full"]],
    hints: { short: "Essentials on hover, details on click.", full: "Every detail on hover." },
    value: () => ibLevel(), choose: (v) => ibSetLevel(v) }, // tooltip.js
  { title: "New version notice", options: [["on", "On"], ["off", "Off"]],
    hints: { on: "One request a day to GitHub, nothing about you.", off: "No request to GitHub." },
    value: () => (versionCheckOn() ? "on" : "off"),
    choose: (v) => {
      themeStore(VERSION_CHECK_KEY, v); // accent.js
      announceVersion(); // app.js
    } },
  { title: "Saved maps", size: ["maps", "roads"], button: "Clear", run: clearMaps, view: () => offOpen(), // offline_maps.js
    hint: () => (storage ? `Images already seen ${fmtBytes(storage.maps)}, paths to draw tracks without connection ${fmtBytes(storage.roads)}. Clear: the images only.` : "") },
  { title: "All data", size: ["database"], button: "Reset", run: () => resetApp(), // app.js
    hint: "Deletes database, settings, keys and maps, as after a fresh install." },
];

function settingAction(s) {
  const row = el("div", "setting");
  const b = el("button", "wk-secondary is-danger", s.button);
  b.type = "button";
  b.disabled = s.run === clearMaps && storage?.maps === 0;
  b.setAttribute("aria-label", `${s.button}: ${s.title}`);
  b.addEventListener("click", s.run);
  const buttons = el("span", "setting-buttons");
  if (s.view) {
    const view = buttons.appendChild(el("button", "wk-secondary", "View"));
    view.type = "button";
    view.setAttribute("aria-label", `View: ${s.title}`);
    view.addEventListener("click", s.view);
  }
  buttons.appendChild(b);
  row.append(el("span", "setting-name", s.title + storageSize(...s.size)), buttons, el("span", "setting-hint", typeof s.hint === "function" ? s.hint() : s.hint));
  return row;
}

function settingsRender() {
  document.getElementById("settings-pop").replaceChildren(el("span", "accent-pop-title", "Settings"), ...SETTINGS.map((s) => {
    if (s.button) return settingAction(s);
    const row = el("div", "setting");
    const choice = el("div", "setting-choice");
    choice.setAttribute("role", "radiogroup");
    choice.setAttribute("aria-label", s.title);
    const now = s.value();
    s.options.forEach(([k, label]) => {
      const b = el("button", null, label);
      b.type = "button";
      b.setAttribute("role", "radio");
      b.setAttribute("aria-checked", String(k === now));
      b.addEventListener("click", () => {
        s.choose(k);
        settingsRender();
        [...document.querySelectorAll("#settings-pop [role=radio]")].find((x) => x.textContent === label && x.closest("[aria-label]").ariaLabel === s.title)?.focus();
      });
      choice.appendChild(b);
    });
    row.append(el("span", "setting-name", s.title), choice, el("span", "setting-hint", s.hints[now]));
    return row;
  }));
}

settingsRender();
headerPopover(document.getElementById("settings-btn"), document.getElementById("settings-pop"));
document.getElementById("settings-btn").addEventListener("click", () => {
  if (!document.getElementById("settings-pop").hidden) storageLoad();
});
