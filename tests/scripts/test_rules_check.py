"""Rules of the interface: what the checker flags (scripts/rules_check.py)."""

import pytest

from scripts import rules_check as rc


@pytest.mark.parametrize(("name", "line", "rule"), [
    ("a.js", 'icon: "\\u{1F3C3}"', "line icon"),
    ("a.js", 'icon: "⚡"', "line icon"),
    ("a.css", "  color: #c98500;", "colour"),
    ("a.js", 'dot.style.background = "#ffbe55";', "colour"),
    ("a.js", 'el("p", "note", "Séance du jour")', "English"),
    ("index.html", '<p class="load-note">Estimate. <a class="help-go" href="#x">Why</a></p>', "bubble"),
    ("index.html", '<span class="info" tabindex="0">ⓘ</span>', "Help"),
])
def test_broken_rules_are_flagged(name, line, rule):
    """An emoji, a fixed colour, French, a note with a link and a bubble without Help are each reported once."""
    found = rc.broken_lines(name, [(3, line)])
    assert len(found) == 1 and rule in found[0][0] and found[0][1] == 3


@pytest.mark.parametrize(("name", "line"), [
    ("a.js", 'const pen = el("button", "wk-icon", "✎"); // ⚡ in a comment'),
    ("a.js", 'a.href = "#help-fuel";'),
    ("a.css", "  mask-image: linear-gradient(90deg, #000 80%, transparent);"),
    ("a.css", "  background: #fff; /* fixed: on the map tiles */"),
    ("colors.js", 'accent: "#3e5f42",'),
    ("a.js", 'title: "Léger VO2max"'),
    ("index.html", '<span class="info" data-help="help-fuel" tabindex="0">ⓘ</span>'),
])
def test_allowed_lines_are_not_flagged(name, line):
    """Plain signs, anchors, masks, colours with their reason, names of people and linked bubbles pass."""
    assert rc.broken_lines(name, [(1, line)]) == []


def test_lines_added_by_a_diff():
    """Only the added lines are read, with their number in the new file."""
    diff = "+++ b/app/web/static/a.js\n@@ -3 +3,2 @@\n-old\n+one\n+two\n@@ -9,0 +11 @@\n+three\n"
    assert rc.added(diff) == {"app/web/static/a.js": [(3, "one"), (4, "two"), (11, "three")]}


def test_help_and_changelog_go_with_the_interface():
    """A change of the interface without its Help or its CHANGELOG line is reported; one elsewhere is not."""
    assert len(rc.missing_docs({"app/web/static/a.js"})) == 2
    assert rc.missing_docs({"app/web/static/a.js", rc.PAGE, "CHANGELOG.md"}) == rc.missing_docs({"app/plan/x.py"}) == []


def test_whole_interface_follows_the_rules():
    """No line of the interface breaks a rule that can be read in the code."""
    assert [(name, *x) for name, lines in rc.whole_interface().items() for x in rc.broken_lines(name, lines)] == []
