// ALL THE COLOURS OF THE INTERFACE are in this file (loaded first, in the <head>).
//
//   MODES   the themes (surfaces). A theme can share another theme's palettes while keeping its own selection.
//           vars    CSS variables of the theme (backgrounds, cards, text, ink of borders and shadows,
//                   status colours, grain...). Written as is in the page.
//           chart   what the charts take from the surface (text, grid, tooltip...), same theme.
//           preview the three dots of the theme in the palette bubble.
//   SETS    the colour sets of each theme: interface accent + data colours (sports, intensity families).
//           green = run / endurance, blue = ride / marathon pace, violet = hike, amber = threshold,
//           red = MAS / alerts, teal = secondary. Amber and red stay warm everywhere (alert colours).
//           Run / ride / hike take three distinct lightnesses in each set, so that they stay readable
//           side by side in a stack, including with deuteranopia. Run / endurance keeps the tint of the accent, the
//           first dot of the set in the palette bubble. Checked by
//           tests/ui/test_palettes.py: run it after changing a colour.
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
      "--text-faint": "#68696c",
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
      "--texture": paperGrain(0.2, 0.2, 0.21),
      "--texture-opacity": "0.3",
      "--pattern-ink": "rgba(var(--ink-rgb), calc(0.12 * var(--pattern-k)))", // drawing of the background (BACKGROUNDS)
      "--sidebar-bg": "rgba(240, 240, 241, 0.56)",
      "--sidebar-bg-narrow": "#f6f6f7",
      "--data-text-mix": "46%",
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
      "--text-muted": "#babcbf",
      "--text-faint": "#a2a4a8",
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
      "--texture": paperGrain(1, 1, 1),
      "--texture-opacity": "0.05",
      "--pattern-ink": "rgba(var(--ink-rgb), calc(0.06 * var(--pattern-k)))",
      "--sidebar-bg": "rgba(28, 29, 31, 0.58)",
      "--sidebar-bg-narrow": "#1e1f21",
      "--data-text-mix": "62%",
    },
    chart: { text: "#b1b3b6", grid: "rgba(255, 255, 255, 0.07)", surface: "#2b2c2e", white: "#ecedee", grey: "#8b8d91",
      slate: "#4d4f53", tooltipBg: "#2f3032", tooltipBorder: "rgba(255, 255, 255, 0.16)", tooltipText: "#ecedee" },
  },
  dark: {
    store: "accent", // local preference holding the colour set chosen for this theme
    label: "Carbon", hint: "smoked glass on a dark background",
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
      "--text-faint": "#8d9691",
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
      "--texture": "none",
      "--texture-opacity": "1",
      "--pattern-ink": "rgba(var(--accent-rgb), calc(0.1 * var(--pattern-k)))",
      "--sidebar-bg": "rgba(10, 14, 12, 0.54)",
      "--sidebar-bg-narrow": "#0c100e",
      "--data-text-mix": "76%", // share of a data colour when it colours a text (the rest: the ink)
    },
    chart: { text: "#a3aba6", grid: "rgba(255, 255, 255, 0.06)", surface: "#141a17", white: "#f2f5f1", grey: "#7d8681",
      slate: "#4b544f", tooltipBg: "#0e1311", tooltipBorder: "rgba(255, 255, 255, 0.16)", tooltipText: "#f2f5f1" },
  },
  // Neutral glass lets the selected accent tint the drawing, the cards and the sidebar.
  // Chart inks stay neutral so they do not compete with the series.
  "liquid-light": {
    store: "accent-liquid-light", palettes: "paper",
    label: "Liquid Glass Light", hint: "clear glass tinted by the selected colour set",
    preview: ["var(--accent)", "#f5f5f5", "#242424"],
    vars: {
      "color-scheme": "light",
      "--bg": "color-mix(in srgb, var(--accent) 8%, #f7f7f7)",
      "--liquid-tint": "rgba(var(--accent-rgb), 0.18)",
      "--glass": "rgba(255, 255, 255, 0.61)",
      "--glass-strong": "rgba(255, 255, 255, 0.79)",
      "--glass-highlight": "rgba(255, 255, 255, 0.78)",
      "--glass-blur": "blur(16px)",
      "--text": "#242424",
      "--text-muted": "#484848",
      "--text-faint": "#595959",
      "--green": "#38855f", "--green-text": "#14643e",
      "--amber-text": "#834310",
      "--red": "#bd4850", "--red-text": "#982e42",
      "--popover-bg": "rgba(255, 255, 255, 0.92)",
      "--ink-rgb": "32, 32, 32",
      "--shadow-rgb": "24, 24, 24", "--shadow-k": "0.26",
      "--surface-solid": "#f5f5f5", "--surface-solid-2": "#eeeeee",
      "--popover-solid": "#fcfcfc", "--option-bg": "#fcfcfc",
      "--backdrop": "rgba(24, 24, 24, 0.28)",
      "--texture": "none",
      "--pattern-ink": "rgba(var(--accent-rgb), calc(0.16 * var(--pattern-k)))",
      "--sidebar-bg": "rgba(255, 255, 255, 0.37)", "--sidebar-bg-narrow": "#f5f5f5",
      "--data-text-mix": "42%",
    },
    chart: { text: "#525252", grid: "rgba(32, 32, 32, 0.1)", surface: "#f5f5f5", white: "#303030", grey: "#909090",
      slate: "#c6c6c6", tooltipBg: "#fcfcfc", tooltipBorder: "rgba(32, 32, 32, 0.18)", tooltipText: "#242424" },
  },
  "liquid-dark": {
    store: "accent-liquid-dark", palettes: "dark",
    label: "Liquid Glass Dark", hint: "smoked glass tinted by the selected colour set",
    preview: ["var(--accent)", "#242424", "#f5f5f5"],
    vars: {
      "color-scheme": "dark",
      "--bg": "color-mix(in srgb, var(--accent) 4%, #101010)",
      "--liquid-tint": "rgba(var(--accent-rgb), 0.15)",
      "--glass": "rgba(35, 35, 35, 0.54)",
      "--glass-strong": "rgba(50, 50, 50, 0.58)",
      "--glass-highlight": "rgba(255, 255, 255, 0.24)",
      "--glass-blur": "blur(16px)",
      "--text": "#f5f5f5",
      "--text-muted": "#cdcdcd",
      "--text-faint": "#b0b0b0",
      "--green": "#58d99d", "--green-text": "#95efc7",
      "--amber-text": "#ffce81",
      "--red": "#ff6d7f", "--red-text": "#ffa5aa",
      "--popover-bg": "rgba(30, 30, 30, 0.91)",
      "--ink-rgb": "255, 255, 255",
      "--shadow-rgb": "0, 0, 0", "--shadow-k": "0.72",
      "--surface-solid": "#242424", "--surface-solid-2": "#2c2c2c",
      "--popover-solid": "#1e1e1e", "--option-bg": "#242424",
      "--backdrop": "rgba(0, 0, 0, 0.55)",
      "--texture": "none",
      "--pattern-ink": "rgba(var(--accent-rgb), calc(0.13 * var(--pattern-k)))",
      "--sidebar-bg": "rgba(16, 16, 16, 0.46)", "--sidebar-bg-narrow": "#202020",
      "--data-text-mix": "60%",
    },
    chart: { text: "#c5c5c5", grid: "rgba(255, 255, 255, 0.09)", surface: "#242424", white: "#f5f5f5", grey: "#989898",
      slate: "#575757", tooltipBg: "#1e1e1e", tooltipBorder: "rgba(255, 255, 255, 0.2)", tooltipText: "#f5f5f5" },
  },
};

