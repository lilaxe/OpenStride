"""A runner in front of the Plan tab: random actions on saved plans, rules checked after each of them.

Every action goes through the real code of the page (page.js runs plan_edit.js on a small fake document, needs Node.js)
and the real HTTP routes, on a throw-away database whose clock moves forward. A broken rule is reported with the
shortest list of actions that still breaks it.

    python -m tests.flows.robot                       # about one minute, one process per core
    python -m tests.flows.robot --seeds 400 --steps 40
    python -m tests.flows.robot --plan half --first 7 --seeds 1
"""

import argparse
import json
import os
import random
import shutil
import subprocess
import sys
import tempfile
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
STATIC = ROOT / "app" / "web" / "static"
FOLDER_PREFIX = "openstride-robot-"  # only a data folder with this name is ever written (see World)
RUNS = ("E", "Q", "L", "T", "X")
START = date(2026, 12, 2)  # Wednesday (tests/fitness/frozen_date.py)


def _day(weeks: int, weekday: int = 6) -> str:
    return (START - timedelta(days=START.weekday()) + timedelta(weeks=weeks, days=weekday)).isoformat()


# name -> (races of the Calendar tab, settings of the plan; with races, the plan prepares the first one)
PLANS = {
    "marathon": ([], {"goal": "marathon", "race_date": _day(14), "race_km": 42.195, "runs_per_week": 5}),
    "half": ([], {"goal": "half", "race_date": _day(9), "race_km": 21.1, "runs_per_week": 5, "strength_per_week": 3,
                  "sports": "1:tennis:90,5:ski:180"}),
    "10k": ([], {"goal": "10k", "race_date": _day(7), "race_km": 10, "runs_per_week": 4, "bike_easy": True}),
    "season": ([{"name": "Goal half", "event_date": _day(13), "distance_km": 21.1, "priority": "A"},
                {"name": "Autumn 10", "event_date": _day(6), "distance_km": 10, "priority": "B"},
                {"name": "Club 5", "event_date": _day(3), "distance_km": 5, "priority": "C"}],
               {"runs_per_week": 5}),
    "trail": ([{"name": "Goal trail", "event_date": _day(12), "distance_km": 45, "elevation_gain_m": 2200, "priority": "A"}],
              {"runs_per_week": 5}),
    "maintenance": ([], {"maintenance": True, "runs_per_week": 4}),
}


class Broken(Exception):
    def __init__(self, rule: str, detail: str):
        super().__init__(f"{rule}: {detail}")
        self.rule, self.detail = rule, detail


# --- What the plan shows --------------------------------------------------------------------------

def sig(s: dict) -> tuple:
    return (s["kind"], s.get("id") if s["kind"] in ("Q", "S") else s["total_s"] if s["kind"] == "O" else None, s["name"], s.get("total_km"))


def days_of(plan: dict) -> dict[str, dict]:
    return {d["date"]: d for w in plan["plan"]["weeks"] for d in w["days"]}


def content(plan: dict) -> dict[str, Counter]:
    return {k: Counter(sig(s) for s in d["sessions"]) for k, d in days_of(plan).items()}


def main_of(day: dict) -> dict | None:
    return next((s for s in day["sessions"] if s.get("extra") is None and (
        s["kind"] in RUNS or (s["kind"] == "V" and str(s.get("id") or "").startswith("bike-")))), None)


def text(c: Counter) -> str:
    return " + ".join(f"{k[2]} ({k[3]} km)" if k[3] else k[2] for k in c.elements()) or "nothing"


def differences(before: dict, after: dict, only=None) -> list[str]:
    return [f"{d}: {text(before.get(d, Counter()))} -> {text(after.get(d, Counter()))}" for d in sorted({*before, *after})
            if (only is None or only(d)) and before.get(d, Counter()) != after.get(d, Counter())]


# --- Application and page -------------------------------------------------------------------------

