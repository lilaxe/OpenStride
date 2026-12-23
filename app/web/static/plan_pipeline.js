// Help › Plan: "How the plan is computed". This file renders the reference parts that are data-driven:
//   - the horizontal flowchart of the 7 stages (Macro phases → Week budget → Week training needs → Workout
//     structure selection → Workout dosing → Assembly → Plan check; the same for road and trail, `trail` = what
//     trail adds, green row) and the Updates loop. A stage opens its block in the page (index.html, #pp-stage-N),
//     which holds the text; `in` / `out` also feed the Plan tab panel (plan_explain.js);
//   - the Glossary (single place where every term of the Help › Plan is defined), the dosing table and the
//     load index B (slots of the stage 5 block), the limits;
//   - the term links: the first use of a defined term in each stage block is underlined and links to its
//     row of the glossary.
// The written reference is index.html (Help › Plan) and this file.
// Uses el() (performance.js).

// Chips of the flowchart (short labels; the full lists are in the stage blocks of index.html)
const PLAN_PIPELINE_STAGES = [
  {
    name: "Macro phases", sub: "phases, volume",
    in: ["recent volume, capacity", "race date, target time", "runs / wk"],
    out: ["phase per week", "recovery weeks", "km / wk trajectory"],
    trail: ["hours, not km", "length by ITRA category", "weekly D+ ramp"],
  },
  {
    name: "Week budget", sub: "capacity, budgets", back: "capacity of a week bounds the volume trajectory (stage 1)",
    in: ["week km, phase", "runs, qualities / wk", "longest run"],
    out: ["long run km", "quality slots + budget", "easy-run envelope"],
    trail: ["long effort in time", "back-to-back weekends", "D+ / D− per week"],
  },
  {
    name: "Week training needs", sub: "domain + dose per slot",
    in: ["quality slots", "goal × phase", "level, pace ramp"],
    out: ["per slot: domain", "role, target dose"],
    trail: ["climb, hike, descent needs", "big-descent weeks"],
  },
  {
    name: "Workout structure selection", sub: "valid for the domain",
    in: ["need: domain, dose", "budget → work target", "structures used"],
    out: ["structure per slot", "closest on work km"],
    trail: ["climb / descent structures", "kept if your terrain allows"],
  },
  {
    name: "Workout dosing", sub: "reps, length, pace",
    in: ["structure, dose", "paces (VDOT / MAS)", "slot budget"],
    out: ["reps × length @ pace", "recovery, warm-up", "work / total km, load B"],
    trail: ["D+ / D− of the session", "stairs, treadmill, slope rates"],
  },
  {
    name: "Assembly", sub: "placement, easy runs", back: "volume a week cannot carry lowers the trajectory (stage 1)",
    in: ["long run, workouts", "week layout", "RPE, recovery data"],
    out: ["days of the week", "long-run format", "easy runs (function, km)"],
    trail: ["long run on a trail day", "trips, shock weekends", "weekend D+ cap"],
  },
  {
    name: "Plan check", sub: "invariants, estimate",
    in: ["generated plan", "current level"],
    out: ["warnings", "success estimate"],
    trail: ["vertical coverage", "time range, safety gates"],
  },
];

// Feedback of the flowchart: small arrows "↰ 1" in the stages 2 and 6 (`back`), the Updates arrow under the chart,
// and the caption line. Updates: a saved plan keeps its volume trajectory (stage 1, only lowered), the weeks are
// rebuilt from stage 2; an unsaved plan is recomputed from stage 1 at each opening.
const PLAN_PIPELINE_UPDATES = { id: "pp-updates", num: "↻", name: "Updates", sub: "sync, edits: weeks rebuilt" };
const PLAN_PIPELINE_LOOPS = [
  ["2 → 1", "capacity of a week bounds the volume trajectory"],
  ["6 → 1", "volume a week cannot carry lowers the trajectory, neighbouring weeks re-smoothed"],
  ["Updates → 2", "sync and edits rebuild the upcoming weeks"],
];

