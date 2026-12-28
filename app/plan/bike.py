"""Road bike alternative to a running workout: same structure (reps, recovery),
same effort durations, intensity translated into cycling zones (% FTP, HR zone, perceived effort).

Usual guidelines:
- the bike carries the body weight and recruits less muscle mass: at equal perceived effort
  HR is 5 to 10 bpm lower than when running; comparison is therefore by zone, not by bpm;
- in endurance, about 1.5 times the running time is needed for a similar aerobic
  stimulus (no impact, lower energy cost); warm-up and cool-down
  are lengthened by 30 %;
- short efforts (hills, sprints) are done as strength work: big gear, 50-60 rpm, seated.
FTP zones: Coggan model (Training and Racing with a Power Meter).
"""

from app.workouts.intensities import estimation_pace_s
from app.workouts.render import fmt_duration

ENDURANCE_FACTOR = 1.5
WARMUP_FACTOR = 1.3

# running intensity -> (cycling label, zone, power / execution cue)
BIKE_INTENSITY = {
    "recovery": ("recovery", "Z1", "< 55 % FTP, very easy spinning"),
    "easy_low": ("endurance", "Z2", "56-65 % FTP, very easy"),
    "easy": ("endurance", "Z2", "56-75 % FTP, conversation possible"),
    "aerobic": ("VT1", "Z2-Z3", "70-80 % FTP"),
    "marathon": ("tempo", "Z3", "76-87 % FTP"),
    "mp_strength": ("high tempo", "Z3", "85-90 % FTP"),
    "fartlek": ("fartlek", "Z2-Z4", "free surges by feel"),
    "subthreshold": ("sweet spot", "Z3-Z4", "88-94 % FTP"),
    "half": ("threshold", "Z4", "91-100 % FTP"),
    "threshold": ("threshold", "Z4", "95-105 % FTP"),
    "10k": ("high threshold", "Z4-Z5", "100-108 % FTP"),
    "5k": ("MAP", "Z5", "106-115 % FTP"),
    "interval": ("MAP", "Z5", "106-120 % FTP"),
    "mas": ("MAP", "Z5", "110-120 % FTP"),
    "yasso": ("MAP", "Z5", "106-115 % FTP"),
    "1500": ("anaerobic", "Z6", "120-150 % FTP"),
    "repetition": ("sprint", "Z6-Z7", "> 120 % FTP, surging"),
    "hill": ("hill strength", "Z4-Z5", "big gear, 50-60 rpm, seated"),
}
# trail efforts: same muscles on the bike with a big gear
BIKE_INTENSITY.update(uphill_z3=("low-cadence climb", "Z3-Z4", "88-94 % FTP, 50-60 rpm, seated"), uphill_z4=BIKE_INTENSITY["threshold"],
                      power_hike=("low-cadence tempo", "Z2-Z3", "70-80 % FTP, 50-60 rpm, seated"),
                      stairs=("low-cadence climb", "Z4", "91-100 % FTP, 50-60 rpm"))
EASY_KEYS = {"easy", "easy_low", "aerobic", "recovery"}


def _work_s(block: dict, vdot: float) -> float:
    """Duration (s) of an effort: its duration, or its distance at the intensity's estimation pace."""
    if block.get("duration_s"):
        return block["duration_s"]
    # paces of the rendered block if they exist: they follow a possible target time
    pace = ((block["pace_fast_s"] + block["pace_slow_s"]) / 2 if block.get("pace_fast_s")
            else estimation_pace_s(vdot, block["intensity"], block.get("pct_mas")))
    return (block.get("distance_m") or 0) * pace / 1000


def _recovery_s(block: dict, vdot: float) -> float:
    """Duration (s) of the recovery between reps (given as time or as jogged distance)."""
    if block.get("recovery_s"):
        return block["recovery_s"]
    if block.get("recovery_m"):
        return block["recovery_m"] * estimation_pace_s(vdot, "recovery") / 1000
    return 0


def _round(seconds: float) -> int:
    """Readable rounding: 5 s below 2 min, 1 min below 20 min, 5 min beyond."""
    step = 5 if seconds < 120 else 60 if seconds < 1200 else 300
    return max(int(round(seconds / step) * step), step)


def bike_alternative(workout: dict, vdot: float, endurance_only: bool = False) -> dict:
    """`workout`: library workout (raw or rendered blocks). `endurance_only`:
    easy run / long run -> an endurance ride of 1.5 times the duration."""
    blocks = workout["blocks"]
    if endurance_only or all(b["intensity"] in EASY_KEYS for b in blocks):
        run_s = sum(_work_s(b, vdot) * (b.get("reps") or 1) * (b.get("sets") or 1) for b in blocks)
        total = _round(run_s * ENDURANCE_FACTOR)
        label, zone, cue = BIKE_INTENSITY["easy"]
        note = next((b.get("note") for b in blocks if b.get("note")), None)
        steps = [{"label": "Bike", "text": f"{fmt_duration(total)} {label} ({zone}, {cue})",
                  "note": "hilly terrain welcome" if note else None}]
        return {"name": f"Bike ride {fmt_duration(total)}", "total_s": total,
                "total_text": f"≈ {fmt_duration(total)}", "steps": steps}

    steps, total = [], 0
    for b in blocks:
        label, zone, cue = BIKE_INTENSITY.get(b["intensity"], BIKE_INTENSITY["easy"])
        reps, sets = b.get("reps") or 1, b.get("sets") or 1
        if b["intensity"] in EASY_KEYS and reps * sets == 1:
            seconds = _round(_work_s(b, vdot) * WARMUP_FACTOR)
            steps.append({"label": b.get("label"), "text": f"{fmt_duration(seconds)} {label} ({zone})", "note": None})
            total += seconds
            continue
        work = _round(_work_s(b, vdot))
        rec_s = _recovery_s(b, vdot)
        rec = _round(rec_s) if rec_s else 0
        text = f"{fmt_duration(work)} {label} ({zone}, {cue})"
        if reps > 1:
            text = f"{reps} × {text}" + (f", recovery {fmt_duration(rec)} easy spinning" if rec else "")
        if sets > 1:
            text = f"{sets} sets of [{text}]"
            if b.get("set_recovery_s"):
                text += f", {fmt_duration(b['set_recovery_s'])} easy spinning between sets"
        steps.append({"label": b.get("label"), "text": text, "note": None})
        total += (work * reps + rec * (reps - 1)) * sets + (b.get("set_recovery_s") or 0) * (sets - 1)
    total = round(total / 60) * 60
    return {"name": f"Bike: {workout['name']}", "total_s": total,
            "total_text": f"≈ {fmt_duration(total)}", "steps": steps}


def endurance_ride(minutes: int) -> dict:
    """Endurance ride added to complete the week's training time."""
    seconds = minutes * 60
    label, zone, cue = BIKE_INTENSITY["easy"]
    return {"name": f"Bike ride {fmt_duration(seconds)}", "total_s": seconds,
            "total_text": f"≈ {fmt_duration(seconds)}",
            "steps": [{"label": "Bike", "text": f"{fmt_duration(seconds)} {label} ({zone}, {cue})", "note": None}]}
