const SOURCE_LABELS = { strava: "Strava", garmin: "Garmin" };
// Name of the service in the connection card
const SOURCE_SERVICES = { strava: "Strava", garmin: "Garmin Connect" };

async function refreshStatus() {
  const res = await fetch("/api/source/status");
  const data = await res.json();
  sourceStatus = data;

  const disconnected = document.getElementById("source-disconnected");
  disconnected.hidden = data.connected;
  // short state in the card; what to do (source hint: key to set, unsupported source) in its tooltip
  disconnected.textContent = "Not connected";
  disconnected.dataset.tip = data.hint ?? "";
  document.getElementById("source-connected").hidden = !data.connected;
  document.getElementById("sync-actions").hidden = !data.connected;
  // OAuth specific to Strava; Garmin is configured by key in private/.env
  document.getElementById("btn-connect").hidden = data.connected || data.source !== "strava";
  showLastSync(data.last_sync);

  const sourceLabel = SOURCE_LABELS[data.source] ?? data.source ?? "Source";
  // not connected: both supported sources named, the configured one is not singled out
  document.getElementById("source-name").textContent = data.connected
    ? SOURCE_SERVICES[data.source] ?? sourceLabel
    : "Garmin / Strava";
  document.getElementById("status-dot").classList.toggle("on", !!data.connected);
  document.getElementById("header-status-text").textContent = data.connected
    ? `${sourceLabel} connected`
    : "Not connected";

  if (data.connected && data.athlete) {
    const name = [data.athlete.firstname, data.athlete.lastname].filter(Boolean).join(" ");
    document.getElementById("profile-name").textContent = name || "Athlete";
    // initials of every word ("Demo Runner" set as a single name: "DR"), two at most
    document.getElementById("athlete-initials").textContent = name.split(/\s+/).filter(Boolean)
      .map((n) => n[0].toUpperCase()).slice(0, 2).join("");
    const avatar = document.getElementById("athlete-avatar");
    if (data.athlete.profile_picture) {
      avatar.src = data.athlete.profile_picture;
      avatar.hidden = false;
    } else {
      avatar.hidden = true;
    }
  }
  updateFirstSyncHint(data);
  return data.connected;
}

// First start (no sync yet): the panels are greyed out (Help and Database stay usable) and a hand-drawn arrow
// points to the Sync button; with a source that has no connect button (Garmin without key), a text only.
function updateFirstSyncHint(data) {
  const first = !!data.first_sync;
  document.body.classList.toggle("needs-sync", first);
  const hint = document.getElementById("sync-hint");
  hint.hidden = !first;
  if (!first) return;
  const connectable = data.connected || data.source === "strava";
  document.getElementById("sync-hint-text").textContent = data.connected
    ? "Start here: sync your activities"
    : "Start connecting your Strava or Garmin (see Readme!), or import your activity files";
  hint.classList.toggle("no-arrow", !connectable);
}

// Result of a sync: number of NEW activities (the same as the server console)
const syncedText = (n) => (n === 0 ? "no new activity" : n === 1 ? "1 new activity" : `${n} new activities`);

// A single line in the connection card: date in figures (20/11/26 09:56), sync result
// reduced to "+N", the full detail in the tooltip.
function showLastSync(iso, synced = null, detail = "") {
  if (!iso) return;
  const d = new Date(iso);
  const p = (n) => String(n).padStart(2, "0");
  const when = `${p(d.getDate())}/${p(d.getMonth() + 1)}/${p(d.getFullYear() % 100)} ${p(d.getHours())}:${p(d.getMinutes())}`;
  const el = document.getElementById("sync-status");
  // non-breaking spaces: the line does not wrap (failure messages, for their part, may wrap)
  el.textContent = `Sync: ${when}${synced !== null ? ` · +${synced}` : ""}`.replace(/ /g, " ");
  el.title = `Last sync on ${fmtDate(d, { dateStyle: "long", timeStyle: "short" })}` +
    (synced !== null ? `: ${syncedText(synced)}${detail}` : "");
}

