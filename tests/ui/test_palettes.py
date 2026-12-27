"""Colour sets of the themes (colors.js): colours used side by side stay apart, also for a colour-blind reader, and
readable on the cards."""

import itertools
import re

import pytest

from app.config import BASE_DIR

STATIC = BASE_DIR / "app" / "web" / "static"
SOURCE = (STATIC / "colors.js").read_text(encoding="utf-8")
STYLE = (STATIC / "style.css").read_text(encoding="utf-8")
MODES, SETS = SOURCE.split("const MODES = {")[1].split("const SETS = {")
THEMES = {m[1].strip('"'): m[2] for m in re.finditer(r'^  ("?[\w-]+"?): \{\n(.*?)^  \},', MODES, re.S | re.M)}
COLOURS = {m[1]: dict(re.findall(r'(\w+): "([^"]*)"', m[2])) for m in re.finditer(r'^  "([\w-]+)": \{(.*?)\},$', SETS, re.S | re.M)}
FAMILIES = {mode: (re.findall(r'palettes: "([\w-]+)"', body) or [mode])[0] for mode, body in THEMES.items()}
COMBINATIONS = [(mode, name) for mode, family in FAMILIES.items() for name, c in COLOURS.items() if c["mode"] == family]

# colour vision deficiencies, linear RGB (Machado 2009, full severity)
DEUTAN = ((.367322, .860646, -.227968), (.280085, .672501, .047413), (-.01182, .04294, .968881))
PROTAN = ((.152286, 1.052583, -.204868), (.114503, .786281, .099216), (-.003882, -.048116, 1.051998))

SPORTS = ("green", "blue", "violet")
# (colours, distance in normal vision, distance with a deficiency), OKLab × 100
PAIRS = [*((p, 15, 9) for p in itertools.combinations(SPORTS, 2)),
         (("blue", "amber"), 13, 7), (("amber", "red"), 14, 7), (("green", "amber"), 13, 7), (("violet", "amber"), 11, 7),
         *(((c, "red"), 13, 6) for c in SPORTS), *((("teal", c), 8, 4) for c in SPORTS)]


def linear(colour):
    """#rrggbb -> linear RGB."""
    parts = (int(colour[i:i + 2], 16) / 255 for i in (1, 3, 5))
    return [c / 12.92 if c <= .04045 else ((c + .055) / 1.055) ** 2.4 for c in parts]


def seen(rgb, matrix):
    """Linear RGB as seen with a deficiency."""
    return [min(1, max(0, sum(k * c for k, c in zip(row, rgb, strict=True)))) for row in matrix]


def oklab(rgb):
    """Linear RGB -> OKLab."""
    r, g, b = rgb
    x, y, z = ((.4122214708 * r + .5363325363 * g + .0514459929 * b) ** (1 / 3), (.2119034982 * r + .6806995451 * g + .1073969566 * b) ** (1 / 3),
               (.0883024619 * r + .2817188376 * g + .6299787005 * b) ** (1 / 3))
    return (.2104542553 * x + .793617785 * y - .0040720468 * z, 1.9779984951 * x - 2.428592205 * y + .4505937099 * z,
            .0259040371 * x + .7827717662 * y - .808675766 * z)


def distance(a, b, matrix=None):
    """Distance of two colours, OKLab × 100."""
    x, y = (oklab(seen(linear(c), matrix) if matrix else linear(c)) for c in (a, b))
    return 100 * sum((i - j) ** 2 for i, j in zip(x, y, strict=True)) ** .5


def contrast(a, b):
    """Contrast ratio of two colours (WCAG)."""
    x, y = sorted((sum(k * c for k, c in zip((.2126, .7152, .0722), linear(v), strict=True)) + .05 for v in (a, b)), reverse=True)
    return x / y


def surface(theme):
    """Card background of a theme."""
    return re.search(r'surface: "(#\w{6})"', THEMES[theme])[1]


def mix(colour, base, share):
    """CSS color-mix in sRGB, with the result rounded to bytes."""
    return "#" + "".join(f"{round(int(colour[i:i + 2], 16) * share + int(base[i:i + 2], 16) * (1 - share)):02x}" for i in (1, 3, 5))


