"""Finds the texts shown to the runner that are too long: Help, bubbles, interface strings, workout descriptions, CHANGELOG.

    python scripts/text_check.py            # texts added or changed since the last commit
    python scripts/text_check.py main       # since another commit or branch
    python scripts/text_check.py --all      # every text, longest first (existing texts included)

Limits in words, by kind of text, and growth of each section of Help (folded details left out). Exit code 1 when a new
text is over its limit or a section grows too much. Skill: concise-text.
"""

import argparse
import ast
import re
import subprocess
import sys
from html.parser import HTMLParser
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LIMITS = {"help paragraph": 30, "help bullet": 28, "table cell": 14, "bubble line": 16, "whole bubble": 70,
          "interface text": 35, "changelog entry": 22}
SECTION_GROWTH = 60  # words a section of Help may gain: beyond, shorten or fold something else
PAGE, CHANGELOG = "app/web/static/index.html", "CHANGELOG.md"
CODE = ("app/web/static/*.js", "app/plan/*.py", "app/workouts/*.py", "app/strength/*.py")
JS_STRINGS = re.compile(r'"(?:[^"\\\n]|\\.)*"(?:\s*\+\s*"(?:[^"\\\n]|\\.)*")*|`(?:[^`\\]|\\.)*`')
VOID = {"br", "img", "input", "hr", "meta", "link", "col", "source", "path", "circle", "line", "rect", "use"}


def words(text: str) -> int:
    return len(re.findall(r"[^\W_][\w'’.,-]*", text))


class _Page(HTMLParser):
    """Texts of the page by kind; the generated list of tests (Help › Tests) is left out."""

    def __init__(self):
        super().__init__()
        self.stack: list[list] = []  # [tag, kind, text]
        self.found: list[tuple[str, str]] = []

    def handle_starttag(self, tag, attrs):
        if tag in VOID:
            return
        attrs = dict(attrs)
        cls = (attrs.get("class") or "").split()
        kind = None
        if "info-bubble" in cls:
            kind = "whole bubble"
        elif any(c.startswith("ib-") for c in cls):
            kind = "bubble line"
        elif tag == "p":
            kind = "help paragraph"
        elif tag == "li" and "title" not in attrs:
            kind = "help bullet"
        elif tag == "td":
            kind = "table cell"
        self.stack.append([tag, kind, ""])

    def handle_data(self, data):
        for item in reversed(self.stack):
            item[2] += data
            if item[1] in ("whole bubble", "help paragraph", "help bullet", "table cell"):
                break  # a bubble inside a bullet is counted on its own

    def handle_endtag(self, tag):
        if tag in VOID:  # <path/> also calls this
            return
        while self.stack:
            name, kind, text = self.stack.pop()
            if kind and text.strip():
                self.found.append((kind, " ".join(text.split())))
            if name == tag:
                break


def page_texts(source: str) -> list[tuple[str, str]]:
    page = _Page()
    page.feed(source)
    return page.found


class _Sections(HTMLParser):
    """Words read when a section of Help is opened: bubbles, folded details and the list of tests left out."""

    def __init__(self):
        super().__init__()
        self.stack: list[tuple[str, str]] = []  # (tag, "section" / "hidden" / "title" / "")
        self.name, self.sizes = "", {}

    def handle_starttag(self, tag, attrs):
        if tag in VOID:
            return
        attrs = dict(attrs)
        cls = (attrs.get("class") or "").split()
        role = ""
        if tag == "details" and "help-section" in cls:
            role, self.name = "section", ""
        elif self._inside() and (tag == "details" or "info-bubble" in cls or (attrs.get("title") or "").startswith("test")):
            role = "hidden"
        elif tag == "summary" and self._inside():
            role = "title"
        self.stack.append((tag, role))

    def _inside(self) -> bool:
        return any(r == "section" for _, r in self.stack)

    def handle_data(self, data):
        roles = [r for _, r in self.stack]
        if "section" not in roles or "hidden" in roles:
            return
        if "title" in roles:
            self.name = self.name or " ".join(data.split())
        else:
            self.sizes[self.name] = self.sizes.get(self.name, 0) + words(data)

    def handle_endtag(self, tag):
        if tag in VOID:  # <path/> also calls this
            return
        while self.stack and self.stack.pop()[0] != tag:
            pass


