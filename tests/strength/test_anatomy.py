"""3D anatomy of the Strength tab: the cards (app/strength/anatomy/), the shapes (app/web/static/anatomy/) and the
window (anatomy.js) name the same structures."""

import json
import re
import shutil
import struct
import subprocess

import pytest

from app.config import BASE_DIR
from app.strength import anatomy, service
from app.strength.anatomy.french_names import FRENCH, FRENCH_GROUPS, FRENCH_MOVES

STATIC = BASE_DIR / "app" / "web" / "static"
CARDS = {"muscle": anatomy.MUSCLES, "tendon": anatomy.TENDONS, "bone": anatomy.BONES, "nerve": anatomy.NERVES}


@pytest.fixture(scope="module")
def shapes() -> dict:
    return json.loads((STATIC / "anatomy" / "body.json").read_text(encoding="utf-8"))


def test_each_card_has_its_shapes_and_each_shape_its_card(shapes):
    """A click on the body always opens a card, and a card always lights something."""
    drawn = {(p["kind"], p["key"], p["name"]) for p in shapes["parts"] if p["kind"] != "skin"}
    told = {(kind, c["key"], part) for kind, cards in CARDS.items() for c in cards for part in c["parts"]}
    assert drawn == told


def test_the_file_of_shapes_is_whole(shapes):
    """Size of body.bin as told by body.json, and parts that follow one another."""
    size = shapes["vertices"] * (6 + 2 + 2 + 4) + shapes["indices"] * 2
    assert (STATIC / "anatomy" / "body.bin").stat().st_size == size
    at = [0, 0]
    for p in shapes["parts"]:
        assert [p["v"][0], p["i"][0]] == at, p["name"]
        at = [at[0] + p["v"][1], at[1] + p["i"][1]]
    assert at == [shapes["vertices"], shapes["indices"]]


def test_cards_only_name_what_exists():
    """Groups, movements, bones, moments of the stride and muscles of the Strength tab named by a card exist."""
    keys = [c["key"] for cards in CARDS.values() for c in cards]
    assert len(keys) == len(set(keys))
    bones = {b["key"] for b in anatomy.BONES}
    stride = {s["key"] for s in anatomy.catalog()["stride"]}
    pickers = {m["key"] for m in service.catalog()["muscles"]}
    for m in anatomy.MUSCLES:
        assert m["group"] in anatomy.GROUPS, m["key"]
        assert m["moves"] and set(m["moves"]) <= set(anatomy.MOVES), m["key"]
        assert set(m["from_bones"]) | set(m["to_bones"]) <= bones, m["key"]
        assert set(m["stride"]) <= stride, m["key"]
        assert m["picker"] is None or m["picker"] in pickers, m["key"]
    assert all(set(t["bones"]) <= bones for t in anatomy.TENDONS)


def test_cards_are_complete_and_short():
    """Names in the three languages of the search, attachments, nerve, and a role that reads at a glance."""
    assert set(FRENCH) == {c["key"] for cards in CARDS.values() for c in cards}
    assert set(FRENCH_GROUPS) == set(anatomy.GROUPS) and set(FRENCH_MOVES) == set(anatomy.MOVES)
    for cards in CARDS.values():
        for c in cards:
            assert c["name"] and c["latin"] and FRENCH[c["key"]], c["key"]
            assert 5 <= len(c["mechanics"].split()) <= 45, c["key"]
            assert len((c["running"] or "").split()) <= 45, c["key"]
    assert all(m["origin"] and m["insertion"] and m["nerve"] for m in anatomy.MUSCLES)


def test_nerves_command_their_muscles():
    """The muscles of a nerve come from the cards of the muscles, and each nerve that moves something names some."""
    nerves = {n["key"]: n for n in anatomy.catalog()["nerves"]}
    assert set(nerves["femoral"]["muscles"]) >= {"rectus_femoris", "vastus_lateralis", "iliacus"} and "quadratus_femoris" not in nerves["femoral"]["muscles"]
    assert set(nerves["tibial"]["muscles"]) >= {"gastrocnemius", "soleus", "tibialis_posterior"} and "tibialis_anterior" in nerves["deep_fibular"]["muscles"]
    assert all(bool(n["muscles"]) == bool(n["named"]) for n in nerves.values())
    assert all(n["roots"] and (n["muscles"] or n["feels"] or n["key"] in ("spinal_cord", "brachial_plexus")) for n in nerves.values())


def test_nerves_run_inside_the_body(shapes):
    """The drawn nerves stay between the feet and the skull, on their side, and do not weigh on the drawing."""
    drawn = [p for p in shapes["parts"] if p["kind"] == "nerve"]
    assert sum(p["v"][1] for p in drawn) < 12000
    assert all(p["centre"][0] < 0 and p["mirror"] for p in drawn if p["key"] != "spinal_cord")


def test_opposite_movements_exist():
    """The "Opposite" button and the "Against" line only lead to movements of the list."""
    source = (STATIC / "anatomy.js").read_text(encoding="utf-8")
    pairs = re.findall(r"(\w+): \"(\w+)\"", source.split("const AN_OPPOSITE = {")[1].split("};")[0])
    assert pairs and {k for pair in pairs for k in pair} <= set(anatomy.MOVES)


