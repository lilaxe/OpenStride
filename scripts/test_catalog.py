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

# Families of the Help, in order: (title, what they guard, files: folder of tests/ or start of a file name of tests/plan)
FAMILIES = [
    ("Plan: volume and weeks", "weekly km, their rise, the days of the runs and of the strength",
     ("volume_ramp", "start_point", "load_balance", "goal_profile", "plan_generation", "forced_recovery", "effort_km",
      "week_layout", "strength_days", "other_sports")),
    ("Plan: quality workouts", "which workout, how much of it, its alternatives",
     ("dosing", "needs", "quality_matrix", "run_as_planned", "category_alternation", "alternatives", "double_threshold", "flow", "work_km",
      "render_cache")),
    ("Plan: trail, D+ and terrain", "D+ asked and placed, long efforts, climbing sessions, strength for the missing D+",
     ("trail_c", "dplus", "trail_e", "trail_g", "trail_l", "trail_s", "trail_t", "trail_v", "terrain", "load_channels", "shock",
      "urban", "case_replay", "terrain/")),
    ("Plan: season and races", "several races in a plan, spacing, B and C races, safety",
     ("chain", "double_peak", "season", "season/", "goals/")),
    ("Plan: maintenance and interruption", "plan without a race, break and return",
     ("maintenance", "interruption")),
    ("Plan: saved plans", "updates, versions, planned and done",
     ("saved", "regeneration", "update_stability", "version", "plan_settings", "tracking", "run_ahead", "moved_workouts", "follow", "print_page", "race_change", "keep_weeks",
      "flows/")),
    ("Tuning", "each parameter changes the plans it says, and only those", ("tuning",)),
    ("Random plans and reference plans", "360 random plans checked rule by rule, reference plans that must not move",
     ("crosscheck", "golden", "warnings")),
    ("Fitness", "level, paces, load, form, predictions", ("fitness/",)),
    ("Data", "sync, import, reset, map tiles, installation", ("sync/", "imports/", "reset/", "maps/", "install/")),
    ("Map", "way between two points, figures and time of a track, GPX files, place search, saved tracks", ("tracks/",)),
    ("Application", "every route answers, the interface loads, the 3D anatomy is whole, texts stay short, this Help is up to date",
     ("api/", "ai/", "architecture/", "strength/", "ui/", "scripts/", "")),
]


def collect_cases() -> Counter:
    """Number of cases per (file, function), from the pytest collection."""
    out = subprocess.run([sys.executable, "-m", "pytest", "--collect-only", "-q", "-n0", "-W", "ignore", "-p", "no:cacheprovider"],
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


def family_of(file: str) -> int:
    """Index of the family of a test file: its folder, or the longest matching start of its name in tests/plan."""
    parts = Path(file).parts
    name = parts[-1].removeprefix("test_") if parts[1] == "plan" else (f"{parts[1]}/" if len(parts) > 2 else "")
    found = [(len(k), i) for i, (_, _, keys) in enumerate(FAMILIES) for k in keys if (name.startswith(k) if k else not name)]
    if parts[1] == "plan" and "crosscheck" in name:  # trail_crosscheck, season_crosscheck
        return next(i for i, f in enumerate(FAMILIES) if "crosscheck" in f[2])
    if not found:
        raise SystemExit(f"{file}: add it to FAMILIES (scripts/test_catalog.py)")
    return max(found)[1]


def undocumented(cases: Counter) -> list[str]:
    return [f"{file}::{name}" for file in sorted({f for f, _ in cases}) for name, doc in describe(file)[1] if not doc]


def title_of(module: str) -> str:
    """Module description without version tags and code references: "Trail volume in hours: ..."."""
    return re.sub(r"\s*\((?:2\.0\.0|TS |ticket|app[./]|tests/|scripts/|see )[^)]*\)", "", module).rstrip(".")


def render(cases: Counter) -> str:
    esc = html.escape
    files = sorted({f for f, _ in cases})
    parts = [f'<p class="help-text"><strong>{sum(cases.values())} tests</strong> in {len(FAMILIES)} families. Open a family to read what it checks.</p>']
    for i, (title, guards, _) in enumerate(FAMILIES):
        mine = [f for f in files if family_of(f) == i]
        n = sum(v for (f, _), v in cases.items() if f in mine)
        body = []
        for f in mine:
            module, tests = describe(f)
            items = "".join(f'<li title="{esc(name)}">{esc(doc or "")}{f" <span>({cases[(f, name)]} cases)</span>" if cases[(f, name)] > 1 else ""}</li>'
                            for name, doc in tests)
            body.append(f'<h5 title="{esc(f)}">{esc(title_of(module))}</h5><ul class="help-list">{items}</ul>')
        parts.append(f'<details class="pp-more tests-family"><summary><strong>{esc(title)}</strong> <span>{n} tests &middot; {esc(guards)}</span></summary>'
                     f'{"".join(body)}</details>')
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