class World:
    """One saved plan, its server and its page, on a temporary data folder."""

    def __init__(self):
        from app.config import DATA_DIR
        if not DATA_DIR.name.startswith(FOLDER_PREFIX) or Path(tempfile.gettempdir()).resolve() not in DATA_DIR.parents:
            raise SystemExit(f"The robot only writes in a temporary folder of its own, not in {DATA_DIR}: use start_worker()")
        from fastapi.testclient import TestClient

        from app.db.database import engine, init_db
        from app.main import app
        from tests.fitness._scenario import seed
        from tests.fitness.frozen_date import freeze_app_clock

        freeze_app_clock()
        init_db()
        seed()
        self.engine, self.db_path = engine, DATA_DIR / "trainingapp.db"
        self.empty = self._bytes()
        self.starts: dict[str, bytes] = {}
        self.http = TestClient(app, raise_server_exceptions=False)
        self.page = subprocess.Popen(["node", str(Path(__file__).with_name("page.js")), str(STATIC)],
                                     stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, encoding="utf-8")
        self.library: dict[str, list] = {}

    def _bytes(self) -> bytes:
        with self.engine.connect() as c:
            c.exec_driver_sql("PRAGMA wal_checkpoint(TRUNCATE)")
        self.engine.dispose()
        return self.db_path.read_bytes()

    def _load(self, data: bytes) -> None:
        from app.fitness import cache
        self.engine.dispose()
        for extra in ("-wal", "-shm"):
            Path(f"{self.db_path}{extra}").unlink(missing_ok=True)
        self.db_path.write_bytes(data)
        cache.invalidate()

    def start(self, name: str) -> None:
        from tests.fitness.frozen_date import move_clock
        self.today = START
        move_clock(START)
        if name not in self.starts:
            self._load(self.empty)
            races, params = PLANS[name]
            ids = [self.call("POST", "/api/goals/events", r)["id"] for r in races]
            self.call("POST", "/api/plan/saved", {"name": name, "params": {**params, **({"event_id": ids[0]} if ids else {})}})
            self.call("PUT", "/api/plan/double-threshold", {"enabled": True})
            self.starts[name] = self._bytes()
        self._load(self.starts[name])
        self.plan_id = self.call("GET", "/api/plan/saved")[0]["id"]
        self.n_runs = 0
        self.new_data = False  # something recorded or set since the last update
        self.seen: dict[int, dict] = {}  # version id -> content last shown
        self.plan = self.get()

    def call(self, method: str, path: str, body=None, ok=(200,)):
        res = self.http.request(method, path, json=body)
        self.status = res.status_code
        if res.status_code >= 500:
            raise Broken("server error", f"{method} {path} {json.dumps(body)} -> {res.status_code} {res.text[:300]}")
        if res.status_code not in ok:
            raise Broken("unexpected answer", f"{method} {path} {json.dumps(body)} -> {res.status_code} {res.text[:300]}")
        return res.json()

    def saved(self, method: str, suffix: str = "", body=None, ok=(200,)):
        return self.call(method, f"/api/plan/saved/{self.plan_id}{suffix}", body, ok)

    def get(self) -> dict:
        return self.saved("GET")

    def planned(self, day: str) -> dict:
        """The day as computed, without the changes of the user."""
        from app.db.database import SessionLocal
        from app.db.models import SavedPlan
        with SessionLocal() as db:
            return days_of(json.loads(db.get(SavedPlan, self.plan_id).payload_json))[day]

    def ask_page(self, act: dict) -> dict:
        goal = self.plan["plan"]["goal"]
        if goal not in self.library:
            self.library[goal] = self.call("GET", f"/api/plan/library?goal={goal}", ok=(200, 400, 404, 422))
            if self.status != 200:
                self.library[goal] = []
        self.page.stdin.write(json.dumps({"plan": self.plan, "act": act, "library": self.library[goal]}) + "\n")
        self.page.stdin.flush()
        out = json.loads(self.page.stdout.readline())
        if out.get("error"):
            raise Broken("page error", out["error"][:600])
        return out

    def record_run(self, km: float, minutes: float) -> None:
        from app.db.database import SessionLocal
        from app.fitness import cache
        from tests.fitness._scenario import _activity
        self.n_runs += 1
        with SessionLocal() as db:
            db.add(_activity(500 + self.n_runs, self.today, km, minutes, 145))
            db.commit()
        cache.invalidate()
        self.new_data = True

    def move_clock(self, days: int) -> None:
        from tests.fitness.frozen_date import move_clock
        self.today += timedelta(days=days)
        move_clock(self.today)


# --- Rules ----------------------------------------------------------------------------------------