// accent / hover: interface accent and its hover; onAccent: text on an accent background;
// glow: halo of the background (dark themes only)
const SETS = {
  "forest": { mode: "paper", label: "Forest", hint: "earthy greens, from sage to pine",
    accent: "#3e5f42", hover: "#334f37", onAccent: "#ffffff",
    green: "#547f60", blue: "#2c473c", violet: "#98ae90", amber: "#d18d47", red: "#c14c34", teal: "#63988f" },
  "sand": { mode: "paper", label: "Sand", hint: "cinnamon, latte and toasted brown",
    accent: "#7c573a", hover: "#674830", onAccent: "#ffffff",
    green: "#896d4f", blue: "#c2a197", violet: "#5a2d19", amber: "#d4790d", red: "#a12a31", teal: "#a78664" },
  "dusk": { mode: "paper", label: "Dusk", hint: "night blue, slate and peach",
    accent: "#2b4b5c", hover: "#223d4b", onAccent: "#ffffff",
    green: "#326580", blue: "#8b98af", violet: "#ef9075", amber: "#ca8300", red: "#a85753", teal: "#56839f" },
  "sky": { mode: "paper", label: "Sky", hint: "sky blue, cobalt and navy",
    accent: "#1c5f9e", hover: "#164e86", onAccent: "#ffffff",
    green: "#106dc0", blue: "#0c247e", violet: "#81afd5", amber: "#d49750", red: "#bf5a4e", teal: "#578dca" },
  // Dark paper: the same four colour sets as Light paper, lightened to read on the dark paper
  "forest-night": { mode: "night", label: "Forest", hint: "earthy greens, from sage to pine",
    accent: "#8fbf93", hover: "#a8d0ab", onAccent: "#10200f",
    green: "#82af7a", blue: "#5c7c71", violet: "#c8e0b6", amber: "#ecb83d", red: "#f995a4", teal: "#89c4b4" },
  "sand-night": { mode: "night", label: "Sand", hint: "cinnamon, latte and toasted brown",
    accent: "#d4a77c", hover: "#e2bd98", onAccent: "#2a1a0c",
    green: "#cc9143", blue: "#fdeed4", violet: "#8c6f60", amber: "#dfbe98", red: "#fb7083", teal: "#bda68e" },
  "dusk-night": { mode: "night", label: "Dusk", hint: "night blue, slate and peach",
    accent: "#8fb3c9", hover: "#a9c6d8", onAccent: "#0d1b24",
    green: "#5a92ae", blue: "#c6d5eb", violet: "#fa8735", amber: "#f1be77", red: "#b97065", teal: "#79b6ce" },
  "sky-night": { mode: "night", label: "Sky", hint: "sky blue, cobalt and navy",
    accent: "#72b9f1", hover: "#8cc2ec", onAccent: "#04152b",
    green: "#6aa1ce", blue: "#1f70ec", violet: "#bbeafa", amber: "#e1b57e", red: "#cd7566", teal: "#89c0e8" },
  "forest-dark": { mode: "dark", label: "Jungle", hint: "mint to deep green",
    accent: "#7fdcb0", hover: "#a3e8c6", onAccent: "#06170f", glow: "rgba(110, 200, 160, 0.07)",
    green: "#61e1aa", blue: "#46a485", violet: "#dff6e6", amber: "#f1ae59", red: "#f76671", teal: "#26c6c6" },
  "warm": { mode: "dark", label: "Warm", hint: "honey, orange and red",
    accent: "#f2b33d", hover: "#f6c66a", onAccent: "#1f1203", glow: "rgba(240, 160, 60, 0.07)",
    green: "#fac420", blue: "#ef8a4b", violet: "#fef2c6", amber: "#b26954", red: "#fe0d08", teal: "#ebd295" },
  "ocean": { mode: "dark", label: "Ocean", hint: "light to navy blues",
    accent: "#6fc4ec", hover: "#97d5f2", onAccent: "#031423", glow: "rgba(80, 160, 230, 0.08)",
    green: "#79b8e3", blue: "#167ae6", violet: "#c1edfd", amber: "#e7a144", red: "#f7708e", teal: "#2dd6d8" },
  "electrique": { mode: "dark", label: "Electric", hint: "electric green (original theme)",
    accent: "#c6f24e", hover: "#d6fa72", onAccent: "#0c1405", glow: "rgba(150, 220, 90, 0.07)",
    green: "#aef168", blue: "#57c1ee", violet: "#9384e3", amber: "#f59d34", red: "#f95b6c", teal: "#24d6bc" },
};

