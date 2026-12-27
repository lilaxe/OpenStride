// Interface theme: button at the top right, bubble with three lists:
// - Theme: the surfaces, data-theme attribute on <html>;
// - Colours: the colour sets of that theme, data-accent attribute (interface accent and data colours);
// - Background: the drawing behind the cards, data-background attribute.
// Then the tabs are redrawn (not for a background). Choices kept as local preferences, read from the <head> (no flash):
// "theme-mode", one colour set per theme (see MODES in colors.js), "background".

const THEME_STORE = Object.fromEntries(Object.entries(MODES).map(([m, t]) => [m, t.store]));

function currentMode() {
  return themeMode(document.documentElement.dataset.theme);
}

function currentTheme() {
  const mode = currentMode();
  return themeKey(document.documentElement.dataset.accent || CSS_BASE_THEME[mode], mode);
}

// Colour set of a printed page, always on Light paper: the one on screen when it exists there, else the last one chosen for it
function printTheme() {
  const { label } = SETS[currentTheme()];
  const twin = Object.keys(SETS).find((k) => SETS[k].mode === "paper" && SETS[k].label === label);
  let chosen = null;
  try {
    chosen = localStorage.getItem(MODES.paper.store);
  } catch (e) { /* storage unavailable: default set */ }
  return twin || themeKey(chosen, "paper");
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
  // charts redrawn with the new colours, from the data on screen (api_memo.js)
  if (!redraw) return;
  if (typeof tabsThemeChanged === "function") tabsThemeChanged(); // tabs.js
  if (typeof refreshAllTabs === "function") apiReplay(refreshAllTabs);
}

function applyBackground(key) {
  document.documentElement.dataset.background = key;
  themeStore("background", key);
  themeRenderPicker();
}

// The picker previews the same colour set that selecting the theme will restore.
function savedTheme(mode) {
  let chosen = null;
  try {
    chosen = localStorage.getItem(THEME_STORE[mode]);
  } catch (e) { /* storage unavailable: default set of the theme */ }
  return themeKey(chosen, mode);
}

// Keep forms open while maps, the 3D body and the charts switch themes.
function applyMode(mode) {
  mode = themeMode(mode);
  if (mode === currentMode()) return;
  themeStore("theme-mode", mode);
  document.documentElement.dataset.theme = mode;
  applyThemeSurface(mode);
  applyTheme(savedTheme(mode));
}

// sample of a theme or of a colour set: three dots
function themeDots(colours) {
  const dots = el("span", "accent-dots");
  colours.forEach((c) => {
    const dot = el("i");
    dot.style.background = c;
    dots.appendChild(dot);
  });
  return dots;
}

// colours of a set as drawn on the charts: accent and run (same tint, one dot), ride, hike
const themeSetDots = (t) => [t.accent, t.blue, t.violet];

// one line of the bubble: a sample, then the name
function themeSwatch(pick, { label, hint }, sample, checked, onPick) {
  const b = el("button", "accent-swatch");
  b.type = "button";
  b.title = hint;
  b.dataset.pick = pick;
  b.setAttribute("role", "menuitemradio");
  b.setAttribute("aria-checked", String(checked));
  b.append(sample, label);
  b.addEventListener("click", onPick);
  return b;
}

// bubble content: the themes, the colour sets of the current theme, the backgrounds
function themeRenderPicker() {
  const pop = document.getElementById("accent-pop");
  if (!pop) return;
  const mode = currentMode();
  const key = currentTheme();
  const focused = pop.contains(document.activeElement) ? document.activeElement.dataset.pick : null;
  pop.replaceChildren(
    el("span", "accent-pop-title", "Theme"),
    ...Object.entries(THEME_MODES).map(([m, t]) => {
      const dots = themeDots(t.preview);
      if (m !== mode && t.preview.includes("var(--accent)")) dots.style.setProperty("--accent", THEMES[savedTheme(m)].accent);
      return themeSwatch(m, t, dots, m === mode, () => applyMode(m));
    }),
    el("span", "accent-pop-title", "Colours"),
    ...Object.entries(THEMES).filter(([k]) => themeHasSet(mode, k))
      .map(([k, t]) => themeSwatch(k, t, themeDots(themeSetDots(t)), k === key, () => applyTheme(k))),
    el("span", "accent-pop-title", "Background"),
    ...Object.entries(BACKGROUNDS).map(([k, b]) => themeSwatch(k, b, textIcon(k),
      k === document.documentElement.dataset.background, () => applyBackground(k))),
  );
  if (focused) pop.querySelector(`[data-pick="${focused}"]`)?.focus();
}

// Button and its bubble: open / close, click outside, Escape. Returns the function that opens or closes it.
function headerPopover(btn, pop) {
  const toggle = (open) => {
    pop.hidden = !open;
    btn.setAttribute("aria-expanded", String(open));
  };
  btn.addEventListener("click", () => toggle(pop.hidden));
  document.addEventListener("click", (e) => {
    // the content is rebuilt at each choice: a click inside the bubble keeps it open
    if (!pop.hidden && !pop.contains(e.target) && !btn.contains(e.target) && e.target.isConnected) toggle(false);
  });
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape" && !pop.hidden) {
      toggle(false);
      btn.focus();
    }
  });
  return toggle;
}

(function initThemePicker() {
  const pop = document.getElementById("accent-pop");
  themeRenderPicker();
  headerPopover(document.getElementById("accent-btn"), pop);
})();
