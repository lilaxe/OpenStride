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

- **Fitness assessment.** Estimate MAS and VO₂max, track fitness, fatigue and training form, assess workload-related injury risks, and analyse sleep and HRV from your activity history.
- **Race planning.** Build week-by-week training plans, from 5K to marathon, or maintain your current fitness level. Adapt plans based on missed workouts, perceived effort and training intensity.
- **Transparency.** All training parameters can be adjusted in the Tuning tab. Metrics and calculations are documented in the Help section, along with their sources.
- **Local data.** All activities are stored in a local database and never uploaded. The application only connects to your configured activity source, weather service and map tile servers.

> Plans: up to the marathon; longer distances, trail and triathlon are not supported yet.

## Get started

**Requirements:** Python 3.10+ ([python.org](https://www.python.org/downloads/)) and either a Garmin Connect or Strava (Pro) account, or activity files from any device (Import button, no account required).

Commands for Windows, typed in a terminal (PowerShell or Command Prompt):

- Clone the repository:

  ```
  git clone https://github.com/lilaxe/OpenStride.git
  ```

- Enter the folder and create the Python environment (`.venv`, private to the application):

  ```
  cd OpenStride
  python -m venv .venv
  ```

- Install the libraries into the environment:

  ```
  .venv\Scripts\pip install -r requirements.txt
  ```

- Create the private settings file, then fill in the activity source in `private/.env` (table below; without a source, files can still be imported):

  ```
  mkdir private
  copy .env.example private\.env
  ```

- Start the application (the only command needed the following times):

  ```
  .venv\Scripts\python.exe run.py
  ```

- *Optional:* desktop shortcut (icon, no console window). Double-click `create_shortcut.bat` at the root of the folder, or:

  ```
  .venv\Scripts\python.exe scripts\create_shortcut.py
  ```

  `OpenStride.lnk` appears on the desktop; it can be moved anywhere (folder, Start menu, taskbar). Create it again if the OpenStride folder is moved.

Settings by source:

| Source | Setting |
|---|---|
| **Garmin** | `ACTIVITY_SOURCE=garmin`, `GARMIN_API_KEY` ([personal token](https://connect.garmin.com/app/settings/personalApiToken)) |
| **Strava** (Pro) | `STRAVA_CLIENT_ID` / `STRAVA_CLIENT_SECRET` ([API settings](https://www.strava.com/settings/api), callback `127.0.0.1`) |
| **Any other device** (COROS, Suunto...) | no setting: **Import** `.fit`, `.tcx`, `.gpx`, or a `.zip` / `.gz` of them |

*Optional:* [Ollama](https://ollama.com/download) for the local AI coach (`ollama pull qwen2.5:3b`, then select the model in the Analysis tab). Without it, all features remain available except the AI analysis.

A synthetic dataset (fictional runner) allows evaluating the application without an account: see [Demo data](#demo-data).

## Overview of the tabs

<table>
  <tr>
    <td><img src="screen/analysis.png" alt="Analysis" /></td>
    <td><img src="screen/charge.png" alt="Load" /></td>
  </tr>
  <tr>
    <td align="center"><b>Analysis</b> · MAS & VO2 max estimation</td>
    <td align="center"><b>Load</b> · Volume, injury risk and load</td>
  </tr>
  <tr>
    <td><img src="screen/plan.png" alt="Plan" /></td>
    <td><img src="screen/goals.png" alt="Goals" /></td>
  </tr>
  <tr>
    <td align="center"><b>Plan</b> · Personalized training plan generation</td>
    <td align="center"><b>Goals</b> · Records, calendar & races</td>
  </tr>
  <tr>
    <td><img src="screen/health.png" alt="Health" /></td>
    <td><img src="screen/workouts.png" alt="Workouts" /></td>
  </tr>
  <tr>
    <td align="center"><b>Health</b> · sleep, HRV, resting HR</td>
    <td align="center"><b>Workouts</b> · Workout library</td>
  </tr>
  <tr>
    <td><img src="screen/help.png" alt="Help: how the plan is computed" /></td>
    <td><img src="screen/tuning.png" alt="Tuning" /></td>
  </tr>
  <tr>
    <td align="center"><b>Help</b> · How the plan is computed</td>
    <td align="center"><b>Tuning</b> · Plan generation parameters (advanced users)</td>
  </tr>
</table>

> Screenshots use sample profile data.

## Tab reference

| Tab | Content |
|---|---|
| **Overview** | Key indicators, weekly chart (drag to zoom), multisport balance, latest activities, map with weather |
| **Analysis** | Training status, VO2max (Daniels and Léger, watch calibration), AI model (analysis + chat), HR zones |
| **Load** | ACWR, monotony, TRIMP, fitness / fatigue / form (CTL / ATL / TSB), easy runs and temperature |
| **Health** | Garmin sleep, HRV, resting HR, Body Battery, stress; recovery |
| **Plan** | Week-by-week plan to a race (5 km to marathon) or fitness maintenance; tracking, perceived effort (RPE), intensity slider, versions, `.fit` / `.ics` export. Trail / Triathlon not yet supported |
| **Workouts** | 110 sourced workouts (Daniels, Pfitzinger, Canova, Hansons, French plans…) |
| **Strength** | Clickable body chart, 48 exercises, 9 template workouts |
| **Tuning** | Control table for advanced users: plan generation parameters |
| **Goals** | Records, today's race prediction, Riegel projection, training mode, calendar and races |
| **Database** | All synced activities |
| **Help** | Concepts, formulas, sources; **Language** panel with the original French terms |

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

- **Scope of the plans**: road running from 5 km to the marathon, and fitness maintenance. No progress aimed at 400 m, 800 m, 1,500 m or 3,000 m, which are specific disciplines (shortest repetition in a plan: 30 s, or 200 m). Trail and triathlon plans are not supported.
- **Training figures** (workout doses, ranges, recoveries) come from secondary summaries of the books and studies cited in Help > Plan (Sources), and from inferences where no source gives a value. They are orders of magnitude, not validated standards. The full list of limits is in Help > Plan.
- Not medical or coaching advice; a personal-use tool.

## Demo data

`scripts/make_demo_db.py` generates a synthetic database (fictional runner, ~70 weeks of runs, health data, races) with no personal data, for screenshots and tests. Dates are relative to today. The generated `private/demo/trainingapp.db` is versioned in the dev repository only (not the public one); the map tiles beside it stay local.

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
| `imports/` | activity file import (.fit, .tcx, .gpx) |
| `fitness/` | overview, records, VDOT, VO2max, load, endurance model, coach analysis, cached streams / laps / HR zones |
| `wellness/` | daily health data (sync, recovery score) |
| `health/` | Health tab: health data over a period, crossed with training load |
| `goals/`, `plan/` | training modes, races, plans |
| `workouts/`, `strength/` | libraries |
| `ai/`, `weather/`, `maps/` | local coach, weather, tile cache |
| `web/static/` | frontend, no bundler |

Dependencies go one way: `config`, `db` → `sources` → `wellness` → `fitness` → `workouts` → `plan` → `api` (the source clients `garmin` / `strava` and `health` sit above `fitness`, below `api`). No import cycle between files or folders, checked by `tests/architecture`.

- **Sync**: calls the configured source. The first sync asks for the history period (104 weeks by default, changeable later with the calendar button beside Sync). A sync stopped by the source quota resumes at the next one. Heavy data (HR streams, weather) is fetched on first request and cached. Syncing never modifies a saved plan.
- **Panels**: a route gets its DB session, delegates to a pure computation module and returns JSON. `fitness/activity_types.py` is the only place that defines run / ride / hike.
- **AI coach**: the model only writes; all numbers are computed in Python, and an answer quoting a number absent from the data is retried, then rejected. Runs on request only, with any Ollama model (only `qwen2.5:3b` tested). Prompts: `ai/coach_context.md`. Without Ollama, everything works except the AI part.
- **Plans**: computed from the whole history and the training literature. The reference (data used, assumptions, formulas, tests, limits, sources) is in **Help > Plan**; terms are defined in **Help > Glossary**.


### Private data

Everything personal is in `private/` (secrets, database, caches), ignored by git. Activities and health data come back with a sync; saved plans, races, custom workouts and settings can be backed up to `private/backup/<name>.json` with `.venv\Scripts\python.exe scripts/backup_private.py` (never committed).

- Reset (button right of the profile): deletes `private/.env`, the database, the caches and the window preferences (also in an `OPENSTRIDE_DATA_DIR` folder), as after a fresh clone; `private/backup/` and the demo database are kept, and the reset is refused while the demo database is open. The application closes; reopening it starts from scratch.
- Restore after a sync on a new database, app closed: `.venv\Scripts\python.exe scripts/restore_private.py`


### Tests

```
.venv\Scripts\pip install -r requirements-dev.txt
.venv\Scripts\python.exe -m pytest
```

`requirements-dev.txt` adds the test and lint tools (pytest, ruff) to the application libraries; not needed to use the application.

Covers HTTP routes (status, writes, response structure in `tests/api/route_shapes.json`, rewritten with `UPDATE_SHAPES=1` after an intended change), plan generation (crosscheck of 360 random plans), `fitness/` computations, sync resilience, and the Help page scroll (headless Chrome / Edge, skipped without it). Every test is listed in **Help > Tests**, written by `scripts/test_catalog.py`; plan test results are in Help > Plan > Test metrics.

</details>
