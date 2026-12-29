<div align="center">

<h1>
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="screen/title_dark.png">
    <img src="screen/title_light.png" alt="OpenStride" height="44">
  </picture>
</h1>

**Plan a road race or trail season from your own running history.**

<a href="https://github.com/lilaxe/OpenStride/tags"><img src="https://img.shields.io/github/v/tag/lilaxe/OpenStride?sort=semver&label=version&color=3e5f42" alt="Version" height="16" align="absmiddle"></a> · Windows and macOS · Python 3.10+ · Garmin, Strava or activity files

[Get started](#get-started) · [Your first plan](#your-first-plan) · [Estimates](#judge-the-estimates) · [Tabs](#find-a-tab) · [Backups](#back-up-and-restore) · [Update or repair](#update-or-repair) · [Release notes](CHANGELOG.md)

</div>

OpenStride is a desktop coach for road and trail runners who want to train for a race or keep a weekly routine. It analyses your running history, estimates race times and builds a plan around your schedule. Each time you open a saved plan, it adjusts upcoming weeks to what you ran.

- **Several races?** Mark your main goals in **Calendar**. The plan includes recovery and flags races too close together.
- **Trail race, flat training ground?** Tell OpenStride when you have hills, stairs or a treadmill. It suggests strength exercises to cover any shortfall in climbing.
- **No race?** Choose **Fitness maintenance** to keep a steady weekly distance.

<img src="screen/overview.webp" alt="Weekly distances, sports and latest activities of a fictional runner">

## Get started

### 1. Install OpenStride

Install [Python 3.10 or later](https://www.python.org/downloads/). On Windows, tick **Add python.exe to PATH**. Download the [OpenStride ZIP](https://github.com/lilaxe/OpenStride/archive/refs/heads/main.zip) and extract it.

- **Windows** · Double-click `install\windows\install.bat` in the extracted folder.
- **macOS** · Move the folder to your home directory. Open Terminal in the folder containing `run.py` and run `bash install/mac/install.command`.

The installer creates a desktop shortcut and `private/.env`.

### 2. Load your activities

Open **OpenStride** from the desktop. For online sync, edit the existing lines in `private/.env` in a text editor, save it and restart OpenStride.

| Source | Setup | In OpenStride |
| --- | --- | --- |
| Watch files | No account or setup needed. | Click **Import** and choose `.fit`, `.tcx` or `.gpx` files, including `.zip` or `.gz` archives. |
| Garmin Connect | Keep `ACTIVITY_SOURCE=garmin`. Paste your [personal key](https://connect.garmin.com/app/settings/personalApiToken) after `GARMIN_API_KEY=`. | Click **Sync**. |
| Strava (paid subscription, activities only) | Create an application in [Strava API settings](https://www.strava.com/settings/api) with callback domain `127.0.0.1`. Set `ACTIVITY_SOURCE=strava`. Paste the client ID after `STRAVA_CLIENT_ID=` and the secret after `STRAVA_CLIENT_SECRET=`. | Click **Connect Strava**, then **Sync**. |

Switching services replaces the previous service’s synced activities. Files you imported by hand stay.

### Demo

<details>
<summary>Try a fictional runner’s saved plans on Windows or macOS</summary>

After installation, close OpenStride. Run these commands from the folder containing `run.py`. The first command replaces any previous demo database in `private/demo`.

**Windows PowerShell**

```powershell
.\.venv\Scripts\python.exe scripts/make_demo_db.py
$env:OPENSTRIDE_DATA_DIR = "private/demo"
$env:ATHLETE_NAME = "Demo Runner"
.\.venv\Scripts\python.exe run.py
```

**macOS Terminal**

```sh
.venv/bin/python scripts/make_demo_db.py
OPENSTRIDE_DATA_DIR=private/demo ATHLETE_NAME="Demo Runner" .venv/bin/python run.py
```

Close both windows. The desktop shortcut opens your own data.

</details>

## Your first plan

1. **Check your starting point.** Open **Analysis** after importing or syncing your runs. Review your maximal aerobic speed (MAS) and predicted race times. Check your resting and maximum heart rates in **Tuning → Profile**.
2. **Choose a goal.** In **Calendar**, click **Add a race**. Enter the date, distance and surface. Give your main race priority A, a secondary race B and a race you’ll run as a workout C. For a season, check the spacing between races. Without a race, choose **Fitness maintenance** in **Plan**.
3. **For a trail race**, enter elevation gain (D+) and loss (D−). In **Tuning → Terrain**, set which days you can train on hills, stairs or a treadmill and see whether that is enough for the race. Add mountain trips in **Calendar**.
4. **Build the week.** In **Plan → New plan**, select the race and check **Level**. Under **Availability**, set your runs per week and maximum weekly distance. Choose whether to include a long run and strength sessions. In **Layout**, drag workouts to the days that suit you.
5. **Review and save.** Check the busiest week and any warnings. For a trail, look at how much climbing the plan covers and how much is missing. Give the plan a name and click **Save**. Use **Export workouts** for watch files (`.fit`) or a calendar (`.ics`).

### After a run

Import or sync the activity, then open the saved plan. Open the completed workout to compare **Planned** and **Done**. For intervals, check individual reps against the target pace using your watch laps. Rate how hard the run felt (RPE).

### Change a saved plan

Opening a saved plan updates upcoming weeks from your runs. Use **Versions** to compare changes or restore an earlier plan.

- To keep a plan unchanged for comparison, select **Update → Update from your runs → Pause auto-updates**. You can still track runs and update it manually.
- To change your goal time, choose **Update → Update options → Target time**. Preview the changes before confirming.
- To repeat a new weekly schedule, rearrange one week, then select **Edit this week → Apply this layout to the following weeks**.

## Judge the estimates

OpenStride does not provide medical advice. **Help**, in the app, explains each calculation and its sources. Search it in English or French.

**MAS.** OpenStride uses up to 30 recent road runs with usable heart rate data. With fewer than five, it looks for your best race in the past two years as a reference. Check **Analysis** for watch coverage and steady runs faster than the estimated range. Tag a MAS test in **Overview** or **Database**.

**Training paces.** If the paces feel wrong, check **Tuning → Profile**. A fixed resting heart rate overrides watch readings. Leave it blank to use Garmin readings. With Strava or watch files, enter it yourself.

**Race goals.** Compare the predicted time in **Analysis** with your target. The plan’s **estimated chance** depends on the training still to come. Use it as a rough guide.

**Trail times.** Without a previous trail result, OpenStride estimates your time from MAS and shows a wider range. Trail plans support up to 170 km and 10,000 m of climbing. Check mountain routes against current maps.

## Find a tab

**Overview**, **Analysis**, **Load** and **Health** share a week slider.

<table>
  <tr>
    <td width="50%" valign="top"><img src="screen/flyover.webp" alt="Flyover of a mountain race on the 3D relief"><br><b>Overview</b> · Zoom in on weekly distances, open recent activities, re-estimate their D+, view tracks in 2D or 3D and play one as a flyover.</td>
    <td width="50%" valign="top"><img src="screen/analysis.webp" alt="Training status and predicted race times"><br><b>Analysis</b> · Review MAS, VO₂max, race predictions with their history, and heart rate zones.</td>
  </tr>
  <tr>
    <td width="50%" valign="top"><img src="screen/charge.webp" alt="Running load and tolerance"><br><b>Load</b> · Compare weekly volume, fatigue and form or see how temperature affects easy runs.</td>
    <td width="50%" valign="top"><img src="screen/plan.webp" alt="Half marathon plan by week"><br><b>Plan</b> · Build, adjust, print or export a training plan.</td>
  </tr>
  <tr>
    <td width="50%" valign="top"><img src="screen/goals.webp" alt="Month view and upcoming races"><br><b>Calendar</b> · Browse activities by month or year, add races and courses, and check personal records.</td>
    <td width="50%" valign="top"><img src="screen/health.webp" alt="Weekly steps and sleep stages"><br><b>Health</b> · Compare training load with sleep, heart rate variability (HRV), resting heart rate and stress from Garmin.</td>
  </tr>
  <tr>
    <td width="50%" valign="top"><img src="screen/workouts.webp" alt="Workout library with pace and interval diagrams"><br><b>Workouts</b> · Filter the library by goal and level, preview each step at your paces or create a workout.</td>
    <td width="50%" valign="top"><img src="screen/anatomy.webp" alt="A quadriceps muscle and its attachments"><br><b>Strength</b> · Find exercises by muscle and equipment or explore the 3D anatomy.</td>
  </tr>
  <tr>
    <td width="50%" valign="top"><img src="screen/map.webp" alt="Route above Chamonix with elevation profile"><br><b>Map</b> · Draw a route along paths, even without connection in a saved zone, check the elevation profile and surfaces, or open and save GPX files.</td>
    <td width="50%" valign="top"><img src="screen/tuning.webp" alt="Plan settings with defaults and limits"><br><b>Tuning</b> · Edit your profile, terrain and plan settings.</td>
  </tr>
  <tr>
    <td width="50%" valign="top"><img src="screen/help.webp" alt="Help topics by tab"><br><b>Help</b> · Search by question or look up a term in the glossary.</td>
    <td width="50%" valign="top"><img src="screen/database.webp" alt="Activities by date and type"><br><b>Database</b> · Search by activity name or type, recover deleted activities and manage backups.</td>
  </tr>
</table>

<details>
<summary>More screenshots of the season, trail week, workout review, anatomy in motion, 3D track and themes</summary>

**Season**

![Race priorities and spacing over twelve months](screen/season.webp)

**Trail week**

![Climbing targets and back-to-back weekend runs](screen/trail_week.webp)

**Planned and done**

![Target and recorded times for each 150 m rep and recovery](screen/plan_review.webp)

**Anatomy in motion**

![Working muscles in red and stretched muscles in blue](screen/anatomy_motion.webp)

**3D track**

![A trail above Chamonix in 3D](screen/map_track_3d.webp)

**Themes**

![Overview in Liquid Glass Dark](screen/theme_liquid_dark.webp)

</details>

For local AI coaching, install [Ollama](https://ollama.com/download), run `ollama pull qwen2.5:3b` and select the model in **Analysis**.

## Back up and restore

Choose **Database → Save a backup**. Keep the JSON file and your original activity files somewhere safe. The backup includes imported activities, plans and their versions, races, saved tracks, custom workouts, effort ratings and settings. API keys stay in `private/.env`. Keep the entire `private/` folder confidential.

**Restore a backup** replaces your current plans, races, tracks, custom workouts and settings with those in the file. Save a fresh backup first. After restoring, click **Sync** to retrieve online activities and health data.

**Settings → All data → Reset** deletes the local database, settings and caches. **Settings → Saved maps** shows what is kept for each zone: **View** deletes one map, **Clear** every map image. To recover a single deleted activity, use **Database → Deleted activities** instead.

## Network use

Your activities, settings and API keys stay on your computer in `private/`. Sync contacts Garmin or Strava. Weather and map services receive locations you run in or view. Routing services receive points you draw on the map, except in zones saved with **Saved maps**: BRouter then runs on your computer, on a Java kept in `private/`. Place searches go to a search provider. OpenStride checks the changelog on GitHub for updates. Disable that check in **Settings** or set `UPDATE_CHECK=0` in `private/.env` and restart.

## Update or repair

1. Save a backup and close OpenStride.
2. To update, copy the new release into your existing OpenStride folder. Keep `private/` intact. For a repair, skip the copy.
3. Run the [installer for your system](#1-install-openstride) again. It keeps existing settings and recreates a broken Python environment. If installation fails, check `private/install.log`.

## Development

<details>
<summary>Code and tests</summary>

FastAPI serves HTML and JavaScript locally in a pywebview window. SQLAlchemy stores data in SQLite. The main entry points are [fitness estimates](app/fitness/recent_runs_level.py), [race predictions](app/fitness/race_prediction.py), [plan generation](app/plan/service.py), [season planning](app/plan/chain.py) and [saved plans](app/plan/saved.py).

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
| Routes and places | [BRouter](https://brouter.de/brouter-web/) (MIT, downloaded with [Eclipse Temurin](https://adoptium.net/) Java for saved zones), [Valhalla](https://valhalla.openstreetmap.de/), [Photon](https://photon.komoot.io/) |
| Weather | [Open-Meteo](https://open-meteo.com/) |
| Libraries in the page | [Chart.js](https://www.chartjs.org/), [MapLibre GL](https://maplibre.org/), [Inter](https://rsms.me/inter/) |
