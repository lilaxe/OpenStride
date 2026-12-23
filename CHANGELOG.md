# Changelog

Format: [Keep a Changelog](https://keepachangelog.com/en/1.1.0/). Versions: [SemVer](https://semver.org/).

## [Unreleased]

## [2.1.1] - 2026-12-23

Upgrading from 2.1.0: nothing to do. A workout already duplicated stays: move or remove it once.

### Fixed

- Saved plan: a workout with its own settings (long run format, distance, chosen workout) moved to another day is no longer duplicated; an extra run left alone on its day becomes the workout of that day.

## [2.1.0] - 2026-12-23

Upgrading from 2.0.x: nothing to do. A saved plan is updated from your last runs when it is opened (this can be undone).

### Added

- Trail plans: own strength work, climbing circuit and stairs / treadmill when D+ is missing, gauges for climbing, leg endurance and descent.
- Plans: 2 runs a week, optional long run, 0 to 3 strength sessions placed on the day of your choice, links to the matching Tuning tables.
- Help: search (English / French, typing errors accepted), road / trail comparison.
- Installation: simpler `install.bat`, `install.command` for macOS.
- Races: course file (.gpx, .tcx, .fit, .kml) and a page per race with its course on a 2D / 3D map and its elevation profile.
- Links from the info bubbles and cards to the matching passage of the Help.
- `scripts/backtest_predictions.py`: race predictions compared with past races.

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

### Fixed

- Plan updates no longer replace a workout already run.
- Road plans: the long run of the week before the race follows a reduced week.
- Workout review: hill repeats show the reps done; recoveries in metres show a duration.
- Display: narrow windows (Plan, Load, AI coach), Fine-tuning links readable under the pointer.

## [2.0.1] - 2026-12-21

### Added

- Update: strength on / off for the upcoming weeks.
- Road plans: runs above 200 m of D+ count in km-effort.
- Trail plans: terrain values shown in the sessions, warning when the terrain is not filled in.

### Changed

- Help rewritten and regrouped, with a road / trail selector.
- Plan charts: past weeks lighter, phases with their weeks.

### Fixed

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

### Fixed

- A race after the plan's race no longer changes the plan.
- Activity names escaped; Database search no longer mixes results.
- Layout at 1000 px, labels left in French.

### Upgrading from 1.x

- Nothing to migrate: saved plans, races and settings open unchanged.
- Existing races become priority A: set B / C for the races you only want to run. B / C races lighten the weeks around them.
- The Plan tab prepares the next A race by default; pick another one in the race selector.
- Without a terrain profile, a trail plan assumes nature trails every day.

## [1.1.1] - 2026-12-13

- Plan computation steps with their inputs and outputs; more compact bubbles.
- Fixed: starting volume and longest run read before the plan start; bubbles past the window edge.

## [1.1.0] - 2026-12-13

- Added: double threshold day, Edit mode, workout alternatives, planned pace chart, planned / done review, desktop shortcut.
- Changed: workouts selected on work km (warm-up, recoveries and cool-down excluded); steadier easy-run volume.
- Fixed: bubbles cut in dialogs, weekly chart axes, work km definition.

## [1.0.2] - 2026-12-12

- Fixed: quality categories of a Tuning cell alternate again.

## [1.0.1]

- Initial release patch.

## [1.0.0]

- Initial release.

[Unreleased]: https://github.com/lilaxe/OpenStride/compare/v2.1.1...HEAD
[2.1.1]: https://github.com/lilaxe/OpenStride/compare/v2.1.0...v2.1.1
[2.1.0]: https://github.com/lilaxe/OpenStride/compare/v2.0.1...v2.1.0
[2.0.1]: https://github.com/lilaxe/OpenStride/compare/v2.0.0...v2.0.1
[2.0.0]: https://github.com/lilaxe/OpenStride/compare/v1.1.1...v2.0.0
[1.1.1]: https://github.com/lilaxe/OpenStride/compare/v1.1.0...v1.1.1
[1.1.0]: https://github.com/lilaxe/OpenStride/compare/v1.0.2...v1.1.0
[1.0.2]: https://github.com/lilaxe/OpenStride/compare/v1.0.1...v1.0.2
[1.0.1]: https://github.com/lilaxe/OpenStride/compare/v1.0.0...v1.0.1
[1.0.0]: https://github.com/lilaxe/OpenStride/releases/tag/v1.0.0