def test_shapes_are_credited():
    """CC BY 4.0: source and licence beside the files, in the window and in the Help."""
    page = (STATIC / "index.html").read_text(encoding="utf-8")
    assert "CC BY 4.0" in json.loads((STATIC / "anatomy" / "body.json").read_text(encoding="utf-8"))["source"]
    assert "licensed under" in (STATIC / "anatomy" / "LICENSE.md").read_text(encoding="utf-8")
    window, sources = page.split('id="anatomy"')[1].split("</section>")[0], page.split('id="help-sources-section"')[1]
    assert "BodyParts3D" in window and "BodyParts3D" in sources


@pytest.mark.skipif(shutil.which("node") is None, reason="needs Node.js")
@pytest.mark.parametrize("typed, expected", [
    ("mollets", {"gastrocnemius", "soleus"}), ("ischios", {"biceps_femoris", "semitendinosus", "semimembranosus"}),
    ("Muscles de la cuisse", {"rectus_femoris", "biceps_femoris", "gracilis"}), ("semitendineux", {"semitendinosus"}),
    ("tendon d’Achille", {"calcaneal_tendon"}), ("orbiculaire de l'oeil", {"orbicularis_oculi"}), ("rotule", {"patella"}), ("péroné", {"fibula"}),
    ("os du pied", {"talus", "calcaneus", "toes"}), ("grands fessiers", {"gluteus_maximus"}), ("soleus", {"soleus"}), ("musculus soleus", {"soleus"}),
    ("omoplate", {"scapula"}), ("nerf sciatique", {"sciatic"}), ("canal carpien", {"median"}), ("muscles intercostaux", {"external_intercostals", "internal_intercostals"}), ("quadri", {"vastus_medialis"})])
def test_french_search(typed, expected):
    """Usual French words find their structures: plurals, accents, hyphens, small words, parts of the body."""
    assert expected <= set(_found(typed))


@pytest.mark.skipif(shutil.which("node") is None, reason="needs Node.js")
def test_search_is_precise():
    """A movement typed in French gives the muscles that make it, "os" only bones, an unknown word nothing."""
    data = anatomy.catalog()
    assert set(_found("flexion du genou")) == {m["key"] for m in data["muscles"] if "knee_flexion" in m["moves"]}
    assert set(_found("os")) == {b["key"] for b in data["bones"]}
    assert _found("guitare") == []


@pytest.mark.skipif(shutil.which("node") is None, reason="needs Node.js")
def test_search_of_an_exercise():
    """Exercises found by name (first), muscle, equipment or usual French words; nothing for an unknown word."""
    data = anatomy.catalog()
    script = [(STATIC / f).read_text(encoding="utf-8") for f in ("anatomy.js", "anatomy_motion.js")]
    search = script[0].split("// --- search")[1].split("// --- end of the search")[0].split("\n", 1)[1]
    find = re.search(r"function anFindExercises.*?\n}\n", script[1], re.S)[0]
    cards = [[c["key"], f"{c['name']} {c['latin']} {c['french']}"] for c in data["muscles"]]
    typed = ["bench", "mollets", "ischios", "fente", "gainage", "haltères", "pompes", "guitare"]
    code = f"""{search}\n{find}
      const an = {{ data: {json.dumps({"muscles": data["muscles"], "exercises": service.exercises()})}, cards: new Map({json.dumps(cards)}.map(([key, text]) => [key, {{ words: anWords(text) }}])) }};
      console.log(JSON.stringify({json.dumps(typed)}.map((t) => anFindExercises(t).map((ex) => ex.name))));"""
    done = subprocess.run(["node", "-"], input=code, capture_output=True, text=True, encoding="utf-8", timeout=30)
    assert done.returncode == 0, done.stderr[-1500:]
    found = dict(zip(typed, json.loads(done.stdout)))
    assert found["bench"][0].startswith("Bench")
    for word, part in {"mollets": "calf", "ischios": "nordic", "fente": "lunge", "gainage": "plank", "haltères": "goblet", "pompes": "push-up"}.items():
        assert any(part in name.lower() for name in found[word]), word
    assert found["guitare"] == []


def test_the_skin_is_neutral(shapes):
    """No genitals: between the thighs, the skin does not come further forward than the thighs."""
    skin = next(p for p in shapes["parts"] if p["kind"] == "skin")
    data = (STATIC / "anatomy" / "body.bin").read_bytes()
    points = [[low + c / 65535 * shapes["size"] for c, low in zip(struct.unpack_from("<3H", data, 6 * i), shapes["low"])]
              for i in range(skin["v"][0], sum(skin["v"]))]

    def front(near, far):
        return max(z for x, y, z in points if near <= abs(x) < far and 690 < y < 790)

    assert front(0, 35) < front(60, 110)


def _found(typed):
    """Keys found by the search of anatomy.js, run with Node.js on the names of the catalogue."""
    data = anatomy.catalog()
    cards = [{"key": c["key"], "text": f"{c['name']} {c['latin']} {c['french']}"} for kind in ("muscles", "tendons", "bones", "nerves") for c in data[kind]]
    search = (STATIC / "anatomy.js").read_text(encoding="utf-8").split("// --- search")[1].split("// --- end of the search")[0].split("\n", 1)[1]
    code = f"{search}\nconst cards = {json.dumps(cards)}.map((c) => ({{ ...c, words: anWords(c.text) }}));\nconsole.log(JSON.stringify(anFind(cards, {json.dumps(typed)}).map((c) => c.key)));"
    done = subprocess.run(["node", "-"], input=code, capture_output=True, text=True, encoding="utf-8", timeout=30)
    assert done.returncode == 0, done.stderr[-1500:]
    return json.loads(done.stdout)
