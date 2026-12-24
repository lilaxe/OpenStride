// Plan sources, shared by "How this plan is computed" (plan_explain.js: detail of what
// each source brings to the displayed plan) and the Help tab ("Sources" card of the Plan
// section: short list of links). A single list to keep up to date.
// Links: those from the research notes (marathon sub-3 bibliography, half marathon and 10 km
// preparation); no link when the notes give none.
// Opened in the browser (target _blank: pywebview, OPEN_EXTERNAL_LINKS_IN_BROWSER).

// Source families, in display order
const PLAN_SOURCE_GROUPS = [
  ["books", "Books and coaching methods"],
  ["science", "Scientific studies"],
  ["fr", "French plans and field reports"],
];

// { group, name, note, url? }: `note` = what the plan takes from it
const PLAN_SOURCES_MARATHON = [
  { group: "books", name: "Pfitzinger & Douglas, Advanced Marathoning", url: "https://runningwithrock.com/pfitz-marathon-training-explained/",
    note: "18/55-18/70 plans (peak 89-113 km), 8-9 week plateau, 32-35 km long run with 19-24 km at MP, 3-week taper (via summaries)" },
  { group: "books", name: "Daniels, Daniels' Running Formula", url: "https://runningwithrock.com/marathon-training-plan-jd-2q/",
    note: "2Q plan, long run at most 2 h 30 / 25-30 % of volume, 2 × 6 miles at MP (via summaries)" },
  { group: "books", name: "Hansons Marathon Method", url: "https://lukehumphreyrunning.com/marathon-strength-workouts/",
    note: "\"strength\" workouts at MP − 10 s/mile, long run capped at 26 km on tired legs" },
  { group: "books", name: "Canova (RunnersConnect)", url: "https://runnersconnect.net/special-block-training/",
    note: "specific block around 95-105 % of MP; coach's opinion, secondary sources" },
  { group: "books", name: "McMillan", url: "https://www.mcmillanrunning.com/marathon-training-plan-guide/",
    note: "8-10 week specific block, longest run 3-4 weeks before the race, \"fast finish\" from 8-10 weeks" },
  { group: "science", name: "Haugen et al. 2022", url: "https://pmc.ncbi.nlm.nih.gov/articles/PMC8975965",
    note: "in elite runners, volume at race pace increases as the race approaches" },
  { group: "science", name: "Bosquet et al. 2007 (meta-analysis)", url: "https://pubmed.ncbi.nlm.nih.gov/17762369/",
    note: "2-week taper, volume −41 to −60 %, intensity and frequency maintained" },
  { group: "science", name: "Smyth & Lawlor 2021", url: "https://pmc.ncbi.nlm.nih.gov/articles/PMC8506252",
    note: "158,117 runners: strict 3-week taper, median gain of 2.6 %" },
  { group: "science", name: "Doherty et al. 2020 (meta-regression)", url: "https://pubmed.ncbi.nlm.nih.gov/31704026/",
    note: "weekly volume, number of runs and peak week associated with a faster marathon" },
  { group: "science", name: "Muniz-Pumares, Smyth et al. 2024", url: "https://pubmed.ncbi.nlm.nih.gov/39616560/",
    note: "151,813 Strava marathons: final time strongly linked to volume, especially easy endurance" },
  { group: "science", name: "Tanda 2011", url: "https://doi.org/10.4100%2Fjhse.2011.63.05",
    note: "marathon pace predicted by the volume and average pace of the last 8 weeks" },
  { group: "science", name: "Garmin-RUNSAFE (5,205 runners, 18 months)", url: "https://www.eurekalert.org/news-releases/1090184",
    note: "increased injury risk when a run exceeds the longest of the previous 30 days by more than 10 %" },
  { group: "science", name: "Nielsen et al. 2014", url: "https://pmc.ncbi.nlm.nih.gov/articles/PMC4060311",
    note: "beginners: +30 % over 2 weeks associated (not significantly) with more injuries" },
  { group: "science", name: "Smyth 2021; Howard 2024", url: "https://pmc.ncbi.nlm.nih.gov/articles/PMC8133477",
    note: "28 % of men hit the wall; watch too optimistic on half marathon prediction" },
  { group: "science", name: "Joyner 1991 (performance model)",
    note: "performance = VO2max × fraction held × economy: reading of the share of MAS held at marathon pace (via the notes)" },
  { group: "fr", name: "Denis Riche (AEIFA)", url: "https://www.aeifa.com/faut-il-sentrainer-a-lallure-marathon-par-denis-riche",
    note: "work at 3000 m / 10 km speed does not improve economy at marathon pace; threshold / threshold+ recommended" },
  { group: "fr", name: "Longuèvre (INSEP coach, Lepape-info)", url: "https://www.lepape-info.com/entrainement/entrainement-running/plan-dentrainement-3-h-au-marathon/",
    note: "3 h plan in 8 weeks, 5-4-3-2 km pyramid at MP, 18 km at MP within a 28 km run" },
  { group: "fr", name: "7Running", url: "https://7running.coach/blog/marathon-sub-3h-combien-km-semaine/",
    note: "peaks of 75-90 km for a sub-3 h marathon" },
  { group: "fr", name: "Arphysiotraining", url: "https://www.arphysiotraining.com/post/plan-d-entra%C3%AEnement-marathon-3h00",
    note: "3 h 00 plan, strength 2-3 × 15-20 min per week" },
  { group: "fr", name: "Positive Nation", url: "https://positive-nation.net/2026/05/31/affutage-marathon/",
    note: "taper: 40 min at MP at D-10 / D-12, 2 km MP reminder at D-5" },
];

