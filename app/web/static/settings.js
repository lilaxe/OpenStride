// Settings of the interface: gear at the top right (same bubble as the themes, accent.js). One entry of
// SETTINGS = one line; `value` reads the choice, `choose` keeps it.

const VERSION_CHECK_KEY = "version-check";

function versionCheckOn() {
  try {
    return localStorage.getItem(VERSION_CHECK_KEY) !== "off";
  } catch (e) {
    return true;
  }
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
];

function settingsRender() {
  document.getElementById("settings-pop").replaceChildren(el("span", "accent-pop-title", "Settings"), ...SETTINGS.map((s) => {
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
