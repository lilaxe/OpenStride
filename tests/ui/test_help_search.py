"""Help search bar (help_search.js): French terms of Help > Language and word matching, run with Node.js."""

import json
import shutil
import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "app" / "web" / "static" / "help_search.js"
pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="needs Node.js")


def _run(expression):
    """Value of a JavaScript expression, the script being loaded without a page."""
    code = ("globalThis.document = { getElementById: () => null };\n" + SCRIPT.read_text(encoding="utf-8")
            + f"\nconsole.log(JSON.stringify({expression}));")
    done = subprocess.run(["node", "-"], input=code, capture_output=True, text=True, encoding="utf-8", timeout=30)
    assert done.returncode == 0, done.stderr[-1500:]
    return json.loads(done.stdout)


def test_french_term_also_searches_the_english_one():
    """A French term, with or without accents, also searches its English term; paired rows match piece by piece."""
    rows = json.dumps([["MAS (maximal aerobic speed)", "VMA (vitesse maximale aérobie)"],
                       ["Base / build / specific / taper", "Base / développement / spécifique / affûtage"]])
    assert _run(f"helpSearchQueries('VMA', helpSearchPairs({rows}))") == ["vma", "mas"]
    assert _run(f"helpSearchQueries('affutage', helpSearchPairs({rows}))") == ["affutage", "taper"]


def test_question_finds_the_closest_passage():
    """A whole question, in English or in French, finds the passage that shares its rare words; words such as "I am" do
    not count, and a question about nothing in the Help finds nothing."""
    entries = json.dumps([{"title": t, "titleNorm": t.lower(), "weight": 1, "leaves": [{"text": x, "norm": x}]} for t, x in (
        ("I am injured", "enter the start of the break"), ("Move a workout", "drag it onto another day"),
        ("Taper", "a workout is shorter before the race"), ("Zones", "time spent in each zone"))])
    pairs = json.dumps([["deplacer", "move"], ["seance", "workout"]])
    find = "helpSearchQuestion('%s', { entries: " + entries + ", pairs: " + pairs + " }).map((h) => h.entry.title)[0] || null"
    assert _run(find % "what if I am injured") == "I am injured"
    assert _run(find % "déplacer une séance") == "Move a workout"
    assert _run(find % "print on paper") is None


def test_search_matches_the_start_of_words():
    """A search matches the start of a word only, and special characters (D+) are taken literally."""
    assert _run("['mas 14', 'thomas'].map((t) => helpSearchRegexes('mas')[0].test(t))") == [True, False]
    assert _run("['weekly d+', 'weekly dd'].map((t) => helpSearchRegexes('d+')[0].test(t))") == [True, False]
