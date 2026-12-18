"""Local AI coach (Ollama): written analysis of the period and chat.

The model computes nothing: it receives aggregated facts (build_facts, without activity names
nor places nor tracks) and rephrases them. Safeguards: enforced JSON output format, invented
numbers rejected (_unsupported_numbers), analyses cached on disk.
"""

import hashlib
import json
import logging
import re
import time
from datetime import date, timedelta
from pathlib import Path

import requests

from app.ai.llm_settings import active_model, capabilities, installed_models, is_installed
from app.config import (
    DATA_DIR,
    LLM_CHAT_NUM_CTX,
    LLM_KEEP_ALIVE,
    LLM_NUM_CTX,
    LLM_NUM_GPU,
    LLM_REPEAT_PENALTY,
    LLM_RETRY_BUDGET_S,
    LLM_TIMEOUT_S,
    LLM_URL,
)
from app.fitness.vdot import fmt_pace, fmt_pace_range
from app.goals.modes import DEFAULT_MODE_KEY, MODES, prep_phase
from app.season.frames import governing_event

log = logging.getLogger(__name__)

CACHE_PATH = DATA_DIR / "ai_cache.json"
CACHE_MAX_ENTRIES = 20

# Integers <= 10 (number of workouts, of weeks...) are tolerated in the generated
# text; above that, every number must come from the facts given to the model.
FREE_NUMBER_MAX = 10

# Coach persona, style and training principles: separate text file, editable
# without touching the code. Included in both prompts (analysis and chat); any change
# automatically invalidates the analysis cache (the prompt is part of the key).
COACH_CONTEXT = (Path(__file__).with_name("coach_context.md")).read_text(encoding="utf-8")

SYSTEM_PROMPT = COACH_CONTEXT + (
    "\n\n# Task: analysis of the period\n"
    "Strict rules:\n"
    "- Always follow `mode.guidance`: it takes precedence over any other consideration.\n"
    "- Use ONLY the JSON facts. Invent nothing, copy the numbers exactly as given.\n"
    "- `weaknesses` are real problems to correct; `strengths` are achievements. "
    "Never confuse them.\n"
    "- `days_since_threshold_workout` and `days_since_speed_workout`: the larger the value, "
    "the bigger the gap; null = never done.\n"
    "- Do not suggest any new workout: rely on `proposed_workouts`.\n"
    "- `bike_allowed` true: you may suggest the `bike_alternative` of a workout (tired legs, "
    "recovery, impact-free volume); false: do not suggest cycling.\n"
    "- `analysis`: 3 sentences maximum, centred on the training mode and its guidance.\n"
    "- `priorities`: 3 items maximum, each a short sentence with its why.\n"
    "- `weekly_advice`: 2 sentences maximum."
)

OUTPUT_SCHEMA = {
    "type": "object",
    "properties": {
        # lengths bounded in the output grammar: the 3B ignores "3 sentences maximum" and
        # loops without this hard limit
        "analysis": {"type": "string", "maxLength": 500},
        "priorities": {"type": "array", "items": {"type": "string", "maxLength": 140}, "maxItems": 3},
        "weekly_advice": {"type": "string", "maxLength": 300},
    },
    "required": ["analysis", "priorities", "weekly_advice"],
}