def check_state(plan: dict) -> None:
    """Rules true of any displayed plan."""
    for w in plan["plan"]["weeks"]:
        total = sum(s.get("total_km") or 0 for d in w["days"] for s in d["sessions"])
        if abs(total - w["planned_km"]) > 0.51:
            raise Broken("week total", f"{w['monday']}: {w['planned_km']} km shown, workouts add up to {total:.1f} km")
        for d in w["days"]:
            off = (plan["plan"].get("interruption") or {}) if not d.get("past") else {}
            # today's run already recorded: its workout stays, shown as done, even if the break starts today
            if off and off["start"] <= d["date"] <= off["end"] and d["date"] >= plan["today"] and not d.get("done"):
                if any(s["kind"] in ("E", "Q", "L", "T") for s in d["sessions"]):
                    raise Broken("run during an interruption", f"{d['date']}: {', '.join(s['name'] for s in d['sessions'])}")
            shown = main_of(d)
            allowed = (["rest", "S"] if shown["kind"] == "X" else [shown["kind"]]) if shown else ["rest", "S"]
            if d.get("edit") and d["edit"]["kind"] not in allowed:
                raise Broken("editor kind", f"{d['date']}: the editor says {d['edit']['kind']}, "
                                            f"the day shows {text(Counter(map(sig, d['sessions'])))}")
    data = plan["overrides"]
    changes = [(d, v) for d, v in data["days"].items()] + [(d, v) for d, vs in data["extra"].items() for v in vs]
    origins = Counter((v["from"], v["kind"] == "S") for _, v in changes if v.get("from"))
    twice = [f for (f, _), n in origins.items() if n > 1]
    if twice:
        raise Broken("same workout twice", f"workout of {twice[0]} placed on {[d for d, v in changes if v.get('from') == twice[0]]}")


def expect(rule: str, before: dict, after: dict, expected: dict[str, Counter]) -> None:
    """The days of `expected` show it, every other day is unchanged."""
    diff = differences({**before, **expected}, after)
    if diff:
        raise Broken(rule, "expected -> shown | " + " | ".join(diff[:4]))


def redrawn(before: Counter, after: Counter) -> bool:
    """Same workouts, drawn again at the paces of the day (day changed by the user): distances within half a km."""
    pairs = list(zip(sorted(before.elements(), key=str), sorted(after.elements(), key=str), strict=False))
    return before.total() == after.total() and all(a[:3] == b[:3] and abs((a[3] or 0) - (b[3] or 0)) <= 0.5 for a, b in pairs)


def expect_past(before: dict, after: dict, today: date) -> None:
    def rounded(c: Counter) -> Counter:  # a workout chosen by hand is drawn again at the paces of the day: a few 100 m
        return Counter((*k[:3], round((k[3] or 0) / 2)) for k in c.elements())

    past = [d for d in before if d < today.isoformat() and rounded(before[d]) != rounded(after.get(d, Counter()))]
    past = [d for d in past if [k[:3] for k in before[d]] != [k[:3] for k in after.get(d, Counter())]
            or abs(sum(k[3] or 0 for k in before[d].elements()) - sum(k[3] or 0 for k in after[d].elements())) > 0.45]
    diff = differences(before, after, only=lambda d: d in past)
    if diff:
        raise Broken("past changed", " | ".join(diff[:4]))


def expect_edits_kept(before: dict, after: dict) -> None:
    """After a new computation, the days changed by the user keep their type, unless an interruption holds them."""
    old, new = days_of(before), days_of(after)
    held = after["plan"].get("interruption") or {}
    for d in before["overrides"]["days"]:
        if held and held["start"] <= d <= held["end"]:
            continue
        if d in new and d in after["overrides"]["days"]:
            a, b = main_of(old[d]) or {}, main_of(new[d]) or {}
            if a.get("kind") != b.get("kind"):
                raise Broken("edited day lost", f"{d}: {a.get('name')} -> {b.get('name')}")


def check_settings(act: dict, shown: tuple) -> None:
    if act.get("km") and abs((shown[3] or 0) - act["km"]) > 0.11:
        raise Broken("edit: distance", f"{act}: {shown[3]} km")
    if act.get("workout_id") and str(shown[1]).split(":")[0] != act["workout_id"].split(":")[0]:
        raise Broken("edit: workout", f"{act}: {shown[1]}")


# --- Actions --------------------------------------------------------------------------------------

def send(world: World, answer: dict) -> tuple[bool, str]:
    """Requests of the page; (accepted, reason of the refusal)."""
    if len(answer["requests"]) > 1:
        raise Broken("several requests", json.dumps(answer["requests"]))
    for r in answer["requests"]:
        out = world.saved(r["method"], r["suffix"], r.get("body"), ok=(200, 400, 409, 422))
        if world.status == 422:
            raise Broken("request not understood", f"{json.dumps(r)} -> {json.dumps(out)[:300]}")
        if world.status != 200:
            return False, str(out.get("detail"))
        world.plan = out
    return bool(answer["requests"]), ""