// Glossary: [term, meaning, aliases]. The aliases are the spellings that get a hint at their first use in a
// stage block (acronyms and spellings with a digit match with their case; others ignore it). No alias: the
// term is defined here but never hinted (too generic a word, or used as a title).
const PLAN_PIPELINE_GLOSSARY = [
  ["Active recovery", "Recovery between reps run as a slow jog (it has its own intensity in the load index B), as opposed to passive recovery (standing or walking, counted 0).", ["active recovery", "jog recovery"]],
  ["Adherence", "Share of the planned workouts done, partial or missed, and km done within the plan, per week (Tracking).", ["adherence"]],
  ["Aerobic development", "Function of an easy run away from the quality workouts: the longest easy run, RPE 3-4 (65-70 % MAS).", ["aerobic development"]],
  ["Assimilation", "Function of an easy run next to a quality workout (the day after it, or the day before): very easy, RPE 1-2 (60-65 % MAS), to absorb the work.", ["assimilation"]],
  ["Base (phase)", "First phase: builds volume with short MAS work, hills and strides. Beyond the useful prep duration, the extra weeks go to the base.", ["base phase"]],
  ["Base endurance / aerobic endurance", "Easy-running zones of the long runs and warm-ups: base endurance 60-65 % of MAS, aerobic endurance 65-70 %. Recovery jogs: 55-60 %. Displayed as \"Base endur.\" and \"Aerobic endur.\".", ["base endurance", "aerobic endurance"]],
  ["Brisk finish (fast finish)", "Long-run format: easy running, then a finish at VT1 (marathon pace for the half marathon), then 1 km easy.", ["brisk finish", "fast finish"]],
  ["Budget", "Km a workout may take in a week (warm-up and cool-down included); comes from the week budget (stage 2).", ["budget"]],
  ["Build (phase)", "Second phase: threshold and long MAS work, progressive and VT1 long runs; race pace starts for 5 and 10 km.", ["build phase"]],
  ["Capacity (of a week)", "What a week can carry: long run + quality workouts + easy runs within their caps. Bounds the volume trajectory.", ["capacity of the week", "capacity of a week"]],
  ["Cruise intervals", "Threshold reps separated by short recoveries (Daniels, work : recovery 5 : 1), e.g. 5 × 1000 m at threshold, r 1'.", ["cruise intervals", "cruise"]],
  ["D-n", "Day n before the race (D-14: two weeks before). Final workouts are placed by days before the race, whatever the race day.", ["D-\\d+"]],
  ["Detected workout type", "Type of a completed run (easy run, long run, intervals, threshold or race) inferred from its structure, the training effect and the time in Z4-Z5 from the watch.", ["detected workout type"]],
  ["Domain", "Intensity family a workout trains: short MAS, long MAS, 5 km pace, 10 km pace, threshold, sub-threshold, half marathon pace, marathon pace, hills. Defines pace, valid rep lengths and dose range.", ["domain", "domains"]],
  ["Dose", "Work done at the domain's intensity in one workout (minutes or km); recoveries and warm-up excluded.", ["dose", "doses", "dosed", "dosing"]],
  ["Easy run", "Run at endurance pace, by feel (RPE 1-4); every easy run has a function: recovery, assimilation, aerobic development or stride.", ["easy run", "easy runs"]],
  ["Efficiency", "Pace at equal heart rate (or HR at equal pace) of your runs; your level is read on it.", ["efficiency"]],
  ["Emphasis", "Which domains a goal trains in each phase (table of stage 3).", ["emphasis"]],
  ["Fartlek", "\"Speed play\": continuous run with free or structured changes of pace (Mona and Kenyan fartlek are published formats).", ["fartlek"]],
  ["FIT file", "Garmin file format; the export gives one structured \"workout\" .fit file per running workout, that a Garmin watch reads.", ["\\.fit", "FIT"]],
  ["Frozen plan", "A saved plan: its volume trajectory is frozen at saving, syncing does not modify it; updates only lower the volume.", ["frozen"]],
  ["Gap to close", "Difference between the target VDOT and the plausible VDOT on race day; when positive, quality paces are limited to the plausible progression and 5 km to half marathon plans get more race pace.", ["gap to close"]],
  ["Garmin VO2max", "Estimate of the watch. It often overestimates, so it is not used for paces.", []],
  ["Goal / goal race", "Target of the plan: a race distance (5 km, 10 km, half marathon, marathon) or fitness maintenance.", []],
  ["Heart rate reserve (Karvonen)", "Max HR − resting HR. The pace of easy runs is scaled to 80 % of max HR through this reserve to compare runs at equal effort.", ["heart rate reserve", "Karvonen"]],
  ["Heat sensitivity / neutral zone", "Effect of temperature on easy pace at equal HR, measured on your easy runs: no effect inside the neutral zone, a loss per °C beyond it (1 %/°C at most).", ["neutral zone", "heat"]],
  ["Heavy week", "Week in which the long run's intense part is softened: quality the day before, three qualities, or quality load above 1.15 × the strongest of the 4 previous weeks.", ["heavy week"]],
  ["HRV", "Heart rate variability, a recovery indicator measured by the watch; with sleep and resting HR it feeds the recovery score.", ["HRV"]],
  ["Hills", "Short uphill repetitions (30 s to 2'), jogged down; a domain of the base phase.", ["hill workouts", "hills"]],
  ["Intensity distribution", "Planned km per pace family (endurance, race pace, threshold, MAS / speed), week by week; a reading of the plan that does not change it.", ["intensity distribution"]],
  ["Intensity factor (IF)", "Speed ÷ threshold speed. The load index B weights the duration by IF⁴.", ["IF"]],
  ["Intensity slider", "Plan setting from −2 to +2, suggested each week from the perceived load, missed workouts, recovery and pain; applied on request it modulates volume, quality paces, the 2nd quality workout and the long run.", ["intensity slider", "slider"]],
  ["I pace / R pace", "Daniels' interval pace (about MAS, reps of 5' at most) and repetition pace (faster than MAS, short reps, long recoveries). Shown as I and R in the workout notation.", ["I pace", "R pace"]],
  ["Invariant", "Property that every generated plan must satisfy (e.g. no volume jump above +20 %), checked by automated tests.", ["invariants", "invariant"]],
  ["Léger VO2max", "VO2max estimated from the MAS alone: 3.5 × MAS (km/h), Léger's rule for an average running economy.", ["Léger"]],
  ["Level class", "Beginner, intermediate or advanced: derived from the target time for the distance; scales doses (× 0.7 / 0.85 / 1) and long-run formats.", ["level class"]],
  ["Level calibration", "Percentage set in the Analysis tab and applied to the level everywhere.", ["calibration"]],
  ["Level confidence", "High: 15 usable runs or more and the last one within 2 weeks. Low: fewer than 10, or none for 4 weeks. Medium otherwise.", ["level confidence"]],
  ["Level factor", "0.7 / 0.85 / 1 for beginner / intermediate / advanced; scales the dose of the quality workouts and of the intense part of the long runs.", ["level factor"]],
  ["Library entry / structure", "Entry of the workout library. A structure describes how effort is repeated (rep type, rep range, recovery rule, compatible domains) without a fixed size or pace.", ["structure", "structures", "library entries", "library entry"]],
  ["Load index B", "Cost of a workout in min-eq (minutes at threshold pace): Σ duration × IF⁴ over all blocks. A cost (fatigue), not a measure of benefit.", ["load index B", "index B"]],
  ["Load week / recovery week", "Load week: full volume. Recovery week: reduced volume (−20 %), intensity kept; the dose of its workouts × 0.65.", ["recovery weeks", "recovery week", "load week", "load weeks"]],
  ["Long run", "The longest run of the week (about 30 % of the volume, 40 % in the specific block), with a format.", ["long run", "long runs"]],
  ["Long-run formats", "Content of the long run within its distance: easy, progressive, VT1 blocks, marathon pace blocks, threshold blocks, goal-pace blocks, brisk finish (table of stage 6).", ["long-run formats", "formats"]],
  ["Longest run (30 d)", "Longest run of the last 30 days; the long runs never exceed 110 % of the longest of the 4 previous weeks.", ["longest run"]],
  ["MAS (VMA)", "Maximal aerobic speed, in km/h: the lowest speed that elicits VO2max; the VDOT expressed as a speed. All training paces are a % of it (VMA in French).", ["MAS", "VMA"]],
  ["Maintenance plan", "Plan without a race (fitness maintenance): 4 to 16 weeks at a weekly volume you choose, the workout types ticked in Tuning in turn, a lighter week every 4 weeks.", ["maintenance", "fitness maintenance"]],
  ["Marathon / half marathon / 10 km / 5 km pace", "Pace of that race, from the target time: roughly 77 / 85 / 90 / 95 % of MAS. \"MP\" is marathon pace.", ["marathon pace", "half marathon pace", "half-marathon pace", "half pace", "half-pace", "10 km pace", "5 km pace", "MP"]],
  ["Mix alternative", "Collapsed multi-pace workout offered under a quality workout, with the same dominant stimulus, to break the routine (named published formats: Mona fartlek, Kenyan fartlek, 5-3-1, Hansons 6-4-2, Bangsbo 10-20-30, Canova alternations).", ["mix alternative", "mix alternatives"]],
  ["min-eq", "Unit of the load index B: one minute at threshold pace.", ["min-eq"]],
  ["Need", "What a quality slot must train: (domain, role, target dose).", ["need", "needs"]],
  ["Pace family", "Four groups used by the intensity distribution: endurance, race pace, threshold, MAS / speed.", ["pace family", "pace families"]],
  ["Pace ramp", "Rise of the quality paces from the current level towards the target pace, no faster than the plausible progression.", ["pace ramp"]],
  ["Peak", "Highest weekly volume of the plan, set by the target time and runs per week; reached 4 weeks before the taper, then held.", ["peak"]],
  ["Perceived load", "RPE × minutes of a run; compared with the load expected for the planned workout.", ["perceived load"]],
  ["Plausible progression", "Rate of VDOT improvement the application considers realistic: +0.3 VDOT per week below 45, +0.2 from 45 to 55, +0.12 beyond, 8 % at most.", ["plausible progression", "plausible level", "plausible VDOT"]],
  ["Quality B", "Load index B restricted to the blocks at marathon pace or faster.", ["quality B"]],
  ["Quality workout", "Demanding workout of the week (intervals, threshold, race pace, MAS...), dosed by the plan; 2 per week as a rule, ≤ 40 % of the volume.", ["quality workout", "quality workouts", "quality"]],
  ["Race pace", "Pace of the goal race, from the target time (marathon, half marathon, 10 km or 5 km pace).", ["race pace", "race-pace", "goal pace", "goal-pace"]],
  ["Ramp smoothing", "The volume each load week really carries bounds the next one (+12 % or +3 km at most), in a single forward pass.", ["ramp smoothing", "forward pass"]],
  ["Recent speed", "VDOT of your recent fast efforts; starting point of the quality workouts. Without a recent fast effort, quality starts from the more cautious level.", ["recent speed"]],
  ["Recent volume", "km per week over the last 4 weeks; the plan starts there.", ["recent volume"]],
  ["Recoverable capacity", "Weekly volume you can return to quickly: the best 8-week block of the last 18 months, discounted by the length of the break (~68 % after 4 weeks off, 52 % after 8, never below 35 %).", ["recoverable capacity"]],
  ["Recovery (easy run)", "Function of an easy run the day after a long run, a test race or a race: RPE 1-2 (55-60 % MAS), ≈ 1.3 × the minimal easy run.", []],
  ["Recovery score", "Daily recovery indicator (0-100) from HRV, sleep and resting HR; below 45, today's hard workout can be swapped with the next easy run.", ["recovery score"]],
  ["Reference race time", "Race or major workout (steady near-maximal effort) adjusted to flat. It sets the level only without enough runs with heart rate.", ["reference race time"]],
  ["Rep / set", "Rep: one effort of a repeated workout (time-based or distance-based). Set: group of reps separated by a longer recovery.", ["reps", "rep length", "rep"]],
  ["Riegel's formula", "Race-time prediction T₂ = T₁ × (D₂ ÷ D₁)^1.06; used to read test races.", ["Riegel"]],
  ["Role", "Purpose of a quality slot in the block: develop, progress, sustain or maintain.", ["role"]],
  ["Rotation", "Choice of the structure among the valid ones: the least used first, never the same twice within 2 weeks.", ["rotation"]],
  ["RPE", "Rating of perceived exertion, from 1 (very easy) to 10 (maximal) (Foster 2001), that you record on each run.", ["RPE"]],
  ["Saved plan / version", "A saved plan keeps its versions (the last 20); an update or a restore creates a new version. Old versions can be deleted from the version history (the current one is always kept).", ["saved plan", "version history"]],
  ["Slot", "Place of a quality workout in the week (weekday workout, second quality).", ["slot", "slots"]],
  ["Specific (phase)", "Third phase: race pace and long runs with race pace; about 55 % of the weeks outside the taper.", ["specific block", "specific phase"]],
  ["Starting endurance", "Share of MAS you can sustain over the race distance, at the start of the prep; sets the starting race pace.", ["starting endurance", "endurance gap", "sustainable share"]],
  ["Strides", "Six relaxed accelerations of about 20 s at the end of an easy run, to keep leg speed; the function \"stride\" of an easy run.", ["strides", "stride"]],
  ["Sub-threshold", "Pace just below threshold (80-84 % of MAS), used in the Norwegian method (reps of 6' to 12', 60 s jog).", ["sub-threshold"]],
  ["Success estimate", "Indicative gauge: the VDOT of the target time compared with the VDOT expected on race day, with penalties; an order of magnitude, not a prediction.", ["success estimate", "estimate"]],
  ["Taper", "Last weeks before the race (marathon 3 weeks, others 2): reduced volume, intensity kept.", ["taper", "taper week"]],
  ["Target dose", "Dose a slot should reach in a given week: level factor × (low + (peak − low) × ramp).", ["target dose"]],
  ["Target time", "Time you aim for on race day; gives the race pace and the target VDOT.", ["target time"]],
  ["Test race", "Shorter race placed in the prep (10 km and half before a marathon, 10 km before a half, 5 km before a 10 km); replaces the long run, with a light quality workout that week.", ["test race", "test races"]],
  ["Threshold", "Pace at about 87 % of MAS (range 86-88 %), sustainable for 20-60 min. Threshold speed is the centre of the range, the reference of the intensity factor.", ["threshold", "threshold speed"]],
  ["Tracking", "Pairing of each planned running workout with the run actually done: done (≥ 75 % of the planned km), partial (25-75 %), missed.", ["tracking"]],
  ["Trajectory (volume)", "Week-by-week weekly volume of the plan, from the recent volume to the peak and down in the taper.", ["trajectory", "volume trajectory"]],
  ["Training effect / Z4-Z5", "Watch estimate of the aerobic effect of a run; Z4-Z5 are the heart-rate zones of threshold and above.", ["training effect", "Z4-Z5"]],
  ["Training notation", "Compact workout writing: 1'30 = 1 min 30 s, 30\" = 30 s, @4:15 = pace per km, r = recovery; recup, Base endur., Aerobic endur., VT1, Thresh., 42K, 21K, 10K, 5K, I, R.", ["training notation"]],
  ["Unwell", "Intensity-tile option: slider −1 or −2 for 3 to 14 days, then automatic return to the plan slider.", []],
  ["VDOT", "Level index of the application: the VO2 of the MAS by Daniels' equation (VDOT and MAS are the same level in two units). Read on the pace and heart rate of your last runs; not comparable number for number with Daniels' tables.", ["VDOT"]],
  ["VO2max", "Maximal oxygen uptake; MAS-pace work (95-105 % of MAS) trains it. Often written VO2max work in 5 and 10 km plans.", ["VO2max"]],
  ["VT1", "First ventilatory threshold, the upper limit of easy aerobic running; 70-75 % of MAS in the application. Used in long runs, never in an easy run.", ["VT1"]],
  ["Warm-up / cool-down", "Easy running before and after the main part of a workout: 15 + 10 min, 10 + 5 min in low-volume weeks.", []],
  ["Workout", "A structure dosed for a domain, a pace and a budget (e.g. 4 × 2000 m at threshold, r 90\").", ["workout", "workouts"]],
  ["Progressive", "Long-run format that speeds up in steps: half / marathon 65 % base endurance → 20 % aerobic endurance → 15 % VT1; 5 / 10 km 50 / 30 / 20.", ["progressive"]],
  ["VT1 blocks", "Long-run format alternating aerobic endurance with blocks at VT1 (half / marathon 35 / 15 / 20 / 15 / 15 %; 5 / 10 km blocks of 2-3 km at 70-75 %, 1 km easy in between).", ["VT1 blocks"]],
  ["Marathon pace blocks", "Long-run format of the marathon: 45 % aerobic endurance, a first block at marathon pace, 20 % aerobic endurance, a second block at marathon pace to finish (6 → 19 km at marathon pace).", ["marathon pace blocks"]],
  ["Threshold blocks", "Long-run format with blocks of about 2 km at threshold, 500 m jogged in between; occasional, never for beginners.", ["threshold blocks"]],
  ["Goal-pace blocks", "Long-run format with short blocks at the goal race pace in the second half (5 km about 0.5 km, 10 km about 1 km, half about 2 km).", ["goal-pace blocks"]],
  ["A / B / C race (priority)", "Role of a race in the season: A = main goal (full peak and taper), B = secondary (mini-taper, no full peak), C = run as a workout at controlled effort, no taper. Asked for every race in Races.", []],
  ["Back-to-back (weekend)", "Trail long-effort format: a long run, then a second long day the next day at 60 % of its duration (e.g. 5 h + 3 h), on tired legs; in the last big weeks of the specific block. Not the same as hard days on consecutive days (flagged by the layout).", []],
  ["Big descent", "Week with one outing carrying at least half of the race D- (long run or downhill session): a primer 10-12 weeks before the race, then every 3 weeks, none in the last 14 days (21 for XL-XXL).", ["big descent", "big-descent"]],
  ["Coverage (vertical)", "D+ the sessions place with the means of their days (terrain profile) divided by the D+ the race asks for, per week and per block. Below 80 % in the specific block: substitutes are listed.", ["vertical coverage"]],
  ["D+ / D-", "Elevation gain / loss in metres (dénivelé positif / négatif). D+ drives the climbing work; D- is the load of the eccentric work of descents.", ["D\\+", "D-(?![n\\d])"]],
  ["Double peak", "Two A races closer than a macrocycle but beyond the spacing minimum: the earlier one gets a short taper (about 65 % of the load level), then the load weeks resume towards the plan race.", ["double peak"]],
  ["Easy outing", "Mountain trip that cannot be a shock weekend (last 21 days, or less than 3 weeks after the previous shock weekend): replaces a planned run (at most 1 h 30), or keeps the long run of its day.", ["easy outing", "easy outings"]],
  ["Governing goal", "Goal (race profile) that rules a week of the season: its phase, volume, workouts and taper; the next A race ahead of the week.", ["governing goal"]],
  ["Interruption", "Declared break without running (injury, illness, other): the runs become cross-training of the tolerated activities, the return follows a ramp, the goal is reviewed (keep, finish, shorter course or later race).", []],
  ["ITRA category", "Class of a trail race by km-effort: XXS < 25, XS 25-44, S 45-74, M 75-114, L 115-154, XL 155-209, XXL 210 and more. Sets the volume, the long efforts and the taper of the plan.", ["ITRA"]],
  ["km-effort", "ITRA measure of a trail race or outing: km + D+ (m) / 100; D- is ignored. 70 km with 4,700 m D+ = 117 km-effort (category L).", ["km-effort", "effort-km"]],
  ["Macrocycle", "Preparation from base to taper for one A race: 20 weeks (30 for trail XL-XXL). A later A race closer than that shares the specific block (double peak).", ["macrocycle"]],
  ["Mini-taper", "Taper of a B race: the week at about 70 % of the load level, nothing hard in the 48 h before, no long run; easy days after.", ["mini-taper"]],
  ["Muscular endurance", "Trail strength session (\"Trail muscular endurance and eccentric\": step-ups, slow step-downs, eccentric squats, wall sit) and long-climb stimulus on a short hill; trains climbing and braking strength under fatigue.", []],
  ["Climbing circuit", "Strength workout of a trail week that places less than 80 % of its D+: split squats or split jumps, squats, step-ups, lunges, 4 to 8 sets of 10. Its climbing work (reps × rise × load, about 90-230 m) is not counted in the D+ of the week.", []],
  ["Power hike", "Fast hiking on a steep grade (12-15 %, treadmill or mountain) at HR zone 2-3, poles if the race uses them; most of the climbing time of a long race is walked.", ["power hike", "power hikes"]],
  ["Return ramp", "Volume of the weeks after an interruption: 75 % after a break of a week or less, then 65, 55 and 50 %, climbing back over 2 to 6 weeks.", ["return ramp"]],
  ["Season", "The planned races of the next 12 months, up to the last A race; the plans are built around its A races, with their B and C races placed in them.", []],
  ["Shock weekend", "Mountain trip of 1-3 days far enough from the race: long days at low intensity carrying the trip's D+, which replace the week's long run (hours by category: 4 h XXS to 18 h XXL). Not within 21 days of the race, nor within 21 days of the previous one.", ["shock weekend", "shock weekends"]],
  ["Prep (preparation)", "The period from the start of the plan to the race (or the maintenance period); its duration sets the length of the phases.", ["prep duration", "prep"]],
  ["Race week", "Last week of the prep, containing the race; easy long run, taper volume.", ["race week"]],
  ["Pool", "Set of workouts or structures eligible for a slot in a given phase; the lightest variant of the pool is used in a recovery or test race week.", ["pool"]],
  ["Pace slot", "A long run that carries race-pace blocks and counts as the week's quality workout (half marathon and marathon, from the last weeks of the build phase).", ["pace slot"]],
  ["Pace reminder", "Short workout at race pace in the last week before the race (D-5), to keep the rhythm without fatigue.", ["pace reminder", "reminder", "reminders"]],
  ["Template week", "Weekly schedule chosen in the Layout tile: days of the long run and of the quality workouts.", ["template week"]],
  ["Easy-run envelope", "Minimum length and caps of the easy runs of a week (minimum 30 / 28 / 25 min; at most 25 % of the week's volume, 80 % of the long run, 20 km).", ["easy-run envelope"]],
  ["Max km / wk", "Optional setting of the new plan: the weekly volume never exceeds it.", ["max km / wk"]],
  ["Global / local impact", "Effect on the success estimate of a plan-wide setting (global) or of the setting or edit of a single week (local).", ["global", "local"]],
  ["Tempo", "Continuous run at threshold pace; Daniels limits it to 20 min.", ["tempo"]],
  ["TSS / rTSS", "Training Stress Score (Coggan) and its running version (Skiba): load measures that weight duration by the square of the intensity; the load index B uses a power 4.", ["TSS", "rTSS"]],
  ["vVO2max", "Speed at VO2max, close to MAS.", ["vVO2max"]],
  ["Norwegian method", "Training approach built on repeated sub-threshold sessions (reps of 6' to 12' with short jog recoveries) (Bakken; Casado et al.).", ["Norwegian method"]],
  ["Garmin-RUNSAFE", "Study of running injuries on Garmin data: an increased risk is associated with a run that exceeds the longest of the previous 30 days by more than 10 %.", ["Garmin-RUNSAFE"]],
  ["Training API (Garmin)", "Garmin's programming interface to send workouts to a watch; reserved for the \"Business\" offer (the personal key is read-only), hence the .fit export.", ["Training API"]],
  ["Export endpoint", "Server route POST /api/workouts/fit that returns the .fit file of one workout.", ["POST /api/workouts/fit"]],
  ["Strength training", "Strength sessions of the plan: 0 to 3 a week, 2 by default (once during the taper), placed away from the long run unless you choose the day.", ["strength"]],
  ["Yasso", "Yasso 800s: 800 m reps at the marathon time expressed in minutes (e.g. 3 h 30 → 3'30), counted in MAS / speed.", ["Yasso"]],
];

