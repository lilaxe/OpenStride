# Shapes of the 3D anatomy

`body.bin` and `body.json` are made by `scripts/make_anatomy.py` from:

> BodyParts3D 3.0, © The Database Center for Life Science, licensed under
> [CC Attribution 4.0 International](https://creativecommons.org/licenses/by/4.0/).
> Source: https://dbarchive.biosciencedbc.jp/en/bodyparts3d/lic.html
> Files: https://dbarchive.biosciencedbc.jp/data/bodyparts3d/20110915/

Changes: 389 parts kept (right side and midline, the left side is mirrored when drawn), surfaces smoothed and
simplified, front of the sheath of the rectus abdominis opened, light, direction of the fibres and share of tendon
computed, patellar ligament and plantar fascia drawn, skin without genitals.

The nerves are not in BodyParts3D: OpenStride draws them (`scripts/make_nerves.py`), simplified courses.
