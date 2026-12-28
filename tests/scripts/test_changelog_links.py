"""Version links of CHANGELOG.md: GitHub compares two published tags only."""

import re

import pytest

from app.config import BASE_DIR

CHANGELOG = (BASE_DIR / "CHANGELOG.md").read_text(encoding="utf-8")


def test_every_version_in_brackets_is_compared_with_the_one_before():
    """Each version in brackets has its link, from the previous version in brackets; one never published on its own has
    neither (its link gave "page not found")."""
    versions = re.findall(r"^## \[([^\]]+)\]", CHANGELOG, re.M)
    links = dict(re.findall(r"^\[([^\]]+)\]: \S+/(?:compare|releases/tag)/(\S+)$", CHANGELOG, re.M))
    tags = ["HEAD" if v == "Unreleased" else f"v{v}" for v in versions]
    expected = [f"{older}...{newer}" for newer, older in zip(tags, tags[1:])] + tags[-1:]
    assert list(links.items()) == list(zip(versions, expected, strict=True))


def test_link_to_a_version_never_published_stops_the_publication():
    """The publishing script refuses a link naming a tag the public repository does not have."""
    publish = pytest.importorskip("scripts.publish_public", reason="publishing script, not in the public repository")
    text = "[1.2.0]: https://github.com/x/y/compare/v1.1.1...v1.2.0\n[1.0.0]: https://github.com/x/y/releases/tag/v1.0.0"
    assert publish.dead_links(text, {"v1.0.0", "v1.2.0"}) == ["/compare/v1.1.1...v1.2.0"]
    assert publish.dead_links(text, {"v1.0.0", "v1.1.1", "v1.2.0"}) == []


def test_readme_images_must_be_in_the_export(tmp_path, monkeypatch):
    """Keep both themes of a picture and standalone screenshots when trimming the public archive."""
    publish = pytest.importorskip("scripts.publish_public", reason="publishing script, not in the public repository")
    monkeypatch.setattr(publish, "forbidden_terms", lambda public: [])
    (tmp_path / "README.md").write_text(
        '<picture><source srcset="screen/dark.png"><img src="screen/light.png"></picture>\n![Plan](screen/plan.webp)',
        encoding="utf-8",
    )
    names = ["dark.png", "light.png", "plan.webp"]
    assert publish.scan(tmp_path) == [f"README.md: image absent from export (screen/{name})" for name in names]
    (tmp_path / "screen").mkdir()
    for name in names:
        (tmp_path / "screen" / name).touch()
    assert publish.scan(tmp_path) == []