// domain, pace (% MAS), valid rep length and reps, dose (intermediate → advanced), recovery rule, source or status
const PLAN_PIPELINE_DOSING = [
  ["Short MAS", "100-105", "30 s – 1'30 (200-400 m), 8-30 reps in sets", "8 → 16 min", "≈ 1:1 to 1:0.33 active (30/30, 45/15); 2-3' between sets", "Billat et al. 2000 (30 s at vVO2max / 30 s at 50 %: more time at VO2max than a continuous run; 15 s reps not used here); 105 % and 45/15 formats: French practice, no source checked"],
  ["Long MAS", "95-100", "2' – 5' (600-1,600 m), 3-8 reps", "12 → 24 min", "jog of about the rep duration (3-5' for 4-5' reps)", "Daniels I (reps 3-5', cap 8 % of weekly volume or 10 km per session), Helgerud 2007 (4 × 4' at 90-95 % HRmax, 3' active recovery); 2' reps and 600 m: below Daniels' range, library practice"],
  ["5 km pace", "93-97", "400 – 2,000 m, 4-10 reps", "3 → 6 km", "1:0.5 to 1:1", "inference; Daniels I cap applies"],
  ["10 km pace", "88-92", "1,000 – 3,000 m, 3-8 reps", "5 → 8 km", "60-90 s to 2'", "inference (existing 10 km plans)"],
  ["Threshold", "86-88", "5' – 15' (≈ 1,200-3,500 m), 2-6 reps", "20 → 35 min", "reps ≤ 6': 1' jog (Daniels 5:1 cruise); reps 8-15': 2-3' jog (≈ 1:4)", "Daniels T (tempo ≤ 20 min, cruise 5:1), secondary sources; longer recovery for long reps: design choice"],
  ["Sub-threshold", "80-84", "6' – 12' (1,000-3,000 m), 4-10 reps", "30 → 45 min", "60 s jog", "Norwegian method (Bakken; Casado et al. 2023, sample week: 5 × 6' and 10 × 1000 m with 1' recovery, 5 × 2 km, 6 × 2000 m; 25 × 400 m with 30 s); not in Daniels"],
  ["Half marathon pace", "84-86", "2 – 8 km, 2-5 reps", "8 → 16 km", "1-2 km easy jog, or continuous", "inference (half rule: 30-50 km in the last 10 weeks)"],
  ["Marathon pace (weekday)", "75-80", "3 km – continuous, 1-3 reps", "6 → 16 km", "1 km easy jog", "Hansons tempo 4-10 miles at marathon pace, secondary sources"],
  ["Marathon pace (long-run block)", "75-80", "5 km – continuous, 1-2 reps", "up to ≈ 19-24 km in a 30-32 km run", "1-2 km at endurance pace", "Pfitzinger: 12-15 miles at marathon pace inside a 20-mile run (McMillan summary, book not checked); stays in long_runs.py"],
  ["Hills", "effort", "30 s – 2', 6-15 reps", "6 → 12 min", "jog down", "existing library"],
];

