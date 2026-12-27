<div align="center">

<h1>
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="screen/title_dark.png">
    <img src="screen/title_light.png" alt="OpenStride" height="44">
  </picture>
</h1>

**Plan a road race or trail season from your own running history.**

Windows and macOS · Python 3.10+ · Garmin, Strava or activity files

[Features](#features) · [Install](#get-started) · [Try the demo](#demo-data) · [Build a plan](#your-first-plan) · [Back up your data](#private-data) · [Release notes](CHANGELOG.md)

<img src="screen/overview.png" alt="Overview of weekly distances, sports, recent activities and routes for a fictional runner" width="900">

</div>

OpenStride is a desktop app that keeps your activities in a database on your computer. It shows how your fitness is changing and builds a training plan, for a race or just to keep a weekly routine. You don't need an account: files from your watch are enough to start.

## Features

One tab for each question. The week slider is shared by Overview, Analysis, Load and Health.

<table>
  <tr>
    <td width="50%" valign="top"><img src="screen/map_3d.png" alt="Overview with a mountain race draped on the 3D relief"><br><b>Overview</b> · Key figures, weekly chart (drag to zoom), share of each sport, latest activities with their weather, and a 2D / 3D map of your tracks.</td>
    <td width="50%" valign="top"><img src="screen/analysis.png" alt="Training status, race predictions and estimated aerobic speed"><br><b>Analysis</b> · Training status, race predictions, MAS and VO₂max read on your last 30 runs, heart rate zones, and an optional AI coach that runs on your computer.</td>
  </tr>
  <tr>
    <td width="50%" valign="top"><img src="screen/charge.png" alt="Weekly running load, injury risk ratio and tolerance"><br><b>Load</b> · Weekly volume, acute / chronic ratio (ACWR), monotony, cardio load, fitness, fatigue and form, easy runs against temperature.</td>
    <td width="50%" valign="top"><img src="screen/plan.png" alt="Half marathon plan with its summary and weekly volume"><br><b>Plan</b> · Week-by-week plan for a road race, a trail or fitness maintenance. Drag workouts to another day, set the intensity, rate each run, go back to an earlier version, print the weeks or export them to <code>.fit</code> and <code>.ics</code>.</td>
  </tr>
  <tr>
    <td width="50%" valign="top"><img src="screen/goals.png" alt="Month calendar, upcoming races with estimated times and mountain trips"><br><b>Calendar</b> · Your activities by month or year, races with priority (A, B, C), estimated time and course file, shock weekends, mountain trips and personal records.</td>
    <td width="50%" valign="top"><img src="screen/health.png" alt="Steps, sleep, resting heart rate and overnight HRV"><br><b>Health</b> · Sleep, HRV, resting heart rate, Body Battery and stress from Garmin, compared with your training load.</td>
  </tr>
  <tr>
    <td width="50%" valign="top"><img src="screen/workouts.png" alt="Workout library with paces and a drawing of each workout"><br><b>Workouts</b> · 126 workouts drawn step by step at your own paces, filtered by goal and level. You can also create yours.</td>
    <td width="50%" valign="top"><img src="screen/anatomy.png" alt="3D anatomy: a head of the quadriceps, its role in running and its attachments"><br><b>Strength</b> · 52 exercises and 11 workouts by muscle and equipment, climbing converted into reps, and a 3D anatomy of 115 muscles and 18 nerves.</td>
  </tr>
  <tr>
    <td width="50%" valign="top"><img src="screen/map.png" alt="Trail drawn along the paths above Chamonix, with its profile and figures"><br><b>Map</b> · Draw a hike, a run or a ride along the paths and read its profile, D+, time and surfaces. Open and save <code>.gpx</code> files, or share the track as an image.</td>
    <td width="50%" valign="top"><img src="screen/tuning.png" alt="Plan parameters with their value, default and limits"><br><b>Tuning</b> · Your profile, every rule of the plan with its default and limits, and the terrain you have on each day of the week.</td>
  </tr>
  <tr>
    <td width="50%" valign="top"><img src="screen/help.png" alt="Help topics by tab"><br><b>Help</b> · How each figure is computed, with formulas, sources and a glossary. The search accepts English and French.</td>
    <td width="50%" valign="top"><img src="screen/database.png" alt="Table of the activities, with a search by name and type"><br><b>Database</b> · Every activity, searchable by name and type. Delete one and bring it back, save a backup or restore it.</td>
  </tr>
</table>

<details>
<summary>More screenshots: season, trail week, workout review, anatomy in motion, 3D track, themes</summary>

<table>
  <tr>
    <td width="50%" valign="top"><img src="screen/season.png" alt="Race priorities and spacing over twelve months"><br><b>Season</b> · Races of the next 12 months with their priority; those too close together are circled.</td>
    <td width="50%" valign="top"><img src="screen/trail_week.png" alt="Trail week with climbing targets and a back-to-back weekend"><br><b>Trail week</b> · Climb and descent of each session, matched to the terrain you have that day.</td>
  </tr>
  <tr>
    <td width="50%" valign="top"><img src="screen/plan_review.png" alt="Interval workout compared with its plan, rep by rep"><br><b>Planned and done</b> · Each rep checked against its target pace, from the laps of your watch.</td>
    <td width="50%" valign="top"><img src="screen/anatomy_motion.png" alt="Skeleton running, muscles at work in red and stretched in blue"><br><b>Anatomy in motion</b> · Muscles at work in red, stretched in blue, for each sport and exercise.</td>
  </tr>
  <tr>
    <td width="50%" valign="top"><img src="screen/map_track_3d.png" alt="The same trail drawn in 3D on the relief"><br><b>Track in 3D</b> · The same route on the relief, with the marked trails.</td>
    <td width="50%" valign="top"><img src="screen/theme_liquid_dark.png" alt="Overview in the Liquid Glass Dark theme"><br><b>Themes</b> · Light paper, Dark paper, Carbon, and Liquid Glass in light and dark, each with four colour sets. Shown: Liquid Glass Dark.</td>
  </tr>
</table>

</details>

The runner in the screenshots is fictional.

## Get started

Install [Python 3.10 or later](https://www.python.org/downloads/), then download [the ZIP](https://github.com/lilaxe/OpenStride/archive/refs/heads/main.zip) and extract it where you want to keep OpenStride.

| System | Installation |
| --- | --- |
| **Windows** | Tick **Add python.exe to PATH** during Python setup. In the extracted folder, double-click `install\windows\install.bat`. |
| **macOS** | Move the extracted folder to your home directory. Open Terminal in that folder and run `bash install/mac/install.command`. |

The installer creates a desktop shortcut, a Python environment and the settings file `private/.env`. Choose a source below, then open **OpenStride**. If you edit `private/.env` later, restart the app.

### Settings by source

| Your activities | How to load them |
| --- | --- |
| Files from any device | Click **Import** and choose `.fit`, `.tcx` or `.gpx` files, including `.zip` or `.gz` archives. No setup needed. |
| Garmin Connect | In `private/.env`, set `ACTIVITY_SOURCE=garmin` and paste your [personal key](https://connect.garmin.com/app/settings/personalApiToken) into `GARMIN_API_KEY`. Open the app and click **Sync**. |
| Strava | Set `ACTIVITY_SOURCE=strava`, `STRAVA_CLIENT_ID` and `STRAVA_CLIENT_SECRET` from your [API settings](https://www.strava.com/settings/api). Use `127.0.0.1` for the callback domain, then connect and sync. |

You can sync with one source at a time. Switching from Garmin to Strava, or back, replaces the synced activities. Files you imported by hand stay.

<details>
<summary>Update, repair or install manually</summary>

To update, close the app and copy the new release into your existing folder, keeping `private/`. Run the installer again: it updates the libraries and keeps your data and settings. If the installation fails, look in `private/install.log`.

To install by hand on Windows, run these commands in PowerShell in a fresh copy of the project.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt -c constraints.txt
New-Item -ItemType Directory -Force private
Copy-Item .env.example private\.env
.\.venv\Scripts\python.exe run.py
```

On macOS, use `python3 -m venv .venv` and `.venv/bin/python`. Copy `.env.example` to `private/.env` only on first installation.

</details>

## Your first plan

1. **Analysis** estimates your maximal aerobic speed (MAS), VO₂max and race times from your heart rate. If your resting or maximum heart rate looks wrong, correct it in **Tuning → Profile**.
2. Add your race in **Calendar** and give it a priority, A for your main goal. For a trail, enter the elevation gain and loss, then set the days you have access to hills, stairs or a treadmill in **Tuning**.
3. In **Plan**, pick the race, or maintenance if you have none, and choose how often you run. Once you like the preview, save it. You can then move workouts and export them to FIT or a calendar.
4. After a run, open the workout to compare what you did with what was planned, and rate how hard it felt. A saved plan adapts its upcoming weeks to your runs. To keep a second plan as it is, choose **Update → Update from your runs → Pause auto-updates** on that plan.

**Help** explains the calculations and their sources. If you want comments from an AI model that runs on your computer, install [Ollama](https://ollama.com/download), run `ollama pull qwen2.5:3b` and select the model in **Analysis**.

### How far to trust the estimates

- **MAS** comes from your recent road runs with usable heart rate, 30 at most. With fewer than five, OpenStride looks for a reference race instead. It flags a steady effort faster than the estimated range so you can check it.
- **Resting heart rate** matters: a wrong value shifts every training pace. OpenStride uses the one in your profile, then the median of the last seven days (three readings at least), then the default in the settings file. If you calibrated an earlier version, enter **0** for calibration in **Analysis** to switch to the new model.
- **VO₂max** is an estimate too. The app shows one from your pace and heart rate over 28 days and one derived from MAS, and the two can differ.
- **Estimated chance** of reaching your target depends on the training in the plan. Treat it as a rough guide.
- **Trail** plans go up to 170 km and 10,000 m of climbing. You need a previous trail result to get a time range. Terrain, climbing conversions and training doses are approximate, so check mountain routes against current maps.

OpenStride is a personal planning tool and cannot provide medical advice.

## Private data

Your activities, settings and API keys are in `private/`, so don't share that folder. **Database → Save a backup** saves plans, races, tracks, custom workouts and settings. **Restore a backup** replaces the current ones with those of the file. Keep your original activity files as well. A full reset deletes the local database, settings and caches.

Some features go online. Sync contacts Garmin or Strava. Weather and map services receive the locations you look at or run in. When you draw a route, its points go to routing services and your place searches to a search provider. The app also reads the changelog on GitHub to tell you about new versions. You can turn that off in Settings or with `UPDATE_CHECK=0`.

## Demo data

To try OpenStride with a fictional runner and saved plans, install it, then run these commands in a new PowerShell window from the project folder. Close the window afterwards to go back to your own data.

```powershell
.\.venv\Scripts\python.exe scripts/make_demo_db.py
$env:OPENSTRIDE_DATA_DIR = "private/demo"
$env:ATHLETE_NAME = "Demo Runner"
.\.venv\Scripts\python.exe run.py
```

<details>
<summary>Development and tests</summary>

A local FastAPI server serves HTML and JavaScript in a pywebview window. SQLAlchemy stores data in SQLite. The main entry points are [fitness estimates](app/fitness/recent_runs_level.py), [race predictions](app/fitness/race_prediction.py), [plan generation](app/plan/service.py), [season planning](app/plan/chain.py) and [saved plans](app/plan/saved.py).

### Tests

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m pytest
.\.venv\Scripts\python.exe -m ruff check app tests scripts
```

Tests use temporary databases. Run `scripts/test_catalog.py` after adding tests to refresh **Help → Tests**. Use `scripts/backtest_predictions.py` to compare past races with the estimates available the day before.

</details>

## Credits

| Used for | Source |
|---|---|
| 3D anatomy | [BodyParts3D](https://dbarchive.biosciencedbc.jp/en/bodyparts3d/lic.html), © The Database Center for Life Science, [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/), shapes simplified ([changes](app/web/static/anatomy/LICENSE.md)) |
| Maps | © [OpenStreetMap](https://www.openstreetmap.org/copyright) contributors, [OpenSnowMap](https://www.opensnowmap.org/), [Waymarked Trails](https://hiking.waymarkedtrails.org/) (CC BY-SA), [IGN](https://geoservices.ign.fr/) (France), altitudes from [Terrain Tiles](https://registry.opendata.aws/terrain-tiles/) (AWS open data) |
| Routes and places | [BRouter](https://brouter.de/brouter-web/), [Valhalla](https://valhalla.openstreetmap.de/), [Photon](https://photon.komoot.io/) |
| Weather | [Open-Meteo](https://open-meteo.com/) |
| Libraries in the page | [Chart.js](https://www.chartjs.org/), [MapLibre GL](https://maplibre.org/), [Inter](https://rsms.me/inter/) |