def build_facts(coach: dict) -> dict:
    """Reduce the coach analysis to aggregates: no activity names, no places, no tracks."""
    summary = coach.get("summary", {})
    dist = coach.get("distribution", {})
    paces = coach.get("training_paces", {})
    load = (coach.get("training_load_history") or [None])[-1]
    sugg = coach.get("suggestions", {})

    goal = coach.get("goal", {})
    mode = MODES.get(goal.get("mode"), MODES[DEFAULT_MODE_KEY])
    events = goal.get("upcoming_events", [])
    facts = {
        "mode": {"name": mode.label, "guidance": mode.guidance},
        "races": [
            {
                "name": e["name"],
                "date": e["event_date"],
                "days_left": e["days_left"],
                "distance_km": e["distance_km"],
                "target": e["target"],
                "priority": e.get("priority"),
                "kind": e.get("kind"),
                **({"elevation_gain_m": e["elevation_gain_m"]} if e.get("elevation_gain_m") else {}),
            }
            for e in events
        ],
        "period_weeks": coach.get("weeks"),
        "strengths": summary.get("strengths", []),
        "weaknesses": summary.get("weaknesses", []),
    }
    if dist.get("available"):
        facts["intensity_distribution_pct"] = {
            "easy_z1_z2": dist["easy_pct"],
            "moderate_z3": dist["moderate_pct"],
            "hard_z4_z5": dist["hard_pct"],
        }
    if mode.key == "training_comment" and coach.get("training_week"):
        facts["training_week"] = coach["training_week"]
    # race governing this week (next A race, or a B race in its race week): the preparation is read against it
    today = date.fromisoformat(events[0]["event_date"]) - timedelta(days=events[0]["days_left"]) if events else None
    gov = governing_event(events, today) if events else None
    gov_event = next((e for e in events if gov and e["id"] == gov.id), None)
    if gov_event:
        facts["governing_race"] = {"name": gov_event["name"], "priority": gov_event.get("priority"),
                                   "date": gov_event["event_date"], "days_left": gov_event["days_left"]}
    if mode.key == "race_prep":
        facts["phase"] = prep_phase(gov_event["days_left"]) if gov_event else "no race defined"
    # Outside the modes that value intensity (return from injury), these gaps are not
    # a shortcoming: they are not shown to the model.
    for g in (coach.get("gaps", []) if mode.flag_intensity_gaps else []):
        name = "days_since_threshold_workout" if g["kind"] == "threshold" else "days_since_speed_workout"
        facts[name] = g["days_since"]
    if paces.get("available"):
        facts["mas_km_h"] = paces["mas"]
        facts["paces_min_km"] = {
            p["label"]: fmt_pace_range(p)
            for p in paces["paces"].values()
        }
    proj = coach.get("half_projection")
    if proj:
        h, rem = divmod(int(proj["predicted_seconds"]), 3600)
        facts["half_marathon_projection"] = {
            "time": f"{h}h{rem // 60:02d}",
            "pace_min_km": fmt_pace(proj["predicted_pace_min_km"]),
            "basis": f"{proj['source_distance_km']} km run on {proj['source_date']}",
        }
    status = coach.get("training_status", {})
    if status.get("available"):
        facts["training_status"] = {"status": status["label"], "explanation": status["description"]}
    vo2 = coach.get("vo2max", {})
    if vo2.get("available"):
        facts["estimated_vo2max"] = {"value": vo2["current"], "change_4_weeks": vo2["delta"]}
    evolution = coach.get("evolution", {})
    if evolution.get("available"):
        # Ready-made sentences, one per date: the small model mixed up the dates of a list
        # of nested records. Only source for comparing with several months ago.
        facts["one_year_evolution"] = {
            p["period"]: _evolution_sentence(p) for p in evolution["points"]
        }
        if evolution.get("vs_12_months"):
            facts["one_year_evolution"]["summary"] = _evolution_summary(evolution["vs_12_months"])
    if load:
        labels = {
            "rolling_km": "km_run_last_7_days",
            "ratio": "acute_to_chronic_load_ratio",
            "monotony": "monotony_index",
            "ramp_pct": "km_increase_vs_previous_week_pct",
        }
        facts["load"] = {labels[k]: load[k] for k in labels if load.get(k) is not None}
        # incomplete current week: the volume increase is read on the last completed week
        done = [w for w in coach["training_load_history"] if not w.get("current")]
        if done and done[-1].get("ramp_pct") is not None:
            facts["load"][labels["ramp_pct"]] = done[-1]["ramp_pct"]
    # Heat / pace slope deliberately not passed on: the small model misread it
    # ("pace decreased by 1.42 degree per km"). The useful finding is already in strengths/weaknesses.
    readiness = coach.get("readiness", {})
    if readiness.get("available"):
        facts["todays_recovery"] = {
            "score_out_of_100": readiness["score"],
            "level": readiness["label"],
            "advice": readiness["advice"],
            "signals": {c["label"]: f"{c['value']}, {c['note']}" for c in readiness["components"]},
        }
    if sugg.get("available"):
        facts["proposed_workouts"] = [
            {"title": s["title"], "reason": s["why"], "duration_min": s["duration_min"],
             **({"bike_alternative": s["bike"]} if s.get("bike") else {})}
            for s in sugg["sessions"]
        ]
    # "Suggestions with bike" setting: the coach suggests cycling, or does not mention it
    facts["bike_allowed"] = bool(coach.get("bike_suggestions"))
    return facts


