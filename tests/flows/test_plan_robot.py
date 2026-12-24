"""Plan tab used by a robot: every action goes through the code of the page and the server, rules checked after each one."""

import json
import shutil

import pytest

pytest.importorskip("sqlalchemy")
pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="needs Node.js")

from tests.flows import robot  # noqa: E402


def drag(src, to, what="main", index=None, choice=None):
    return {"do": "drag", "from": f"2026-{src}", "to": f"2026-{to}", "what": what, "index": index, "choice": choice}


def edit(day, kind=None, **settings):
    return {"do": "edit", "day": f"2026-{day}", **({"kind": kind} if kind else {}), **settings}


def add(day, kind, **settings):
    return {"do": "add", "day": f"2026-{day}", "kind": kind, **settings}


ADD, SWAP = "Add to this day", "Swap"

# Shortest lists of actions of the bugs the robot found: (what went wrong, plan, actions)
CASES = [
    ("workout swapped for an alternative, then moved: the planned one came back", "maintenance",
     [{"do": "swap", "day": "2026-12-15", "name": "2 × fartlek 5-3-1 (half / 10 km / 3000 m)"}, drag("12-15", "12-10")]),
    ("copy of a workout moved: the original left its day", "season", [add("12-16", "Q"), drag("12-16", "12-10", choice=ADD)]),
    ("copy of the long run changed when the original moved", "10k", [edit("12-12", "L"), drag("12-13", "12-14", choice=SWAP)]),
    ("added easy run changed distance in another week", "10k", [add("12-17", "E"), drag("12-17", "12-21")]),
    ("moved workout replaced by a ride: the planned one came back", "trail",
     [drag("12-24", "12-23"), drag("12-22", "12-23", choice=SWAP), edit("12-22", "V", minutes=45)]),
    ("moved workout replaced by rest in another week: it came back", "season", [drag("12-15", "12-12"), edit("12-12", "rest")]),
    ("extra workout deleted: it came back to its original day", "marathon",
     [drag("12-08", "12-13", choice=ADD), {"do": "delete", "day": "2026-12-13", "index": 1}]),
    ("editor opened and applied without a change: strength deleted", "marathon", [edit("12-21")]),
    ("workout postponed: strength of its day deleted", "marathon",
     [drag("12-06", "11-30"), drag("11-30", "12-03", choice="Replace")]),
    ("alternative of an extra long run replaced the workout of the day", "10k",
     [drag("12-01", "12-06", choice=ADD), {"do": "swap", "day": "2026-12-06", "name": "Hill sprints 8 × 10 s"}]),
    ("strength put in place of a run, then moved: duplicated", "season", [edit("12-17", "S"), drag("12-17", "12-13", "strength")]),
    ("strength moved, then another one asked on its day: nothing", "marathon",
     [drag("12-18", "12-22", "strength"), edit("12-18", "S")]),
    ("same workout placed on two days", "trail", [drag("12-06", "12-12"), drag("12-03", "12-02"), drag("12-02", "12-06")]),
    ("run dropped on a day of strength only: strength deleted", "marathon", [edit("12-20", "S"), drag("12-22", "12-20")]),
    ("run dropped on a day set to rest: its strength came back", "maintenance", [edit("12-09", "rest"), drag("12-13", "12-09")]),
    ("past day rewritten by a new computation", "half",
     [{"do": "sleep", "days": 2}, {"do": "sleep", "days": 1}, add("12-05", "L"), {"do": "sleep", "days": 1},
      {"do": "set", "path": "/unwell", "body": {"level": -1, "days": 5}}]),
    ("update right after the creation shortened the race week", "trail", [{"do": "refresh"}]),
    ("run dropped on a day of strength chosen by hand: the climbing circuit became another workout", "trail",
     [{"do": "options", "body": {"runs": 4}}, edit("12-22", "S"), drag("12-23", "12-22")]),
    ("strength added by hand: another circuit moved to an earlier week changed its version", "trail",
     [{"do": "week", "monday": "2026-11-30", "field": "runs", "value": "3"}, edit("12-26", "S"), drag("12-23", "12-20", "strength")]),
    ("strength added by hand: another circuit moved to a later week changed its version", "trail",
     [edit("12-26", "S"), drag("12-23", "12-30", "strength")]),
    ("run recorded on the first day of a break: its workout stays, as done", "trail",
     [{"do": "sleep", "days": 1}, {"do": "break", "after": 0, "length": 3}, {"do": "run", "km": 9.0}, {"do": "version", "back": 3},
      {"do": "refresh"}]),
    ("plan realigned, then race distance doubled: server error", "trail",
     [{"do": "set", "path": "/realign", "body": {"action": "shift"}}, {"do": "sleep", "days": 5},
      {"do": "race", "gone": False, "days": -7, "share": 2}]),
    ("restore the plan after a swap: the day stayed empty", "marathon",
     [drag("12-13", "12-08", choice=SWAP), edit("12-08", button="Restore the plan")]),
    ("workout added back to its original day, taken by another one: it disappeared", "10k",
     [drag("12-11", "12-08", choice=SWAP), drag("12-08", "12-11", choice=ADD)]),
    ("run moved or added before an injury was declared: still planned during the break", "trail",
     [drag("12-08", "12-11", choice=ADD), add("12-10", "L", km=21), {"do": "break", "after": 0, "length": 14},
      {"do": "break", "after": 0, "length": 0}]),
    ("run moved into an interruption: shown again once its day was past", "marathon",
     [drag("12-10", "12-07"), {"do": "break", "after": 5, "length": 7}, {"do": "sleep", "days": 1}, {"do": "sleep", "days": 5}]),
    ("workout postponed, then injury: back on its past day", "half",
     [drag("12-01", "12-03"), {"do": "break", "after": 1, "length": 7}]),
    ("layout applied to the following weeks, then injury: a run during the break", "half",
     [drag("12-06", "12-01"), {"do": "pattern", "monday": "2026-11-30"}, {"do": "break", "after": 0, "length": 14}]),
    ("easy run moved, then fewer runs a week: it changed when another workout moved", "marathon",
     [drag("12-17", "12-19", choice=ADD), {"do": "options", "body": {"runs": 4}}, drag("12-16", "12-12")]),
    ("other sport of every week moved for one week, then removed", "half",
     [drag("12-12", "12-07", "sport"), {"do": "delete", "day": "2026-12-07", "index": 0}, {"do": "refresh"}]),
    ("older version restored after the race changed distance: recomputed at once", "season",
     [{"do": "race", "gone": False, "days": 1, "share": 0.5}, {"do": "version", "back": 3}]),
    ("strength moved twice, a new one put on its day in between: the new one disappeared", "half",
     [drag("12-09", "12-07", "strength"), drag("12-07", "12-10", "extra", 0), {"do": "edit", "day": "2026-12-09", "kind": "S"},
      drag("12-10", "12-08", "extra", 0)]),
    ("workout moved, then deleted next to an extra run: it came back to its original day", "half",
     [drag("12-14", "12-20", choice=SWAP), drag("12-11", "12-14", choice=ADD), edit("12-20", "rest"), edit("12-14", "rest")]),
    ("ride dropped on the cross-training of an interruption: swap announced, nothing came back", "10k",
     [{"do": "break", "after": 1, "length": 7}, drag("12-13", "12-16", choice=SWAP), drag("12-13", "12-09")]),
    ("race of another distance: plan computed a second time at the next opening, with other distances", "season",
     [{"do": "sleep", "days": 5}, {"do": "race", "gone": False, "days": 0, "share": 2}]),
    ("race moved, then deleted and another one added: the plan did not follow, then followed the wrong race", "trail",
     [{"do": "race", "gone": False, "days": 7, "share": 1}, {"do": "race", "gone": True}]),
]


