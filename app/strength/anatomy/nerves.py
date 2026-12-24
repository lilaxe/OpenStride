"""Main nerves of the 3D anatomy, drawn by scripts/make_nerves.py: roots, what they command and feel, where they suffer in
running.

Courses, roots and muscles: StatPearls (brachial plexus NBK531473, sciatic nerve statpearls.com/point-of-care/28770). Nerves
squeezed in runners: Clinics in Sports Medicine 2015 (PubMed 26409596). Reflex of the soleus: PubMed 8871224.
"""

from app.strength.anatomy.card import tissue


def nerve(key: str, name: str, latin: str, *, roots: str, feels: str = "", named: tuple[str, ...] = (), mechanics: str, running: str = "",
          midline: bool = False) -> dict:
    """Card of a nerve. `named`: words that tell it in the `nerve` field of a muscle, which gives the muscles it commands."""
    card = tissue(key, name, latin, kind="nerve", parts=[f"{key} (drawn)"], mechanics=mechanics, running=running, midline=midline)
    return {**card, "roots": roots, "feels": feels, "named": list(named)}


NERVES = [
    nerve(
        "spinal_cord", "Spinal cord and cauda equina", "Medulla spinalis, cauda equina", roots="C1 to S5", midline=True,
        mechanics="Runs in the canal of the spine down to the first lumbar vertebrae. Below, only the roots go on: the cauda "
                  "equina. Each pair of roots leaves between two vertebrae.",
        running="The stretch reflex of the calf passes here: in walking, the soleus answers 42 ms after it is stretched.",
    ),
    nerve(
        "brachial_plexus", "Brachial plexus", "Plexus brachialis", roots="C5 to T1",
        mechanics="Five roots of the neck that join, then part into the nerves of the arm, under the clavicle.",
        running="Straps of a heavy pack press on it: tingling in the arm or the hand.",
    ),
    nerve(
        "axillary", "Axillary nerve", "Nervus axillaris", roots="C5 to C6", named=("axillary nerve",), feels="Outer side of the shoulder",
        mechanics="Goes around the neck of the humerus: exposed when the shoulder is dislocated.",
    ),
    nerve(
        "musculocutaneous", "Musculocutaneous nerve", "Nervus musculocutaneus", roots="C5 to C7", named=("musculocutaneous nerve",),
        feels="Outer side of the forearm",
        mechanics="Crosses the coracobrachialis, then runs between the biceps and the brachialis: it bends the elbow.",
    ),
    nerve(
        "median", "Median nerve", "Nervus medianus", roots="C5 to T1", named=("median nerve", "anterior interosseous nerve"),
        feels="Palm side of the thumb, index and middle fingers",
        mechanics="Bends the wrist and the fingers and opposes the thumb. At the wrist it shares a narrow tunnel with nine tendons.",
    ),
    nerve(
        "ulnar", "Ulnar nerve", "Nervus ulnaris", roots="C8 to T1", named=("ulnar nerve",), feels="Little finger and half of the ring finger",
        mechanics="Passes under the skin behind the elbow, then commands most of the small muscles of the hand.",
        running="Long hours on handlebars or poles press on it at the wrist: the last two fingers go numb.",
    ),
    nerve(
        "radial", "Radial nerve", "Nervus radialis", roots="C5 to T1", named=("radial nerve", "posterior interosseous nerve"), feels="Back of the hand, thumb side",
        mechanics="Winds around the back of the humerus. It extends the elbow, the wrist and the fingers.",
    ),
    nerve(
        "femoral", "Femoral nerve", "Nervus femoralis", roots="L2 to L4", named=("femoral nerve",), feels="Front of the thigh",
        mechanics="Comes out along the psoas, passes under the inguinal ligament and fans out in the quadriceps.",
        running="It commands the quadriceps, which brakes each landing, downhill above all.",
    ),
    nerve(
        "saphenous", "Saphenous nerve", "Nervus saphenus", roots="L3 to L4", feels="Inner side of the leg and of the foot",
        mechanics="Longest branch of the femoral nerve. It only feels: no muscle depends on it.",
        running="Irritated on the inner side of the knee, it can pass for a joint pain.",
    ),
    nerve(
        "obturator", "Obturator nerve", "Nervus obturatorius", roots="L2 to L4", named=("obturator nerve",), feels="Inner side of the thigh",
        mechanics="Leaves the pelvis by the obturator foramen and commands the adductors.",
    ),
    nerve(
        "lateral_femoral_cutaneous", "Lateral femoral cutaneous nerve", "Nervus cutaneus femoris lateralis", roots="L2 to L3",
        feels="Outer side of the thigh",
        mechanics="Passes at the front corner of the pelvis, near the end of the inguinal ligament. It only feels.",
        running="A tight belt or waist pack can press on it: burning or numb skin on the outer thigh.",
    ),
    nerve(
        "sciatic", "Sciatic nerve", "Nervus ischiadicus", roots="L4 to S3", named=("sciatic nerve",), feels="With its branches: back of the leg and the foot",
        mechanics="Thickest nerve of the body. It leaves the pelvis under the piriformis, runs under the hamstrings and parts above "
                  "the knee into the tibial and the common fibular nerves.",
        running="Pain down the back of the thigh can come from a root in the back, from the piriformis or from the top of the "
                "hamstrings.",
    ),
    nerve(
        "tibial", "Tibial nerve", "Nervus tibialis", roots="L4 to S3", named=("tibial nerve",), feels="Heel and sole, by its branches",
        mechanics="Goes down behind the knee, under the soleus, then behind the inner ankle in the tarsal tunnel. It commands the "
                  "calf: the push.",
        running="Squeezed in the tarsal tunnel, it burns or tingles under the foot.",
    ),
    nerve(
        "plantar", "Plantar nerves", "Nervi plantares medialis et lateralis", roots="S1 to S3", named=("plantar nerve",), feels="Sole of the foot and toes",
        mechanics="The two ends of the tibial nerve. They command the small muscles that hold the arch.",
        running="The medial one can be squeezed under the arch (jogger's foot); a branch of the lateral one gives a heel pain often "
                "taken for a plantar fasciitis.",
    ),
    nerve(
        "common_fibular", "Common fibular nerve", "Nervus fibularis communis", roots="L4 to S2", feels="Upper outer side of the leg",
        mechanics="Turns around the neck of the fibula, just under the skin, then parts into a deep and a superficial branch.",
        running="A blow, a tight strap or long crossed legs press on it there. The foot then drops and slaps the ground.",
    ),
    nerve(
        "deep_fibular", "Deep fibular nerve", "Nervus fibularis profundus", roots="L4 to S1", named=("deep fibular nerve",), feels="Between the first two toes",
        mechanics="Runs on the front of the leg with the tibialis anterior. It lifts the foot and the toes.",
        running="Laces too tight on the instep press on it: tingling between the first two toes.",
    ),
    nerve(
        "superficial_fibular", "Superficial fibular nerve", "Nervus fibularis superficialis", roots="L4 to S1", named=("superficial fibular nerve",),
        feels="Lower leg and top of the foot",
        mechanics="Commands the fibularis muscles, which hold the outer ankle, then comes out under the skin in the lower third of "
                  "the leg.",
        running="It can be squeezed where it comes out: pain on the top of the foot, in effort.",
    ),
    nerve(
        "sural", "Sural nerve", "Nervus suralis", roots="S1 to S2", feels="Outer side of the ankle and of the foot",
        mechanics="Runs under the skin of the calf, beside the Achilles tendon. It only feels.",
        running="Stretched by an ankle sprain, it can stay sensitive.",
    ),
]


def commands(card: dict, muscles: list[dict]) -> list[str]:
    """Keys of the muscles a nerve commands."""
    return [m["key"] for m in muscles if any(words in m["nerve"].lower() for words in card["named"])]
