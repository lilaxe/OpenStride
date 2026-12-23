<div align="center">

<h1>
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="screen/title_dark.png">
    <img src="screen/title_light.png" alt="OpenStride" height="44">
  </picture>
</h1>

**Running analytics and race planning, on the desktop.**<br>
Training analysis, fitness estimation and race plans computed from the athlete's own activities. Data is stored locally.

<sub><a href="https://github.com/lilaxe/OpenStride/tags"><img src="https://img.shields.io/github/v/tag/lilaxe/OpenStride?sort=semver&label=version&color=3e5f42" alt="Version" height="16" align="top"></a> · Desktop app · Python 3.10+ · local data · Garmin · Strava · `.fit` / `.tcx` / `.gpx`</sub>

<br>

<img src="screen/overview.png" alt="OpenStride overview: key indicators, weekly distance, sport distribution, latest activities and map" width="900" />

</div>

## What it does
- **Training visualisation.** Get an overview of your training history with 2D and 3D GPX map projections.
- **Fitness assessment.** Estimate MAS and VO₂max, track fitness and fatigue, assess injury risks, and analyse sleep and HRV.
- **Season planning.** Manage multiple races, set priorities and generate race-specific plans. Add the course file of a race (`.gpx`, `.tcx`, `.fit`, `.kml`) to see it on a 2D / 3D map with its elevation profile.
- **Road race plans.** Generate weekly plans from 5K to marathon, on 2 to 7 runs a week, with or without long runs. Adapt to missed workouts, perceived effort and training intensity.
- **Fitness maintenance.** Hold a weekly volume without a race, with the workout types of your choice in turn.
- **Trail race plans.** Generate weekly plans for ITRA categories XXS to XXL, including elevation gain and loss targets. When a week lacks D+, the plan shows how much, adds leg strength and, where the terrain allows it, stairs or treadmill climbing.
- **Terrain constraints.** Define weekday access to trails, hills, stairs and treadmills, accounting for urban environments. Add mountain trips to adapt workouts accordingly.
- **Transparency.** Few choices in the plan form, every training parameter in the Tuning tab. Definitions, calculations and sources are in Help, with a search that accepts English, French and typing errors.
- **Local data.** Store all activities locally, never uploaded. Connections are limited to your activity source, weather service and map tile servers.

## Get started