// Database tab: activities in pages of ACTIVITIES_PAGE; the table scrolls within its frame
// (fixed header) and the next page loads when reaching near the bottom of the frame.
const ACTIVITIES_PAGE = 100;
const ACTIVITIES_PRELOAD_PX = 300; // distance from the bottom of the frame that triggers the next page
let activitiesLoaded = 0;
let activitiesShown = new Set(); // ids already shown: a sync between two pages shifts the offset
let activitiesBusy = false;
let activitiesHasMore = false;
let activitiesRequest = 0; // number of the latest request: an older answer (search typed since, page in flight) is dropped

// Number of activities loaded, or why there is none
function activitiesShowCount() {
  const filtered = document.getElementById("activities-search").value.trim() || document.getElementById("activities-type").value;
  const empty = document.getElementById("activities-empty");
  empty.textContent = filtered ? "No activity matches the search." : "No activity synced yet.";
  empty.hidden = activitiesLoaded > 0;
  document.getElementById("activities-count").title = activitiesHasMore ? "Most recent first; more load as you scroll" : "";
  document.getElementById("activities-count").textContent = activitiesLoaded
    ? `${activitiesLoaded} ${activitiesLoaded === 1 ? "activity" : "activities"}`
    : "";
}

function activityRow(a) {
  const tr = document.createElement("tr");
  const date = a.start_date_local ? fmtDate(new Date(a.start_date_local)) : "";
  tr.innerHTML = `
    <td>${date}</td>
    <td></td>
    <td>${a.type ?? ""}</td>
    <td>${a.run_type ?? ""}</td>
    <td>${a.distance_km ? fmtKm(a.distance_km) : "—"}</td>
    <td>${fmtDuration(a.moving_time_min * 60)}</td>
    <td>${a.average_heartrate ?? "—"}</td>
    <td class="act-elev">${fmtGainLoss(a.total_elevation_gain, a.elevation_loss_m, a.elevation_loss_source)}</td>
    <td>${a.origin === "import" ? "Import" : SOURCE_LABELS[a.source] ?? a.source}</td>
  `;
  tr.children[1].textContent = a.name ?? ""; // name from a source or an imported file: text, never markup
  // run, trail, hike or other: the category is changed in the detail window (click on the row)
  tr.dataset.id = a.id;
  tr.children[2].className = "act-category";
  if (a.category) tr.children[2].textContent = AD_CATEGORY_LABEL[a.category]; // activity_detail.js
  tr.classList.add("act-row");
  tr.title = "Click: detail (category, MAS test, D+ entered by hand, laps)";
  tr.addEventListener("click", () => openActivityDetail(a.id));
  return tr;
}

async function loadActivities(more = false) {
  if (more && (activitiesBusy || !activitiesHasMore)) return;
  if (!more) loadDeletedActivities();
  activitiesBusy = true;
  const request = ++activitiesRequest;
  let rows;
  const offset = more ? activitiesLoaded : 0;
  try {
    const q = encodeURIComponent(document.getElementById("activities-search").value.trim());
    const type = encodeURIComponent(document.getElementById("activities-type").value);
    const res = await fetch(`/api/activities?limit=${ACTIVITIES_PAGE}&offset=${offset}&q=${q}&type=${type}`);
    rows = await res.json();
  } finally {
    if (request === activitiesRequest) activitiesBusy = false;
  }
  if (request !== activitiesRequest) return;
  const tbody = document.querySelector("#activities-table tbody");
  if (!more) {
    tbody.innerHTML = "";
    activitiesShown = new Set();
  }
  activitiesLoaded = offset + rows.length;

  activitiesHasMore = rows.length === ACTIVITIES_PAGE;
  activitiesShowCount();

  for (const a of rows) {
    if (activitiesShown.has(a.id)) continue;
    activitiesShown.add(a.id);
    tbody.appendChild(activityRow(a));
  }
}

document.getElementById("activities-scroll").addEventListener("scroll", (e) => {
  const box = e.currentTarget;
  if (box.scrollTop + box.clientHeight >= box.scrollHeight - ACTIVITIES_PRELOAD_PX) loadActivities(true);
});