// intensity, % MAS (centre), IF^4
const PLAN_PIPELINE_WEIGHTS = [
  ["Recovery jog", "57 %", "0.18"], ["Aerobic endurance (easy run, warm-up)", "67 %", "0.35"],
  ["Marathon pace", "77 %", "0.61"], ["Sub-threshold", "82 %", "0.79"], ["Half marathon", "85 %", "0.91"],
  ["Threshold", "87 %", "1.00"], ["10 km", "90 %", "1.14"], ["5 km", "95 %", "1.42"],
  ["MAS", "100 %", "1.74"], ["105 % MAS", "105 %", "2.12"],
];

// worked examples: MAS 18 km/h, warm-up 15 min + cool-down 10 min at 0.35 = 8.8 min-eq
const PLAN_PIPELINE_EXAMPLES = [
  ["6 × 5' threshold, r 1' jog", "30.0", "5 × 1' × 0.18 = 0.9", "8.8", "39.7"],
  ["5 × 1000 m at MAS, r 2' jog", "16.7 × 1.74 = 29.0", "4 × 2' × 0.18 = 1.5", "8.8", "39.3"],
  ["20 × (30 s at 105 % MAS / 30 s jog)", "10 × 2.12 = 21.2", "9.5 × 0.18 = 1.7", "8.8", "31.7"],
  ["10 × 200 m at 105 % MAS, r 200 m jog", "6.4 × 2.12 = 13.6", "9 × 1' × 0.18 = 1.7", "8.8", "24.1"],
  ["60 min easy run", "60 × 0.35 = 21.1", "–", "–", "21.1"],
];