def do_page(world: World, act: dict, stats: Counter) -> bool:
    """Action made on the page; False if the page does not offer it."""
    before = world.plan
    old, days = content(before), days_of(before)
    answer = world.ask_page(act)
    if not answer["available"]:
        return False
    if answer.get("choices"):
        choices = [c for c in answer["choices"] if c != "Cancel"]
        act["choice"] = act["choice"] if act.get("choice") in choices else choices[act.get("pick", 0) % len(choices)]
        answer = world.ask_page(act)
    act.pop("pick", None)
    sent, refused = send(world, answer)
    if refused:
        stats[f"refused: {act['do']}: {refused.split(' : ')[-1]}"] += 1
        diff = differences(old, content(world.get()))
        if diff:
            raise Broken("refused but changed", " | ".join(diff))
        return True
    if not sent:
        stats[f"no request: {act['do']}: {' '.join(answer['messages'])}"] += 1
        return True
    new = content(world.plan)
    today = world.today.isoformat()
    kind = act["do"]
    if kind == "drag":
        check_drag(act, days, old, new, today)
    elif kind == "delete":
        gone = Counter(old[act["day"]])
        gone[sig(days[act["day"]]["sessions"][act["index"]])] -= 1
        expect("delete", old, new, {act["day"]: +gone})
    elif kind == "add":
        diff = new[act["day"]] - old[act["day"]]
        if (before["overrides"]["days"].get(act["day"]) or {}).get("kind") == "rest":  # its planned strength is back too
            diff = Counter({k: n for k, n in diff.items() if k[0] == act["kind"]}) or diff
        if old[act["day"]] - new[act["day"]] or sum(diff.values()) != 1 or next(iter(diff))[0] != act["kind"]:
            raise Broken("add", f"{act}: {text(old[act['day']])} -> {text(new[act['day']])}")
        expect("add: another day changed", old, new, {act["day"]: new[act["day"]]})
        check_settings(act, next(iter(diff)))
    elif kind == "edit" and not act.get("button"):
        check_edit(act, days, old, new, days_of(world.plan))
    elif kind == "swap":
        s, a = next((s, a) for s in days[act["day"]]["sessions"] for a in s.get("alternatives") or [] if a["name"] == act["name"])
        swapped = Counter(old[act["day"]])
        swapped[sig(s)] -= 1
        put = new[act["day"]] - +swapped  # distance announced to 0.4 km: computed again for this day
        if len(put) != 1 or next(iter(put))[2] != a["name"] or abs(next(iter(put))[3] - a["total_km"]) > 0.45:
            raise Broken("alternative", f"{act}: {text(old[act['day']])} -> {text(new[act['day']])}")
        expect("alternative", old, new, {act["day"]: +swapped + put})
    elif kind == "reset":
        data = world.plan["overrides"]
        if data["pattern"] or any(d >= today for part in ("days", "extra", "removed") for d in data[part]):
            raise Broken("reset", "changes left")
        expect_postponed_back(world, old, new)
    elif act.get("button") == "Restore the plan":
        planned = main_of(world.planned(act["day"]))
        shown = main_of(days_of(world.plan)[act["day"]])
        if not world.plan["overrides"]["pattern"] and (planned and sig(planned)) != (shown and sig(shown)):
            raise Broken("restore the plan", f"{act['day']}: planned {planned and planned['name']}, shown {shown and shown['name']}")
    elif kind == "pattern":
        expect_postponed_back(world, old, new)
    else:  # restore the strength, week: a new computation
        expect_past(old, new, world.today)
        if kind == "week" and act["field"] != "runs":
            expect_edits_kept(before, world.plan)
        if kind == "week":
            world.new_data = True
    return True


def expect_postponed_back(world: World, old: dict, new: dict) -> None:
    """Changes of the coming days dropped: a workout postponed comes back to its past day, nothing else changes there."""
    for d in (d for d in old if d < world.today.isoformat() and old[d] != new[d]):
        if (new[d] - old[d]) - Counter(sig(s) for s in world.planned(d)["sessions"]):  # only planned workouts come back
            raise Broken("past day after a reset", f"{d}: {text(old[d])} -> {text(new[d])}")


def check_drag(act: dict, days: dict, old: dict, new: dict, today: str) -> None:
    a, b = days[act["from"]], days[act["to"]]
    if act["what"] == "main":
        moved = main_of(a) or a["sessions"][0]
    elif act["what"] == "extra":
        moved = next(s for s in a["sessions"] if s.get("extra") == act["index"])
    else:
        moved = next(s for s in a["sessions"] if s["kind"] == {"strength": "S", "sport": "O"}[act["what"]] and s.get("extra") is None)
    other = main_of(b)
    if other and other["kind"] == "X":  # the cross-training of an interruption stays on its day
        other = None
    src, dst = Counter(old[act["from"]]), Counter(old[act["to"]])
    src[sig(moved)] -= 1
    dst[sig(moved)] += 1
    postponed = act["from"] < today <= act["to"]
    if act["what"] == "main" and other and act.get("choice") != "Add to this day":
        dst[sig(other)] -= 1
        if not postponed:
            src[sig(other)] += 1
    label = {"Add to this day": "add to a day", "Swap": "swap", "Replace": "postpone"}.get(act.get("choice"), "move")
    expect(f"drag: {label} ({act['what']})", old, new, {act["from"]: +src, act["to"]: +dst})