// Drawing of the background, the same in every theme: a mask filled with --pattern-ink (style.css); icons: icons.js.
// Drawings: scripts/make_topo_texture.py, make_track_texture.py, make_backgrounds.py
const pageDrawing = (file) => ({ image: `url("/static/${file}")`, size: "100% auto", repeat: "repeat-y" });
const BACKGROUNDS = {
  topo: { label: "Contour lines", hint: "relief of a topographic map", ...pageDrawing("topo.svg") },
  relief: { label: "Dotted relief", hint: "hills drawn by dots", ...pageDrawing("relief.svg") },
  waves: { label: "Dotted waves", hint: "swell drawn by dots", ...pageDrawing("waves.svg") },
  ridges: { label: "Ridges", hint: "elevation profiles one behind the other", ...pageDrawing("ridges.svg") },
  track: { label: "Track", hint: "lanes of an athletics track", ...pageDrawing("track.svg"), strength: 2 }, // lines that fade
  grid: { label: "Grid", hint: "squared paper", size: "26px 26px", repeat: "repeat",
    image: "linear-gradient(#000 1px, transparent 1px), linear-gradient(90deg, #000 1px, transparent 1px)" }, // fixed: mask, no colour
  none: { label: "None", hint: "plain background" },
};
const DEFAULT_BACKGROUND = "topo";