// [topic, limit]: what the plan cannot guarantee, by cause
const PLAN_PIPELINE_LIMITS = [
  ["Scope", "Road 5 km to marathon, and trail by ITRA category (XXS-XXL) up to 170 km / 10,000 m D+ (beyond: the race is kept, no plan, a message). Seasons of up to 12 months and 3 A races a year (2 advised; XL-XXL: 2). No triathlon nor other sports, no 400-3,000 m track plans (shortest rep: 30 s or 200 m)."],
  ["Trail evidence", "Category values (hours, D+ share, longest effort, back-to-back, shock weekends, taper), the D+ / D- ramps, the descent schedule, spacing between races, mini-taper, interruption hours and return ramp, easy-outing and shock-weekend hours are expert rules and inferences (Koop, Uphill Athlete, TrainRight, published 50 km-100 mile plans), not measured results; each is tagged assumption or inference. Trail race time: a range from your own trail results, wide with few results, none without one. No trail plan is validated against race results. Treadmill, stairs and stair-machine D+ are conversions (proposal § 4.4), not measurements; the 4 % limit of a flat-equivalent pace follows Foreman 2022. Safety gates and medical prompt are warnings, not advice."],
  ["Sources", "Book figures (Pfitzinger, Daniels, Hansons) from secondary summaries. 5 km extrapolated from the 10 km. No 10 km taper study (7-10 days = coaching consensus)."],
  ["Inferences", "Doses, ranges, recoveries, race-pace totals, level × runs grid, quality-count and slider factors: orders of magnitude, no published dose-response. Plan can exceed race-pace guides for advanced runners."],
  ["Hand-calibrated", "Capacity retention after a break, level taken on the good runs, load index B exponent. Marathon: −2 % VDOT without 30 km experience, indicative."],
  ["Measurement", "HR / pace efficiency biased by heat, sensor, mixed intensity, elevation; heat correction noisy with few hot runs. Garmin VO2max overestimates: not used. No recent fast effort: cautious start. VDOT based on MAS, not Daniels' table. Index B ignores terrain, heat."],
  ["Success estimate", "Order of magnitude, not a race time prediction; uncertainty grows with prep length."],
  ["Updates", "Volume only decreases (done < 75 %): aim higher = new plan. +10 % rule may keep long run under guide when returning and drop a test race longer than recent runs."],
];

