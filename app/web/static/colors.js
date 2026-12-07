// ALL THE COLOURS OF THE INTERFACE are in this file (loaded first, in the <head>).
//
//   MODES   the themes (surfaces): "dark" (Dark glass), "paper" (Light paper), "night" (Dark paper).
//           vars    CSS variables of the theme (backgrounds, cards, text, ink of borders and shadows,
//                   status colours, grain...). Written as is in the page.
//           chart   what the charts take from the surface (text, grid, tooltip...), same theme.
//           preview the three dots of the theme in the palette bubble.
//   SETS    the colour sets of each theme: interface accent + data colours (sports, intensity families).
//           green = run / endurance, blue = ride / marathon pace, violet = hike, amber = threshold,
//           red = MAS / alerts, teal = secondary. Amber and red stay warm everywhere (alert colours).
//           Run / ride / hike take three distinct lightnesses in each set, so that they stay readable
//           side by side in a stack, including with deuteranopia.
//
// To try a colour: change it here and reload. The variables derived from these ones (borders, veils,
// input fields...) are computed in style.css from --ink-rgb, --accent-rgb... and follow.
// Not here: the status colours of a few badges (shell.css, overview.css) and the map tiles.
//
// The CSS is generated below (buildThemeCss), before the first paint; theme.js carries the data colours
// into the charts, accent.js draws the palette bubble.

// Light paper grain: noise tinted with r g b (0-1); more or less yellow through these three numbers
function paperGrain(r, g, b) {
  return `url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='220' height='220'%3E%3Cfilter id='n'%3E%3CfeTurbulence type='fractalNoise' baseFrequency='0.85' numOctaves='3' stitchTiles='stitch'/%3E%3CfeColorMatrix values='0 0 0 0 ${r} 0 0 0 0 ${g} 0 0 0 0 ${b} 0 0 0 0.55 0'/%3E%3C/filter%3E%3Crect width='100%25' height='100%25' filter='url(%23n)'/%3E%3C/svg%3E") repeat`;
}

