// Interface theme: discreet button at the top right, floating bubble in two levels (theme.js):
// - Theme: the surfaces (Dark glass, Light paper, Dark paper), data-theme attribute on <html> (style.css);
// - Colours: the colour sets of that theme, data-accent attribute (interface accent) and data colours
//   (sports, chart intensities).
// - Info bubbles: Short (essentials on hover, details on click) or Full (everything on hover), tooltip.js.
// Then the tabs are redrawn. Choices kept as local preferences, read from the <head> (no flash):
// "theme-mode", and one colour set per theme (see MODES in colors.js).

const THEME_STORE = Object.fromEntries(Object.entries(MODES).map(([m, t]) => [m, t.store]));

function currentMode() {
  return themeMode(document.documentElement.dataset.theme);
}

function currentTheme() {
  const mode = currentMode();
  return themeKey(document.documentElement.dataset.accent || CSS_BASE_THEME[mode], mode);
}

function themeStore(key, value) {
  try {
    localStorage.setItem(key, value);
  } catch (e) {
    /* storage unavailable: choice kept for this session only */
  }
}


// colour set of the current theme
function applyTheme(key, redraw = true) {
  const mode = currentMode();
  key = themeKey(key, mode);
  if (key === CSS_BASE_THEME[mode]) delete document.documentElement.dataset.accent;
  else document.documentElement.dataset.accent = key;
  applyThemePalette(key);
  themeStore(THEME_STORE[mode], key);
  themeRenderPicker();
  // charts redrawn with the new colours (data re-read, AI analyses cached)
  if (redraw && typeof refreshAllTabs === "function") refreshAllTabs();
}

// theme (surfaces): stored, then the page is reloaded so that every chart, the map and the canvases are
// rebuilt with the new surface (the head script applies it before display, with its last colour set);
// the open tab is kept
function applyMode(mode) {
  mode = themeMode(mode);
  if (mode === currentMode()) return;
  themeStore("theme-mode", mode);
  // the open tab comes back after the reload (tab link #name, tabs.js)
  if (typeof currentTab === "string") history.replaceState(null, "", `${location.pathname}${location.search}#${currentTab}`);
  location.reload();
}

function themeSwatch(cls, label, hint, colors, checked, onClick) {
  const b = el("button", cls);
  b.type = "button";
  b.title = hint;
  b.setAttribute("role", "menuitemradio");
  b.setAttribute("aria-checked", String(checked));
  const dots = el("span", "accent-dots");
  colors.forEach((c) => {
    const dot = el("i");
    dot.style.background = c;
    dots.appendChild(dot);
  });
  b.append(dots, document.createTextNode(label));
  b.addEventListener("click", onClick);
  return b;
}

// bubble content: the themes, then the colour sets of the current theme
function themeRenderPicker() {
  const pop = document.getElementById("accent-pop");
  if (!pop) return;
  const mode = currentMode();
  const key = currentTheme();
  pop.replaceChildren(el("span", "accent-pop-title", "Theme"));
  Object.entries(THEME_MODES).forEach(([m, t]) => {
    pop.appendChild(themeSwatch("accent-swatch accent-mode", t.label, t.hint, t.preview, m === mode, () => applyMode(m)));
  });
  pop.appendChild(el("span", "accent-pop-title", "Colours"));
  Object.entries(THEMES).filter(([, t]) => t.mode === mode).forEach(([k, t]) => {
    pop.appendChild(themeSwatch("accent-swatch", t.label, t.hint, [t.accent, t.blue, t.violet], k === key, () => applyTheme(k)));
  });
  // ⓘ bubbles: essentials on hover (click for details) or everything on hover (tooltip.js)
  pop.appendChild(el("span", "accent-pop-title", "Info bubbles"));
  const level = ibLevel();
  [["short", "Short", "Essentials on hover; click the ⓘ for the details"],
    ["full", "Full", "Every detail on hover"]].forEach(([k, label, hint]) => {
    const b = themeSwatch("accent-swatch accent-ib", label, hint, [], k === level, () => {
      ibSetLevel(k);
      themeRenderPicker();
    });
    pop.appendChild(b);
  });
}

(function initThemePicker() {
  const btn = document.getElementById("accent-btn");
  const pop = document.getElementById("accent-pop");
  themeRenderPicker();
  const toggle = (open) => {
    pop.hidden = !open;
    btn.setAttribute("aria-expanded", String(open));
  };
  btn.addEventListener("click", (e) => {
    e.stopPropagation();
    toggle(pop.hidden);
  });
  document.addEventListener("click", (e) => {
    // the content is rebuilt at each choice: a click inside the bubble keeps it open
    if (!pop.hidden && !pop.contains(e.target) && e.target.isConnected) toggle(false);
  });
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape" && !pop.hidden) {
      toggle(false);
      btn.focus();
    }
  });
})();
