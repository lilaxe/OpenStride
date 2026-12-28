// Line icons of the interface (viewBox 0 0 24 24, drawn with the text colour or the accent): sports, workouts, weather.
// No emoji in the interface: they change with the system and ignore the themes.
const CLOUD = "M7 18h9.5a4 4 0 0 0 .4-8A5.5 5.5 0 0 0 6.3 11.2 3.5 3.5 0 0 0 7 18z";
const CLOUD_HIGH = "M7 14h9.5a4 4 0 0 0 .4-8A5.5 5.5 0 0 0 6.3 7.2 3.5 3.5 0 0 0 7 14z";
const ICON_PATHS = {
  run: '<circle cx="15" cy="5" r="2"/><path d="M6 11l4-3 4 2 2 3h3M11 9l-1 6-4 5M10 15l4 2 1 4"/>',
  trail: '<path d="M3 19l6-10 4 6 2-3 6 7z"/>',
  ride: '<circle cx="6" cy="16" r="3.5"/><circle cx="18" cy="16" r="3.5"/><path d="M6 16l4-7h5l3 7M10 9l2 7h-6M13 6h3"/>',
  hike: '<circle cx="12" cy="4" r="2"/><path d="M12 7l-1.5 6 3 3v5M10.5 13l-2.5 8M11.5 8.5l3.5 2.5M11 9l-3 3M17 11l1 10"/>',
  swim: '<circle cx="16" cy="6" r="2"/><path d="M3 17c1.5 1 3 1 4.5 0s3-1 4.5 0 3 1 4.5 0 3-1 4.5 0M6 13l4-4 3 3 3-2"/>',
  // workouts
  quality: '<path d="M13 3L5.5 13.5H11L10 21l8-11h-5.5z"/>',
  strength: '<path d="M7 12h10M7 7v10M17 7v10M3.5 9.5v5M20.5 9.5v5"/>',
  race: '<path d="M5.5 21V4h13l-3.5 4 3.5 4h-13"/>',
  // other sports of a plan (plan_sports.js)
  ski: '<circle cx="15.5" cy="4.5" r="1.8"/><path d="M13.5 7.5L9 10.5l4 2.5-2.5 4M13 9.5l5 2.5M3 14.5l17 6.5"/>',
  xc_ski: '<circle cx="14" cy="4" r="1.8"/><path d="M12.5 7.5L11 13l3 2.5V20M11 13l-3.5 6.5M12.5 8.5l4.5 2.5v9M3 21.5h18"/>',
  snowshoe: '<ellipse cx="12" cy="9.5" rx="4.5" ry="7"/><path d="M12 16.5V22M7.8 7.5h8.4M7.8 12h8.4"/>',
  tennis: '<ellipse cx="9.5" cy="9" rx="5" ry="6.5" transform="rotate(-35 9.5 9)"/><path d="M13.2 14.3L18.5 21"/><circle cx="19" cy="6" r="1.8"/>',
  padel: '<circle cx="10" cy="9" r="6"/><path d="M14 13.5l5 7M8 7.5h.01M12 7.5h.01M10 11h.01"/>',
  badminton: '<circle cx="7" cy="17" r="2.8"/><path d="M5 14.7L10.5 4l9.5 9.5L9.3 19M8.5 14.8L15 8.7"/>',
  football: '<circle cx="12" cy="12" r="8.5"/><path d="M12 8l3.8 2.8-1.5 4.4H9.7l-1.5-4.4zM12 8V3.5M15.8 10.8l4.3-1.4M14.3 15.2l2.7 3.6M9.7 15.2L7 18.8M8.2 10.8L3.9 9.4"/>',
  team: '<circle cx="12" cy="12" r="8.5"/><path d="M12 12c0-4 1.5-6.5 4.5-7.2M12 12c3.5 2 6.5 1.9 8.3.4M12 12c-3.5 2-4.7 4.8-3.7 7.6M12 12c-3.5-2-6.5-1.8-8.2 0"/>',
  climbing: '<circle cx="10.5" cy="5" r="2"/><path d="M18.5 3v18M10.5 8.5L9.5 14l4 1.5 5-1M9.5 14L6 20M10.5 9.5l8-3"/>',
  rowing: '<circle cx="8.5" cy="5" r="1.8"/><path d="M8 8l1 5.5h6M8.5 9.5l5.5 1M17 6l-6 10M3 16.5h18L18.5 20h-13z"/>',
  combat: '<path d="M7 15V8a4.5 4.5 0 0 1 4.5-4.5H14A4.5 4.5 0 0 1 18.5 8v3.5L16.5 15v5H7zM7 15h9.5M7 11.5a2.5 2.5 0 0 1 0-5M11 9h3.5"/>',
  yoga: '<circle cx="12" cy="4.5" r="2"/><path d="M12 7.5v6M12 8.5l-5.5 6M12 8.5l5.5 6M4 19.5c4 0 5-6 8-6s4 6 8 6z"/>',
  dance: '<circle cx="13" cy="4" r="2"/><path d="M13 7l-2 6 3.5 3-1 5M11 13l-4 3.5 1 4M13 8.5l5-3M12.5 8.5L7 7.5"/>',
  other: '<circle cx="12" cy="15.5" r="5"/><path d="M9.5 11L6 3M14.5 11L18 3M10 3l2 4.5L14 3"/>',
  // backgrounds of the theme menu (colors.js, BACKGROUNDS)
  topo: '<path d="M3 8c4-4.5 7.5-1.5 11-3s4.5-2 7-1M3 13.5c5-4.5 8-.5 12-2.5s4-2.5 6-2M3 19c5-4 9-1 12-2.5s4-2 6-1.5"/>',
  relief: '<path stroke-width="3.4" d="M9.7 13h.01M14.3 13h.01M12 9h.01"/><path stroke-width="2.4" d="M5 13h.01M19 13h.01M7.3 9h.01M16.7 9h.01M7.3 17h.01M12 17h.01M16.7 17h.01"/><path stroke-width="1.5" d="M9.7 5h.01M14.3 5h.01M2.7 17h.01M21.3 17h.01M5 20.7h.01M9.7 20.7h.01M14.3 20.7h.01M19 20.7h.01"/>',
  waves: '<path stroke-width="2.6" d="M3 9.5h.01M6 7h.01M9 7.5h.01M3 16.5h.01M6 14h.01M9 14.5h.01M18 11h.01M21 8.5h.01M18 18h.01M21 15.5h.01"/><path stroke-width="1.6" d="M12 10h.01M15 12h.01M12 17h.01M15 19h.01"/>',
  ridges: '<path d="M2.5 11.5L7 6l3.5 4 2.5-2.5 8.5 6.5M2.5 18.5L8 13l3.5 3.5 2.5-2 7.5 5"/>',
  track: '<rect x="2.5" y="5" width="19" height="14" rx="7"/><rect x="6.5" y="9" width="11" height="6" rx="3"/>',
  grid: '<path d="M4 9.3h16M4 14.7h16M9.3 4v16M14.7 4v16"/>',
  none: '<circle cx="12" cy="12" r="8"/><path d="M6.4 17.6L17.6 6.4"/>',
  // sections of the Tuning tab (tuning.js, TN_ICONS)
  phases: '<path d="M2.5 19.5H7v-4h4.5v-5H16V6h2.5v8h3v5.5"/>',
  budget: '<circle cx="12" cy="12" r="8.5"/><path d="M12 3.5V12l6.3 5.7M12 12l-8 2.8"/>',
  needs: '<path d="M3.5 6.5L5 8l3-3.5M3.5 12.5L5 14l3-3.5M3.5 18.5L5 20l3-3.5M12 6.5h9M12 12.5h9M12 18.5h9"/>',
  settings: '<path d="M4 6h9M18 6h2M4 12h3M12 12h8M4 18h10M19 18h1"/><circle cx="15.5" cy="6" r="2.2"/><circle cx="9.5" cy="12" r="2.2"/><circle cx="16.5" cy="18" r="2.2"/>',
  double_quality: '<path d="M8.5 3L3 12.5h4L6 21l6-10H8.5zM18.5 3L13 12.5h4L16 21l6-10h-3.5z"/>',
  route: '<circle cx="5" cy="19" r="2"/><circle cx="19" cy="5" r="2"/><path d="M7 19h7.5a3.5 3.5 0 0 0 0-7h-5a3.5 3.5 0 0 1 0-7H17"/>',
  up_down: '<path d="M8 20V4.5M3.8 8.7L8 4.5l4.2 4.2M16 4v15.5M11.8 15.3l4.2 4.2 4.2-4.2"/>',
  heart: '<path d="M12 20s-7.5-4.6-7.5-10A4.3 4.3 0 0 1 12 7.3 4.3 4.3 0 0 1 19.5 10c0 5.4-7.5 10-7.5 10z"/>',
  stopwatch: '<circle cx="12" cy="13.5" r="7.5"/><path d="M12 13.5V9M9.5 2.5h5M12 2.5V6M18.3 7l1.5-1.5"/>',
  // track planner (map_planner.js)
  turn_left: '<path d="M4.5 4.5v5.5H10"/><path d="M5 10a8 8 0 1 1-1 4"/>',
  turn_right: '<path d="M19.5 4.5v5.5H14"/><path d="M19 10a8 8 0 1 0 1 4"/>',
  view_top: '<path d="M5 5h14v14H5zM12 5v14M5 12h14"/>',
  view_low: '<path d="M8 8.5h8l5.5 9h-19zM12 8.5v9M5.4 12.7h13.2"/>',
  undo: '<path d="M8 5L3.5 9.5 8 14"/><path d="M3.5 9.5H14a5.5 5.5 0 0 1 0 11H9"/>',
  redo: '<path d="M16 5l4.5 4.5L16 14"/><path d="M20.5 9.5H10a5.5 5.5 0 0 0 0 11h5"/>',
  loop: '<circle cx="4.5" cy="19" r="2"/><path d="M4.5 17V9.5a5 5 0 0 1 5-5h5a5 5 0 0 1 5 5V14a5 5 0 0 1-5 5h-5"/><path d="M12.5 16l-3 3 3 3"/>',
  trash: '<path d="M4 6.5h16M9 6.5V4h6v2.5M6 6.5l1 13.5h10l1-13.5M10 10.5v6M14 10.5v6"/>',
  line: '<circle cx="5" cy="19" r="2"/><circle cx="19" cy="5" r="2"/><path d="M6.6 17.4L17.4 6.6"/>',
  lock: '<rect x="5" y="11" width="14" height="9.5" rx="2"/><path d="M8 11V7.5a4 4 0 0 1 8 0V11"/>',
  unlock: '<rect x="5" y="11" width="14" height="9.5" rx="2"/><path d="M8 11V6.5a4 4 0 0 1 7.8-1.2"/>',
  whole: '<path d="M3.5 8.5v-5h5M15.5 3.5h5v5M20.5 15.5v5h-5M8.5 20.5h-5v-5M7.5 15l3-5 3 3.5 3-4.5"/>',
  // signs of the small buttons (signIcon)
  plus: '<path d="M12 5v14M5 12h14"/>',
  minus: '<path d="M5 12h14"/>',
  close: '<path d="M6.5 6.5l11 11M17.5 6.5l-11 11"/>',
  pencil: '<path d="M4.5 19.5l1-4.5L16 4.5l3.5 3.5L9 18.5zM13.5 7l3.5 3.5"/>',
  chevron: '<path d="M6 9.5l6 6 6-6"/>',
  play: '<path d="M7.5 5l11 7-11 7z"/>',
  pause: '<path d="M9 5.5v13M15 5.5v13"/>',
  follow: '<circle cx="12" cy="12" r="6"/><path d="M12 2.5V6M12 18v3.5M2.5 12H6M18 12h3.5M12 12h.01"/>',
  span: '<path d="M3 12h18M7.5 7.5L3 12l4.5 4.5M16.5 7.5L21 12l-4.5 4.5"/>',
  first: '<path d="M12 6l-6 6 6 6M18.5 6l-6 6 6 6"/>',
  last: '<path d="M12 6l6 6-6 6M5.5 6l6 6-6 6"/>',
  before: '<path d="M14.5 6l-6 6 6 6"/>',
  after: '<path d="M9.5 6l6 6-6 6"/>',
  up: '<path d="M12 20V4.5M5.5 11L12 4.5l6.5 6.5"/>',
  down: '<path d="M12 4v15.5M5.5 13l6.5 6.5 6.5-6.5"/>',
  // weather (app/weather/client.py)
  sun: '<circle cx="12" cy="12" r="4"/><path d="M12 3v2.5M12 18.5V21M3 12h2.5M18.5 12H21M5.6 5.6l1.8 1.8M16.6 16.6l1.8 1.8M18.4 5.6l-1.8 1.8M7.4 16.6l-1.8 1.8"/>',
  "part-sun": `<path d="${CLOUD}"/><path d="M7 7.5A3.5 3.5 0 0 1 12 5M8 2.5V4M3.5 4.5l1 1M2.5 9.5H4"/>`,
  cloud: `<path d="${CLOUD}"/>`,
  fog: '<path d="M4 8h12M7 12h13M4 16h10M17 16h3M19 8h1"/>',
  drizzle: `<path d="${CLOUD_HIGH}"/><path d="M9 17.5l-.5 1.5M14 17.5l-.5 1.5"/>`,
  rain: `<path d="${CLOUD_HIGH}"/><path d="M8.5 17l-1.5 4M12.5 17L11 21M16.5 17L15 21"/>`,
  snow: `<path d="${CLOUD_HIGH}"/><path d="M8 18h.01M12 18h.01M16 18h.01M10 21h.01M14 21h.01"/>`,
  snowflake: '<path d="M12 3v18M4.2 7.5l15.6 9M4.2 16.5l15.6-9M9.5 4.5L12 7l2.5-2.5M9.5 19.5L12 17l2.5 2.5"/>',
  storm: `<path d="${CLOUD_HIGH}"/><path d="M12.5 14.5L10 18h3.5L11 21.5"/>`,
};

// HTML of an icon ("" when unknown): constant paths above, no server content. "sport-ico": accent colour, 20 px.
function sportIcon(key, cls = "sport-ico") {
  const paths = ICON_PATHS[key];
  return paths ? `<svg class="${cls}" viewBox="0 0 24 24" aria-hidden="true">${paths}</svg>` : "";
}

// Icon in the colour and size of the text around it, as a node
function textIcon(key) {
  const box = document.createElement("span");
  box.className = "text-ico";
  box.innerHTML = sportIcon(key, "");
  return box;
}

// Icon alone in a button: exactly in its middle, whatever the font (a typed "+" or "×" is not)
function signIcon(key) {
  const box = textIcon(key);
  box.classList.add("is-sign");
  box.classList.toggle("is-bold", ["plus", "minus", "close"].includes(key));
  return box;
}

// "icon 12°C" of a run, as HTML
function weatherHtml(w, unit = "°C") {
  return `<span class="text-ico" title="${w.label || ""}">${sportIcon(w.icon, "")}</span> ${Math.round(w.temp_c)}${unit}`;
}
