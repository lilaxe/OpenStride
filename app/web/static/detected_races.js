// Analysis tab: identified reference races (near-maximal efforts that can serve as the
// reference race time for today's level), with manual removal when the detection is wrong (workout
// taken for a race) and manual addition of a race (date, distance, time). Each change
// recomputes the level: VO2max tile, prediction, plan.

function racesFmtTime(s) {
  const h = Math.floor(s / 3600);
  const m = Math.floor((s % 3600) / 60);
  const sec = String(Math.round(s % 60)).padStart(2, "0");
  return h ? `${h}h${String(m).padStart(2, "0")}'${sec}` : `${m}'${sec}`;
}

function racesDistance(km) {
  if (Math.abs(km - 42.195) < 0.3) return "Marathon";
  if (Math.abs(km - 21.0975) < 0.3) return "Half";
  return `${String(Math.round(km * 100) / 100)} km`;
}

// "1:23:45", "42:10" or "42'10" -> seconds; null if unreadable
function racesParseTime(text) {
  const parts = text.trim().replace(/['h]/g, ":").replace(/"$/, "").split(":").map((p) => p.trim());
  if (!parts.length || parts.length > 3 || parts.some((p) => !/^\d+$/.test(p))) return null;
  return parts.map(Number).reduce((acc, v) => acc * 60 + v, 0) || null;
}

async function loadDetectedRaces() {
  const list = document.getElementById("detected-races");
  const msg = document.getElementById("detected-races-msg");
  try {
    const data = await (await fetch("/api/fitness/detected-races")).json();
    renderDetectedRaces(data.races);
  } catch (e) {
    list.replaceChildren();
    msg.textContent = "List unavailable.";
  }
}

function renderDetectedRaces(races) {
  const list = document.getElementById("detected-races");
  const msg = document.getElementById("detected-races-msg");
  list.replaceChildren();
  const kept = races.filter((r) => !r.excluded).length;
  // count on hover of the tile title; a line only when nothing was found
  const label = list.closest(".status-tile")?.querySelector(".stat-label");
  if (label) label.title = races.length ? `${kept} kept${races.length > kept ? `, ${races.length - kept} removed` : ""} over 2 years` : "";
  msg.textContent = races.length ? "" : "No race nor near-maximal effort over 2 years.";
  msg.hidden = Boolean(races.length);
  races.forEach((r) => {
    const li = document.createElement("li");
    li.className = "detected-race" + (r.excluded ? " detected-race-excluded" : "");
    const main = document.createElement("span");
    main.className = "detected-race-main";
    const name = document.createElement("span");
    name.className = "detected-race-name";
    name.textContent = r.name;
    name.title = r.name;
    const meta = document.createElement("span");
    meta.className = "status-meta";
    meta.textContent = `${new Date(r.date).toLocaleDateString("en-GB")} · ${racesDistance(r.distance_km)} in ${racesFmtTime(r.time_s)}` +
      ` · VDOT ${String(r.vdot)}${r.hr ? ` · ${r.hr} bpm` : ""}`;
    main.append(name, meta);
    const tags = document.createElement("span");
    tags.className = "detected-race-tags";
    const tag = (text, cls, title) => {
      const t = document.createElement("span");
      t.className = `detected-race-tag ${cls}`;
      t.textContent = text;
      t.title = title;
      tags.appendChild(t);
    };
    if (r.manual) tag("entered", "tag-race", "Race added manually");
    else tag(r.race ? "race" : "effort", r.race ? "tag-race" : "tag-effort",
      r.race ? "Tagged as a race in Garmin / Strava" : "Steady segment at near-maximal HR (not tagged as a race)");
    if (r.role === "reference") tag("reference", "tag-ref", "Reference race time of today's level");
    if (r.role === "recent_speed") tag("speed", "tag-speed", "Recent speed (best effort of the last 8 weeks)");
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "wk-secondary detected-race-btn";
    if (r.manual) {
      btn.textContent = "Supprimer";
      btn.title = "Delete this entered race";
      btn.addEventListener("click", () => racesChange("DELETE", `/api/fitness/detected-races/manual/${r.manual_id}`, null, btn));
    } else {
      btn.textContent = r.excluded ? "Restore" : "Remove";
      btn.title = r.excluded ? "Count this run again" : "It was not a race: stop using it as a race time";
      btn.addEventListener("click", () => toggleDetectedRace(r.activity_id, !r.excluded, btn));
    }
    li.append(main, tags, btn);
    list.appendChild(li);
  });
}

function toggleDetectedRace(activityId, excluded, btn) {
  return racesChange("PUT", `/api/fitness/detected-races/${activityId}`, { excluded }, btn);
}

// List change (removal, restoration, addition, deletion): list rendered, then level
// re-read everywhere. Returns true if saved; otherwise server error shown in `errorEl`.
async function racesChange(method, url, body, btn, errorEl = null) {
  const msg = document.getElementById("detected-races-msg");
  btn.disabled = true;
    msg.textContent = "Recomputing the level…";
  try {
    const res = await fetch(url, {
      method,
      headers: body ? { "Content-Type": "application/json" } : {},
      body: body ? JSON.stringify(body) : undefined,
    });
    if (!res.ok) {
      const err = await res.json().catch(() => ({}));
      throw new Error(typeof err.detail === "string" ? err.detail : "");
    }
    renderDetectedRaces((await res.json()).races);
    btn.disabled = false;
    const vo2 = await (await fetch(`/api/fitness/vo2max?weeks=${coachWeeks}`)).json();
    renderVo2Tile(vo2); // coach.js: MAS / VDOT of the recomputed level
    markCoachStale(); // rest of the analysis at the next load
    loadRacePrediction(); // dashboard.js: the prediction follows the level
    return true;
  } catch (e) {
    btn.disabled = false;
    msg.textContent = "";
    (errorEl || msg).textContent = e.message ? `Not saved: ${e.message}.` : "Not saved, try again.";
    return false;
  }
}

// Manual addition of a race: date, distance (km, comma accepted), time
document.getElementById("races-add-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const out = document.getElementById("races-add-msg");
  const km = Number(document.getElementById("races-add-km").value.trim().replace(",", "."));
  const time = racesParseTime(document.getElementById("races-add-time").value);
  if (!km || !time) {
    out.textContent = !km ? "Unreadable distance." : "Unreadable time (h:mm:ss or mm:ss).";
    return;
  }
  out.textContent = "";
  const ok = await racesChange("POST", "/api/fitness/detected-races/manual", {
    date: document.getElementById("races-add-date").value, distance_km: km, time_s: time,
    name: document.getElementById("races-add-name").value || null,
  }, e.submitter || e.target.querySelector("button"), out);
  if (ok) {
    e.target.reset();
    document.getElementById("races-add").open = false;
  }
});

// floating panel: a click elsewhere closes it
document.addEventListener("click", (e) => {
  const form = document.getElementById("races-add");
  if (form.open && !form.contains(e.target)) form.open = false;
});