const PLAN_SOURCES_ROAD = [
  { group: "books", name: "Pfitzinger & Latter, Faster Road Racing", url: "https://runningwithrock.com/pete-pfitzinger-half-marathon-plans/",
    note: "10 km and half marathon in 12 weeks, volume peak 3 weeks before, threshold early then VO2max, two 10 km tune-up races (via excerpt and summary)" },
  { group: "books", name: "Daniels, Daniels' Running Formula", url: "https://runningwithrock.com/jack-daniels-half-marathon/",
    note: "long run at most 25 % of volume or 120 min; R / T / I phases; 10 km and half marathon paces trained only in races" },
  { group: "books", name: "Hansons Half-Marathon Method", url: "https://lukehumphreyrunning.com/wp-content/uploads/2019/11/preview_HMM2.pdf",
    note: "long run capped at 25.7 km, \"strength\" workouts at half marathon pace − 6 s/km, race pace in the specific phase" },
  { group: "books", name: "Higdon", url: "https://runningwithrock.com/hal-higdon-half-marathon-plans/",
    note: "11-12 week half marathon plans, from 4 to 6 runs (peak 40-56 km), HM3 with 3 runs + cross-training" },
  { group: "books", name: "FIRST (Furman)", url: "https://www.furman.edu/first/services-training-programs/",
    note: "3 key workouts per week (intervals, tempo, long run) + cross-training; 12 weeks (10 km), 16 (half marathon)" },
  { group: "books", name: "McMillan", url: "https://www.mcmillanrunning.com/marathon-training-plan-guide/",
    note: "10 km in 8-12 weeks, half marathon in 12-20; \"fast finish\" long runs; target pace short then increasing" },
  { group: "books", name: "Canova (methods, RunnersConnect)", url: "https://static1.squarespace.com/static/5ee7adf2d2607b6317b264a2/t/617b39fd2ab06110f223ae2d/1635465725741/The-Methods-of-Renato-Canova.pdf",
    note: "race pace trained around 95-105 %; less volume = more specific work in proportion" },
  { group: "books", name: "Norwegian method", url: "https://marathonhandbook.com/norwegian-singles-training/",
    note: "2-3 sub-threshold workouts per week, the rest easy; coach's opinion" },
  { group: "science", name: "Haugen et al. 2022", url: "https://pmc.ncbi.nlm.nih.gov/articles/PMC8975965",
    note: "world level: 130-190 km/wk over 5,000-10,000 m, at least 80 % of volume at low intensity" },
  { group: "science", name: "Casado et al. (2021-2022)", url: "https://pubmed.ncbi.nlm.nih.gov/35418513/",
    note: "total volume is the variable most linked to performance; pyramidal in preparation, more polarised in competition" },
  { group: "science", name: "Rosenblat et al. 2019 (meta-analysis)", url: "https://pubmed.ncbi.nlm.nih.gov/29863593/",
    note: "polarised slightly better than threshold on a time trial (only 3 studies)" },
  { group: "science", name: "Oliveira et al. 2024 (meta-analysis)", url: "https://link.springer.com/content/pdf/10.1007/s40279-024-02034-z.pdf",
    note: "polarised superior only for VO2peak" },
  { group: "science", name: "Bosquet et al. 2007 (meta-analysis)", url: "https://pubmed.ncbi.nlm.nih.gov/17762369/",
    note: "2-week taper, volume −41 to −60 % in progressive decrease, intensity and frequency kept" },
  { group: "science", name: "Vickers & Vertosick 2016", url: "https://synapse.mskcc.org/synapse/works/101585",
    note: "2,303 recreational runners: Riegel well calibrated up to the half marathon (not the marathon)" },
  { group: "science", name: "Fokkema et al. 2020", url: "https://pmc.ncbi.nlm.nih.gov/articles/PMC7496388/",
    note: "more than 32 km/wk and a long run of more than 21 km associated with a faster half marathon, without more injuries" },
  { group: "fr", name: "Conseils-courseapied", url: "https://www.conseils-courseapied.com/plan-entrainement/10km/plan-entrainement-10km-en-35-minutes.html",
    note: "10 km in 35' and half marathon in 1 h 20 with 3 workouts; specific block 4 × 1500 → 3 × 2000 → 3000-2000-1000" },
  { group: "fr", name: "Vollmer (Lepape-info)", url: "https://www.lepape-info.com/entrainement/entrainement-running/progresser/plan-dentrainement-pour-courir-un-semi-marathon-en-1h20/",
    note: "half marathon 1 h 20: 3 × 2000 → 4000-3000-2000 at half marathon pace" },
  { group: "fr", name: "Decathlon Coach", url: "https://conseilsport.decathlon.fr/preparer-un-10km",
    note: "10 km and half marathon 1 h 40 plans; 6-8 weeks minimum for the 10 km" },
  { group: "fr", name: "RunMotion (10 km sub-35)", url: "https://en.run-motion.com/10k-sub-35-training-plan-vvo2max/",
    note: "MAS and 10 km pace alternating in the specific block" },
  { group: "fr", name: "Campus Coach", url: "https://www.campus.coach/blog/allure-specifique-definition",
    note: "specific block of 3 weeks (10 km) or 4 (half marathon), one-week taper for the 10 km, 1-2 for the half marathon" },
  { group: "fr", name: "Pheidi (sub-1 h 20, US)", url: "https://pheidi.training/articles/sub-1-20-half-marathon-training-plan/",
    note: "sub-1 h 20 half marathon plan: increasing race pace" },
];