// Reloads all views depending on activities (Overview, Analysis/Load, Workouts, Activities).
// Hidden tabs are reloaded on their next display by tabs.js; here only the visible ones
// are restarted so as not to start the local model needlessly.
async function refreshAllTabs() {
  const visible = (id) => !document.getElementById(id).hidden;
  markCoachStale();
  // coach.js: the oldest activity may have changed (sync, import); awaited so that the loads below
  // use the period given back when the history grows
  await loadHistoryWeeks();
  const jobs = [loadActivities(), loadSummary(currentWeeks), loadRecent(currentWeeks), loadRecords()];
  if (visible("tab-coach") || visible("tab-load")) jobs.push(loadCoach());
  if (visible("tab-health")) jobs.push(loadHealth());
  if (visible("tab-workouts")) jobs.push(loadWorkouts());
  if (visible("tab-performance")) jobs.push(loadPerformance());
  if (visible("tab-plan")) jobs.push(loadPlan());
  if (visible("tab-map")) jobs.push(refreshMap());
  await Promise.allSettled(jobs);
}

document.getElementById("btn-connect").addEventListener("click", async () => {
  const res = await fetch("/api/strava/connect");
  const data = await res.json();
  window.location.href = data.authorize_url;
});

let sourceStatus = null; // last /api/source/status response (first sync or not)

// Weeks covered by the current history start (whole weeks from its Monday to this week's Monday)
function currentSyncWeeks() {
  const start = sourceStatus?.history_start;
  if (!start) return null;
  const monday = new Date();
  monday.setHours(0, 0, 0, 0);
  monday.setDate(monday.getDate() - ((monday.getDay() + 6) % 7));
  const weeks = Math.round((monday - new Date(`${start}T00:00:00`)) / (7 * 86400000)) + 1;
  return weeks >= 1 ? Math.min(weeks, 520) : null;
}

// Asks for the period to import (weeks): first sync (104 by default), or the calendar button
// (current period). Resolves with the number of weeks, or null if cancelled.
function askFirstSyncWeeks(defaultWeeks, first = true) {
  const dialog = document.getElementById("first-sync-dialog");
  const input = document.getElementById("first-sync-weeks");
  document.getElementById("first-sync-title").textContent = first ? "First sync" : "Sync period";
  document.getElementById("first-sync-text").textContent = first
    ? "History period to import. The longer it is, the longer the first import (≈ 15 min for 2 years on Garmin), but the plan and the analysis rely on the whole history."
    : "History period to import, kept for the next syncs. A longer period fetches older activities (longer sync); a shorter one keeps the activities already imported.";
  input.value = defaultWeeks ?? 104;
  dialog.querySelectorAll("[data-weeks]").forEach((b) => {
    b.onclick = () => { input.value = b.dataset.weeks; };
  });
  return new Promise((resolve) => {
    dialog.onclose = () => {
      const weeks = Math.round(Number(input.value));
      resolve(dialog.returnValue === "ok" && weeks >= 1 ? Math.min(weeks, 520) : null);
    };
    dialog.returnValue = "";
    dialog.showModal();
  });
}

const SYNC_TIMEOUT_MS = 5 * 60 * 1000;
// Beyond this duration, the running count of new activities is shown (once per second): the
// user sees that a long sync is working
const SYNC_PROGRESS_AFTER_S = 5;

// Animation during the sync: button disabled, "Sync" followed by animated dots drawn outside the text
// flow (the button keeps its width, nothing moves); progress and elapsed seconds in the tooltip.
const SYNC_BUSY_HTML = '<span class="sync-label">Sync<span class="sync-dots" aria-hidden="true"></span></span>';
function setSyncBusy(busy) {
  const btn = document.getElementById("btn-sync");
  btn.disabled = busy;
  btn.classList.toggle("is-busy", busy);
  btn.innerHTML = busy ? SYNC_BUSY_HTML : "Sync";
  btn.setAttribute("aria-label", busy ? "Syncing" : "Sync");
  if (!busy) {
    btn.title = "";
    delete btn.dataset.tip;
    tipSetRich(btn, null);
    tipRefresh(btn); // bubble open over the button: closed, not left on "N s · Sync running"
    document.getElementById("sync-count").hidden = true;
  }
}