const DEFAULT_MODE = "paper";
const DEFAULT_THEME = "forest";
const DEFAULT_THEME_BY_MODE = { dark: "forest-dark", paper: "forest", night: "forest-night", "liquid-light": "forest", "liquid-dark": "forest-dark" };
// colour set drawn by the theme block itself (no data-accent attribute)
const CSS_BASE_THEME = { ...DEFAULT_THEME_BY_MODE, dark: "electrique" };
// old keys of the colour picker and removed sets → sets
const THEME_ALIASES = { green: "electrique", blue: "ocean", magenta: "electrique", synthwave: "electrique", white: "forest-dark", monochrome: "forest-dark", graphite: "forest", orange: "warm", braise: "warm", slate: "forest", sage: "forest", olive: "sky" };

// names kept for theme.js / accent.js
const THEME_MODES = MODES;
const THEMES = SETS;
const THEME_SURFACES = Object.fromEntries(Object.entries(MODES).map(([m, t]) => [m, t.chart]));

function themeHasSet(mode, key) {
  return SETS[key]?.mode === (MODES[mode].palettes || mode);
}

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
    Object.entries(SETS).filter(([k, t]) => themeHasSet(mode, k) && t !== base).forEach(([k, t]) => {
      css += block(mode === "dark" ? `:root[data-accent="${k}"]` : `:root[data-theme="${mode}"][data-accent="${k}"]`, setVars(t));
    });
  });
  Object.entries(BACKGROUNDS).filter(([, b]) => b.image).forEach(([k, b]) => {
    css += block(`:root[data-background="${k}"]`, { "--pattern": b.image, "--pattern-size": b.size, "--pattern-repeat": b.repeat,
      "--pattern-k": b.strength || 1 });
  });
  return css;
}

(function applyThemeCss() {
  const style = document.createElement("style");
  style.id = "theme-colors";
  style.textContent = buildThemeCss();
  document.head.appendChild(style);
})();