// Trail and season rules (2.0.0): only the sources cited by a rule of the application
const PLAN_SOURCES_TRAIL = [
  { group: "books", name: "Koop, Training Essentials for Ultrarunning (TrainRight)", url: "https://trainright.com/how-much-do-you-need-to-train-for-a-100-mile-ultramarathon/",
    note: "long-effort ladder (+20 %, +10 %, +5 % steps), minimum-maximum weekly hours before the taper (6 h × 3 weeks for 50 km, 9 h × 6 weeks for 100 km), taper of 2-3 weeks (via TrainRight summaries)" },
  { group: "books", name: "Uphill Athlete (mountain running plans)", url: "https://uphillathlete.com/training-plans/16-week-advanced-mountain-running-training-plan/",
    note: "weekly D+ and distance from about 50 % of the event's biggest day to 90-100 %, long efforts by time, power hiking, stairs and treadmill hiking (coach's opinion)" },
  { group: "books", name: "TrainRight, ultramarathon calendar", url: "https://trainright.com/event-calendar-ultramarathon-ultrarunning-season/",
    note: "1-3 major events a year, about 12 weeks between 50 mi - 100 mi events, tune-up race 2-4 weeks before the A race (coach's opinion)" },
  { group: "books", name: "TrainRight, recovery after an ultramarathon", url: "https://trainright.com/recovery-after-running-an-ultramarathon/",
    note: "rest, then short recovery runs for 3-4 weeks after a 100 mi race: basis of the spacing table (coach's opinion)" },
  { group: "books", name: "TrainingPeaks, annual training plan (A / B / C races)", url: "https://www.trainingpeaks.com/learn/articles/the-comprehensive-guide-to-creating-an-annual-training-plan/",
    note: "A race: full peak and taper, 3 at most a year; C race: training unchanged" },
  { group: "books", name: "Run-Motion, downhill training for ultras", url: "https://en.run-motion.com/how-much-downhill-training-you-actually-need-for-your-ultra/",
    note: "descent primer 10-12 weeks out, maintenance every 3-4 weeks, no downhill work in the last 2 weeks" },
  { group: "books", name: "Campus Coach, muscle pre-fatigue (FAQ)", url: "https://faq.campus.coach/en/article/muscle-pre-fatigue-crex6y/",
    note: "short climbs after a pre-fatiguing session when no long climb is nearby" },
  { group: "books", name: "ITRA, categories and km-effort", url: "https://itra.run/About/DiscoverTrailRunning",
    note: "km-effort = km + D+ / 100; categories XXS to XXL (ITRA pages read through summaries)" },
  { group: "science", name: "Maeo et al. 2017", url: "https://pmc.ncbi.nlm.nih.gov/articles/PMC5348007",
    note: "repeated-bout effect of eccentric exercise: basis of the big-descent schedule" },
  { group: "science", name: "Khassetarash et al. 2022", url: "https://pmc.ncbi.nlm.nih.gov/articles/PMC9189713",
    note: "30 min of downhill running at -20 % still protects 3 weeks later (descent stimulus every 2-3 weeks)" },
  { group: "science", name: "Foreman et al. 2022", url: "https://pmc.ncbi.nlm.nih.gov/articles/PMC10707652",
    note: "flat-equivalent pace on steep grades: basis of the 4 % limit above which steep work is run by heart rate or effort (application rule)" },
  { group: "science", name: "Costa et al. 2017", url: "https://pubmed.ncbi.nlm.nih.gov/28508559/",
    note: "2 weeks of gut training at 90 g/h of carbohydrate reduced gastrointestinal symptoms (gut training of the long efforts)" },
  { group: "science", name: "Coyle et al. 1984", url: "https://pubmed.ncbi.nlm.nih.gov/6511559/",
    note: "detraining: VO2max -7 % by day 21 and -16 % by day 56 (return ramp after an interruption)" },
  { group: "science", name: "Mujika & Padilla 2000", url: "https://pubmed.ncbi.nlm.nih.gov/10966148/",
    note: "significant VO2max loss within 2-4 weeks in highly trained athletes (return ramp after an interruption)" },
  { group: "science", name: "Acute kidney injury in ultramarathons", url: "https://www.ultrarunning.com/ultrarunning-news/acute-kidney-injury-in-ultramarathons/",
    note: "36.2 % at Western States; hyponatremia 15.1 % in 161 km races (medical prompt for XL-XXL; via a summary)" },
];