const MODES = {
  paper: {
    store: "accent-paper",
    label: "Light paper", hint: "off-white paper with grain, sober colours, no glow",
    preview: ["#f6f6f6", "#fcfcfc", "#2a2b2d"],
    // Off-white paper (slightly cool), grain, white cards, neutral ink, soft shadows; no glow, no blur
    vars: {
      "color-scheme": "light",
      "--bg": "#f6f6f6",
      "--bg-glow-1": "transparent",
      "--bg-glow-2": "transparent",
      "--glass": "rgba(253, 253, 253, 0.88)",
      "--glass-strong": "rgba(255, 255, 255, 0.95)",
      "--glass-highlight": "transparent",
      "--glass-blur": "none",
      "--text": "#2a2b2d",
      "--text-muted": "#606164",
      "--text-faint": "#78797c",
      "--green": "#5f9a63",
      "--green-text": "#3d7743",
      "--amber-text": "#94590f",
      "--red": "#c45a54",
      "--red-text": "#a63f39",
      "--popover-bg": "rgba(255, 255, 255, 0.98)",
      "--ink-rgb": "44, 45, 48",
      "--shadow-rgb": "60, 61, 64",
      "--shadow-k": "0.22",
      "--surface-solid": "#fcfcfc",
      "--surface-solid-2": "#f5f5f6",
      "--popover-solid": "#ffffff",
      "--option-bg": "#ffffff",
      "--backdrop": "rgba(40, 41, 44, 0.25)",
      "--map-filter": "grayscale(0.65) brightness(1.04) contrast(0.9)",
      "--texture": paperGrain(0.2, 0.2, 0.21),
      "--texture-opacity": "0.3",
      "--sidebar-bg": "rgba(240, 240, 241, 0.72)",
      "--sidebar-bg-narrow": "rgba(246, 246, 247, 0.95)",
      "--data-text-mix": "55%",
    },
    chart: { text: "#626366", grid: "rgba(44, 45, 48, 0.09)", surface: "#fcfcfc", white: "#38393b", grey: "#a0a1a4",
      slate: "#cfd0d2", tooltipBg: "#ffffff", tooltipBorder: "rgba(44, 45, 48, 0.18)", tooltipText: "#2a2b2d" },
  },
  night: {
    store: "accent-night",
    label: "Dark paper", hint: "neutral dark grey paper with grain, flat cards, no glow",
    preview: ["#222325", "#2b2c2e", "#ecedee"],
    // The Light paper look on a dark, neutral grey (no warm tint): grain, flat cards, soft shadows
    vars: {
      "color-scheme": "dark",
      "--bg": "#222325",
      "--bg-glow-1": "transparent",
      "--bg-glow-2": "transparent",
      "--glass": "rgba(43, 44, 46, 0.9)",
      "--glass-strong": "rgba(49, 50, 52, 0.95)",
      "--glass-highlight": "transparent",
      "--glass-blur": "none",
      "--text": "#ecedee",
      "--text-muted": "#b1b3b6",
      "--text-faint": "#8b8d91",
      "--green": "#6fc97f",
      "--green-text": "#9ee6a8",
      "--amber-text": "#ffbe55",
      "--red": "#ff6b64",
      "--red-text": "#ff9a94",
      "--popover-bg": "rgba(47, 48, 50, 0.98)",
      "--ink-rgb": "255, 255, 255",
      "--shadow-rgb": "0, 0, 0",
      "--shadow-k": "0.5",
      "--surface-solid": "#2b2c2e",
      "--surface-solid-2": "#313234",
      "--popover-solid": "#2f3032",
      "--option-bg": "#2c2d2f",
      "--backdrop": "rgba(0, 0, 0, 0.5)",
      "--map-filter": "invert(1) hue-rotate(180deg) grayscale(0.6) brightness(0.88) contrast(0.9)",
      "--texture": paperGrain(1, 1, 1),
      "--texture-opacity": "0.05",
      "--sidebar-bg": "rgba(28, 29, 31, 0.78)",
      "--sidebar-bg-narrow": "rgba(30, 31, 33, 0.96)",
      "--data-text-mix": "100%",
    },
    chart: { text: "#b1b3b6", grid: "rgba(255, 255, 255, 0.07)", surface: "#2b2c2e", white: "#ecedee", grey: "#8b8d91",
      slate: "#4d4f53", tooltipBg: "#2f3032", tooltipBorder: "rgba(255, 255, 255, 0.16)", tooltipText: "#ecedee" },
  },
  dark: {
    store: "accent", // local preference holding the colour set chosen for this theme
    label: "Dark glass", hint: "smoked glass on a dark background",
    preview: ["#070a09", "#1b221e", "#f2f5f1"],
    vars: {
      "color-scheme": "dark",
      "--bg": "#070a09",
      "--bg-glow-2": "rgba(90, 170, 140, 0.05)",
      "--glass": "rgba(24, 31, 28, 0.55)",
      "--glass-strong": "rgba(34, 43, 38, 0.6)",
      "--glass-highlight": "rgba(255, 255, 255, 0.07)",
      "--glass-blur": "blur(22px) saturate(130%)",
      "--text": "#f2f5f1",
      "--text-muted": "#a3aba6",
      "--text-faint": "#737c77",
      "--green": "#5fcf7a",
      "--green-text": "#9ee6a8",
      "--amber-text": "#ffbe55",
      "--red": "#ff5a5f",
      "--red-text": "#ff8a8e",
      "--popover-bg": "rgba(14, 19, 17, 0.96)",
      "--ink-rgb": "255, 255, 255", // veils, borders and hovers: rgba(var(--ink-rgb), a)
      "--shadow-rgb": "0, 0, 0",
      "--shadow-k": "1", // shadow strength
      "--surface-solid": "#141a17", // opaque card tint (outlines between stacked segments, sticky headers)
      "--surface-solid-2": "#18201c",
      "--popover-solid": "#101613", // info bubbles
      "--option-bg": "#121316", // native option list
      "--backdrop": "rgba(0, 0, 0, 0.55)", // behind a modal window
      "--map-filter": "invert(1) hue-rotate(180deg) brightness(0.9) contrast(0.9)", // light OSM tiles darkened
      "--texture": 'url("/static/topo.svg") top center / 100% auto repeat-y',
      "--texture-opacity": "0.06",
      "--sidebar-bg": "rgba(10, 14, 12, 0.72)",
      "--sidebar-bg-narrow": "rgba(12, 16, 14, 0.88)",
      "--data-text-mix": "100%", // share of a data colour when it colours a text (the rest: the ink)
    },
    chart: { text: "#a3aba6", grid: "rgba(255, 255, 255, 0.06)", surface: "#141a17", white: "#f2f5f1", grey: "#7d8681",
      slate: "#4b544f", tooltipBg: "#0e1311", tooltipBorder: "rgba(255, 255, 255, 0.16)", tooltipText: "#f2f5f1" },
  },
};