**Requirements:** Python 3.10+ ([python.org](https://www.python.org/downloads/)), and a Garmin Connect or Strava (Pro) account, or activity files from any device (no account needed).

### Install on Windows

1. Install Python 3.10 or later from [python.org](https://www.python.org/downloads/) (tick "Add python.exe to PATH").
2. On GitHub, **Code > Download ZIP**. Before unzipping: right-click the ZIP > **Properties** > tick **Unblock** > OK (Windows then does not warn about the files).
3. Unzip it where the application will stay, then double-click **`install.bat`**. It takes a few minutes the first time.
4. Fill in the activity source in `private\.env` ([settings by source](#settings-by-source)) and open the **OpenStride** shortcut on the desktop.

### Install on macOS

1. Install Python 3.10 or later from [python.org](https://www.python.org/downloads/).
2. Open **Terminal** and paste this line. It puts the application in your home folder and installs it:

```
cd ~ && curl -L https://github.com/lilaxe/OpenStride/archive/refs/heads/main.tar.gz | tar xz && bash OpenStride-main/install.command
```

3. Fill in the activity source in `OpenStride-main/private/.env` ([settings by source](#settings-by-source)) and open **OpenStride** on the desktop. `OpenStride.app` is made on your Mac, so macOS does not treat it as a download.

Keep the folder out of Downloads, Desktop and Documents: macOS asks for a permission before an application reads them.

### Update or repair

Run `install.bat` or `bash install.command` again: the libraries are updated, `.venv`, `private/.env` and your data are kept. If a step fails, the window shows the reason and the full log is in `private/install.log`.

### Manual install

The same steps in a Windows terminal (PowerShell or Command Prompt), in the unzipped folder:

```
cd OpenStride                         # Navigate to the project directory
python -m venv .venv                  # Create a virtual environment
.venv\Scripts\pip install -r requirements.txt  # Install dependencies
mkdir private                         # Create the configuration directory
copy .env.example private\.env        # Create the local environment file
.venv\Scripts\python.exe run.py       # Launch the application (fill in the activity source in private\.env before)
```

Fill in the activity source in `private\.env` before the first start (without a source, files can still be imported). The run is the only command needed afterwards. Desktop shortcut (icon, no console window): double-click `create_shortcut.bat`; `OpenStride.lnk` can then be moved anywhere; run it again if the folder moves. 

### Settings by source

| Source | Setting |
|---|---|
| **Garmin** | `ACTIVITY_SOURCE=garmin`, `GARMIN_API_KEY` ([personal token](https://connect.garmin.com/app/settings/personalApiToken)) |
| **Strava** (Pro) | `STRAVA_CLIENT_ID` / `STRAVA_CLIENT_SECRET` ([API settings](https://www.strava.com/settings/api), callback `127.0.0.1`) |
| **Any other device** (Coros, Suunto...) | no setting: **Import** `.fit`, `.tcx`, `.gpx`, or a `.zip` / `.gz` of them |

*Optional:* [Ollama](https://ollama.com/download) for the local AI coach (`ollama pull qwen2.5:3b`, then select the model in the Analysis tab). Without it, all features remain available except the AI analysis.

To try the application without an account, use the synthetic dataset: see [Demo data](#demo-data).

## Screenshots

<table>
  <tr>
    <td><img src="screen/analysis.png" alt="Analysis" /></td>
    <td><img src="screen/charge.png" alt="Load" /></td>
  </tr>
  <tr>
    <td align="center"><b>Analysis</b> · MAS and VO2max estimation</td>
    <td align="center"><b>Load</b> · Volume, injury risk, fitness and fatigue</td>
  </tr>
  <tr>
    <td><img src="screen/plan.png" alt="Plan" /></td>
    <td><img src="screen/goals.png" alt="Calendar: calendar, race definition with season band and estimated times, shock weekends" /></td>
  </tr>
  <tr>
    <td align="center"><b>Plan</b> · Week-by-week training plan</td>
    <td align="center"><b>Calendar</b> · Calendar, races (A / B / C, estimated time), shock weekends</td>
  </tr>
  <tr>
    <td><img src="screen/health.png" alt="Health" /></td>
    <td><img src="screen/workouts.png" alt="Workouts" /></td>
  </tr>
  <tr>
    <td align="center"><b>Health</b> · Sleep, HRV, resting HR</td>
    <td align="center"><b>Workouts</b> · Workout library</td>
  </tr>
  <tr>
    <td><img src="screen/help.png" alt="Help: how the plan is computed" /></td>
    <td><img src="screen/tuning.png" alt="Tuning" /></td>
  </tr>
  <tr>
    <td align="center"><b>Help</b> · How the plan is computed</td>
    <td align="center"><b>Tuning</b> · Plan parameters by family: road, trail, general</td>
  </tr>
</table>

<table>
  <tr>
    <td colspan="2"><img src="screen/map_3d.png" alt="Overview tab with the 3D map: a mountain trail race around Mont Blanc draped on the relief (IGN plan)" /></td>
  </tr>
  <tr>
    <td colspan="2" align="center"><b>3D map</b> · Tracks draped on the relief (demo: loop around Mont Blanc)</td>
  </tr>
  <tr>
    <td width="50%"><img src="screen/plan_review.png" alt="Plan: planned vs done review of an interval workout from the watch laps" /></td>
    <td><b>Planned vs done</b> · Each rep of a plan workout checked against its target pace from the watch laps</td>
  </tr>
  <tr>
    <td width="50%"><img src="screen/season.png" alt="Calendar: season band with an A half marathon, a B 10 km and an A trail race" /></td>
    <td><b>Season</b> · Races of the next 12 months with their priority (A, B, C) in the Calendar tab; races too close are circled in amber</td>
  </tr>
  <tr>
    <td colspan="2"><img src="screen/trail_week.png" alt="Plan: trail build week with D+ / D− per session, climbing speed and a back-to-back weekend" /></td>
  </tr>
  <tr>
    <td colspan="2" align="center"><b>Trail week</b> · D+ and D− of the week and of each session, climbing speed, back-to-back weekend (Paris profile: weekday treadmill, weekend trails)</td>
  </tr>
</table>

> Screenshots use the demo database (fictional runner).

## Tabs

| Tab | Content |
|---|---|
| **Overview** | Key indicators, weekly chart (drag to zoom), multisport balance, latest activities, 2D / 3D map with weather |
| **Analysis** | Training status, race predictions and level read on the last 30 runs (nothing to choose), VO2max (Daniels and Léger, watch calibration), AI model (analysis + chat), HR zones |
| **Load** | ACWR, monotony, TRIMP, fitness / fatigue / form (CTL / ATL / TSB), easy runs and temperature |
| **Plan** | Week-by-week plan to a race (5 km to ultra-trail) or fitness maintenance; days laid out by drag and drop, strength included; season (A / B / C races), trail hours and D+ / D−, missing D+ and how to close it, interruption; tracking, planned vs done from the watch laps, perceived effort (RPE), intensity slider, versions, `.fit` / `.ics` export |
| **Calendar** | Records, Riegel projection, training mode, calendar and races (priority, D+ / D−, estimated time, course on a 2D / 3D map), season band, shock weekends and mountain trips |
| **Health** | Garmin sleep, HRV, resting HR, Body Battery, stress; recovery |
| **Workouts** | 122 sourced workouts (Daniels, Pfitzinger, Canova, Hansons, French plans…), drawn step by step |
| **Strength** | Clickable body chart, 52 exercises, 11 template workouts, D+ converted into climbing time and exercises |
| **Tuning** | Control table for advanced users: plan generation parameters (Road / Trail / General), workout types of each phase and of fitness maintenance, terrain of each weekday |
| **Help** | Search, concepts, formulas, sources, conversion of D+ into climbing time and strength; **Language** panel with the original French terms |
| **Database** | All synced activities, search by name and type |

The period slider (2 calendar weeks at least, up to the oldest activity) is shared by all tabs.

## Themes

The palette button (top right) offers three themes: **Light paper** (default; Forest, Sand, Dusk, Sky), **Dark paper** (the same four sets, lightened) and **Dark glass** (Jungle, Warm, Ocean, Electric). The colour set drives the interface accent and the data colours (sports, intensity families); amber and red stay warm in every set, as alert colours. All the colours are in one file, `app/web/static/colors.js`.

<table>
  <tr>
    <td><img src="screen/theme_dark_paper.png" alt="Dark paper, Forest" /></td>
    <td><img src="screen/theme_dark_glass.png" alt="Dark glass, Jungle" /></td>
  </tr>
  <tr>
    <td align="center"><b>Dark paper</b> · Forest</td>
    <td align="center"><b>Dark glass</b> · Jungle</td>
  </tr>
</table>

## Limits

- **Scope of the plans**: road running from 5 km to the marathon, trail races by ITRA category up to 170 km and 10,000 m D+ (beyond, no plan), and fitness maintenance. Triathlon and track events (400 m to 3,000 m) are not covered; the shortest repetition in a plan is 30 s or 200 m.
- **Trail evidence**: the trail rules (hours, D+ share, longest effort, back-to-back, shock weekends, taper) are expert rules and inferences from coaching books and published plans, not results validated against races; the race time is a range, wide with few trail results, and none without one. Stairs, treadmill and stair-machine D+ are conversions. Safety gates are warnings, not advice.
- **Training figures** (workout doses, ranges, recoveries) come from secondary summaries of the books and studies cited in Help > Plan (Sources), and from inferences where no source gives a value. They are orders of magnitude, not validated standards. The full list of limits is in Help > Plan.
- Not medical or coaching advice; a personal-use tool.

## Demo data

`scripts/make_demo_db.py` generates a synthetic database (fictional runner, ~70 weeks of runs, health data, races, a season with a trail A race, a road B race and a Paris terrain profile, two saved plans) with no personal data, for screenshots and tests. Dates are relative to today. The generated `private/demo/trainingapp.db` is versioned in the dev repository only (not the public one); the map tiles beside it stay local.

```
.venv\Scripts\python.exe scripts/make_demo_db.py          # -> private/demo/trainingapp.db
$env:OPENSTRIDE_DATA_DIR = "private/demo"; $env:ATHLETE_NAME = "Demo Runner"; .venv\Scripts\python.exe run.py
```

<details>
<summary><b>Under the hood</b>: architecture, private data, tests</summary>

### How it works

One Python application: a local **FastAPI** server serves the API and the frontend (plain HTML / JS, Chart.js, Leaflet) in a native **pywebview** window. All logic is in Python; JavaScript only displays. Data lives in a local SQLite database (`private/data/`).

| Folder `app/` | Role |
|---|---|
| `config/` | settings read from `private/.env` |
| `api/` | FastAPI routes, injected DB session |
| `db/` | SQLAlchemy models |
| `sources/` | common source interface, sync state, time bound of a sync |
| `strava/`, `garmin/` | activity sources (Garmin mapped to the Strava format on import) |
| `imports/` | activity file import (.fit, .tcx, .gpx), course files of races |
| `fitness/` | overview, records, level read on the last 30 runs (`recent_runs_level.py`), race predictions, VO2max, load, endurance model, coach analysis, cached streams / laps / HR zones |
| `wellness/` | daily health data (sync, recovery score) |
| `health/` | Health tab: health data over a period, crossed with training load |
| `goals/`, `plan/` | training modes, races (kind, priority, elevation, course), plans; season plan (`plan/chain.py`: one preparation per race, recovery between them) and its warnings |
| `season/` | season of several races: model and spacing rules, race ↔ activity links, week frames read by the plan build, trail safety gates, race time estimates |
| `terrain/` | terrain profile (means of each weekday, mountain trips): model and storage |
| `workouts/`, `strength/` | libraries |
| `ai/`, `weather/`, `maps/` | local coach, weather, tile cache |
| `web/static/` | frontend, no bundler |

Dependencies go one way: `config`, `db` → `sources` → `wellness` → `fitness` → `workouts` → `season` → `plan` → `api` (the source clients `garmin` / `strava` and `health` sit above `fitness`, below `api`). No import cycle between files or folders, checked by `tests/architecture`.

- **Sync**: calls the configured source. The first sync asks for the history period (104 weeks by default, changeable later with the calendar button beside Sync). A sync stopped by the source quota resumes at the next one. Heavy data (HR streams, weather) is fetched on first request and cached. A saved plan follows the synced runs when it is opened: upcoming weeks updated from the level and endurance of the Analysis tab, as an automatic version that can be undone (`plan/saved.py`, `follow`).
- **Panels**: a route gets its DB session, delegates to a pure computation module and returns JSON. Costly results are cached until the data changes (`fitness/cache.py`). `fitness/activity_types.py` is the only place that defines run / ride / hike; `fitness/activity_category.py` holds the category chosen by hand (treadmill or stairs as Other: D+ only), kept across syncs.
- **AI coach**: the model only writes; all numbers are computed in Python, and an answer quoting a number absent from the data is retried, then rejected. Runs on request only, with any Ollama model (only `qwen2.5:3b` tested). Prompts: `ai/coach_context.md`. Without Ollama, everything works except the AI part.
- **Plans**: computed from the whole history and the training literature. The reference (data used, assumptions, formulas, tests, limits, sources) is in **Help > Plan**; terms are defined in **Help > Glossary**.

### Private data

Everything personal is in `private/` (secrets, database, caches), ignored by git. Activities and health data come back with a sync; saved plans, races, custom workouts and settings can be backed up to `private/backup/<name>.json` with `.venv\Scripts\python.exe scripts/backup_private.py` (never committed).

- Reset (button right of the profile): deletes `private/.env`, the database, the caches and the window preferences (also in an `OPENSTRIDE_DATA_DIR` folder), as after a fresh clone; `private/backup/` and the demo database are kept, and the reset is refused while the demo database is open. The application closes; reopening it starts from scratch.
- Restore after a sync on a new database, app closed: `.venv\Scripts\python.exe scripts/restore_private.py`

### Tests

```
.venv\Scripts\pip install -r requirements-dev.txt
.venv\Scripts\python.exe -m pytest        # about 90 s, on all processor cores
```

`requirements-dev.txt` adds the test and lint tools (pytest, ruff) to the application libraries; not needed to use the application.

Covers HTTP routes (status, writes, response structure in `tests/api/route_shapes.json`, rewritten with `UPDATE_SHAPES=1` after an intended change), plan generation (crosscheck of 360 random plans), `fitness/` computations, sync resilience, and the Help page scroll (headless Chrome / Edge, skipped without it). Every test is listed in **Help > Tests**, written by `scripts/test_catalog.py`; plan test results are in Help > Plan > Test metrics.

</details>