def check_edit(act: dict, days: dict, old: dict, new: dict, shown_days: dict) -> None:
    if act.get("kind") is None:
        expect("editor applied untouched", old, new, {})
        return
    shown = main_of(shown_days[act["day"]])
    extra_run = any(s.get("extra") is not None and s["kind"] not in ("S", "O") for s in days[act["day"]]["sessions"])
    if act["kind"] in ("rest", "S"):
        if shown and not extra_run and not (act["kind"] == "S" and shown["kind"] == "X"):  # strength joins the cross-training
            raise Broken("edit: type", f"{act}: {shown['name']} still there")
        if act["kind"] == "S" and not any(k[0] == "S" for k in new[act["day"]]):
            raise Broken("edit: type", f"{act}: no strength")
    elif not shown or shown["kind"] != act["kind"]:
        raise Broken("edit: type", f"{act}: {text(new[act['day']])}")
    else:
        check_settings(act, sig(shown))
    expect("edit: another day changed", old, new, {act["day"]: new[act["day"]]})


def do_other(world: World, act: dict, stats: Counter) -> bool:
    before = world.plan
    old = content(before)
    kind = act["do"]
    if kind == "sleep":
        world.move_clock(act["days"])
        world.plan = world.get()
        expect_edits_kept(before, world.plan)
        if world.plan["saved"]["version"]["id"] == before["saved"]["version"]["id"]:  # no automatic update (level of the day)
            new, edited = content(world.plan), before["overrides"]["days"]
            diff = differences(old, new, only=lambda d: not (d in edited and redrawn(old[d], new.get(d, Counter()))))
            if diff:
                raise Broken("days pass", " | ".join(diff[:4]))
    elif kind == "run":
        world.record_run(act["km"], act["km"] * 6)
        world.plan = world.get()
        expect_past(old, content(world.plan), world.today)
        expect_edits_kept(before, world.plan)
    elif kind == "refresh":
        world.plan = world.saved("POST", "/refresh")
        diff = differences(old, content(world.plan))
        if diff and not world.new_data:
            raise Broken("update without news", " | ".join(diff[:4]))
        expect_past(old, content(world.plan), world.today)
        expect_edits_kept(before, world.plan)
        world.new_data = False
    elif kind == "version":
        versions = world.saved("GET", "/versions")
        v = versions[act["back"] % len(versions)]
        world.plan = world.saved("POST", f"/versions/{v['id']}/restore")
        if v["id"] in world.seen:
            diff = differences(world.seen[v["id"]], content(world.plan))
            if diff:
                raise Broken("version restored differently", " | ".join(diff[:4]))
        world.new_data = True
    elif kind == "double":
        offered = before["double_threshold"]["eligible"] if act["on"] else [  # past day: no × on the page
            d for d in before["double_threshold"]["doubles"] if d >= world.today.isoformat()]
        if act["day"] not in offered:
            return False
        world.plan = world.saved("PUT", "/double-threshold", {"day": act["day"], "on": act["on"]}, ok=(200, 400))
        if world.status != 200:
            raise Broken("double threshold offered then refused", str(world.plan))
        expect_past(old, content(world.plan), world.today)
    elif kind == "set":
        world.plan = world.saved("PUT", act["path"], act["body"])
        expect_past(old, content(world.plan), world.today)
        expect_edits_kept(before, world.plan)
        world.new_data = True
    elif kind == "race":
        from app.goals.races import MAX_DISTANCE_KM  # imported once the data folder is set (see World)

        races = [e for e in world.call("GET", "/api/goals")["events"] if e["name"] == before["race"]["name"]]
        if not races:
            return False
        race = {k: races[0][k] for k in ("name", "distance_km", "target", "priority", "kind", "elevation_gain_m")}
        path = f"/api/goals/events/{races[0]['id']}"
        if act["gone"]:  # deleted, then another race takes its place in the calendar
            world.call("DELETE", path)
            world.call("POST", "/api/goals/events", {**race, "name": "Another race", "event_date": _day(20)})
        else:
            day = date.fromisoformat(races[0]["event_date"]) + timedelta(days=act["days"])
            if day <= world.today + timedelta(days=14) or race["distance_km"] * act["share"] > MAX_DISTANCE_KM:  # no plan beyond
                return False
            world.call("PUT", path, {**race, "event_date": day.isoformat(), "distance_km": race["distance_km"] * act["share"]})
            if not world.get()["saved"]["race_change"] and (act["days"] or act["share"] != 1):
                raise Broken("race changed without a word", f"{act}")
        world.plan = world.saved("POST", "/refresh")
        if act["gone"] and world.plan["race"]["name"] != before["race"]["name"]:
            raise Broken("plan of another race", f"{before['race']['name']} -> {world.plan['race']['name']}")
        if world.get()["saved"]["race_change"]:
            raise Broken("race not followed", str(world.get()["saved"]["race_change"]))
        expect_past(old, content(world.plan), world.today)
        expect_edits_kept(before, world.plan)
        world.new_data = True
    elif kind == "break":
        start = world.today + timedelta(days=act["after"])
        if act["length"]:
            world.call("PUT", "/api/plan/interruption", {"start": start.isoformat(), "end": (start + timedelta(days=act["length"])).isoformat(),
                                                         "cause": "illness", "allowed": ["bike"]})
        else:
            world.call("DELETE", "/api/plan/interruption")
        world.plan = world.saved("POST", "/refresh")
        if world.get()["saved"]["interruption_change"]:
            raise Broken("interruption not applied", str(world.get()["saved"]["interruption_change"]))
        expect_past(old, content(world.plan), world.today)
        world.new_data = True
    elif kind == "options":
        world.plan = world.saved("POST", "/update/options", act["body"])["plan"]
        expect_past(old, content(world.plan), world.today)
        expect_edits_kept(before, world.plan)
        world.new_data = True
    return True