// Tooltip of the running sync: progress and elapsed time first, in bold, the explanation below.
// Rich bubble refreshed in place (tooltip.js): no title rewritten every second, so no native
// Windows bubble blinking over it.
function setSyncTip(btn, head, text = "") {
  tipSetRich(btn, () => {
    const box = el("div", "sync-tip");
    box.append(el("strong", "sync-tip-head", head));
    if (text) box.append(el("div", "sync-tip-text", text));
    return box;
  });
  tipRefresh(btn);
}

// Readable failure message: detail returned by the server (JSON), otherwise HTTP code
async function syncErrorText(res) {
  let detail = null;
  try {
    detail = (await res.json()).detail;
  } catch {
    /* non-JSON response (internal error, proxy) */
  }
  if (typeof detail !== "string") detail = detail ? JSON.stringify(detail) : `error ${res.status}`;
  return `Sync failed: ${detail}`;
}

document.getElementById("btn-sync").addEventListener("click", async () => {
  if (sourceStatus?.first_sync) {
    const weeks = await askFirstSyncWeeks(sourceStatus.default_weeks);
    if (weeks === null) return;
    await runSync(weeks);
  } else {
    await runSync(null);
  }
});

// Calendar button: period to import, whenever (not only at the first sync)
document.getElementById("btn-sync-period").addEventListener("click", async () => {
  if (document.getElementById("btn-sync").disabled) return; // a sync is running
  const weeks = await askFirstSyncWeeks(currentSyncWeeks() ?? sourceStatus?.default_weeks, !!sourceStatus?.first_sync);
  if (weeks !== null) await runSync(weeks);
});

async function runSync(weeks) {
  const statusEl = document.getElementById("sync-status");
  const query = weeks ? `?weeks=${weeks}` : "";
  setSyncBusy(true);
  const btn = document.getElementById("btn-sync");
  const started = Date.now();
  const tick = async () => {
    const elapsed = Math.round((Date.now() - started) / 1000);
    setSyncTip(btn, `${elapsed} s`, "Sync running");
    if (elapsed < SYNC_PROGRESS_AFTER_S) return;
    try {
      const p = await (await fetch("/api/sync/progress")).json();
      if (!p.running || !btn.disabled) return;  // finished meanwhile: the result replaces this line
      // same "+N" notation as after the sync (showLastSync), to the right of "connected"
      const count = document.getElementById("sync-count");
      count.textContent = `+${p.synced}`;
      count.dataset.tip = `Downloading… ${p.synced} ${p.synced === 1 ? "activity" : "activities"} detected`;
      tipRefresh(count);
      count.hidden = false;
      if (p.percent !== null && p.percent !== undefined) {
        // percentage of the history period read (activities) or of the GPS tracks fetched (tracks)
        setSyncTip(btn, `${p.percent} % · ${elapsed} s`, p.phase === "tracks"
          ? "Loading the GPX tracks of older activities. The API limits downloads, so only a batch is fetched per sync and the rest follows on the next ones."
          : "Activities of the history period read so far.");
      }
    } catch {
      /* progress unavailable: the sync goes on */
    }
  };
  tick();
  const timer = setInterval(tick, 1000);
  // the server stops by itself after 240 s (routes_sync.SYNC_DEADLINE_S); safety net
  // if the request never comes back (server stuck): no more endless counter
  const abort = new AbortController();
  const watchdog = setTimeout(() => abort.abort(), SYNC_TIMEOUT_MS);
  try {
    const res = await fetch(`/api/sync${query}`, { method: "POST", signal: abort.signal });
    if (!res.ok) {
      statusEl.textContent = await syncErrorText(res);
      statusEl.title = statusEl.textContent;
      return;
    }
    const data = await res.json();
    if (sourceStatus) {
      sourceStatus.first_sync = false;
      updateFirstSyncHint(sourceStatus);
      if (weeks) sourceStatus.history_start = (await (await fetch("/api/source/status")).json()).history_start;
    }
    // saved plans are no longer recomputed at sync: update from the Plan tab
    const plans = data.saved_plans && data.synced ? " (plan to update in the Plan tab)" : "";
    statusEl.textContent = `${syncedText(data.synced)}${plans}.`;
    showLastSync(data.last_sync, data.synced, plans);
    clearInterval(timer);
    setSyncBusy(false);
    await refreshAllTabs();
  } catch (e) {
    statusEl.textContent = e.name === "AbortError"
      ? "Sync interrupted: no response after 5 min, try again."
      : `Sync failed: server unreachable (${e.message || e.name}).`;
    statusEl.title = statusEl.textContent;
  } finally {
    clearTimeout(watchdog);
    clearInterval(timer);
    setSyncBusy(false);
  }
}