// Source name, as a link if there is one (opened in the browser)
function planSourceTitle(s) {
  if (!s.url) return el("span", "plan-source-name", s.name);
  const a = el("a", "plan-source-name", s.name);
  a.href = s.url;
  a.target = "_blank";
  a.rel = "noopener noreferrer";
  a.title = s.url;
  return a;
}

// List grouped by family: name (link) + what the plan takes from it (`withNotes`), or names only
function planSourcesList(sources, withNotes = true) {
  const box = el("div", "plan-sources");
  PLAN_SOURCE_GROUPS.forEach(([key, label]) => {
    const items = sources.filter((s) => s.group === key);
    if (!items.length) return;
    box.appendChild(el("h5", "plan-sources-group", `${label} (${items.length})`));
    const ul = el("ul", "plan-sources-list" + (withNotes ? "" : " plan-sources-compact"));
    items.forEach((s) => {
      const li = el("li");
      li.appendChild(planSourceTitle(s));
      if (withNotes && s.note) li.appendChild(el("span", "plan-source-note", s.note));
      ul.appendChild(li);
    });
    box.appendChild(ul);
  });
  return box;
}

// Help tab, Plan section: all sources (marathon, 5 km to half marathon, then trail, without duplicates), as
// links; the detail of what each one brings is in "How this plan is computed".
(function planRenderHelpSources() {
  const box = document.getElementById("help-plan-sources");
  if (!box) return;
  const seen = new Set();
  const all = [...PLAN_SOURCES_MARATHON, ...PLAN_SOURCES_ROAD, ...PLAN_SOURCES_TRAIL].filter((s) => !seen.has(s.name) && seen.add(s.name));
  const list = planSourcesList(all, false);
  list.querySelectorAll("h5").forEach((h) => h.replaceWith(el("h4", null, `Plan: ${h.textContent.replace(/^[A-Z](?=[a-z])/, (c) => (h.textContent.startsWith("French") ? c : c.toLowerCase()))}`)));
  box.appendChild(list);
})();
