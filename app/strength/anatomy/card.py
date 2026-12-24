"""One card of the 3D anatomy: its fields, in one place."""


def muscle(
    key: str,
    name: str,
    latin: str,
    *,
    group: str,
    layer: int,
    parts: list[str],
    moves: list[str],
    origin: str,
    insertion: str,
    nerve: str,
    mechanics: str,
    running: str = "",
    from_bones: list[str],
    to_bones: list[str],
    fibres: tuple[float, float] | None = None,
    stride: list[str] | None = None,
    picker: str | None = None,
    midline: bool = False,
    sheet: bool = False,
) -> dict:
    """Card of a muscle.

    `parts`: names of its models in BodyParts3D (right side; `midline`: one model for both sides).
    `layer`: 1 superficial, 2 middle, 3 deep.
    `fibres`: fibre length (cm), cross-section (cm²). `picker`: muscle of the Strength tab that covers it.
    `sheet`: thin layer in the skin, drawn as a veil so that it does not hide the muscles below.
    """
    return {
        "key": key, "name": name, "latin": latin, "group": group, "layer": layer, "parts": parts,
        "moves": moves, "origin": origin, "insertion": insertion, "nerve": nerve, "mechanics": mechanics,
        "running": running, "from_bones": from_bones, "to_bones": to_bones,
        "fibres": {"length_cm": fibres[0], "area_cm2": fibres[1]} if fibres else None,
        "stride": stride or [], "picker": picker, "midline": midline, "sheet": sheet,
    }


def tissue(key: str, name: str, latin: str, *, kind: str, parts: list[str], mechanics: str,
           running: str = "", bones: list[str] | None = None, midline: bool = False, layer: int = 3) -> dict:
    """Card of a tendon, ligament or fascia (`kind`), or of a bone. `layer`: as for a muscle."""
    return {"key": key, "name": name, "latin": latin, "kind": kind, "parts": parts,
            "mechanics": mechanics, "running": running, "bones": bones or [], "midline": midline, "layer": layer}
