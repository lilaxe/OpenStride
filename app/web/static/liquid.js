// Refract the background of visible tiles and controls. Only layout changes need a new map.
(() => {
  if (!window.ResizeObserver || !CSS.supports("backdrop-filter", "url(#lens)")) return;
  const root = document.documentElement;
  const reduced = matchMedia("(prefers-reduced-transparency: reduce), (forced-colors: active)");
  const nav = document.getElementById("tab-nav");
  const panels = ".card, #tab-coach .status-tile, .tn-toolbar";
  const tiles = `${panels}, .kpi-card`;
  const svg = (tag, attrs) => {
    const node = document.createElementNS("http://www.w3.org/2000/svg", tag);
    for (const [key, value] of Object.entries(attrs)) node.setAttribute(key, value);
    return node;
  };

  // Red and green encode the offsets along the normal of the rounded rectangle.
  // Blue controls how quickly the frosted rim fades into the clear centre.
  function displacement(width, height, radius) {
    const canvas = document.createElement("canvas");
    // Bound the texture even when a long plan or Help section is fully expanded.
    const w = canvas.width = Math.min(512, Math.ceil(width / 2));
    const h = canvas.height = Math.min(1024, Math.ceil(height / 2));
    // The map goes straight from ImageData to PNG. Avoid waiting for a GPU readback in toDataURL.
    const ctx = canvas.getContext("2d", { willReadFrequently: true });
    const pixels = ctx.createImageData(w, h);
    const r = Math.min(radius, width / 2, height / 2);
    const rim = Math.min(14, r);
    for (let y = 0; y < h; y++) {
      const py = (y + 0.5) * height / h;
      // The straight sides have identical rows. Compute the rounded ends and one middle row.
      if (py - height / h >= r && py <= height - r) {
        pixels.data.copyWithin(4 * y * w, 4 * (y - 1) * w, 4 * y * w);
        continue;
      }
      const dy = py - Math.max(r, Math.min(height - r, py));
      for (let x = 0; x < w; x++) {
        const px = (x + 0.5) * width / w;
        const dx = px - Math.max(r, Math.min(width - r, px));
        const distance = Math.sqrt(dx * dx + dy * dy);
        const t = Math.max(0, Math.min(1, (distance - r + rim) / rim));
        const edge = t * t * (3 - 2 * t);
        const bend = distance ? 127 * edge / distance : 0;
        const i = 4 * (y * w + x);
        pixels.data[i] = 128 - dx * bend;
        pixels.data[i + 1] = 128 - dy * bend;
        // Start diffusing the line before the bend is steep enough to show a kink.
        pixels.data[i + 2] = 255 * edge * (2 - edge);
        pixels.data[i + 3] = 255;
      }
    }
    ctx.putImageData(pixels, 0, 0);
    return canvas.toDataURL();
  }

  const filters = svg("svg", { width: 0, height: 0, "aria-hidden": true });
  filters.style.position = "absolute";
  let nextId = 0;
  const lenses = new Map(); // one filter per visible size
  const assigned = new Map();

  function createLens(width, height, radius, panel) {
    const filter = svg("filter", { id: `liquid-${nextId++}`, x: 0, y: 0, width: "100%", height: "100%", "color-interpolation-filters": "sRGB" });
    const image = svg("feImage", { href: displacement(width, height, radius), preserveAspectRatio: "none", result: "offsets" });
    filter.append(image,
      svg("feDisplacementMap", { in: "SourceGraphic", in2: "offsets", scale: 14, xChannelSelector: "R", yChannelSelector: "G", result: "bent" }));
    // On large panels use the CSS edge fade to avoid compositing several full-size copies per frame.
    if (!panel) {
      filter.append(
        svg("feColorMatrix", { in: "offsets", values: "0 0 0 0 0  0 0 0 0 0  0 0 0 0 0  0 0 1 0 0", result: "rim" }),
        svg("feGaussianBlur", { in: "bent", stdDeviation: 2.5, edgeMode: "duplicate" }),
        svg("feComposite", { in2: "rim", operator: "in" }),
        svg("feComposite", { in2: "bent", operator: "over" }));
    }
    filters.append(filter);
    return { filter, users: 0 };
  }

  function release(target) {
    const key = assigned.get(target);
    if (!key) return;
    const lens = lenses.get(key);
    if (--lens.users === 0) {
      lens.filter.remove();
      lenses.delete(key);
    }
    assigned.delete(target);
    target.style.removeProperty("--lens");
  }

  // Hidden tabs release their filters. Repeated tiles of the same size share both map and filter.
  const sizes = new ResizeObserver((entries) => {
    for (const { target } of entries) {
      // The desktop navigation refracts only the active tab. The floating bar is a single lens.
      const box = target === nav && getComputedStyle(nav).position !== "fixed" ? nav.firstElementChild : target;
      const width = box.offsetWidth, height = box.offsetHeight;
      if (!width || !height) {
        release(target);
        continue;
      }
      const radius = parseFloat(getComputedStyle(box).borderTopLeftRadius);
      const panel = target.matches(panels);
      const key = `${width}:${height}:${radius}:${panel}`;
      if (assigned.get(target) === key) continue;
      release(target);
      if (!lenses.has(key)) lenses.set(key, createLens(width, height, radius, panel));
      const lens = lenses.get(key);
      lens.users++;
      assigned.set(target, key);
      target.style.setProperty("--lens", `url(#${lens.filter.id})`);
    }
  });

  // These two lists replace entire tiles when the sport or the parameter search changes.
  const lists = new MutationObserver((changes) => {
    for (const { addedNodes, removedNodes } of changes) {
      for (const node of removedNodes) {
        if (node.isConnected || !node.matches?.(tiles)) continue;
        sizes.unobserve(node);
        release(node);
      }
      for (const node of addedNodes) {
        if (node.isConnected && node.matches?.(tiles)) sizes.observe(node);
      }
    }
  });

  function sync() {
    const active = root.dataset.theme?.startsWith("liquid-") && !reduced.matches;
    if (active === filters.isConnected) return;
    if (active) {
      document.body.append(filters);
      document.querySelectorAll(`${tiles}, .sport-filter, .period-pill, .accent-pop, .device-card, .accent-btn, #tab-nav`)
        .forEach((el) => sizes.observe(el));
      document.querySelectorAll("#stats-global, #tn-groups").forEach((el) => lists.observe(el, { childList: true }));
    } else {
      lists.disconnect();
      sizes.disconnect();
      for (const target of assigned.keys()) release(target);
      filters.remove();
    }
  }
  new MutationObserver(sync).observe(root, { attributes: true, attributeFilter: ["data-theme"] });
  reduced.addEventListener("change", sync);
  sync();
})();