def _evolution_sentence(p: dict) -> str:
    """Record of one date in one sentence (volume, easy runs, VO2max)."""
    parts = [f"{p['km_per_week']} km per week ({p['runs']} runs over 4 weeks)"]
    f = p.get("easy_runs")
    parts.append(
        f"easy runs at {f['median_pace_min_km']} min/km for an HR of {f['median_hr_bpm']} bpm ({f['count']} easy runs)"
        if f else "not enough easy runs for a reference pace"
    )
    if p.get("vo2max") is not None:
        parts.append(f"estimated VO2max {p['vo2max']}")
    return "; ".join(parts)


def _evolution_summary(d: dict) -> str:
    """Differences today vs 12 months ago, in plain words."""
    def signed(v, unit):
        return f"{'+' if v > 0 else ''}{v} {unit}"
    out = []
    if "km_per_week" in d:
        out.append(f"volume {signed(d['km_per_week'], 'km per week')}")
    if "easy_pace_s_km" in d:
        v = d["easy_pace_s_km"]
        pace = f"{abs(v)} s/km {'faster' if v < 0 else 'slower'}" if v else "same pace"
        out.append(f"easy runs {pace}, HR {signed(d['easy_hr_bpm'], 'bpm')}")
    if "vo2max" in d:
        out.append(f"VO2max {signed(d['vo2max'], '')}".rstrip())
    text = "Today compared with 12 months ago: " + ", ".join(out) + "."
    if d.get("easy_run_reading"):
        text += f" Reading: {d['easy_run_reading']}."
    return text


def _numbers(text: str) -> set[str]:
    """Numbers present in a text, decimal comma normalised to a point."""
    return {n.replace(",", ".") for n in re.findall(r"\d+(?:[.,]\d+)?", text)}


def _principles_text() -> str:
    """"Training principles" section of the coach context (reference numbers allowed in answers)."""
    start = COACH_CONTEXT.find("# Training principles")
    end = COACH_CONTEXT.find("# Example")
    return COACH_CONTEXT[start:end] if start != -1 else ""


def _unsupported_numbers(output: dict, facts: dict) -> list[str]:
    """Numbers of the generated text absent from the facts (apart from small integers): sign of invention."""
    # Numbers of the training principles allowed (80 %, 10 %...), not those of the example
    # in the context: a model that copied the example would be detected.
    allowed = _numbers(json.dumps(facts, ensure_ascii=False)) | _numbers(_principles_text())
    text = " ".join([output["analysis"], output["weekly_advice"], *output["priorities"]])
    bad = []
    for n in _numbers(text):
        if n in allowed:
            continue
        if "." not in n and int(n) <= FREE_NUMBER_MAX:
            continue
        bad.append(n)
    return sorted(bad)


ANALYSIS_NUM_CTX = LLM_NUM_CTX  # analysis: prompt + facts + short output JSON
# chat: the pre-prompt (context + facts) is ~2,200 tokens; at 4096, the conversation overflowed
# and Ollama cut the start of the prompt (the facts), hence "off-topic" answers
CHAT_NUM_CTX = LLM_CHAT_NUM_CTX


def _options(temperature: float, num_ctx: int = ANALYSIS_NUM_CTX) -> dict:
    """Ollama inference options shared by analysis and chat; the context never exceeds
    what the active model supports."""
    limit = capabilities(active_model())["context"]
    if limit:
        num_ctx = min(num_ctx, limit)
    opts = {"temperature": temperature, "repeat_penalty": LLM_REPEAT_PENALTY, "num_ctx": num_ctx}
    if LLM_NUM_GPU >= 0:
        opts["num_gpu"] = LLM_NUM_GPU
    return opts


def _compact(obj) -> str:
    """JSON without spaces: fewer tokens for the model to read (CPU: cost ~ linear)."""
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":"))


def _log_timings(kind: str, resp: dict) -> None:
    """Durations returned by Ollama (ns): distinguishes prompt reading, generation, loading."""
    def s(key: str) -> float:
        return resp.get(key, 0) / 1e9

    log.info(
        "LLM %s: prompt %d tokens in %.1f s, output %d tokens in %.1f s, load %.1f s",
        kind, resp.get("prompt_eval_count", 0), s("prompt_eval_duration"),
        resp.get("eval_count", 0), s("eval_duration"), s("load_duration"),
    )


