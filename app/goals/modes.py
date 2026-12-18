"""Training modes: what the coach may suggest (workout types) and the instructions given to
the AI model."""

from dataclasses import dataclass

# SESSION_TEMPLATES keys (app/fitness/coach_analysis.py) allowed for each mode.
ALL_SESSIONS = frozenset({"easy", "long", "threshold", "interval", "recovery"})


@dataclass(frozen=True)
class TrainingMode:
    """A training mode and its rules."""

    key: str
    label: str
    description: str  # shown in the UI
    guidance: str  # injected into the local model's context
    allowed_sessions: frozenset
    flag_intensity_gaps: bool  # report the absence of threshold / VO2max work as a gap?


MODES: dict[str, TrainingMode] = {
    m.key: m
    for m in (
        TrainingMode(
            key="maintenance",
            label="Level keeping",
            description="Keep the current level: stable volume, at most one quality workout.",
            guidance=(
                "Maintain current fitness without seeking progress. Stable volume, mostly "
                "easy running (Z1-Z2), at most one quality workout per week, no VO2max "
                "workout. No pressure on race times."
            ),
            allowed_sessions=frozenset({"easy", "long", "threshold", "recovery"}),
            flag_intensity_gaps=True,
        ),
        TrainingMode(
            key="progression",
            label="Progression without a target race",
            description="Progress without a target date: alternating load / recovery weeks, quality 1-2x per week.",
            guidance=(
                "Progress without a specific target race. Alternate load weeks and recovery weeks, "
                "1 to 2 quality workouts per week (threshold, VO2max) only if the easy base is "
                "solid. Volume increase of 10 % per week at most."
            ),
            allowed_sessions=ALL_SESSIONS,
            flag_intensity_gaps=True,
        ),
        TrainingMode(
            key="injury_return",
            label="Injury return",
            description="Cautious return: easy running only, very gradual volume, no intensity.",
            guidance=(
                "Return after injury: caution takes precedence over everything else. NO intensity "
                "workout (no threshold, no VO2max, no intervals): easy running (Z1-Z2) and "
                "recovery only. Very gradual volume increase, 10 % per week at most. "
                "In case of pain: reduce or stop, and consult a health professional. "
                "Do NOT present the absence of threshold or VO2max work as a gap or a flaw."
            ),
            allowed_sessions=frozenset({"easy", "recovery"}),
            flag_intensity_gaps=False,
        ),
        TrainingMode(
            key="training_comment",
            label="Training comment",
            description="Comments on your recent training and on the current week of your saved plan: what went "
                        "well, what deviates, what is left to do this week.",
            guidance=(
                "Comment on the training already done and on the current week of the athlete's saved plan "
                "(`training_week`): what went well, what deviates from the plan (partial or missed workouts, "
                "gaps in km), what to do with the rest of the week. Stay within the planned workouts: do not "
                "prescribe a new plan nor new workouts. If no plan is saved, comment on the recent training "
                "(volume, intensity distribution, load, perceived effort) and suggest saving a plan in the Plan tab."
            ),
            allowed_sessions=ALL_SESSIONS,
            flag_intensity_gaps=True,
        ),
        TrainingMode(
            key="race_prep",
            label="Race prep.",
            description="Structured preparation towards the next race in the calendar.",
            guidance=(
                "Prepare for the next race in the calendar. Structure by phases according to the days "
                "remaining (see `phase`). Recall the race and what remains to be done. If no race "
                "is defined, tell the athlete to add one in the calendar."
            ),
            allowed_sessions=ALL_SESSIONS,
            flag_intensity_gaps=True,
        ),
    )
}

DEFAULT_MODE_KEY = "injury_return"
# Training modes offered in the Analysis tab, in this order
SELECTABLE_MODE_KEYS = ("race_prep", "maintenance", "injury_return", "training_comment")


def prep_phase(days_left: int) -> str:
    """Preparation phase from the number of days before the race (usual periodisation
    rule: base > build > specific > taper)."""
    if days_left < 0:
        return "race passed"
    if days_left <= 14:
        return "taper (last 2 weeks: reduced volume, freshness)"
    if days_left <= 42:
        return "specific (2 to 6 weeks: race pace)"
    if days_left <= 84:
        return "build (6 to 12 weeks: threshold and VO2max)"
    return "base (more than 12 weeks: easy volume, gradual progression)"


# Content of each phase, without duration: the prep plan (app.plan.periodization) sizes
# its phases from the total duration, prep_phase keeps the fixed rule by days remaining.
PHASE_CONTENTS = {
    "base": "easy volume, gradual progression",
    "build": "threshold and VO2max",
    "specific": "race pace",
    "taper": "reduced volume, specific intensity kept",
    "maintenance": "stable volume, alternating threshold and speed",
}


def phase_label(phase: str) -> str:
    """Label of a preparation phase: "specific (race pace)"."""
    content = PHASE_CONTENTS.get(phase)
    return f"{phase} ({content})" if content else phase