@pytest.fixture(scope="module")
def replayed():
    return robot.start_worker("--replay", json.dumps([{"plan": p, "acts": a} for _, p, a in CASES]))


@pytest.mark.parametrize("i", range(len(CASES)), ids=[c[0] for c in CASES])
def test_bug_does_not_come_back(replayed, i):
    """A list of actions that once lost, duplicated or changed a workout keeps every rule."""
    assert replayed[i] is None


def test_random_actions_keep_the_rules():
    """Six runners (road, season, trail, maintenance), 25 random actions each: moves, edits, updates, versions, days passing."""
    result = robot.run_all(range(1), 25, processes=3)
    assert not result["broken"], robot.report(result)
    assert result["stats"]["drag"] > 30
    assert min(result["stats"][act] for act in ("add", "edit", "swap")) > 3  # a button no longer found would skip them silently


def test_double_threshold_is_offered_only_where_it_is_accepted():
    """No double threshold offered in the quiet days before a C race."""
    assert robot.start_worker("--replay", json.dumps([
        {"plan": "season", "acts": [{"do": "double", "day": "2026-12-26", "on": True}]}])) == [None]


def test_robot_refuses_any_other_folder(tmp_path, monkeypatch):
    """The robot rewrites its database: it stops when the data folder is not a temporary one of its own."""
    monkeypatch.setattr("app.config.DATA_DIR", tmp_path)
    with pytest.raises(SystemExit, match="temporary folder"):
        robot.World()