PAGE_ACTS = ("drag", "edit", "add", "delete", "swap", "week", "pattern", "reset")


def play(world: World, act: dict, stats: Counter) -> bool:
    before = world.plan
    done = (do_page if act["do"] in PAGE_ACTS else do_other)(world, act, stats)
    if not done:
        return False
    stats[act["do"]] += 1
    if act.get("undo") and world.plan["saved"]["undo"] > before["saved"]["undo"]:
        world.plan = world.saved("POST", "/undo")
        diff = differences(content(before), content(world.plan))
        if diff:
            raise Broken("undo", " | ".join(diff[:4]))
        stats["undo"] += 1
    check_state(world.plan)
    again = world.get()
    diff = differences(content(world.plan), content(again))
    if diff:
        raise Broken("reload", " | ".join(diff[:4]))
    world.plan = again
    world.seen[again["saved"]["version"]["id"]] = content(again)
    return True


# --- Drawing actions, shortest failing list -------------------------------------------------------

def draw(world: World, rng: random.Random) -> dict:
    act = _draw(world, rng)
    if act["do"] in PAGE_ACTS and rng.random() < 0.15:
        act["undo"] = True  # the edit, then the Undo button: the plan is as before
    return act


def _draw(world: World, rng: random.Random) -> dict:
    plan, today = world.plan, world.today.isoformat()
    days = days_of(plan)
    monday = (world.today - timedelta(days=world.today.weekday())).isoformat()
    near = [d for d in days if monday <= d < (world.today + timedelta(days=24)).isoformat()] or list(days)[-14:]
    coming = [d for d in near if d >= today] or near
    weights = {"drag": 40, "edit": 14, "add": 8, "delete": 6, "swap": 12, "week": 4, "pattern": 1, "reset": 1, "sleep": 6,
               "run": 5, "refresh": 4, "version": 2, "double": 3, "set": 3, "options": 2,
               "race": 3 if plan["race"] else 0, "break": 2}
    kind = rng.choices(list(weights), list(weights.values()))[0]
    if kind == "drag":
        src = rng.choice([d for d in near if days[d]["sessions"]] or near)
        choices = [("main", None)] if main_of(days[src]) and main_of(days[src])["kind"] != "X" else []
        choices += [("extra", s["extra"]) for s in days[src]["sessions"] if s.get("extra") is not None]
        choices += [("strength", None) for s in days[src]["sessions"] if s["kind"] == "S" and s.get("extra") is None]
        choices += [("sport", None) for s in days[src]["sessions"] if s["kind"] == "O" and s.get("extra") is None]
        if not choices:  # rest, race or cross-training of an interruption: nothing to drag
            return {"do": "sleep", "days": 1}
        what, index = rng.choice(choices)
        close = [d for d in near if d != src and abs((date.fromisoformat(d) - date.fromisoformat(src)).days) <= 6]
        return {"do": "drag", "from": src, "what": what, "index": index, "to": rng.choice(close or near), "pick": rng.randrange(6)}
    if kind in ("edit", "add"):
        act = {"do": kind, "day": rng.choice(coming)}
        if kind == "edit" and rng.random() < 0.2:
            return act  # "Apply" on the editor as it opens
        if kind == "edit" and rng.random() < 0.15:
            return {**act, "button": rng.choice(["Restore the plan", "Restore the strength workout", "Restore the weekly sport"])}
        act["kind"] = rng.choice(["E", "Q", "L", "V", "S"] + (["T", "rest", "rest"] if kind == "edit" else ["O"]))
        if rng.random() < 0.5:
            if act["kind"] in ("E", "L"):
                act["km"] = rng.choice([6, 8.5, 14, 21])
            elif act["kind"] == "V":
                act["minutes"] = rng.choice([45, 90])
            elif act["kind"] == "Q" and world.library.get(plan["plan"]["goal"]):
                act["workout_id"] = rng.choice(world.library[plan["plan"]["goal"]])["id"]
        return act
    if kind == "delete":
        day = rng.choice(coming)
        return {"do": "delete", "day": day, "index": rng.randrange(max(1, len(days[day]["sessions"])))}
    if kind == "swap":
        offers = [(d, a["name"]) for d in coming for s in days[d]["sessions"] for a in s.get("alternatives") or []]
        day, name = rng.choice(offers or [(coming[0], "none")])
        return {"do": "swap", "day": day, "name": name}
    mondays = [w["monday"] for w in plan["plan"]["weeks"] if monday <= w["monday"]][:4] or [days_of(plan) and plan["plan"]["weeks"][-1]["monday"]]
    if kind == "week":
        field, value = rng.choice([("adjust", ""), ("adjust", "-1"), ("adjust", "2"), ("recovery", "1"), ("recovery", "0"),
                                   ("recovery", ""), ("runs", "3"), ("runs", "6")])
        return {"do": "week", "monday": rng.choice(mondays), "field": field, "value": value}
    if kind == "pattern":
        return {"do": "pattern", "monday": rng.choice(mondays)}
    if kind == "sleep":
        return {"do": "sleep", "days": rng.choice([1, 1, 1, 2, 5])}
    if kind == "run":
        planned = main_of(days[today]) if today in days else None
        return {"do": "run", "km": (planned or {}).get("total_km") or rng.choice([5.0, 9.0])}
    if kind == "version":
        return {"do": "version", "back": rng.randrange(1, 4)}
    if kind == "double":
        state = plan["double_threshold"]
        if state["doubles"] and rng.random() < 0.6:
            return {"do": "double", "day": rng.choice(state["doubles"]), "on": False}
        return {"do": "double", "day": rng.choice([d for d in state["eligible"] if d in near] or [today]), "on": True}
    if kind == "set":
        path, body = rng.choice([("/adjust", {"level": rng.randint(-2, 2)}), ("/quality", {"delta": rng.randint(-2, 1)}),
                                 ("/unwell", {"level": -1, "days": 5}), ("/unwell", {"level": 0}),
                                 ("/realign", {"action": rng.choice(["skip", "shift", "soft"])})])
        return {"do": "set", "path": path, "body": body}
    if kind == "race":
        return {"do": "race", "gone": rng.random() < 0.15, "days": rng.choice([-14, -7, -1, 0, 1, 7, 14, 21]), "share": rng.choice([1, 1, 1, 0.5, 2])}
    if kind == "break":
        return {"do": "break", "after": rng.choice([0, 1, 5]), "length": rng.choice([0, 3, 7, 14])}
    if kind == "options":
        return {"do": "options", "body": rng.choice([{"max_week_km": 35}, {"max_week_km": 0}, {"strength": False}, {"strength": True},
                                                     {"long_run": False}, {"long_run": True}, {"quality_delta": -1}, {"runs": 4}])}
    return {"do": kind}