const PLAN_PIPELINE_LIMIT_FACTS = [
  ["5 km to 170 km", "road up to the marathon, trail up to 170 km and 10,000 m D+; no track, no triathlon"],
  ["Expert rules", "many doses and ranges come from coaching practice, not from measured results"],
  ["Estimates", "the success estimate and the times are orders of magnitude, not promises"],
];

function planPipelineTable(head, rows, className) {
  const t = el("table", className || "info-table");
  const tr = el("tr");
  head.forEach((h) => tr.appendChild(el("th", null, h)));
  t.appendChild(el("thead")).appendChild(tr);
  const body = el("tbody");
  rows.forEach((r) => {
    const row = el("tr");
    r.forEach((c, i) => row.appendChild(el(i === 0 ? "th" : "td", i === 0 ? "pp-term" : null, c)));
    body.appendChild(row);
  });
  t.appendChild(body);
  return t;
}

function planPipelineWrap(table) {
  const w = el("div", "pp-tablewrap");
  w.appendChild(table);
  return w;
}

function planPipelineBlock(title, ...content) {
  const d = el("details", "pp-block");
  d.appendChild(el("summary", null, title));
  content.forEach((c) => d.appendChild(c));
  return d;
}

// Opens the block of stage i (0-based) and scrolls to it
function planPipelineGoto(id) {
  const target = document.getElementById(id);
  if (!target) return;
  for (let d = target.closest("details"); d; d = d.parentElement && d.parentElement.closest("details")) d.open = true;
  target.scrollIntoView({ behavior: "smooth", block: "start" });
}

function planPipelineNode(stage, i) {
  const node = el("a", "pp-node");
  const id = stage.id || `pp-stage-${i + 1}`;
  node.href = `#${id}`;
  node.append(el("span", "pp-num", stage.num || String(i + 1)), el("strong", null, stage.name), el("small", null, stage.sub));
  node.addEventListener("click", (e) => { e.preventDefault(); planPipelineGoto(id); });
  if (stage.back) {
    const back = el("span", "pp-back", "↰ 1");
    back.title = stage.back;
    node.appendChild(back);
  }
  return node;
}

// Inputs / outputs of a stage: what it receives (mostly the previous stage's output) and what it hands on.
// Shared with the "How is this plan computed?" panel of the Plan tab (plan_explain.js).
function planPipelineIo(stage, className = "pp-io") {
  const box = el("div", className);
  [["in", stage.in], ["out", stage.out]].forEach(([key, items]) => {
    const row = el("div", `pp-io-row pp-io-${key}`);
    const list = el("span", "pp-io-items");
    items.forEach((t) => list.appendChild(el("span", null, t)));
    row.append(el("b", null, key), list);
    box.appendChild(row);
  });
  return box;
}

// Builds the flowchart into `container`: the 7 stages, what a trail plan adds to each (green), the Updates loop.
// The data, assumptions and sources of a stage are in its block (index.html), not on the chart.
function planRenderPipeline(container) {
  if (!container) return;
  container.replaceChildren();
  const scroll = el("div", "pp-scroll");
  const chart = el("div", "pp-chart");
  PLAN_PIPELINE_STAGES.forEach((s, i) => {
    const col = 1 + i * 2;
    const place = (node, row) => { node.style.gridColumn = String(col); node.style.gridRow = String(row); chart.appendChild(node); };
    place(planPipelineNode(s, i), 1);
    if (i < PLAN_PIPELINE_STAGES.length - 1) {
      const arrow = el("span", "pp-arrow", "→");
      arrow.style.gridColumn = String(col + 1);
      arrow.style.gridRow = "1";
      chart.appendChild(arrow);
    }
    const trail = el("div", "pp-cell");
    trail.dataset.family = "trail";
    s.trail.forEach((t) => trail.appendChild(el("span", "pp-chip pp-trail", t)));
    place(trail, 2);
  });
  const arrow = el("div", "pp-return");
  arrow.style.setProperty("--a", "1");
  arrow.style.setProperty("--b", "6");
  arrow.appendChild(planPipelineNode(PLAN_PIPELINE_UPDATES, 7));
  chart.appendChild(arrow);
  const loops = el("div", "pp-loops");
  loops.appendChild(el("strong", null, "↺ Feedback"));
  PLAN_PIPELINE_LOOPS.forEach(([path, text]) => {
    const item = el("span", "pp-loop");
    item.append(el("em", null, path), ` ${text}`);
    loops.appendChild(item);
  });
  chart.appendChild(loops);
  scroll.appendChild(chart);
  container.appendChild(scroll);
}