def test_every_theme_and_set_is_read():
    """Five themes with independent colour preferences and four palettes each."""
    assert set(THEMES) == {"paper", "night", "dark", "liquid-light", "liquid-dark"}
    assert len({re.search(r'store: "([\w-]+)"', body)[1] for body in THEMES.values()}) == len(THEMES)
    for mode in THEMES:
        keys = [k for m, k in COMBINATIONS if m == mode]
        assert len(keys) == 4
    assert {c["mode"] for c in COLOURS.values()} == set(FAMILIES.values())


@pytest.mark.parametrize("name", COLOURS)
def test_colours_side_by_side_stay_apart(name):
    """Run, ride, hike, threshold, MAS and secondary colours: distinct in normal vision, deuteranopia and protanopia."""
    c = COLOURS[name]
    close = [(a, b, round(distance(c[a], c[b])), round(min(distance(c[a], c[b], m) for m in (DEUTAN, PROTAN))))
             for (a, b), normal, deficient in PAIRS
             if distance(c[a], c[b]) < normal or min(distance(c[a], c[b], m) for m in (DEUTAN, PROTAN)) < deficient]
    assert not close, close


@pytest.mark.parametrize("name", COLOURS)
def test_run_keeps_the_tint_of_the_palette(name):
    """Run / endurance has the tint of the accent, the colour shown first in the palette bubble: only lighter or darker."""
    (_, a, b), (_, c, d) = (oklab(linear(COLOURS[name][k])) for k in ("accent", "green"))
    assert 100 * ((a - c) ** 2 + (b - d) ** 2) ** .5 <= 4.5


@pytest.mark.parametrize("mode,name", COMBINATIONS)
def test_accent_and_data_colours_read_on_the_cards(mode, name):
    """Accent and selection labels keep 4.5:1 contrast. Data colours reach 2:1 on light cards and 3:1 on dark cards."""
    c = COLOURS[name]
    card = surface(mode)
    light = '"color-scheme": "light"' in THEMES[mode]
    assert contrast(c["accent"], card) >= 4.5 and contrast(c["accent"], c["onAccent"]) >= 4.5
    assert contrast(c["hover"], c["onAccent"]) >= 4.5
    ink = re.search(r'"--text": "(#\w{6})"', THEMES[mode])[1]
    share = int(re.search(r"--accent-text: .*?var\(--accent\) (\d+)%", STYLE)[1]) / 100
    tint = float(re.search(r"--accent-soft: .*?var\(--accent-rgb\), ([\d.]+)", STYLE)[1])
    assert contrast(mix(c["accent"], ink, share), mix(c["accent"], card, tint)) >= 4.5
    low = {k: round(contrast(c[k], card), 1) for k in (*SPORTS, "amber", "red", "teal") if contrast(c[k], card) < (2 if light else 3)}
    assert not low, low


@pytest.mark.parametrize("mode,name", COMBINATIONS)
def test_texts_in_a_data_colour_read_on_the_cards(mode, name):
    """Coloured labels keep at least 4.5:1 contrast on cards and on badges tinted with the same colour."""
    c, theme = COLOURS[name], THEMES[mode]
    ink, share = re.search(r'"--text": "(#\w{6})"', theme)[1], int(re.search(r'"--data-text-mix": "(\d+)%"', theme)[1]) / 100
    for k in (*SPORTS, "amber", "red", "teal"):
        text = mix(c[k], ink, share)
        assert contrast(text, surface(mode)) >= 4.5, k
        assert contrast(text, mix(c[k], surface(mode), .16)) >= 4.5, k


@pytest.mark.parametrize("theme", THEMES)
def test_texts_read_on_the_cards(theme):
    """Text, muted, faint and status texts: 4.5:1 at least on the cards."""
    names = ("text", "text-muted", "text-faint", "green-text", "amber-text", "red-text")
    low = {n: round(contrast(re.search(rf'"--{n}": "(#\w{{6}})"', THEMES[theme])[1], surface(theme)), 1) for n in names}
    assert all(v >= 4.5 for v in low.values()), low