// Return from the Strava authorisation page (/api/strava/callback redirects to /?strava_connected=1 or
// /?strava_error=<code>): the failure is shown in the connection card, then the address is cleaned.
const STRAVA_ERRORS = {
  access_denied: "Strava connection cancelled: access was not granted.",
  invalid_state: "Strava connection refused: the return address was not issued by this application. Try again.",
  exchange_failed: "Strava connection failed: the access token could not be obtained. Check the client ID and secret in private/.env, then try again.",
};

function showStravaReturn() {
  const params = new URLSearchParams(window.location.search);
  const code = params.get("strava_error");
  if (code) {
    const statusEl = document.getElementById("sync-status");
    statusEl.textContent = STRAVA_ERRORS[code] ?? `Strava connection failed (${code.slice(0, 60)}).`;
    statusEl.title = statusEl.textContent;
  }
  if (code || params.has("strava_connected")) {
    params.delete("strava_error");
    params.delete("strava_connected");
    const rest = params.toString();
    history.replaceState(null, "", window.location.pathname + (rest ? `?${rest}` : "") + window.location.hash);
  }
}

// Import: .fit / .tcx / .gpx files (or .zip / .gz of them), one request per file; a sync never deletes them
const importButton = document.getElementById("btn-import");
const importInput = document.getElementById("import-files");
importButton.addEventListener("click", () => importInput.click());
importInput.addEventListener("change", async () => {
  const files = [...importInput.files];
  importInput.value = ""; // the same file can be chosen again
  if (files.length) await runImport(files);
});

async function runImport(files) {
  const statusEl = document.getElementById("sync-status");
  const syncBtn = document.getElementById("btn-sync");
  importButton.disabled = syncBtn.disabled = true;
  const totals = { imported: 0, duplicates: 0, errors: 0 };
  const problems = [];
  let planCount = 0;
  try {
    for (const [i, file] of files.entries()) {
      statusEl.textContent = `Importing ${i + 1}/${files.length}…`;
      statusEl.title = file.name;
      const res = await fetch(`/api/import?filename=${encodeURIComponent(file.name)}`, { method: "POST", body: file });
      if (!res.ok) {
        totals.errors += 1;
        problems.push(`${file.name}: ${(await syncErrorText(res)).replace("Sync failed: ", "")}`);
        continue;
      }
      const data = await res.json();
      for (const key of Object.keys(totals)) totals[key] += data[key];
      planCount = data.saved_plans;
      problems.push(...data.results.filter((r) => r.status === "error").map((r) => `${r.file}: ${r.reason}`));
    }
  } catch (e) {
    problems.push(`server unreachable (${e.message || e.name})`);
  } finally {
    importButton.disabled = syncBtn.disabled = false;
  }
  if (totals.imported) {
    await refreshStatus(); // rewrites the sync line: the import summary comes after
    await refreshAllTabs();
  }
  const parts = [`${totals.imported} imported`];
  if (totals.duplicates) parts.push(`${totals.duplicates} already there`);
  if (totals.errors) parts.push(`${totals.errors} failed`);
  const plans = planCount && totals.imported ? " (plan to update in the Plan tab)" : "";
  statusEl.textContent = `Import: ${parts.join(", ")}${plans}.`;
  statusEl.title = problems.length ? problems.slice(0, 8).join("\n") : statusEl.textContent;
}

(async () => {
  await refreshStatus();
  showStravaReturn();
  await loadActivities();
  announceVersion();
})();

