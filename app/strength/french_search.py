"""French words that find an exercise in the search of the 3D body (names shown stay in English)."""

# part of the English name -> words of the search
NAMES = {
    "squat": "accroupi flexion", "pistol": "pistolet", "lunge": "fente", "step-up": "montée marche", "step-down": "descente marche",
    "wall sit": "chaise mur", "hip thrust": "relevé bassin", "bridge": "pont", "clamshell": "coquillage huître",
    "plank": "planche gainage", "side plank": "latéral", "band walk": "marche latérale", "adduct": "adducteurs", "abduct": "abducteurs",
    "deadlift": "soulevé terre", "rdl": "soulevé terre roumain", "nordic": "nordique ischios", "calf": "mollet",
    "calves": "mollet", "raises": "relevé montée", "toe raises": "pointe pied", "balance": "équilibre", "jump": "saut pliométrie",
    "hops": "saut cheville", "bounding": "foulée bondissante pliométrie", "dead bug": "gainage insecte", "bird dog": "gainage quadrupédie",
    "curl-up": "enroulement abdos", "pallof": "gainage antirotation", "knee": "genou", "push-up": "pompes", "row": "tirage rowing",
    "pull-up": "tractions", "dips": "répulsions", "overhead press": "développé militaire", "carry": "marche chargée",
    "single-leg": "une jambe unilatéral", "one side": "unilatéral", "eccentric": "excentrique", "slow": "lent", "heavy": "lourd",
}
EQUIPMENT = {
    "none": "sans matériel poids du corps", "weights": "haltères barre charge", "bench": "banc", "band": "élastique bande",
    "pullup_bar": "barre fixe",
}


def words(ex: dict) -> str:
    """French words of an exercise: its name, then its equipment."""
    name = ex["name"].lower()
    return " ".join([*(french for part, french in NAMES.items() if part in name), *(EQUIPMENT[g] for g in ex["equipment"])])
