"""Cards of the tendons, ligaments and bones (3D anatomy, Strength tab).

`parts`: models of BodyParts3D (right side). The patellar ligament and the plantar fascia are missing there:
scripts/make_anatomy.py draws them between their bones.
"""

from app.strength.anatomy.card import tissue

TENDONS = [
    tissue(
        "calcaneal_tendon", "Calcaneal tendon (Achilles)", "Tendo calcaneus",
        kind="tendon", layer=2, parts=["right calcaneal tendon"], bones=["calcaneus"],
        mechanics="Strongest tendon of the body, shared by the gastrocnemius and the soleus. Its fibres twist by about "
                  "a quarter turn before the heel.",
        running="A spring: it stretches in the first half of the stance and returns most of this energy at the push. "
                "It adapts more slowly than the muscles, so the load must rise step by step.",
    ),
    tissue(
        "patellar_ligament", "Patellar ligament", "Ligamentum patellae",
        kind="tendon", parts=["patellar ligament (drawn)"], bones=["patella", "tibia"],
        mechanics="End of the quadriceps, from the patella to the tibia. The patella moves it away from the axis of the "
                  "knee, which gives the quadriceps a longer lever.",
        running="Heavily loaded in jumps and downhill.",
    ),
    tissue(
        "iliotibial_tract", "Iliotibial tract", "Tractus iliotibialis",
        kind="fascia", layer=1, parts=["right iliotibial tract"], bones=["hip", "tibia"],
        mechanics="Thick band of the fascia lata, tightened by the tensor fasciae latae and the gluteus maximus. It "
                  "holds the outer side of the hip and knee on one leg.",
        running="It presses on the lateral condyle when the knee is bent by about 30°, the angle of landing: site of "
                "the iliotibial band syndrome.",
    ),
    tissue(
        "plantar_fascia", "Plantar fascia", "Aponeurosis plantaris",
        kind="fascia", layer=1, parts=["plantar fascia (drawn)"], bones=["calcaneus", "toes"],
        mechanics="Bowstring of the arch, from the heel to the toes. When the toes lift, it winds around the heads of "
                  "the metatarsals and raises the arch (windlass effect).",
        running="Makes the foot rigid for the push. The arch as a whole stores and returns about 17% of the energy of a "
                "step.",
    ),
    tissue(
        "long_plantar_ligament", "Long plantar ligament", "Ligamentum plantare longum",
        kind="ligament", parts=["right long plantar ligament"], bones=["calcaneus", "cuboid", "metatarsals"],
        mechanics="Deep to the plantar muscles: it holds the lateral arch without any effort and covers the tendon of "
                  "the fibularis longus.",
    ),
    tissue(
        "inguinal_ligament", "Inguinal ligament", "Ligamentum inguinale",
        kind="ligament", parts=["right inguinal ligament"], bones=["hip"],
        mechanics="Lower edge of the external oblique, border between the abdomen and the thigh. The femoral nerve and "
                  "vessels pass under it.",
    ),
    tissue(
        "linea_alba", "Linea alba", "Linea alba",
        kind="fascia", parts=["linea alba"], bones=["sternum", "hip"], midline=True,
        mechanics="Seam where the abdominal muscles of both sides meet: one side pulls on the other through it.",
    ),
    tissue(
        "interosseous_leg", "Interosseous membrane (leg)", "Membrana interossea cruris",
        kind="ligament", parts=["interosseous membrane of right leg"], bones=["tibia", "fibula"],
        mechanics="Joins the tibia to the fibula and gives a wide attachment to the deep muscles of the leg.",
    ),
    tissue(
        "interosseous_forearm", "Interosseous membrane (forearm)", "Membrana interossea antebrachii",
        kind="ligament", parts=["interosseous membrane of right forearm"], bones=["radius", "ulna"],
        mechanics="Passes part of the load of the hand from the radius to the ulna.",
    ),
    tissue(
        "flexor_retinaculum", "Flexor retinaculum (wrist)", "Retinaculum musculorum flexorum manus",
        kind="ligament", layer=2, parts=["flexor retinaculum of right wrist"], bones=["hand"],
        mechanics="Roof of the carpal tunnel: it keeps the flexor tendons against the bones. The median nerve runs "
                  "under it.",
    ),
    tissue(
        "epicranial_aponeurosis", "Epicranial aponeurosis", "Galea aponeurotica",
        kind="fascia", layer=1, parts=["aponeurosis of epicranius"], bones=["skull"], midline=True,
        mechanics="Tendon sheet of the scalp, between the frontal and occipital bellies.",
    ),
]

