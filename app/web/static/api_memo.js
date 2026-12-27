// Last answer of each GET /api/ request, replayed when only the look changes (colour set, accent.js): the tabs are
// drawn again from the data on screen, without asking the server. Loaded before every script that calls fetch.

const apiMemo = new Map(); // URL -> JSON text
let apiReplays = 0; // redraws in progress
let apiEpoch = 0; // raised by each write: an answer asked before it is not kept
const apiNetwork = globalThis.fetch.bind(globalThis);

function apiForget() {
  apiMemo.clear();
  apiEpoch += 1;
}

globalThis.fetch = async (input, init) => {
  const url = typeof input === "string" ? input : String(input.url || input);
  if (!url.startsWith("/api/")) return apiNetwork(input, init);
  if ((init?.method || input.method || "GET").toUpperCase() !== "GET") {
    // previews store nothing: the answers kept stay right (plan preview of a redraw, workout being edited)
    if (apiReplays || /\/preview(\?|$)/.test(url)) return apiNetwork(input, init);
    apiForget();
    try {
      return await apiNetwork(input, init);
    } finally {
      apiForget();
    }
  }
  if (apiReplays && apiMemo.has(url)) {
    return new Response(apiMemo.get(url), { status: 200, headers: { "Content-Type": "application/json" } });
  }
  const epoch = apiEpoch;
  const res = await apiNetwork(input, init);
  if (res.ok && (res.headers.get("content-type") || "").includes("application/json")) {
    res.clone().text().then((text) => {
      if (epoch === apiEpoch) apiMemo.set(url, text);
    }, () => { /* request aborted: nothing to keep */ });
  }
  return res;
};

// `redraw` (async) reads the answers already received
async function apiReplay(redraw) {
  apiReplays += 1;
  try {
    await redraw();
  } finally {
    apiReplays -= 1;
  }
}
