"""3D anatomy (Strength tab): cards of the muscles, tendons, ligaments, bones and main nerves of the human body.

The shapes are in app/web/static/anatomy/ (scripts/make_anatomy.py, from BodyParts3D); the cards name their parts.
One file per region: lower_limb.py, trunk.py, upper_limb.py, head_neck.py; tissues.py and nerves.py for the rest.
"""

from functools import lru_cache

from app.strength.anatomy.french_names import french_words
from app.strength.anatomy.head_neck import HEAD_NECK
from app.strength.anatomy.lower_limb import LOWER_LIMB
from app.strength.anatomy.nerves import NERVES, commands
from app.strength.anatomy.tissues import BONES, TENDONS
from app.strength.anatomy.trunk import TRUNK
from app.strength.anatomy.upper_limb import UPPER_LIMB

MUSCLES = LOWER_LIMB + TRUNK + UPPER_LIMB + HEAD_NECK

# key -> label, region (list of the window), data colour of the theme (--data-<colour>): neighbours never share one
GROUPS: dict[str, dict] = {
    "quads": {"label": "Front of the thigh", "region": "Lower limb", "color": "amber"},
    "hamstrings": {"label": "Hamstrings", "region": "Lower limb", "color": "blue"},
    "adductors": {"label": "Adductors", "region": "Lower limb", "color": "violet"},
    "glutes": {"label": "Buttock and hip rotators", "region": "Lower limb", "color": "red"},
    "hip_flexors": {"label": "Hip flexors", "region": "Lower limb", "color": "teal"},
    "calf": {"label": "Calf", "region": "Lower limb", "color": "green"},
    "shin": {"label": "Shin and side of the leg", "region": "Lower limb", "color": "red"},
    "foot": {"label": "Foot", "region": "Lower limb", "color": "violet"},
    "abdomen": {"label": "Abdomen", "region": "Trunk", "color": "green"},
    "back": {"label": "Deep back", "region": "Trunk", "color": "violet"},
    "breathing": {"label": "Breathing", "region": "Trunk", "color": "teal"},
    "pelvic_floor": {"label": "Pelvic floor", "region": "Trunk", "color": "amber"},
    "upper_back": {"label": "Upper back", "region": "Upper limb", "color": "blue"},
    "chest": {"label": "Chest", "region": "Upper limb", "color": "amber"},
    "shoulder": {"label": "Shoulder", "region": "Upper limb", "color": "teal"},
    "arm": {"label": "Arm", "region": "Upper limb", "color": "red"},
    "forearm": {"label": "Forearm", "region": "Upper limb", "color": "green"},
    "hand": {"label": "Hand", "region": "Upper limb", "color": "violet"},
    "neck": {"label": "Neck", "region": "Head and neck", "color": "red"},
    "head": {"label": "Head", "region": "Head and neck", "color": "teal"},
}

# movements: key -> (joint, label)
MOVES: dict[str, tuple[str, str]] = {
    "hip_flexion": ("Hip", "Flexion"),
    "hip_extension": ("Hip", "Extension"),
    "hip_abduction": ("Hip", "Abduction"),
    "hip_adduction": ("Hip", "Adduction"),
    "hip_medial_rotation": ("Hip", "Medial rotation"),
    "hip_lateral_rotation": ("Hip", "Lateral rotation"),
    "knee_extension": ("Knee", "Extension"),
    "knee_flexion": ("Knee", "Flexion"),
    "ankle_plantar_flexion": ("Ankle", "Plantar flexion"),
    "ankle_dorsiflexion": ("Ankle", "Dorsiflexion"),
    "foot_inversion": ("Foot", "Inversion"),
    "foot_eversion": ("Foot", "Eversion"),
    "arch_support": ("Foot", "Support of the arch"),
    "toe_flexion": ("Foot", "Toe flexion"),
    "toe_extension": ("Foot", "Toe extension"),
    "trunk_flexion": ("Trunk", "Flexion"),
    "trunk_extension": ("Trunk", "Extension"),
    "trunk_rotation": ("Trunk", "Rotation"),
    "trunk_side_bending": ("Trunk", "Side bending"),
    "abdominal_pressure": ("Trunk", "Abdominal pressure"),
    "pelvic_support": ("Trunk", "Support of the pelvic organs"),
    "breathing_in": ("Breathing", "Breathing in"),
    "breathing_out": ("Breathing", "Breathing out"),
    "scapula_elevation": ("Scapula", "Elevation"),
    "scapula_depression": ("Scapula", "Depression"),
    "scapula_retraction": ("Scapula", "Retraction"),
    "scapula_protraction": ("Scapula", "Protraction"),
    "scapula_upward_rotation": ("Scapula", "Upward rotation"),
    "shoulder_flexion": ("Shoulder", "Flexion"),
    "shoulder_extension": ("Shoulder", "Extension"),
    "shoulder_abduction": ("Shoulder", "Abduction"),
    "shoulder_adduction": ("Shoulder", "Adduction"),
    "shoulder_medial_rotation": ("Shoulder", "Medial rotation"),
    "shoulder_lateral_rotation": ("Shoulder", "Lateral rotation"),
    "elbow_flexion": ("Elbow", "Flexion"),
    "elbow_extension": ("Elbow", "Extension"),
    "forearm_pronation": ("Forearm", "Pronation"),
    "forearm_supination": ("Forearm", "Supination"),
    "wrist_flexion": ("Wrist and hand", "Wrist flexion"),
    "wrist_extension": ("Wrist and hand", "Wrist extension"),
    "finger_flexion": ("Wrist and hand", "Finger flexion"),
    "finger_extension": ("Wrist and hand", "Finger extension"),
    "thumb": ("Wrist and hand", "Thumb"),
    "neck_flexion": ("Neck", "Flexion"),
    "neck_extension": ("Neck", "Extension"),
    "neck_rotation": ("Neck", "Rotation"),
    "neck_side_bending": ("Neck", "Side bending"),
    "swallowing": ("Neck", "Swallowing"),
    "jaw_closing": ("Head", "Closing the jaw"),
    "jaw_opening": ("Head", "Opening the jaw"),
    "facial_expression": ("Head", "Facial expression"),
}

# moments of the running stride, in order
STRIDE: dict[str, str] = {
    "landing": "Landing",
    "push": "Push",
    "early_swing": "Early swing",
    "late_swing": "Late swing",
}


@lru_cache(maxsize=1)
def catalog() -> dict:
    """Everything the window needs besides the shapes. `french`: words of the search, not displayed."""
    def told(cards: list[dict], kind: str) -> list[dict]:
        return [{**c, "french": french_words(c, kind)} for c in cards]

    return {
        "groups": [{"key": k, **g} for k, g in GROUPS.items()],
        "moves": [{"key": k, "joint": joint, "label": label} for k, (joint, label) in MOVES.items()],
        "stride": [{"key": k, "label": label} for k, label in STRIDE.items()],
        "muscles": told(MUSCLES, "muscle"),
        "tendons": told(TENDONS, "tendon, ligament"),
        "bones": told(BONES, "os"),
        "nerves": [{**c, "muscles": commands(c, MUSCLES)} for c in told(NERVES, "nerf")],
    }