_ORDINALS = ["first", "second", "third", "fourth", "fifth", "sixth", "seventh", "eighth", "ninth", "tenth",
             "eleventh", "twelfth"]
_FINGERS = ["index finger", "middle finger", "ring finger", "little finger"]
_TOES = ["second toe", "third toe", "fourth toe", "little toe"]

_PAIRED_SKULL = ["parietal bone", "temporal bone", "zygomatic bone", "maxilla", "nasal bone", "lacrimal bone",
                 "palatine bone", "inferior nasal concha"]
_UPPER_TEETH = [f"right upper {t} tooth" for t in (
    "central secondary incisor", "lateral secondary incisor", "secondary canine", "first secondary premolar",
    "second secondary premolar", "first secondary molar", "second secondary molar")]

BONES = [
    tissue(
        "skull", "Skull", "Cranium",
        kind="bone", midline=True,
        parts=["frontal bone", "occipital bone", "sphenoid bone", "ethmoid", "vomer"]
              + [f"right {b}" for b in _PAIRED_SKULL] + _UPPER_TEETH,
        mechanics="Weighs 4 to 5 kg with the brain and sits slightly forward of the spine: the muscles of the neck "
                  "balance it without a break.",
    ),
    tissue(
        "mandible", "Mandible", "Mandibula",
        kind="bone", midline=True,
        parts=["mandible"] + [t.replace("upper", "lower") for t in _UPPER_TEETH],
        mechanics="Only mobile bone of the skull. Its two joints turn, then slide forward to open the mouth.",
    ),
    tissue(
        "hyoid", "Hyoid bone", "Os hyoideum",
        kind="bone", parts=["hyoid bone", "thyroid cartilage"], midline=True,
        mechanics="Touches no other bone: muscles and ligaments hang it above the larynx.",
    ),
    tissue(
        "spine", "Vertebral column", "Columna vertebralis",
        kind="bone", midline=True,
        parts=["atlas", "axis"] + [f"{o} cervical vertebra" for o in _ORDINALS[2:7]]
              + [f"{o} thoracic vertebra" for o in _ORDINALS] + [f"{o} lumbar vertebra" for o in _ORDINALS[:5]]
              + ["intervertebral disk of axis"]
              + [f"intervertebral disk of {o} cervical vertebra" for o in _ORDINALS[2:7]]
              + [f"intervertebral disk of {o} thoracic vertebra" for o in _ORDINALS]
              + [f"intervertebral disk of {o} lumbar vertebra" for o in _ORDINALS[:5]],
        mechanics="24 vertebrae in four curves with the sacrum. The curves and the disks work as a spring; the lumbar "
                  "vertebrae, lowest and largest, carry the most.",
        running="Each stride turns the chest against the pelvis: most of this rotation comes from the thoracic part.",
    ),
    tissue(
        "sacrum", "Sacrum", "Os sacrum",
        kind="bone", parts=["sacrum"], midline=True,
        mechanics="Five fused vertebrae wedged between the hip bones: it passes the weight of the trunk to the legs.",
    ),
    tissue(
        "ribs", "Ribs and costal cartilages", "Costae, cartilagines costales",
        kind="bone",
        parts=[f"right {o} rib" for o in _ORDINALS] + [f"right {o} costal cartilage" for o in _ORDINALS[:7]]
              + ["right costal cartilage"],
        mechanics="Twelve pairs. Elastic cartilages let them rise and widen the chest at each breath.",
    ),
    tissue(
        "sternum", "Sternum", "Sternum",
        kind="bone", parts=["manubrium", "body of sternum", "xiphoid process"], midline=True,
        mechanics="Front keystone of the chest; the clavicles hang the arms from it.",
    ),
    tissue(
        "clavicle", "Clavicle", "Clavicula",
        kind="bone", parts=["right clavicle"],
        mechanics="Strut that keeps the shoulder away from the chest: the only bony link between the arm and the trunk.",
    ),
    tissue(
        "scapula", "Scapula", "Scapula",
        kind="bone", parts=["right scapula"],
        mechanics="Slides on the ribs, held by muscles alone. For two degrees of the shoulder joint, it turns by about "
                  "one.",
    ),
    tissue(
        "humerus", "Humerus", "Humerus",
        kind="bone", parts=["right humerus"],
        mechanics="Its large head rests on a socket much smaller than itself: a very mobile joint, held by the rotator "
                  "cuff.",
    ),
    tissue(
        "radius", "Radius", "Radius",
        kind="bone", parts=["right radius"],
        mechanics="Turns around the ulna to orient the hand, and carries most of its load at the wrist.",
    ),
    tissue(
        "ulna", "Ulna", "Ulna",
        kind="bone", parts=["right ulna"],
        mechanics="Fixed axis of the forearm: its hook grips the humerus and makes the elbow a hinge.",
    ),
    tissue(
        "hand", "Bones of the hand", "Ossa manus",
        kind="bone",
        parts=[f"right {b}" for b in ("scaphoid", "lunate", "triquetral", "pisiform", "trapezium", "trapezoid",
                                      "capitate", "hamate")]
              + [f"right {o} metacarpal bone" for o in _ORDINALS[:5]]
              + ["proximal phalanx of right thumb", "distal phalanx of right thumb"]
              + [f"{p} phalanx of right {f}" for f in _FINGERS for p in ("proximal", "middle", "distal")],
        mechanics="27 bones: 8 in the wrist, 5 metacarpals, 14 phalanges.",
    ),
    tissue(
        "hip", "Hip bone", "Os coxae",
        kind="bone", parts=["right hip bone"],
        mechanics="Ilium, ischium and pubis fused at the socket of the hip. The pelvis passes the load from the spine "
                  "to the femurs and gives their attachment to the large muscles of the thigh.",
        running="Drops slightly on the side of the swinging leg at each stance.",
    ),
    tissue(
        "femur", "Femur", "Femur, os femoris",
        kind="bone", parts=["right femur"],
        mechanics="Longest and strongest bone. Its neck sets the shaft away from the hip, which gives the gluteal "
                  "muscles a lever.",
        running="Takes several times the body weight at each stance, mostly from the pull of the muscles.",
    ),
    tissue(
        "patella", "Patella", "Patella",
        kind="bone", parts=["right patella"],
        mechanics="Largest sesamoid bone, inside the tendon of the quadriceps: a pulley that lengthens its lever.",
        running="Its pressure on the femur rises as the knee bends under load: downhill, stairs, long strides.",
    ),
    tissue(
        "tibia", "Tibia", "Tibia",
        kind="bone", parts=["right tibia"],
        mechanics="Carries nearly the whole weight of the leg. Its inner face lies just under the skin.",
        running="Bone rebuilds under load, more slowly than the muscles gain strength: too fast a rise in volume leads "
                "to stress fractures here first.",
    ),
    tissue(
        "fibula", "Fibula", "Fibula",
        kind="bone", parts=["right fibula"],
        mechanics="Carries little weight: it holds the outer side of the ankle and gives attachment to the muscles.",
    ),
    tissue(
        "talus", "Talus", "Talus",
        kind="bone", parts=["right talus"],
        mechanics="Joins the leg to the foot. No muscle attaches to it: ligaments and the shape of the bones hold it.",
    ),
    tissue(
        "calcaneus", "Calcaneus", "Calcaneus",
        kind="bone", parts=["right calcaneus"],
        mechanics="Heel bone and lever of the calf: the calcaneal tendon pulls on its back end.",
    ),
    tissue(
        "navicular", "Navicular", "Os naviculare",
        kind="bone", parts=["navicular bone of right foot"],
        mechanics="Top of the medial arch. The tibialis posterior holds it up.",
        running="Poorly supplied with blood in its centre: its stress fracture is rare but slow to heal.",
    ),
    tissue(
        "cuboid", "Cuboid", "Os cuboideum",
        kind="bone", parts=["right cuboid bone"],
        mechanics="Keystone of the lateral arch, with a groove for the tendon of the fibularis longus.",
    ),
    tissue(
        "cuneiforms", "Cuneiforms", "Ossa cuneiformia",
        kind="bone",
        parts=["right medial cuneiform bone", "right intermediate cuneiform bone", "right lateral cuneiform bone"],
        mechanics="Three wedges that form the transverse arch of the foot.",
    ),
    tissue(
        "metatarsals", "Metatarsals", "Ossa metatarsi",
        kind="bone", parts=[f"right {o} metatarsal bone" for o in _ORDINALS[:5]] + ["sesamoid bone of right foot"],
        mechanics="Five rays of the forefoot. The first is thick and mobile; the second, long and fixed, bends the most "
                  "under load.",
        running="Shafts of the second and third: frequent site of stress fracture after a rapid change of volume or "
                "shoes.",
    ),
    tissue(
        "toes", "Phalanges of the toes", "Ossa digitorum pedis",
        kind="bone",
        parts=["proximal phalanx of right big toe", "distal phalanx of right big toe"]
              + [f"{p} phalanx of right {t}" for t in _TOES for p in ("proximal", "middle", "distal")],
        mechanics="Two in the great toe, three in the others. The last support before the foot leaves the ground.",
        running="The great toe bends far upwards at the push, which tightens the plantar fascia.",
    ),
]
