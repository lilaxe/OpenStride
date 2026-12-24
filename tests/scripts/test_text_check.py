"""Length of the texts shown to the runner: what the checker reads and flags (scripts/text_check.py)."""

from scripts import text_check as tc


def test_page_texts_by_kind():
    """A bubble inside a bullet is counted on its own, icons do not cut the reading, generated tests are left out."""
    page = ('<li>Short rule <svg><path/></svg><span class="info-bubble"><span class="ib-row">One line</span></span> here</li>'
            '<li title="test_x">generated</li><td>8 min</td>')
    assert tc.page_texts(page) == [("bubble line", "One line"), ("whole bubble", "One line"), ("help bullet", "Short rule here"),
                                   ("table cell", "8 min")]


def test_long_texts_are_flagged_worst_first():
    """A text over the limit of its kind is reported, the most excessive first; one at the limit is not."""
    limit = tc.LIMITS["changelog entry"]
    found = [("changelog entry", "w " * limit), ("changelog entry", "w " * (limit + 1)), ("changelog entry", "w " * 60)]
    assert [n for n, _, _ in tc.too_long(found)] == [60, limit + 1]


def test_strings_of_the_code():
    """Joined strings count as one text, docstrings and identifiers as none."""
    assert tc.code_texts("a.js", 'x = "One sentence, " + "then two."; y = "plan-row";') == [("interface text", "One sentence, then two.")]
    assert tc.code_texts("a.py", '"""Doc, long."""\nx = ("One, "\n     "two.")\n') == [("interface text", "One, two.")]


def test_section_size_leaves_out_what_is_folded():
    """Words of a section of Help: folded details and bubbles are not read at first sight."""
    page = ('<details class="help-section"><summary>Load</summary><p>Two words</p><details><summary>More</summary><p>a b c</p>'
            '</details><span class="info-bubble">hidden</span></details><p>outside</p>')
    assert tc.section_sizes(page) == {"Load": 2}


def test_unreleased_changelog_is_short():
    """The entries of the next version stay one short line each."""
    assert not tc.too_long(tc.changelog_texts(tc._now(tc.CHANGELOG)))