def replay(world: World, name: str, acts: list[dict]) -> Broken | None:
    world.start(name)
    for act in acts:
        try:
            play(world, dict(act), Counter())
        except Broken as e:
            return e
    return None


def shorten(world: World, name: str, acts: list[dict], rule: str) -> tuple[list[dict], Broken | None]:
    """Fewest actions that still break the same rule."""
    error, size = None, max(1, len(acts) // 2)
    while size:
        i = 0
        while i < len(acts):
            fewer = acts[:i] + acts[i + size:]
            found = replay(world, name, fewer)
            if found and found.rule == rule:
                acts, error = fewer, found
            else:
                i += size
        size //= 2
    return acts, error


def run(world: World, name: str, seed: int, steps: int, stats: Counter, known: set[str]) -> dict | None:
    """One runner: None, or the broken rule with its shortest list of actions (the first time this rule breaks)."""
    rng = random.Random(f"{name}-{seed}")
    world.start(name)
    done: list[dict] = []
    while len(done) < steps:
        act = draw(world, rng)
        done.append(act)
        try:
            play(world, act, stats)
        except Broken as e:
            acts, error = (done, e) if e.rule in known else shorten(world, name, done, e.rule)
            known.add(e.rule)
            return {"plan": name, "seed": seed, "rule": e.rule, "detail": (error or e).detail, "acts": acts}
    return None


def worker(jobs: list[tuple[str, int]], steps: int) -> dict:
    world, stats, broken, known = World(), Counter(), [], set()
    try:
        for name, seed in jobs:
            found = run(world, name, seed, steps, stats, known)
            if found:
                broken.append(found)
    finally:
        world.page.stdin.close()
        world.page.wait(10)
        world.engine.dispose()
    return {"broken": broken, "stats": stats}


def worker_replay(cases: list[dict]) -> list[str | None]:
    """The broken rule of each list of actions, None when all its rules hold."""
    world = World()
    try:
        return [str(found) if (found := replay(world, c["plan"], c["acts"])) else None for c in cases]
    finally:
        world.page.stdin.close()
        world.page.wait(10)
        world.engine.dispose()


def start_worker(*args: str):
    """This module in a process of its own (temporary data folder, frozen clock, no account); its JSON answer."""
    folder = tempfile.mkdtemp(prefix=FOLDER_PREFIX)
    env = {**os.environ, "OPENSTRIDE_DATA_DIR": folder, "OPENSTRIDE_FROZEN_DATE": START.isoformat(), "PYTHONPATH": str(ROOT),
           "HR_MAX": "188", "HR_REST": "48", "VO2MAX_FACTOR": "1.0", "ACTIVITY_SOURCE": "strava", "ATHLETE_NAME": "",
           "ATHLETE_PHOTO_URL": "", "GARMIN_API_KEY": "", "STRAVA_CLIENT_ID": "", "STRAVA_CLIENT_SECRET": "", "PYTHONIOENCODING": "utf-8"}
    try:
        done = subprocess.run([sys.executable, "-W", "ignore", "-m", "tests.flows.robot", *args],
                              cwd=ROOT, env=env, capture_output=True, text=True, encoding="utf-8", timeout=1500)
        if done.returncode:
            raise RuntimeError(done.stderr[-3000:])
        return json.loads(done.stdout.strip().splitlines()[-1])
    finally:
        shutil.rmtree(folder, ignore_errors=True)


def run_all(seeds: range, steps: int, names=tuple(PLANS), processes: int = os.cpu_count() or 2) -> dict:
    jobs = [(n, s) for s in seeds for n in names]
    parts = [p for i in range(processes) if (p := jobs[i::processes])]
    with ThreadPoolExecutor(len(parts)) as pool:
        results = list(pool.map(lambda p: start_worker("--jobs", json.dumps(p), "--steps", str(steps)), parts))
    stats: Counter = Counter()
    for r in results:
        stats.update(r["stats"])
    return {"broken": [b for r in results for b in r["broken"]], "stats": stats}


def report(result: dict) -> str:
    """Broken rules, most frequent first, with the shortest example of each."""
    by_rule: dict[str, list[dict]] = {}
    for b in result["broken"]:
        by_rule.setdefault(b["rule"], []).append(b)
    out = []
    for rule, found in sorted(by_rule.items(), key=lambda x: -len(x[1])):
        b = min(found, key=lambda x: len(x["acts"]))
        out += [f"\n## {rule}: {len(found)} run(s) ({dict(Counter(x['plan'] for x in found))})", f"{b['plan']} seed {b['seed']}: {b['detail']}"]
        out += [f"   {json.dumps(a)}" for a in b["acts"]]
    return "\n".join(out)


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--seeds", type=int, default=20, help="runners per plan")
    p.add_argument("--first", type=int, default=0, help="first seed")
    p.add_argument("--steps", type=int, default=30, help="actions per runner")
    p.add_argument("--plan", choices=list(PLANS))
    p.add_argument("--jobs", help=argparse.SUPPRESS)
    p.add_argument("--replay", help=argparse.SUPPRESS)
    p.add_argument("--stats", action="store_true", help="also print how many actions were made and refused")
    args = p.parse_args()
    if args.replay:
        print(json.dumps(worker_replay(json.loads(args.replay))))
        return 0
    if args.jobs:
        print(json.dumps(worker([tuple(j) for j in json.loads(args.jobs)], args.steps)))
        return 0
    result = run_all(range(args.first, args.first + args.seeds), args.steps, (args.plan,) if args.plan else tuple(PLANS))
    print(report(result))
    if args.stats:
        print("\n".join(f"{n:6d}  {k}" for k, n in result["stats"].most_common()))
    print(f"\n{sum(n for k, n in result['stats'].items() if ':' not in k)} actions, {len(result['broken'])} runner(s) stopped by a broken rule")
    return 1 if result["broken"] else 0


if __name__ == "__main__":
    sys.exit(main())