def section_sizes(source: str) -> dict[str, int]:
    page = _Sections()
    page.feed(source)
    return page.sizes


def changelog_texts(source: str) -> list[tuple[str, str]]:
    """Entries of the Unreleased section."""
    part = source.split("## [Unreleased]")[-1].split("\n## [")[0]
    return [("changelog entry", " ".join(x.split())) for x in re.findall(r"^- (.+(?:\n  .+)*)", part, re.M)]


def code_texts(name: str, source: str) -> list[tuple[str, str]]:
    """Sentences written in the code: strings of JavaScript, strings of Python without the docstrings."""
    if name.endswith(".js"):
        found = [re.sub(r'"\s*\+\s*"', "", m)[1:-1] for m in JS_STRINGS.findall(source)]
    else:
        tree = ast.parse(source)
        docs = {id(n.value) for n in ast.walk(tree) if isinstance(n, ast.Expr)}
        parts = {id(v) for n in ast.walk(tree) if isinstance(n, ast.JoinedStr) for v in n.values}
        found = [n.value for n in ast.walk(tree) if isinstance(n, ast.Constant) and isinstance(n.value, str)
                 and id(n) not in docs | parts]
        found += ["".join(v.value if isinstance(v, ast.Constant) else "0" for v in n.values)
                  for n in ast.walk(tree) if isinstance(n, ast.JoinedStr)]
    return [("interface text", " ".join(re.sub(r"\$\{[^}]*\}", "0", x).split())) for x in found if "<" not in x and "=>" not in x and "data:" not in x and "#version" not in x
            and re.search(r"[A-Z0-9(].*[.:,]", x, re.S)]


def texts(read) -> set[tuple[str, str]]:
    """Every text, with `read(name)` giving a file of the version looked at ("" when it does not exist)."""
    found = page_texts(read(PAGE)) + changelog_texts(read(CHANGELOG))
    for pattern in CODE:
        for path in sorted(ROOT.glob(pattern)):
            name = path.relative_to(ROOT).as_posix()
            found += code_texts(name, read(name))
    return set(found)


def _now(name: str) -> str:
    return (ROOT / name).read_text(encoding="utf-8").replace("\r\n", "\n")


def _at(ref: str):
    def read(name: str) -> str:
        out = subprocess.run(["git", "show", f"{ref}:{name}"], cwd=ROOT, capture_output=True, check=False)
        return out.stdout.decode("utf-8").replace("\r\n", "\n") if out.returncode == 0 else ""
    return read


def too_long(found) -> list[tuple[int, str, str]]:
    """(words, kind, text) over the limit of their kind, the most excessive first."""
    over = [(words(t), kind, t) for kind, t in found if words(t) > LIMITS[kind]]
    return sorted(over, key=lambda x: -x[0] / LIMITS[x[1]])


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("ref", nargs="?", default="HEAD")
    parser.add_argument("--all", action="store_true")
    args = parser.parse_args()
    found = texts(_now)
    if not args.all:
        found -= texts(_at(args.ref))
    over = too_long(found)
    for n, kind, text in over:
        print(f"{n:4} words (limit {LIMITS[kind]}) {kind}: {text[:160]}{'…' if len(text) > 160 else ''}")
    now = section_sizes(_now(PAGE))
    before = now if args.all else section_sizes(_at(args.ref)(PAGE))
    grown = []
    for name, n in sorted(now.items(), key=lambda x: -x[1]):
        gain = n - before.get(name, n)
        if args.all or gain:
            print(f"Help › {name}: {n} words" + ("" if args.all else f" ({gain:+d})"))
        if gain > SECTION_GROWTH:
            grown.append(name)
    print(f"{len(over)} too long of {len(found)} texts" + ("" if args.all else f" new since {args.ref}"))
    return 1 if (over or grown) and not args.all else 0


if __name__ == "__main__":
    sys.exit(main())