// Glossary: top-level Help section (table Term | Meaning), built on first use like the pipeline
function planRenderGlossary() {
  const slot = document.getElementById("help-glossary");
  if (!slot || slot.firstChild) return;
  const table = planPipelineTable([`Term (${PLAN_PIPELINE_GLOSSARY.length})`, "Meaning"],
    PLAN_PIPELINE_GLOSSARY.map(([t, m]) => [t, m]).sort((a, b) => a[0].localeCompare(b[0])));
  table.querySelectorAll("tbody tr").forEach((tr) => { tr.id = planPipelineTermId(tr.firstChild.textContent); });
  slot.appendChild(planPipelineWrap(table));
}

// Dosing table and load index B, in the slots of the stage 5 block
function planRenderPipelineTables() {
  const dosingSlot = document.getElementById("pp-slot-dosing");
  if (dosingSlot) {
    const note = el("p", "help-src",
      "Dose = work at the domain's intensity per session (time for MAS and threshold, km for race paces). Orders of magnitude from library entries and usual coaching ranges, scaled by level (advanced = peak, beginner = 0.7 × range start).");
    dosingSlot.replaceChildren(planPipelineBlock("Dosing table",
      planPipelineWrap(planPipelineTable(["Domain", "Pace (% MAS)", "Valid rep length, reps", "Dose (intermediate → advanced)", "Recovery rule", "Source or status"], PLAN_PIPELINE_DOSING)), note));
  }
  const bSlot = document.getElementById("pp-slot-loadb");
  if (bSlot) {
    const text = el("p", "help-text",
      "Load index B compares workouts of different structures and balances the week. Sum over every block (warm-up, cool-down, active recoveries included; passive recovery 0) of duration × IF⁴. Unit: min-eq (minute at threshold pace). Exponent 4 is an assumption (TSS / rTSS use 2: duration then dominates, a 60 min easy run would outweigh 5 × 1000 m at MAS). Calibrated by one ordering test: an easy run never exceeds a quality workout of the same duration.");
    const formula = el("p", "help-formula");
    formula.append("B = Σ duration × IF⁴", el("small", null, "IF = speed ÷ threshold speed (0.87 MAS) · cost (fatigue), not benefit"));
    const uses = el("ul", "pp-uses");
    [
      "Inside a domain: reps = B ÷ (rep duration × IF⁴). Stimulus follows the dose range, not B alone: 25 × 200 m costs as much as 5 × 1000 m without its benefit.",
      "Week balance: quality B (blocks at marathon pace or faster) ≤ share of week B; vs strongest of last 4 weeks (heavy-week rule, 1.15).",
      "Two structures of equal domain and budget: closest to target B.",
    ].forEach((t) => uses.appendChild(el("li", null, t)));
    bSlot.replaceChildren(planPipelineBlock("Load index B",
      text, formula,
      planPipelineWrap(planPipelineTable(["Intensity", "% MAS (centre)", "IF⁴"], PLAN_PIPELINE_WEIGHTS, "info-table pp-narrow")),
      el("p", "help-src", "Worked examples (MAS 18 km/h; warm-up 15 min + cool-down 10 min at 0.35 = 8.8 min-eq):"),
      planPipelineWrap(planPipelineTable(["Workout", "Work", "Recoveries", "Warm-up / cool-down", "B (min-eq)"], PLAN_PIPELINE_EXAMPLES)),
      uses));
  }
}

function planRenderPipelineLimits() {
  const slot = document.getElementById("pp-slot-limits");
  if (!slot) return;
  const lim = el("details", "pp-stage pp-limits");
  lim.id = "pp-limits";
  const summary = el("summary");
  summary.append(el("span", "pp-num", "+"), " Limits ", el("small", null, "to keep in mind"));
  lim.appendChild(summary);
  const facts = el("div", "pp-facts");
  PLAN_PIPELINE_LIMIT_FACTS.forEach(([fig, text]) => {
    const fact = el("div", "pp-fact");
    fact.append(el("b", null, fig), el("span", null, text));
    facts.appendChild(fact);
  });
  const more = el("details", "pp-more");
  more.append(el("summary", null, "All the limits"), planPipelineWrap(planPipelineTable(["Topic", "Limit"], PLAN_PIPELINE_LIMITS)));
  lim.append(el("p", "pp-q", "What should I not expect from the plan?"), facts, more);
  slot.replaceChildren(lim);
}

// Term links: first use of each glossary term in each block is underlined and links to its glossary row
function planPipelineTermId(term) {
  return "pp-g-" + term.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "");
}

function planPipelineTermClick(e) {
  e.preventDefault();
  planRenderGlossary();
  const row = document.getElementById(e.currentTarget.getAttribute("href").slice(1));
  const section = document.getElementById("help-glossary-section");
  if (!row || !section) return;
  section.open = true;
  row.scrollIntoView({ behavior: "smooth", block: "center" });
  row.classList.add("pp-flash");
  setTimeout(() => row.classList.remove("pp-flash"), 1600);
}

function planPipelineHintRegexes() {
  const out = [];
  PLAN_PIPELINE_GLOSSARY.forEach(([term, meaning, aliases]) => {
    aliases.forEach((a) => {
      const exact = a === a.toUpperCase() || /\d/.test(a) || ["Léger", "Riegel", "Karvonen", "Yasso"].includes(a);
      out.push({ term, meaning, alias: a, re: new RegExp(String.raw`(?<![\w-])(?:${a})(?![\w-])`, exact ? "" : "i") });
    });
  });
  // longest aliases first, so that "half marathon pace" wins over "marathon pace"
  return out.sort((x, y) => y.alias.length - x.alias.length);
}

// Text of a block where a hint may go (titles, tables headers, code, links and chips are left alone)
function planPipelineTextNodes(root) {
  const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT, {
    acceptNode(n) {
      if (!n.nodeValue.trim()) return NodeFilter.FILTER_REJECT;
      const p = n.parentElement;
      // titles, controls and bubbles are left alone; so is text that a script updates by id,
      // and a label next to an ⓘ: its bubble already carries the definition (no double information)
      return p.id || p.parentElement?.querySelector(":scope > .info") || p.closest("summary, h1, h2, h3, h4, h5, .stat-label, .section-label, .tn-name, th, code, abbr, a, button, label, select, textarea, .info-bubble, .pp-key, .pp-tag, .pp-q, .pp-facts, .pp-example, .help-chip, .help-node, .help-phases, li > strong")
        ? NodeFilter.FILTER_REJECT : NodeFilter.FILTER_ACCEPT;
    },
  });
  const nodes = [];
  while (walker.nextNode()) nodes.push(walker.currentNode);
  return nodes;
}

