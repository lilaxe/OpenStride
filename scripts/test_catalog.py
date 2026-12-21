"""Catalogue of the automated tests, written into Help > Tests (app/web/static/index.html).

Every test function needs a one-line docstring (its description in the Help); the number of cases of a
parametrised test comes from the pytest collection. After adding or changing a test:

    .venv/Scripts/python scripts/test_catalog.py          # rewrites the catalogue in the Help
    .venv/Scripts/python scripts/test_catalog.py --check  # exit 1 if the Help is out of date

tests/test_help_catalog.py fails when the Help is out of date or a test has no description."""

import ast
import html
import re
import subprocess
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
INDEX = ROOT / "app" / "web" / "static" / "index.html"
CROSSCHECK = "tests/plan/test_crosscheck.py"

# Test folder -> (area title, what the area guards, how its tests run)
AREAS = {
    "plan": ("Plan generation", "the plan pipeline: volume, needs, dosing, assembly, warnings, and the crosscheck of 360 random plans",
             "pure functions and generated plans, no database"),
    "fitness": ("Fitness computations", "level, paces, load, form, predictions",
                "formulas, then a seeded temporary database (12 weeks of runs and one reference race)"),
    "api": ("Routes", "every HTTP route of the application: status, effect of the writes, structure of the responses",
            "one seeded temporary database, network disabled, source not configured"),
    "sync": ("Sync", "Garmin and Strava sync under quota errors, interruption and resume", "temporary database, simulated source"),
    "imports": ("Import", "activity files (.gpx, .tcx, .zip, .gz) stored like synced activities, kept by a sync, never counted twice",
                "temporary database, generated files"),
    "reset": ("Reset", "the Reset button empties private/ except the backup, the demo database and .gitkeep; "
              "a file still in use is deleted at the next start", "temporary folder"),
    "maps": ("Map tiles", "tiles of the 3D map layers: disk cache, second attempt, blank or missing tiles replaced by the fallback layer",
             "temporary folder, simulated tile servers"),
    "architecture": ("Architecture", "no import cycle between the files or the folders of app/", "reads the source files"),
    "ui": ("Interface", "scroll smoothness of the longest page, and that every JavaScript file parses", "headless Chrome or Edge (scroll test), Node.js (syntax test); skipped without them"),
    "": ("Documentation", "this Help section against the tests", "reads the test files and the Help"),
}


def collect_cases() -> Counter:
    """Number of cases per (file, function), from the pytest collection."""
    out = subprocess.run([sys.executable, "-m", "pytest", "--collect-only", "-q", "-W", "ignore", "-p", "no:cacheprovider"],
                         cwd=ROOT, capture_output=True, text=True, encoding="utf-8", check=True).stdout
    cases: Counter = Counter()
    for line in out.splitlines():
        if "::" in line:
            file, name = line.split("::", 1)
            cases[(file, re.split(r"[\[ ]", name)[0])] += 1
    return cases


def describe(file: str) -> tuple[str, list[tuple[str, str | None]]]:
    """Module description (first paragraph) and (test name, docstring) in file order."""
    tree = ast.parse((ROOT / file).read_text(encoding="utf-8"))
    module = " ".join((ast.get_docstring(tree) or "").split("\n\n")[0].split())
    tests = [(n.name, ast.get_docstring(n)) for n in tree.body if isinstance(n, ast.FunctionDef) and n.name.startswith("test_")]
    return module, tests


def area_of(file: str) -> str:
    parts = Path(file).parts
    return parts[1] if len(parts) > 2 else ""


def undocumented(cases: Counter) -> list[str]:
    return [f"{file}::{name}" for file in sorted({f for f, _ in cases}) for name, doc in describe(file)[1] if not doc]


def render(cases: Counter) -> str:
    esc = html.escape
    files = sorted({f for f, _ in cases})
    total = sum(cases.values())
    parts = [f'<p class="help-text"><strong>{total} tests</strong> in {len(files)} files, in {len(AREAS)} areas. '
             f'Written by <code>scripts/test_catalog.py</code> from the test files: each test has a one-line description, '
             f'and the Help is checked against the tests by <code>tests/test_help_catalog.py</code>.</p>']
    rows = []
    for key, (title, guards, how) in AREAS.items():
        n = sum(v for (f, _), v in cases.items() if area_of(f) == key)
        rows.append(f"<tr><td>{esc(title)}</td><td>{n}</td><td>{esc(guards)}; {esc(how)}</td></tr>")
    parts.append('<table class="info-table tests-table"><thead><tr><th>Area</th><th>Tests</th><th>Guards; how it runs</th></tr></thead>'
                 f"<tbody>{''.join(rows)}</tbody></table>")
    for key, (title, _, _) in AREAS.items():
        area_files = [f for f in files if area_of(f) == key]
        parts.append(f'<h4 class="help-sub tests-area">{esc(title)}</h4>')
        for f in area_files:
            module, tests = describe(f)
            n = sum(v for (ff, _), v in cases.items() if ff == f)
            parts.append(f'<p class="help-text"><strong><code>{esc(f)}</code></strong> &middot; {n} {"test" if n == 1 else "tests"}'
                         f"{' &middot; ' + esc(module) if module else ''}</p>")
            body = "".join(f"<tr><td><code>{esc(name)}</code></td><td>{cases[(f, name)]}</td><td>{esc(doc or '')}</td></tr>"
                           for name, doc in tests)
            parts.append('<table class="info-table tests-table"><thead><tr><th>Test</th><th>Cases</th><th>Checks</th></tr></thead>'
                         f"<tbody>{body}</tbody></table>")
    return "\n      ".join(parts)


def apply(text: str, cases: Counter) -> str:
    """The Help text with its catalogue and the totals of Help > Tests > Plan crosscheck refreshed."""
    total, crosscheck = sum(cases.values()), sum(v for (f, _), v in cases.items() if f == CROSSCHECK)
    text, n = re.subn(r"(<!-- tests-catalog:start -->\n      ).*?(<!-- tests-catalog:end -->)",
                      lambda m: m.group(1) + render(cases) + "\n      " + m.group(2), text, flags=re.S)
    assert n == 1, "markers tests-catalog:start / end missing in index.html"
    for name, value in (("tests-crosscheck", crosscheck), ("tests-total", total), ("tests-other", total - crosscheck)):
        text, n = re.subn(rf"(<!--{name}-->).*?(<!--/{name}-->)", rf"\g<1>{value}\g<2>", text)
        assert n >= 1, f"marker {name} missing in index.html"
    return text


def main() -> int:
    cases = collect_cases()
    missing = undocumented(cases)
    if missing:
        print("tests without a docstring:", *missing, sep="\n  ")
        return 1
    raw = INDEX.read_text(encoding="utf-8")
    new = apply(raw.replace("\r\n", "\n"), cases)
    if "--check" in sys.argv:
        print("Help up to date" if new == raw.replace("\r\n", "\n") else "Help out of date: run scripts/test_catalog.py")
        return 0 if new == raw.replace("\r\n", "\n") else 1
    if "\r\n" in raw:
        new = new.replace("\n", "\r\n")
    INDEX.write_bytes(new.encode("utf-8"))
    print(f"{sum(cases.values())} tests written into Help > Tests")
    return 0


if __name__ == "__main__":
    sys.exit(main())