def _load_cache() -> dict:
    """Analyses already generated, by fingerprint (model + prompt + facts)."""
    try:
        return json.loads(CACHE_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _save_cache(cache: dict) -> None:
    """Save the cache, keeping only the CACHE_MAX_ENTRIES most recent ones."""
    while len(cache) > CACHE_MAX_ENTRIES:
        cache.pop(next(iter(cache)))
    CACHE_PATH.write_text(json.dumps(cache, ensure_ascii=False), encoding="utf-8")


def _model_available() -> bool | None:
    """None = Ollama server unreachable; False = model not downloaded."""
    models = installed_models()
    if models is None:
        return None
    return is_installed(active_model(), models)


def _thinking_off(payload: dict) -> dict:
    """Disables the reasoning mode of models that have one (qwen3, deepseek-r1, gpt-oss...):
    it slows the answer and, with the enforced JSON format, pollutes it."""
    if capabilities(active_model())["thinking"]:
        payload["think"] = False
    return payload


_THINK_BLOCK = re.compile(r"<think>.*?</think>", re.S)


# Answer rejected for invented numbers: new attempts, telling the model which
# numbers to remove (slightly higher temperature to break out of the same wording).
AI_RETRIES = 2
RETRY_TEMPERATURE = 0.4
# No new attempt beyond this total time (s): on a slow model, better to hand back control.
AI_RETRY_BUDGET_S = LLM_RETRY_BUDGET_S


def _ask_analysis(messages: list[dict], temperature: float) -> dict:
    """One JSON answer from the model (OUTPUT_SCHEMA fields); raises on failure."""
    r = requests.post(
        f"{LLM_URL}/api/chat",
        json=_thinking_off({
            "model": active_model(),
            "stream": False,
            "format": OUTPUT_SCHEMA,
            "keep_alive": LLM_KEEP_ALIVE,
            "options": _options(temperature),
            "messages": messages,
        }),
        timeout=LLM_TIMEOUT_S,
    )
    r.raise_for_status()
    _log_timings("analysis", r.json())
    output = json.loads(_THINK_BLOCK.sub("", r.json()["message"]["content"]).strip())
    for field in OUTPUT_SCHEMA["required"]:
        if field not in output:
            raise ValueError(field)
    output["priorities"] = [str(p) for p in output["priorities"]][:3]
    return output


def generate_ai_analysis(coach: dict, refresh: bool = False, cached_only: bool = False) -> dict:
    """Analysis written by the local LLM. Never raises: if something goes wrong, returns
    `available: False` + `reason`, and the UI keeps the rule-based summary.
    `refresh` ignores the cached analysis and replaces it with a new generation.
    `cached_only`: never a call to the model; the cached analysis for these facts, otherwise
    `reason: "not_generated"` (the model only starts on request)."""
    facts = build_facts(coach)
    key = hashlib.sha256(
        json.dumps([active_model(), SYSTEM_PROMPT, facts], sort_keys=True, ensure_ascii=False).encode()
    ).hexdigest()

    cache = _load_cache()
    if key in cache and not refresh:
        return {**cache[key], "cached": True}
    if cached_only:
        return {"available": False, "reason": "not_generated"}

    problem = llm_unavailable()
    if problem:
        return {"available": False, **problem}

    messages = [{"role": "system", "content": SYSTEM_PROMPT}, {"role": "user", "content": _compact(facts)}]
    attempts = 0
    started = time.monotonic()
    while True:
        attempts += 1
        try:
            output = _ask_analysis(messages, 0.2 if attempts == 1 else RETRY_TEMPERATURE)
        except requests.Timeout:
            return {"available": False, "reason": "timeout", "attempts": attempts}
        except (requests.RequestException, ValueError, KeyError, TypeError):
            return {"available": False, "reason": "invalid_response", "attempts": attempts}
        unsupported = _unsupported_numbers(output, facts)
        if not unsupported:
            break
        if attempts > AI_RETRIES or time.monotonic() - started > AI_RETRY_BUDGET_S:
            return {"available": False, "reason": "unsourced_numbers", "numbers": unsupported,
                    "attempts": attempts}
        # new attempt: base instruction + numbers to avoid (without the previous answer, so as not to
        # exceed the context window and lose the instruction or the facts)
        messages = [messages[0], {"role": "user", "content": (
            _compact(facts) + "\n\nWarning: a previous answer quoted numbers absent from these facts ("
            + ", ".join(str(n) for n in unsupported)
            + "). Only use numbers copied exactly from the facts, or no number at all.")}]

    result = {
        "available": True,
        "model": active_model(),
        "analysis": output["analysis"],
        "priorities": output["priorities"],
        "weekly_advice": output["weekly_advice"],
        "attempts": attempts,
    }
    cache[key] = result
    _save_cache(cache)
    return {**result, "cached": False}


CHAT_SYSTEM_PROMPT = COACH_CONTEXT + (
    "\n\n# Task: conversation with your athlete\n"
    "You talk freely with your athlete, as in real life. Adapt the length to the question: "
    "a few sentences for a simple question, a developed answer (steps, workout examples, "
    "explanations) when they ask for advice, a detail or a \"why\".\n"
    "\n## Their data (strict rule)\n"
    "- Every number about them (volume, paces, HR, VO2max, load, dates, status) comes "
    "ONLY from the JSON facts below, copied exactly. Do not invent, estimate or round any.\n"
    "- If a piece of data about them is missing from the facts, simply say so instead of guessing.\n"
    "- Your analysis of their training relies on the facts: `weaknesses` are real problems, "
    "`strengths` are achievements. To compare with 3, 6 or 12 months ago, use `one_year_evolution` "
    "and its `easy_run_reading`. To suggest workouts, start from `proposed_workouts`.\n"
    "- Cycling: suggest it (with `bike_alternative`) only if `bike_allowed` is true; otherwise only "
    "mention it if they ask.\n"
    "- Always follow `mode.guidance`: it takes precedence over everything else.\n"
    "\n## General knowledge (allowed)\n"
    "- You may answer general running questions (technique, nutrition, recovery, "
    "gear, physiology, training methods) with your coaching knowledge.\n"
    "- In that case, say it is a general guideline (\"in general\", \"most plans\") and never "
    "present it as a number measured on them. If you are not sure, say so.\n"
    "\nBase endurance = easy runs. Units: VO2max and VDOT in ml/kg/min, MAS (maximal aerobic speed) in km/h, "
    "paces in min/km, volumes in km.\n\nFacts:\n"
)
CHAT_MAX_MESSAGES = 12  # enlarged context (CHAT_NUM_CTX): a little more history
CHAT_MAX_CHARS = 1500


def llm_unavailable() -> dict | None:
    """None if Ollama and the model are ready, otherwise `{reason, hint?}` (same vocabulary as the analysis)."""
    status = _model_available()
    if status is None:
        return {"reason": "ollama_unreachable"}
    if not active_model():
        return {"reason": "no_model_selected"}
    if status is False:
        return {"reason": "model_missing", "hint": f"ollama pull {active_model()}"}
    return None


def chat_system_prompt(coach: dict) -> str:
    """Full chat pre-prompt (context, guidance, facts): sent to the model and shown as is."""
    return CHAT_SYSTEM_PROMPT + _compact(build_facts(coach))


def chat_stream(coach: dict, messages: list[dict]):
    """Generator of text chunks for a chat answer. Bounded history (last
    messages, capped length): the small model's context is short."""
    history = [
        {"role": m["role"], "content": m["content"][:CHAT_MAX_CHARS]}
        for m in messages
        if m.get("role") in ("user", "assistant") and isinstance(m.get("content"), str)
    ][-CHAT_MAX_MESSAGES:]

    try:
        with requests.post(
            f"{LLM_URL}/api/chat",
            json=_thinking_off({
                "model": active_model(),
                "stream": True,
                "keep_alive": LLM_KEEP_ALIVE,
                "options": _options(0.4, CHAT_NUM_CTX),
                "messages": [{"role": "system", "content": chat_system_prompt(coach)}, *history],
            }),
            stream=True,
            timeout=(5, LLM_TIMEOUT_S),
        ) as r:
            r.raise_for_status()
            for line in r.iter_lines():
                if not line:
                    continue
                chunk = json.loads(line)
                if chunk.get("error"):
                    yield "\n[Local model error]"
                    return
                yield chunk.get("message", {}).get("content", "")
                if chunk.get("done"):
                    _log_timings("chat", chunk)
                    return
    except (requests.RequestException, ValueError):
        yield "\n[Answer interrupted: the local model did not respond]"