function planPipelineHint(root, hints) {
  const nodes = planPipelineTextNodes(root);
  const done = new Set();
  hints.forEach((h) => {
    if (done.has(h.term)) return;
    for (let i = 0; i < nodes.length; i++) {
      const node = nodes[i];
      const m = h.re.exec(node.nodeValue);
      if (!m) continue;
      const abbr = el("a", "pp-hint", m[0]);
      abbr.href = `#${planPipelineTermId(h.term)}`;
      abbr.dataset.tip = `${h.term}: ${h.meaning}`; // bubble on hover (tooltip.js), click goes to the Glossary
      abbr.addEventListener("click", planPipelineTermClick);
      const after = node.splitText(m.index + m[0].length);
      node.nodeValue = node.nodeValue.slice(0, m.index);
      node.parentNode.insertBefore(abbr, after);
      nodes.splice(i, 1, node, after);
      done.add(h.term);
      break;
    }
  });
}

// Term links are added when a stage block is first opened (blocks are closed by default): no cost at load.
function planRenderPipelineHints() {
  let hints = null;
  document.querySelectorAll(".pp-stage").forEach((stage) => {
    const hint = () => {
      if (!stage.open) return;
      stage.removeEventListener("toggle", hint);
      hints = hints || planPipelineHintRegexes();
      planPipelineHint(stage, hints);
    };
    if (stage.open) hint();
    else stage.addEventListener("toggle", hint);
  });
}

// Built on first use (opening Help > Plan, or the link of the Plan tab panel), not at page load.
function planPipelineInit() {
  if (planPipelineInit.done) return;
  planPipelineInit.done = true;
  planRenderGlossary();
  planRenderPipeline(document.getElementById("help-plan-pipeline"));
  planRenderPipelineTables();
  planRenderPipelineLimits();
  planRenderPipelineHints();
  // In-page jump links (e.g. "your starting point"): the target block is collapsed, so open it first
  document.querySelectorAll("a.pp-jump[href^='#pp-']").forEach((a) => {
    a.addEventListener("click", (e) => { e.preventDefault(); planPipelineGoto(a.getAttribute("href").slice(1)); });
  });
}

const planPipelineSection = document.getElementById("help-plan-pipeline").closest("details.help-section");
planPipelineSection.addEventListener("toggle", () => {
  if (planPipelineSection.open) planPipelineInit();
});
if (planPipelineSection.open) planPipelineInit();

const planGlossarySection = document.getElementById("help-glossary-section");
planGlossarySection.addEventListener("toggle", () => {
  if (planGlossarySection.open) planRenderGlossary();
});
if (planGlossarySection.open) planRenderGlossary();

// Opens every folded block above a Help passage, then scrolls to it (jump links, help_search.js)
function helpReveal(target) {
  // a road-only or trail-only target the Help > Plan selector hides (or will hide when the section opens and
  // restores the kept choice): show both families, and keep them through that opening
  const fam = target.closest("[data-family]");
  if (fam && planPipelineSection.contains(fam) && planPipelineSection.dataset.show !== fam.dataset.family) {
    helpPlanFamily.value = "";
    helpPlanFamilyApply();
    if (!planPipelineSection.open) helpPlanFamilyByJump = true;
  }
  for (let d = target.closest("details"); d; d = d.parentElement && d.parentElement.closest("details")) d.open = true;
  target.scrollIntoView({ behavior: "smooth", block: "start" });
}

// Links to the Season (Help > Calendar) / Trail / Terrain / Interruption blocks (from any Help section): open the section first
document.addEventListener("click", (e) => {
  const a = e.target.closest ? e.target.closest("a.pp-jump[href^='#help-']") : null;
  const target = a && document.getElementById(a.getAttribute("href").slice(1));
  if (!target) return;
  e.preventDefault();
  helpReveal(target);
});

// Help > Plan family selector: road plans, trail plans or both. Blocks tagged data-family="road" / "trail" are hidden
// when the other family is shown. The choice is kept; without one, it follows the race of the plan last displayed.
const HELP_PLAN_FAMILY_KEY = "openstride.help.planFamily";
// three-stop slider: road, both (""), trail
const HELP_PLAN_FAMILIES = ["road", "", "trail"];
const helpPlanFamilyRange = document.getElementById("help-plan-family");
const helpPlanFamily = {
  get value() { return HELP_PLAN_FAMILIES[Number(helpPlanFamilyRange.value)]; },
  set value(family) { helpPlanFamilyRange.value = String(Math.max(0, HELP_PLAN_FAMILIES.indexOf(family))); },
};
let helpPlanFamilyByJump = false; // both families set by a jump link: not replaced by the kept choice at opening
function helpPlanFamilyApply() {
  const family = helpPlanFamily.value;
  planPipelineSection.dataset.show = family;
  helpPlanFamilyRange.setAttribute("aria-valuetext", { road: "Road plans", trail: "Trail plans" }[family] || "Road and trail plans");
  document.querySelectorAll("#help-plan-family-box [data-fam]").forEach((b) => b.classList.toggle("is-on", b.dataset.fam === family));
}
function helpPlanFamilyChoose() {
  try { localStorage.setItem(HELP_PLAN_FAMILY_KEY, helpPlanFamily.value); } catch (err) { /* private mode: not kept */ }
  helpPlanFamilyApply();
}
helpPlanFamilyRange.addEventListener("input", helpPlanFamilyChoose);
document.querySelectorAll("#help-plan-family-box [data-fam]").forEach((b) => b.addEventListener("click", () => {
  helpPlanFamily.value = b.dataset.fam;
  helpPlanFamilyChoose();
}));
helpPlanFamilyApply();
planPipelineSection.addEventListener("toggle", () => {
  if (!planPipelineSection.open) return;
  if (helpPlanFamilyByJump) {
    helpPlanFamilyByJump = false;
    return;
  }
  let kept = null;
  try { kept = localStorage.getItem(HELP_PLAN_FAMILY_KEY); } catch (err) { /* private mode */ }
  const goal = typeof planLastData !== "undefined" && planLastData ? planLastData.race_goal : null;
  helpPlanFamily.value = kept !== null ? kept : goal ? (goal.startsWith("trail-") ? "trail" : "road") : "";
  helpPlanFamilyApply();
});
