# Changelog

Format: [Keep a Changelog](https://keepachangelog.com/en/1.1.0/). Versions: [SemVer](https://semver.org/).

## [Unreleased]

## [2.0.1] - 2026-12-21

### Added

- Plan › Update with new options: Strength on / off for the upcoming weeks of a saved plan; the "strength is switched off" warning links to it (to the plan form box before saving).
- Road plans: a run with more than 200 m of D+ counts in km-effort (distance + 1 km per 100 m of D+) for the workout it stands for, the km done in the week and the credited long run; the workout analysis shows the split.
- Trail plans: sessions with D+ state the terrain values behind them (treadmill max incline, stairs height or the assumed one, longest climb nearby); a trail plan built on the default terrain asks to fill Tuning › Terrain, as a red first item of the plan Warnings (link Open Terrain).
- Help › Plan: the flowchart shows what trail adds to each of the 7 stages (green row), the rest being shared with road.

### Changed

- Calendar: the season spacing conflicts and the warnings of each race are amber bubbles, as the Plan warnings; the Plan chart legend gives the phases a line of their own.
- Plan chart legend: the phases come with their weeks (base W1-W4 → build W5-W8 → ...).
- Plan: the season plan shows the recovery after each race on the race line; the terrain warning holds on one line.
- Plan charts (volume, D+): the weeks that are over have lighter bars and their done figure is a dot, joined by a dotted line; the current week is no longer drawn as a shortfall (km done: named in the tooltip, no legend entry).
- Help: shorter Trail plans, Terrain and Tuning › Terrain texts; the climb grade and the treadmill decline are noted as saved but not used yet.
- Help › Plan: selector Road and trail / Road plans / Trail plans (kept; by default the kind of the displayed plan's race); Interruption moved to the bottom.
- Help: running text kept within about 80 characters a line, slightly larger line spacing.
- Help: sections grouped under Start (Get started, Paces, Glossary), Your data (Overview, Analysis, Load, Health, Calendar), Training (Plan, Workouts, Strength, Tuning) and Reference (Database, Sources, Tests, Language).
- Help: Test metrics moved from Plan to Help › Tests (Plan crosscheck); a single Sources section gathers the sources of Plan, Workouts and Strength.
- Help › Plan flowchart: only the 7 stages, the trail row and the Updates loop; the data, assumptions and sources of each stage are in its block.
- Help: no assumption / user / optional chips nor coloured dots in the text; one sentence says that rules without a cited study are choices of the application. Values adjustable in Tuning are underlined with dots (tooltip: the Tuning parameter); 11 more of them marked (recovery week, quality size and cap, easy-run length, threshold cap, trail long effort, back-to-back, D+ ramp and start, long-run D+, descent spacing, gut training).
- Help › Plan: the Trail plans fold is gone; its rules sit in the 7 stages, labelled Road / Trail when both families are shown and hidden by the selector otherwise. Help › Calendar: Season and priorities is a sub-heading, no longer a fold. Planned items are called workouts throughout.
- Help: Season and priorities moved from Plan to Calendar, opened by its link with the plan (Target race, B / C races, season plan); Plan links to it.
- Help: full text review for readability (every section but Tests): short sentences with a verb instead of fragments, no abbreviations or code paths, one idea per bullet, implementation details dropped.
- Help › Plan: each block opens on one lead sentence, then a single list (amber dot: rule of the application, blue dot: data read; no inner fold, no repeated summary); road-only parts (paces, emphasis table, long-run formats, intensity distribution) hidden with "Trail plans"; source file names removed from the text (kept in Test metrics and Help › Tests).

### Fixed

- Open Terrain (plan Warnings) clears the Tuning search and filters and scrolls to the Terrain card once Tuning is laid out.
- Help: links to a road-only or trail-only block of Help › Plan keep both families shown when they open the section.
- Help › Workouts: urban sessions pointed to Calendar › Terrain instead of Tuning › Terrain.
- Tuning › Terrain: a number typed in a paired field (longest climb, weekend D+, treadmill incline / decline) is no longer erased when the other value of the pair is still empty.

## [2.0.0] - 2026-12-18

Season planning and trail preparation. Road plans of 1.x are unchanged (golden plans of the test suite).

### Added

- Activities: category of a run, trail run, hike or other session chosen in the Database tab or the activity detail, kept across syncs. A Garmin (or imported FIT) treadmill run is now Other: out of the running volume, counted for its D+; set it back to Run per activity. A D+ entered by hand replaces the recorded one and can be entered for indoor and Other sessions.
- Plan: season plan. The plan ends with the race chosen; the races before it (up to 12 months) build it by priority: its own preparation for every A race, every B race after the last A race and the race chosen, each by its distance, surface (road / trail with D+ work) and priority, with a recovery after each race: a reverse taper by distance (marathon 25 / 45 / 65 % of the peak, trail L 4 weeks...), never shortened by the next race, the next block climbing back from it. "Check the plan" lists warnings: too many A races, races too close, short preparations, missing or misplaced shock weekends, D+ not covered by the terrain, strength off. A race too soon after another is run for the finish in the transition and flagged. The B / C races inside a preparation keep their rules. A saved plan advises an update when the races prepared change.
- Plan: a race entered by hand has a surface (road / trail, with D+ / D−) and a priority; "Other races" switches off the other races of the Calendar tab. A race prepared with priority B or C keeps only a lightened race week (-30 % / -10 %).
- Plan (trail): free weekends suggested as shock weekends (M to XXL), added to Calendar only on request.
- Plan (trail): D− beside D+ on weeks, weekly chart of D+ planned against done, D+ / D− and climbing speed (m/h) on planned and done workouts.
- Races: estimated time of each upcoming race (road: the model of the Analysis prediction; trail: from your trail results) and the experience warnings of trail races.
- Races: the season band has one graduation per week, shows every race, and moves with the mouse wheel or by dragging.
- Interruption: the training done before the break counts in the goal decision; an open-ended break takes the number of days you expect.
- Season: races carry a kind (road / trail / other), a priority (A / B / C), D+ / D−, km-effort, a finish or time target, a cut-off and a status; the form of Goals asks for them (✎ edits a race in place). Races already run are linked to the run of their day (D+ / D− copied, trail recognised). The Goals tab shows the season band of the next 12 months (priority badges, spacing rule on hover, conflicts in amber with the options to resolve them).
- Plan (season): "Season" selector (the race prepared, with the B / C races before it). B race: mini-taper week (about -30 %), nothing hard in the 48 h before, easy days after; C race: run at controlled effort in place of a workout. An A race closer than the spacing minimum to the next one is run at controlled effort; closer than one macrocycle (20 weeks, 30 for trail XL-XXL) it becomes a double peak (short taper, the race, a recovery week, the build resumes). A saved plan advises an update when Goals races were added or removed; the version summary names them.
- Plan (season): maintenance dose of the B races of the other family: a road B race inside a trail plan gets one race-pace session in each of the 2 weeks before it; a trail B race inside a road plan (up to 8 weeks after the A race) gets a weekly vertical session and a hilly long run every second week.
- Plan (trail): trail races are planned by ITRA category of km-effort, XXS to XXL, up to 170 km and 10,000 m D+, with their own taper (10 to 21 days), no road test race and no race-pace work. The volume is set in hours (5-7 h for XXS-XS up to 10-14 h for XL-XXL at the peak), the km follow at the easy pace.
- Plan (trail): long runs in time (steps of at most +20 %, one long effort every other build week, capped by the category and by 65 % of the week); back-to-back weekends in the last big weeks of the specific block (M to XXL); the km shown are those of the terrain.
- Plan (trail): weekly D+ and D− targets (D+ rising by at most 15 % a load week towards a share of the race D+ set by category), "big descent" weeks on a schedule that respects the cut-off before the race; D+ / D− done vs planned in tracking.
- Plan (trail): seven trail structures dosed by phase (short and long uphill reps, uphill tempo, stair reps, power hike, downhill reps, slow downhill stairs), run by HR zone or RPE, plus stair ladder, treadmill power hike and pre-fatigued short climbs; a trail strength session; gut training, night runs and gear tests in the long-effort notes. Trail sessions in the `.fit`, `.ics` and `.txt` exports.
- Plan (trail): race time estimate as a range from your own trail results (km-effort per hour in the same category, a Riegel-type exponent calibrated on your results otherwise), with the cut-off margin; safety gates (a "not recommended" warning with a stepping stone, never a block) and a race-week checklist.
- Goals › Terrain: what each weekday gives access to (flat, road hills, nature trails, stairs, treadmill, stair machine), the longest climb nearby, stair height, treadmill slopes, weekend outing D+, road hills accepted, dated mountain trips. Workouts are drawn by the means of their day; vertical sessions name their means and D+ / D−; mountain trips become shock weekends (or easy outings when too close to the race); the vertical coverage of the race's D+ demand is shown per week and per block, with substitutes below 80 % in the specific block.
- Plan: interruption mode. Declare a break without running (injury, illness, other; start, end or open-ended, the activities you tolerate); at the next update its runs become cross-training sessions, the return is ramped, and the update preview helps to decide between keeping or changing the goal.
- Tuning: a "Trail" section with nine parameters (each changes trail plans only). Goals › Terrain: "Hill sessions on road hills" off removes road hill work from every plan type.
- Activities: elevation loss (D−) of every activity (watch, else altitude profile, else estimated and marked "≈"); D+ climbed indoors entered by hand and counted in the weekly D+; altitude profile stored with the streams.
- Overview › Activity map: 3D view (tracks draped on the relief; IGN plan, topographic, winter, aerial, OpenStreetMap backgrounds) and an Enlarge button.
- Plan › Update and version comparison: a changed week shows its workouts day by day, before / after. Analysis › Coach: races given with their priority and read against the race governing the week.
- Load › Running tolerance (weekly impact load against a tolerance that follows the chronic load); Analysis › MAS / VO2max: click a figure to draw its curve; Database: search by name and filter by type; Strength and Workouts: empty state and step drawing as in the Plan.
- `install.bat` (one double-click installation); tile proxy for named layers with disk cache.
- Help: Plan blocks "Season and priorities", "Trail plans", "Terrain, mountain trips and coverage" and "Interruption", 17 glossary terms, trail sources, limits (Scope, Trail evidence) and French terms.
- Demo data: a season (half marathon A, road 10 km B, trail A race of 55 km / 2,800 m D+), a Paris terrain profile with a mountain trip, trail long runs with D+, a second saved plan; README screenshots of the season band and of a trail week.
- Tests: golden 1.x plans, random season and trail crosschecks (0 structural errors), and the replay of the Hautacam case (six lessons).

### Changed

- Plan: at least 4 days without running after a marathon or a trail M (L 5, XL 6, XXL 7) in a season plan's recovery week. Race of a week stacked on its bar of the weekly km chart (neutral grey, legend "race"). "Other races" also in Update with new options. New plan form: "Season" renamed "Target", "Other races" at the right end of the Race row. Trail race: estimated time and range in the first summary tile (place of the road chance of success), edge coloured by the cut-off margin, details in its bubble. Suggested shock weekends as theme-coloured bubbles above the warnings. Terrain coverage line reworded ("D+ your terrain allows"). Week by week: only the current week unfolded on opening (the first one before the plan starts). Help › Plan: "Season and priorities", "Trail plans" (with terrain) and "Interruption" as folds before "How the plan is computed", shorter text, recovery table.
- Plan: warnings shown as bubbles in a "Warnings" section under the distance and D+ charts. Interruption card moved to the bottom of the Plan tab (above How it is computed), with a pharmacy cross, a chevron and a wider help bubble.
- Calendar tab layout: Calendar and Shock weekends and mountain trips on the left; Race definition (season band, races, form) on the right, as tall as the left column and scrolling inside; Previous records (road bests, projection, one column per sport) in a full-width fold below.
- Plan (trail): a long run's D− equals its D+ (loop or out-and-back), big descent weeks included; when the terrain caps it below the descent stimulus, the run says so (a mountain trip reaches it).
- The "Goals" tab is named "Calendar".
- The terrain settings moved to Tuning > Terrain; dated mountain trips and shock weekends stay in Calendar.
- Experience warning of an L trail goal: only S or M races (or larger) of the last 24 months count.
- A saved plan whose race is B or C gets the lightened race week at its next update.
- Internal refactor of the plan week build (no plan change).
- One format for durations, distances and elevation in every tab (`format.js`: "46 min", "1 h 32", "1:21:33", "9.1 km", "1,240 m").
- Plan: a schedule change refused on a race day names the race; B / C race days and the quiet days around them are refused the same way.
- Load: ACWR optimal zone drawn as a shaded band; Fitness (CTL) as the main line with VO2max hidden by default; symmetric y axis on a regular step in Easy runs and temperature. Health: Steps goal as a dashed line, Body Battery "daily low → high", resting HR axis of at least 8 bpm.
- Lists scrolling inside a card show a faded edge where rows are hidden; Tuning toolbar and section links stay at the top while scrolling.

### Fixed

- Profile: a name set in `ATHLETE_NAME` without `ATHLETE_PHOTO_URL` no longer shows the photo of the source account (initials instead, e.g. "DR" for "Demo Runner"; initials of every word of the name).
- Plan: a race after the plan's race no longer acts on it (a trail B race up to 8 weeks after a road A race used to add vertical sessions and hilly long runs to the road plan); the plan period drives everything.
- Season plan: the race week of an earlier preparation (e.g. a marathon before a trail) no longer shows the "double peak" tag nor the trail mandatory-gear list; the week total shows the race beside the planned km ("24 km running + race 42.2 km").
- Trail plans: a saved plan kept its race D+ / D− and kind only while the race existed (wrong category, no D+ targets after a recomputation).
- Plan (trail): an easy outing on the day of the long run no longer replaces it; a shock weekend never exceeds the longest effort of the category nor one step above the longest so far; a dated taper workout is never left empty.
- Plan (trail): a back-to-back or shock weekend is no longer flagged "2 consecutive hard workouts", nor "easy run left out: volume too low" when it takes the volume by design; the step of a long run shows the km of the terrain, not the flat km of the easy speed (56.65 km for a 36.1 km run).
- Plan: an A race closer than the spacing minimum says "A race · controlled effort" (it read "C race"); version comparison no longer lists your own schedule edits as changes of the plan.
- Plan at 1000 px: selector and buttons overlapped; strength card label ran under its "×"; Goals delete button dropped alone on a second line; "Sept" cut in the season band.
- Overview: activity names are escaped (a name holding HTML was rendered as markup); a test guards every HTML template.
- Database: a slow answer no longer mixes its rows into the current search; "%" and "_" are plain characters; the nine columns fit at 1000 px.
- Narrow window (about 1100 px): AI coach settings, MAS / VO2max figures, latest activity names, Plan day cards broken mid-word, calendar distances and race list. Map attribution unreadable in dark themes; Health axis label "auj." (now "today"); laps heading "Tours".
- Tests run on a throw-away data folder (the route listing test imported the application on the personal database).

### Upgrading from 1.x

- Nothing to migrate by hand: existing saved plans, races and settings open unchanged, and a road plan is identical to the one 1.x computed (golden plans).
- Existing races become priority A. Priority is now asked for every new race; check B / C for the races you only want to run.
- Saved plans read the Goals races (B / C before the plan race) and your terrain profile at each opening, like the race date; nothing is stored in the plan. An update is advised when a race was added or removed, and the version summary names it.
- The Plan tab now prepares the next A race by default (before: the nearest race); pick another race in "Season".
- A B / C race before the plan race now changes the weeks around it (mini-taper, controlled effort); the plan stays the same without B / C races.
- Without a terrain profile, a trail plan assumes nature trails every day.

## [1.1.1] - 2026-12-13

### Changed

- Help › Plan: inputs / outputs under each stage of the flowchart; stage 4 text (work km, workout detail) compacted.
- Plan, "How is this plan computed?": "Steps" section, inputs → outputs per stage (click → Help).
- Info bubbles and tooltips: width follows content (≤ 520 px), fewer line breaks; texts compacted.
- Help › Plan, stage 4: share of work by category (median of the library at VDOT 50, range, reason).
- README screenshots retaken (demo data regenerated).

### Fixed

- Plan, "Your starting point": volume and longest run read before the plan start; a long run of the plan no longer replaces it.
- Info bubbles running past the window edge on small screens.
- Help › Plan flowchart: inputs / outputs overflowing their boxes in a narrow window (scrolls sideways instead).
- Plan, "How is this plan computed?" steps: hover / click turned the box dark green; now a neutral darker grey.

## [1.1.0] - 2026-12-13

### Added

- Plan: double threshold day (Norwegian), Edit mode, eligible days only.
- Plan: up to 3 alternatives per quality / long run, Swap button. Tuning "Bike alternatives".
- Workout detail: selection bubble (target size × share of work = work target → picked workout; week Q1/Q2/Q3). Long run: distance, share of week, format, previous long run.
- Workout detail: planned pace chart (pace + time scales) + compact steps, reps indented.
- Workout review: KPIs vs plan, planned vs done chart, phase table (step ↔ laps, status), verdict, laps folded.
- Weekly chart: click → week (+ workout if single); fixed Y scale.
- Plan tiles: "Moved" chip; pain toggle next to RPE.
- Versions: "Reset numbering".
- Overview: hide sport from legend / Distribution (bars, average, KPIs); strength tag.
- Desktop shortcut + icon.

### Changed

- Selection and alternatives on work km (warm-up, recoveries, cool-down excluded). Budget stays total km.
- Quality rotation: volume first; replay-safe clock.
- Easy runs: no cap after light quality; 6 km absorbed (less saw-tooth).
- Library: "Kenyan hills" → 3 × 8 min threshold, hilly course; not drawn.
- Plan tiles: fixed 4 lines; done run inside tile; strength on top; missed greyed.
- Help + test catalogue updated.

### Fixed

- Verdict / selection bubbles cut or scrolling the dialog.
- RPE + pain wrapping.
- Weekly chart axes moving on intensity change.
- Work km: one definition of non-work blocks (render, display fallback, phases).

## [1.0.2] - 2026-12-12

### Fixed

- Tuning cell quality categories alternate again.

## [1.0.1]

### Fixed

- Initial release patch.

## [1.0.0]

- Initial release.

[Unreleased]: https://github.com/lilaxe/OpenStride/compare/v2.0.1...HEAD
[2.0.1]: https://github.com/lilaxe/OpenStride/compare/v2.0.0...v2.0.1
[2.0.0]: https://github.com/lilaxe/OpenStride/compare/v1.1.1...v2.0.0
[1.1.1]: https://github.com/lilaxe/OpenStride/compare/v1.1.0...v1.1.1
[1.1.0]: https://github.com/lilaxe/OpenStride/compare/v1.0.2...v1.1.0
[1.0.2]: https://github.com/lilaxe/OpenStride/compare/v1.0.1...v1.0.2
[1.0.1]: https://github.com/lilaxe/OpenStride/compare/v1.0.0...v1.0.1
[1.0.0]: https://github.com/lilaxe/OpenStride/releases/tag/v1.0.0
