# Changelog

Format: [Keep a Changelog](https://keepachangelog.com/en/1.1.0/). Versions: [SemVer](https://semver.org/).

## [Unreleased]

## [2.3.1] - 2026-12-29

Upgrading from 2.3.0: nothing to do.

### Added

- Overview, detail of an activity: Re-estimate D+, from its altitude profile or from the ground under its track.

### Fixed

- Analysis uses only runs up to each week to estimate the level around a reference race.
- Manual races count for the same weeks in prediction history regardless of the period opened first.
- Prediction charts leave gaps for weeks without estimates and show all three times for isolated weeks.

## [2.3.0] - 2026-12-28

Upgrading from 2.2.3: nothing to do.

### Added

- Analysis, Today's prediction: click a time to see its history, estimated, fast and cautious.

### Fixed

- Plan: the km already run show in the row of the current week from its first run, Monday included.
- Analysis: dates under the VO2max curve no longer one day early in the time zones west of Greenwich.

## [2.2.3] - 2026-12-28

Upgrading from 2.2.2: nothing to do. Your terrain settings are carried over: check them in Tuning, Terrain. Saved trail plans follow the new D+ rules at their next update, yours or automatic; Versions keeps the earlier plan.

### Added

- Overview: the play button of an activity, in the list or once selected, runs it on the map in 2D or 3D.
- Tuning, Terrain: whether your places are enough for your trail race, and what stairs, a stair machine or a treadmill would add.
- Tuning, Terrain, Details: what closes the gap for your race, and a typical specific week, drawn as in Plan.
- Tuning, Terrain: after a change, see the new D+ of your saved trail plans and open the update preview.
- Plan, Update, Preview: untick a week to leave it as planned. Later updates leave it too, until you tick it again.
- Map: save the paths of a zone, then draw tracks there without connection.
- Settings, Saved maps, View: what is kept, zone by zone and map by map, on a map. Delete only what you want.
- Settings: space taken by the saved maps and by the database. Clear the maps without touching your data.

### Changed

- Tuning, Terrain: say where you train (mountains, hills nearby, city), then the days of each place, the size of one climb and the most D+ in a run.
- Tuning, Terrain: a hilly loop and one hill, up and down, replace nature trails and road hills.
- Trail plan: a day without a place to climb has no D+. When D+ lacks, stairs and treadmill take the place of an easy run, the stair machine that of strength.
- Trail plan: the second long run of a weekend follows the size of the first. Long runs use your easy pace.
- Plan: the D+ a week of a trail plan is that of the specific phase, no longer mixed with the build.
- Plan: on a hill or stairs, workouts and long runs say how many times to go up and down.
- Plan, Update, Preview: what changes each week in words; opened, only the days that change.
- Tuning: clearer names and effects; each parameter lists only the races it changes. More space under the menu.
- Map: the search suggests places as you type. Enter goes to the first one. Reset is now Clear.
- Settings: Reset moves there from the profile button.
- README on one page: get started, first plan, estimates, tabs, backup. Screenshots in 16:9 (Full HD).

### Fixed

- Map: far points are joined, up to 400 km on foot, by gravel bike and by MTB, 1,000 km by road bike.
- Map: when the route service is slow, the way still follows the activity. Too busy: a message offers to try again.
- Tuning: taper volumes apply with a taper of 1 to 3 weeks.
- Tuning: a refused field no longer saves the others, and shows the value in use again.
- Update: a changed parameter is reported for every race of the season and for maintenance weeks.
- 5 km to half marathon plans at low volume: weeks keep their easy run, so the volume no longer stalls.
- Double threshold: a week left with more than three quality workouts is announced.

## [2.2.2] - 2026-12-27

Upgrading from 2.2.1: if you calibrated your MAS, enter 0 for calibration in Analysis to use the new estimate.

### Added

- Liquid Glass Light and Dark in the palette menu. The selected accent tints the background, faintly visible through tiles across all tabs.
- Set resting heart rate in Profile. Analysis shows watch coverage and flags steady efforts faster than the estimated range.
- MAS test: new type in Workouts (half-Cooper, Cooper, 5 km, VAMEVAL). Tag the run in Overview or Database to set your MAS.
- Pause automatic updates for a saved plan under Update. Tracking and manual updates remain available.
- Calendar tells what a new race date does to the plan, and warns when a long delay comes late.
- A plan saved with a custom date adds its race to Calendar, marked "from plan".
- Calendar shows shock weekends and mountain trips, in the month and the year.
- Trail race without any trail result: time estimated from your MAS, with a wide range.
- Plans with Other races off flag earlier A races that fall within their dates.

### Changed

- Dark glass is now Carbon. Stronger contrast for selected tabs, coloured labels and pale chart series.
- Vice colour sets removed. A theme using one returns to its default set.
- Background patterns scroll at half speed in all themes. Liquid Glass softens the pattern along tile edges.
- Plan: weeks in columns: D+, distance, time (done / planned once started, your terrain when it falls short). Km-effort on hover.
- Plan: all warnings under one line, closed at first unless one is urgent. Paler D+ bars in the weeks.
- Profile shows the automatic resting HR and the source of each heart rate. Analysis uses the same weekly figure.
- Analysis bubbles and Help show how resting HR sets the MAS.
- MAS now uses recent resting HR and the easy-run cost from Analysis. Reset an existing calibration to zero to switch.
- Plan: today's workout, or the next one, on the first line of a saved plan. Missed and past workouts are readable.
- Clearer texts: a race changed in Calendar, automatic updates of a plan, restoring a backup, Help. "Chance of success" becomes "estimated chance".
- Info bubbles: links easier to reach, Esc closes them, never cut by the window. Shorter texts.
- Update of a saved plan: tabs renamed "Update from your runs", "Update options", "Update tuning".
- All tabs: one spacing between cards, tighter in a small window. On a large one, Analysis fills the height.
- Overview: latest activities before the map in a narrow window. Analysis: MAS comes first.
- Maps: finer tracks. Colour sets: run and endurance keep the tint of the palette button.
- Maps open on the standard OpenStreetMap background; one already chosen is kept. Menu: only your name on the profile button.
- Faster predictions, plan lists, version history and changes of the Analysis period.

### Fixed

- Plan: the delete button of a strength workout, now a bin, no longer covers "done?", moved to the bottom right.
- Workout list: pace label of MAS workouts, and no warm-up pace shown for hills.
- Race moved after low-volume weeks: the plan keeps its reduced volume. The update lists the weeks gained or lost by phase.
- Preview and Save use the same calendar race. A missing race prompts a new choice.
- Target estimates count only the remaining preparation for that race, including in previews.
- Changing from road to trail clears distance-specific settings. Unmatched repetitions no longer lower quality paces.
- Calibration applies once to fallback estimates. The four curves stay available after calibration.
- Analysis stays visible without HR zones. Coach suggestions use the same pace reference as the plan.
- Theme changed, then another tab opened: its charts no longer show the previous colours first.
- MAS no longer jumps when a MAS test stops counting: the calibration comes back as the test fades.
- Texts no longer cut or overlapping at some window widths: Analysis, activity names, plan workouts, Help tables.
- Analysis and Overview always show the period of the slider, and Analysis reloads after a server error.
- 3D maps: the ground no longer disappears when you zoom in or turn near a hillside.
- Missed workouts: 7 days counted, not 8. A race that could not be deleted with its plan is reported.

## [2.2.1] - 2026-12-25

Replaces 2.2.0, withdrawn: Save and Duplicate had no effect on the Map tab.

Upgrading from 2.1.x: nothing to do. A saved trail plan is recomputed in km-effort when it is opened; Versions brings the previous one back.

### Added

- Map tab: tracks drawn along the paths (hike / trail, run, road, gravel or mountain bike); profile, figures, GPX file, 2D / 3D.
- Map: saved tracks, padlock against stray clicks, Reset, and a "passport" of the track, an image to share.
- Maps: marked trails, steep slopes; buttons to turn, tilt, raise or lower the 3D camera with the mouse alone.
- Strength: 3D anatomy, 115 muscles and 18 nerves with their role and movements; search in English or French.
- 3D anatomy › In motion: six sports and every exercise; muscles red at work or short, blue when stretched.
- Strength: pictures and technique of each exercise; a workout lacking equipment is grey, with what it needs.
- Strength: D+ converted into reps by energy, with added load in kg; energy and D+ of your own session.
- Strength: what was really done, entered in the plan or on the activity; a synced activity linked to a logged workout.
- Trail plan lacking D+: bodyweight circuits sized by the D+ missing; weekly D+ split into runs, strength and missing.
- Trail plan lacking D+: the warning can be reduced to one line.
- Plan: "Undo" (Ctrl+Z), target time changed without a new plan, coming weeks printed on one page with boxes to tick.
- Plan: other sports (skiing, tennis…), every week or on one day.
- Run detail: energy, carbohydrate burnt and to take on the way, planned or done.
- Calendar: race cancelled or not finished (✎ › Status); deleting a race asks whether to keep its plan.
- Database: delete an activity and bring it back; save and restore a backup, imported activities included.
- Tuning › Profile: max HR, zones and weight (no longer in Analysis), also opened from your name at the bottom left.
- AI coach: the chat can be enlarged over the page.
- Themes: Vice Sunset and Vice Ocean on each surface; choice of the background drawing.
- Settings button (top right): info bubbles, notice of a new version.
- Help: "How do I…" section, search by question in English or French; sources and scripts of the 3D anatomy.

### Changed

- Trail plans: volume and long run in km-effort (km + D+ / 100), time as an estimate; saved plans updated when opened.
- After an injury: 7 days without fast running, first long run at most 60 % of the longest one before.
- Overview: same map as the Map tab; "›" opens the detail of an activity.
- Faster: 3D maps up to 60 images per second, Analysis displayed at once, activity lists, plan and calendar.
- Without network: charts and maps start, they come with the application.
- Same sizes for buttons and number fields, line icons instead of emojis, dates written dd/mm/yyyy in every tab.
- Colour sets: shades moved apart, also for colour-blind readers.
- Plan: opens on the plan of your next race; hollow dot on the charts for the week under way.
- Plan › How this plan is computed: same layout as in Help.
- Calendar: "Estimated time" named, "+ GPX" for the course.
- AI analysis: a number given with the wrong unit or over the wrong period is refused.
- Help › Sources: one style for every list, dead link replaced, six studies added.
- Windows: OpenStride icon in the taskbar, the window can be pinned.
- Installation and shortcut files grouped in `install/windows` and `install/mac`.
- Theme: changing surface no longer reloads the page, a form being filled is kept.
- Installation: exact versions of the libraries, those the tests run with.

### Fixed

- Saved plan: moving, copying, swapping or deleting a workout only touches the days concerned.
- Interruption: no run left inside the break, changes respect the easy return; its card says when to update the plan.
- Plan: weeks never exceed your maximum volume, climbs and mountain trips included.
- Plan: the easy run of the last two weeks before the taper is no longer lost when the long run changes day.
- Plan created during a week: earlier days no longer "missed"; "Edit this week" accepts 2 runs.
- Trail plan: updates keep the terrain, easy runs, race week and edited long runs; the taper never lengthens.
- Trail plan: D+ of tall stairs no longer overestimated.
- Season ending with a trail: a long run edited in the marathon weeks stays a road long run.
- Plan versions: a restored one is no longer recomputed at once; the preview shows the biggest week to come.
- Race changed or deleted: its plan says so and never follows another race.
- Plan put back by a week, then race distance changed: the update no longer fails.
- Race marked as done only by a run of about its distance.
- Sync: an imported run is replaced only by the same sport, time and distance; RPE and links are kept.
- Health: a longer history fetches its older days.
- Workout detail: blocks of a long run, short reps, hill reps and paces without recovery read correctly.
- 3D maps: track centred in the mountains; no longer an empty map for a short track in a high valley.
- Narrow windows: bubbles, tables and figures no longer cut; numbers stay with their unit.
- Saved plan: a workout with its own settings, moved to another day, is no longer duplicated; one already duplicated stays, remove it once.
- Plan: no more error with two races in the same week, a race soon after an A race, or a cancelled one.
- Race changed beyond 170 km or 10,000 m D+: its plan says why it cannot follow.
- Trail plan: a circuit added by hand keeps its version (climbing or downhill) when another one moves.

## [2.1.0] - 2026-12-23

Upgrading from 2.0.0: nothing to do. A saved plan is updated from your last runs when it is opened (this can be undone).

### Added

- Trail plans: own strength work, climbing circuit and stairs / treadmill when D+ is missing, gauges for climbing, leg endurance and descent.
- Plans: 2 runs a week, optional long run, 0 to 3 strength sessions placed on the day of your choice, links to the matching Tuning tables.
- Help: search (English / French, typing errors accepted), road / trail comparison.
- Installation: simpler `install.bat`, `install.command` for macOS.
- Races: course file (.gpx, .tcx, .fit, .kml) and a page per race with its course on a 2D / 3D map and its elevation profile.
- Links from the info bubbles and cards to the matching passage of the Help.
- `scripts/backtest_predictions.py`: race predictions compared with past races.
- Update of a plan: strength on / off for the upcoming weeks.
- Road plans: runs above 200 m of D+ count in km-effort.
- Trail plans: terrain values shown in the sessions, warning when the terrain is not filled in.

### Changed

- Level, predictions and plan paces: read on the last 30 runs, pace adjusted to flat by the application. Values can move slightly.
- Saved plan: follows the runs and the Analysis tab when opened; each change can be undone.
- Fitness maintenance: holds the weekly volume entered, workout types chosen in Tuning; hills only if ticked.
- Low-volume plans: shortest easy run of 30 min instead of 5 km.
- Alternatives of a quality workout: same work target as the planned workout.
- Race definition: icon of the kind (road, trail), clearer rows, form folded.
- Workouts: slider to choose the pace basis.
- Plan warnings in one list, most urgent first; workout library on one line per workout.
- Help and info bubbles: summary first, details on click.
- Faster plan, records, level and AI coach; better text contrast.
- Help rewritten and regrouped, with a road / trail selector.
- Plan charts: past weeks lighter, phases with their weeks.

### Fixed

- Plan updates no longer replace a workout already run.
- Road plans: the long run of the week before the race follows a reduced week.
- Workout review: hill repeats show the reps done; recoveries in metres show a duration.
- Display: narrow windows (Plan, Load, AI coach), Fine-tuning links readable under the pointer.
- Tuning › Terrain: a number typed in a paired field is no longer erased.
- Help and Terrain links open the right place.


## [2.0.0] - 2026-12-18

Season planning and trail preparation. Road plans of 1.x are unchanged.

### Added

- Season: races with priority (A / B / C), surface and target; one plan prepares them in turn, with taper, recovery and conflict warnings.
- Trail plans, XXS to XXL: volume in hours, D+ / D− targets, back-to-back and shock weekends, trail workouts, time estimate, safety warnings.
- Terrain: means available each day, mountain trips, D+ coverage.
- Interruption mode: break, cross-training and ramped return.
- Activities: category, D+ and D− of each activity, editable category and D+.
- 3D activity map, running tolerance, before / after view of plan updates, `install.bat`.

### Changed

- "Goals" tab renamed "Calendar"; terrain settings in Tuning.
- Same formats for durations, distances and elevation in every tab.
- Plan computation steps with their inputs and outputs; more compact bubbles.

### Fixed

- A race after the plan's race no longer changes the plan.
- Activity names escaped; Database search no longer mixes results.
- Layout at 1000 px, labels left in French.
- Starting volume and longest run read before the plan start; bubbles past the window edge.

### Upgrading from 1.x

- Nothing to migrate: saved plans, races and settings open unchanged.
- Existing races become priority A: set B / C for the races you only want to run. B / C races lighten the weeks around them.
- The Plan tab prepares the next A race by default; pick another one in the race selector.
- Without a terrain profile, a trail plan assumes nature trails every day.

## [1.1.0] - 2026-12-13

- Added: double threshold day, Edit mode, workout alternatives, planned pace chart, planned / done review, desktop shortcut.
- Changed: workouts selected on work km (warm-up, recoveries and cool-down excluded); steadier easy-run volume.
- Fixed: bubbles cut in dialogs, weekly chart axes, work km definition, quality categories of a Tuning cell alternate again.

## [1.0.0] - 2026-12-07

- Initial release.

[Unreleased]: https://github.com/lilaxe/OpenStride/compare/v2.3.1...HEAD
[2.3.1]: https://github.com/lilaxe/OpenStride/compare/v2.3.0...v2.3.1
[2.3.0]: https://github.com/lilaxe/OpenStride/compare/v2.2.3...v2.3.0
[2.2.3]: https://github.com/lilaxe/OpenStride/compare/v2.2.2...v2.2.3
[2.2.2]: https://github.com/lilaxe/OpenStride/compare/v2.2.1...v2.2.2
[2.2.1]: https://github.com/lilaxe/OpenStride/compare/v2.1.0...v2.2.1
[2.1.0]: https://github.com/lilaxe/OpenStride/compare/v2.0.0...v2.1.0
[2.0.0]: https://github.com/lilaxe/OpenStride/compare/v1.1.0...v2.0.0
[1.1.0]: https://github.com/lilaxe/OpenStride/compare/v1.0.0...v1.1.0
[1.0.0]: https://github.com/lilaxe/OpenStride/releases/tag/v1.0.0