// accent / hover: interface accent and its hover; onAccent: text on an accent background;
// glow: halo of the background (dark themes only)
const SETS = {
  "forest": { mode: "paper", label: "Forest", hint: "earthy greens, from sage to pine",
    accent: "#3e5f42", hover: "#334f37", onAccent: "#ffffff",
    green: "#5a8a5c", blue: "#2f4a40", violet: "#a6b38c", amber: "#c99350", red: "#b8584f", teal: "#7d9f8f" },
  "sand": { mode: "paper", label: "Sand", hint: "cinnamon, latte and toasted brown",
    accent: "#7c573a", hover: "#674830", onAccent: "#ffffff",
    green: "#9c6a47", blue: "#dfb893", violet: "#5e4330", amber: "#d08a3a", red: "#b5524a", teal: "#b08a6d" },
  "dusk": { mode: "paper", label: "Dusk", hint: "night blue, slate and peach",
    accent: "#2b4b5c", hover: "#223d4b", onAccent: "#ffffff",
    green: "#3d6377", blue: "#a9b4c2", violet: "#eeaa78", amber: "#e0a060", red: "#c4604f", teal: "#6f8ea3" },
  "sky": { mode: "paper", label: "Sky", hint: "sky blue, cobalt and navy",
    accent: "#266ca9", hover: "#0f2573", onAccent: "#ffffff",
    green: "#266ca9", blue: "#0f2573", violet: "#ade1fb", amber: "#dda15e", red: "#c4604f", teal: "#6fa3cf" },
  // Dark paper: the same four colour sets as Light paper, lightened to read on the dark paper
  "forest-night": { mode: "night", label: "Forest", hint: "earthy greens, from sage to pine",
    accent: "#8fbf93", hover: "#a8d0ab", onAccent: "#10200f",
    green: "#7fb283", blue: "#4f7a66", violet: "#cfdcb4", amber: "#e0b268", red: "#e07a70", teal: "#9cc4b2" },
  "sand-night": { mode: "night", label: "Sand", hint: "cinnamon, latte and toasted brown",
    accent: "#d4a77c", hover: "#e2bd98", onAccent: "#2a1a0c",
    green: "#c48a5e", blue: "#ecd0b0", violet: "#8a6648", amber: "#e0a050", red: "#d9776c", teal: "#c9a68a" },
  "dusk-night": { mode: "night", label: "Dusk", hint: "night blue, slate and peach",
    accent: "#8fb3c9", hover: "#a9c6d8", onAccent: "#0d1b24",
    green: "#6f9bb3", blue: "#c4cdd8", violet: "#e8975f", amber: "#e8b070", red: "#de7a68", teal: "#8fb0c4" },
  "sky-night": { mode: "night", label: "Sky", hint: "sky blue, cobalt and navy",
    accent: "#5fa8e0", hover: "#8cc2ec", onAccent: "#04152b",
    green: "#4d95d1", blue: "#2f74d0", violet: "#bfe9ff", amber: "#e8b070", red: "#de7a68", teal: "#7fb8e0" },
  "forest-dark": { mode: "dark", label: "Jungle", hint: "mint to deep green",
    accent: "#7fdcb0", hover: "#a3e8c6", onAccent: "#06170f", glow: "rgba(110, 200, 160, 0.07)",
    green: "#7fdcb0", blue: "#3fa37e", violet: "#d4f5e4", amber: "#f0b35a", red: "#ff6b6b", teal: "#5cc0b8" },
  "warm": { mode: "dark", label: "Warm", hint: "honey, orange and red",
    accent: "#f2b33d", hover: "#f6c66a", onAccent: "#1f1203", glow: "rgba(240, 160, 60, 0.07)",
    green: "#f6c344", blue: "#e5852e", violet: "#fde6b0", amber: "#d9642a", red: "#ff3b30", teal: "#f3d27a" },
  "ocean": { mode: "dark", label: "Ocean", hint: "light to navy blues",
    accent: "#6fc4ec", hover: "#97d5f2", onAccent: "#031423", glow: "rgba(80, 160, 230, 0.08)",
    green: "#6fc4ec", blue: "#2f7fd0", violet: "#c9ecf8", amber: "#f0a13a", red: "#ff6b81", teal: "#4fd1e0" },
  "electrique": { mode: "dark", label: "Electric", hint: "electric green (original theme)",
    accent: "#c6f24e", hover: "#d6fa72", onAccent: "#0c1405", glow: "rgba(150, 220, 90, 0.07)",
    green: "#a6dd5c", blue: "#4db4ec", violet: "#b59cf2", amber: "#f0a13a", red: "#ff5a5f", teal: "#3fd0c0" },
};