// New version published: line above the profile, with the steps
async function announceVersion() {
  const res = versionCheckOn() ? await fetch("/api/version").catch(() => null) : null; // settings.js
  const v = res && res.ok ? await res.json() : {};
  const button = document.getElementById("btn-new-version");
  button.hidden = !v.newer;
  if (!v.newer) return;
  button.textContent = `Version ${v.published} available`;
  button.onclick = async () => {
    if (await appConfirm("Close OpenStride. Unzip the new version over the current folder: your data in private/ are kept. " +
      "Run install/windows/install.bat (macOS: bash install/mac/install.command), then open OpenStride.",
    { title: `Version ${v.published} (installed: ${v.current})`, ok: "Open the download page", cancel: "Later" })) {
      window.open(v.url, "_blank");
    }
  };
}

// Deleted activities (Database tab): list with a Restore button, hidden when empty
async function loadDeletedActivities() {
  const rows = await (await fetch("/api/activities/deleted")).json();
  const card = document.getElementById("deleted-activities");
  card.hidden = !rows.length;
  card.querySelector("summary").textContent = `Deleted activities (${rows.length})`;
  card.querySelector("ul").replaceChildren(...rows.map((a) => {
    const li = document.createElement("li");
    const back = document.createElement("button");
    back.type = "button";
    back.className = "wk-secondary";
    back.textContent = "Restore";
    back.addEventListener("click", async () => {
      back.disabled = true;
      await fetch(`/api/activities/${a.id}/restore`, { method: "POST" });
      await refreshAllTabs();
    });
    const label = document.createElement("span");
    label.textContent = [a.date && fmtDate(new Date(a.date)), a.name, a.distance_km && fmtKm(a.distance_km)].filter(Boolean).join(" · ");
    li.append(label, back);
    return li;
  }));
}

// Backup (Database tab): file chosen, confirmed, then the page reloads on the restored data
document.getElementById("backup-save").addEventListener("click", () => {
  const a = document.createElement("a");
  a.href = "/api/backup";
  a.download = ""; // name given by the server
  a.click();
});
document.getElementById("backup-restore").addEventListener("click", () => document.getElementById("backup-file").click());
document.getElementById("backup-file").addEventListener("change", async (e) => {
  const file = e.target.files[0];
  e.target.value = "";
  if (!file || !(await appConfirm("Plans, races, tracks, workouts, settings, RPE, MAS tests and strength log are replaced by those of the file. Imported runs are added. Synced activities stay. Your current data is saved first.",
    { title: `Restore ${file.name}`, ok: "Restore", danger: true }))) return;
  const res = await fetch("/api/backup", { method: "POST", headers: { "X-OpenStride-Restore": "confirm" }, body: file });
  const answer = await res.json().catch(() => ({}));
  if (!res.ok) {
    appAlert(`Nothing restored: ${answer.detail || res.status}.`);
    return;
  }
  if (answer.restored?.map_tracks != null) mpDetachDraft();
  const warning = answer.restored?.ai_cache_failed ? "The analysis cache could not be restored. " : "";
  await appAlert(`${warning}Previous data saved in ${answer.before}.`, { title: "Backup restored" });
  location.reload();
});

// Reset (button right of the profile): back to the state of a fresh clone, see app/reset.py
document.getElementById("btn-reset-app").addEventListener("click", async () => {
  const ok = await appConfirm(
    "Save a backup first. Reset deletes the database, settings, API keys, caches and preferences. " +
      "The backup folder stays. OpenStride then closes.",
    { title: "Reset the application", ok: "Reset", danger: true },
  );
  if (!ok) return;
  try {
    const res = await fetch("/api/reset", { method: "POST", headers: { "X-OpenStride-Reset": "confirm" } });
    if (!res.ok) appAlert((await syncErrorText(res)).replace("Sync failed: ", "Reset not possible: "));
  } catch (e) {
    appAlert(`Reset not possible: ${e.message || e.name}`);
  }
});

// Database tab: search by name (typed, 300 ms pause) and activity type reload the first page
(() => {
  let timer = null;
  document.getElementById("activities-search").addEventListener("input", () => {
    clearTimeout(timer);
    timer = setTimeout(() => loadActivities(), 300);
  });
  document.getElementById("activities-type").addEventListener("change", () => loadActivities());
})();
