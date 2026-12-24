"""Checks the rules of the interface on what changed since a commit: skill app-rules.

    python scripts/rules_check.py            # changes since the last commit
    python scripts/rules_check.py main       # since another commit or branch
    python scripts/rules_check.py --all      # the whole interface, older lines included

Exit code 1 when a rule is broken. What cannot be measured is listed in the skill.
"""

import argparse
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STATIC = "app/web/static/"
THIRD_PARTY = f":(exclude){STATIC}vendor"  # libraries copied unmodified
PAGE = STATIC + "index.html"
SERVER_TEXTS = ("app/plan", "app/workouts", "app/strength", "app/weather")  # texts written by the server

# pictographs drawn by the system in colour; plain signs (✓ ✎ ✕ ⚠ ⛶) follow the text and are left alone
EMOJI = re.compile("[\U0001F000-\U0001FAFF☀-☄☇-⚟⚡-⛵⛷-✄✈-✍✨-❋⭐⭕️]|\\\\u\\{?1F[0-9A-Fa-f]{3}|&#x1F")
FIXED_COLOUR = re.compile(r":[^;#]*#(?!0{3}\b)(?:[0-9a-fA-F]{6}|[0-9a-fA-F]{3})\b|[\"'`]#(?:[0-9a-fA-F]{6}|[0-9a-fA-F]{3})[\"'`]")  # #000: masks
FRENCH = re.compile(r"[éèêàçùôûœ]|\b(?:séance|allure|semaine|vous|avec|dans)\b", re.I)
NAMES = re.compile(r"Léger|Géoplateforme|Longuèvre|https?://\S+")
NOTE = re.compile(r'<(p|span) class="[^"]*(?:note|hint)[^"]*"[^>]*>(?=[^<]*\w[^<]*<a )', re.S)
INFO = re.compile(r'<span class="info"(?![^>]*data-help)[^>]*>')

# files where a rule does not apply: colours have their own file, French helps the search and the glossary
COLOUR_FILES = {"colors.js", "theme.js", "print.css", "map3d.js"}  # map3d.js: sky and relief of the map
FRENCH_FILES = {"help_search.js", "plan_pipeline.js", "index.html", "french_names.py", "french_search.py"}


def broken_lines(name: str, lines: list[tuple[int, str]]) -> list[tuple[str, int, str]]:
    """(rule, line number, text) of the lines that break a rule readable on one line."""
    short, out = Path(name).name, []
    script, style = name.endswith(".js"), name.endswith(".css")
    for n, line in lines:
        code = re.sub(r"(?<!:)//.*", "", line) if script else line
        if EMOJI.search(code):
            out.append(("line icon instead of an emoji (icons.js)", n, line))
        if (script or style) and short not in COLOUR_FILES and FIXED_COLOUR.search(code) and "/* fixed" not in line:
            out.append(("colour of the theme (colors.js), or the reason in a /* fixed: ... */ comment", n, line))
        if short not in FRENCH_FILES and FRENCH.search(NAMES.sub("", code)):
            out.append(("text in English", n, line))
        if short == "index.html":
            if NOTE.search(line):
                out.append(("explanation in an ⓘ bubble, not under the block", n, line))
            if INFO.search(line) and "coach-prompt-info" not in line:
                out.append(("ⓘ linked to its passage of the Help (data-help)", n, line))
    return out


def git(*args: str) -> str:
    return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, check=True).stdout.decode("utf-8", "replace")


def added(diff: str) -> dict[str, list[tuple[int, str]]]:
    """Lines added by a `git diff -U0`, by file."""
    out, name, n = {}, "", 0
    for line in diff.splitlines():
        if line.startswith("+++ "):
            name = line[6:].strip()
        elif line.startswith("@@"):
            n = int(re.search(r"\+(\d+)", line)[1])
        elif line.startswith("+"):
            out.setdefault(name, []).append((n, line[1:]))
            n += 1
    return out


def missing_docs(files: set[str]) -> list[str]:
    """Help and CHANGELOG go with a change of the interface."""
    if not any(f.startswith(STATIC) and f.endswith((".js", ".css", ".html")) for f in files):
        return []
    return [f"{doc}: not updated with the interface" for doc in (PAGE, "CHANGELOG.md") if doc not in files]


def numbered(path: Path) -> list[tuple[int, str]]:
    return list(enumerate(path.read_text(encoding="utf-8").splitlines(), 1)) if path.suffix in (".js", ".css", ".html", ".py") else []


def whole_interface() -> dict[str, list[tuple[int, str]]]:
    return {p.relative_to(ROOT).as_posix(): numbered(p)
            for p in sorted((ROOT / STATIC).iterdir()) if p.suffix in (".js", ".css", ".html")}


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("ref", nargs="?", default="HEAD")
    parser.add_argument("--all", action="store_true")
    args = parser.parse_args()
    if args.all:
        files, docs = whole_interface(), []
    else:
        files = added(git("diff", "-U0", args.ref, "--", STATIC, THIRD_PARTY, *SERVER_TEXTS))
        for new in git("ls-files", "--others", "--exclude-standard", "--", STATIC, THIRD_PARTY, *SERVER_TEXTS).splitlines():
            files[new] = numbered(ROOT / new)
        docs = missing_docs({*files, *git("diff", "--name-only", args.ref).splitlines()})
    failed = 0
    for name, lines in files.items():
        for rule, n, text in broken_lines(name, lines):
            failed += 1
            print(f"{name}:{n}  {rule}\n    {text.strip()[:150]}")
    for line in docs:
        failed += 1
        print(line)
    print(f"{failed} to look at in {'the whole interface' if args.all else f'the changes since {args.ref}'}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