const DEFAULT_MODE = "paper";
const DEFAULT_THEME = "forest";
const DEFAULT_THEME_BY_MODE = { dark: "forest-dark", paper: "forest", night: "forest-night" };
// colour set drawn by the theme block itself (no data-accent attribute)
const CSS_BASE_THEME = { dark: "electrique", paper: "forest", night: "forest-night" };
// old keys of the colour picker and removed sets → sets
const THEME_ALIASES = { green: "electrique", blue: "ocean", magenta: "electrique", synthwave: "electrique", white: "forest-dark", monochrome: "forest-dark", graphite: "forest", orange: "warm", braise: "warm", slate: "forest", sage: "forest", olive: "sky" };

// names kept for theme.js / accent.js
const THEME_MODES = MODES;
const THEMES = SETS;
const THEME_SURFACES = Object.fromEntries(Object.entries(MODES).map(([m, t]) => [m, t.chart]));

// CSS of a colour set: accent, and the data colours carried into the sport variables
function setVars(t) {
  const rgb = [1, 3, 5].map((i) => parseInt(t.accent.slice(i, i + 2), 16)).join(", ");
  const v = {
    "--accent": t.accent, "--accent-rgb": rgb, "--accent-hover": t.hover, "--on-accent": t.onAccent,
    "--sport-run": t.green, "--sport-ride": t.blue, "--sport-hike": t.violet, "--sport-swim": t.teal,
    "--data-green": t.green, "--data-blue": t.blue, "--data-violet": t.violet, "--data-amber": t.amber,
    "--data-red": t.red, "--data-teal": t.teal,
  };
  if (t.glow) v["--bg-glow-1"] = t.glow;
  return v;
}

function buildThemeCss() {
  const block = (selector, vars) => `${selector} {\n${Object.entries(vars).map(([k, v]) => `  ${k}: ${v};`).join("\n")}\n}\n`;
  let css = "";
  Object.entries(MODES).forEach(([mode, m]) => {
    const base = SETS[CSS_BASE_THEME[mode]];
    const modeSel = mode === "dark" ? ":root" : `:root[data-theme="${mode}"]`;
    css += block(modeSel, { ...m.vars, ...setVars(base) });
    Object.entries(SETS).filter(([k, t]) => t.mode === mode && t !== base).forEach(([k, t]) => {
      css += block(mode === "dark" ? `:root[data-accent="${k}"]` : `:root[data-theme="${mode}"][data-accent="${k}"]`, setVars(t));
    });
  });
  return css;
}

(function applyThemeCss() {
  const style = document.createElement("style");
  style.id = "theme-colors";
  style.textContent = buildThemeCss();
  document.head.appendChild(style);
})();
