"""Week layout chosen when creating the plan: long run day, quality workout days and easy run
days (0 = Monday … 6 = Sunday).

The template for the number of runs (generator.WEEK_TEMPLATES) gives the workouts of the week; they
are moved to the chosen days. Easy runs placed one by one on the day furthest from the
runs already placed (week seen as a loop), avoiding the day before the long run: with
few runs, they spread over the week; the remaining days are rest. Easy days chosen by the
user are used first (those taken by a hard workout are ignored, the missing ones are
placed as above). Quality not
chosen ("Auto"): free day least adjacent to hard workouts, the template's one on a tie.

Race weeks, test races and dated workouts keep their own rules
(generator.week_slots), applied after this layout.
"""

HARD = ("Q1", "Q2", "L")
QUALITY = ("Q1", "Q2")


def parse_days(text: str | None) -> list[int]:
    """"1,3" -> [1, 3]; ignores values outside 0-6 and duplicates."""
    out: list[int] = []
    for part in (text or "").split(","):
        part = part.strip()
        if part.isdigit() and 0 <= int(part) <= 6 and int(part) not in out:
            out.append(int(part))
    return out


def _gap(a: int, b: int) -> int:
    """Days apart on the week seen as a loop (Sunday -> Monday: 1)."""
    return min(abs(a - b), 7 - abs(a - b))


def _easy_score(d: int, slots: dict[int, str]) -> tuple:
    """Easy run: furthest from the runs already placed, then not the day before the long run."""
    spacing = min((_gap(d, r) for r in slots), default=7)
    return (spacing, slots.get((d + 1) % 7) != "L", -d)


def custom_template(template: dict[int, str], long_day: int | None = None,
                    quality_days: list[int] | None = None, easy_days: list[int] | None = None) -> dict[int, str]:
    """Reorganised template (day -> workout); unchanged without a choice."""
    quality_days = [d for d in (quality_days or []) if d != long_day]
    easy_days = easy_days or []
    if long_day is None and not quality_days and not easy_days:
        return template
    kinds = list(template.values())
    n_q = sum(1 for k in kinds if k in QUALITY)
    has_long = "L" in kinds

    slots: dict[int, str] = {}
    if has_long:
        slots[long_day if long_day is not None else next(d for d, k in template.items() if k == "L")] = "L"
    q_days = [d for d in quality_days if d not in slots][:n_q]
    # unchosen qualities: free day least adjacent to the hard workouts already placed, the
    # template's one on a tie
    template_q = {d for d, k in template.items() if k in QUALITY}
    while len(q_days) < n_q:
        taken = set(slots) | set(q_days)
        free = [d for d in range(7) if d not in taken]
        q_days.append(min(free, key=lambda d: (((d - 1) % 7 in taken) + ((d + 1) % 7 in taken),
                                               d not in template_q, d)))
    for d, k in zip(sorted(q_days), QUALITY, strict=False):  # the 1st of the week is the main one
        slots[d] = k

    for d in easy_days:  # easy runs on the chosen days (a day taken by a hard workout is skipped)
        if len(slots) < len(kinds) and d not in slots:
            slots[d] = "E"
    for _ in range(len(kinds) - len(slots)):  # the other easy runs spread one by one
        free = [d for d in range(7) if d not in slots]
        slots[max(free, key=lambda d: _easy_score(d, slots))] = "E"
    return dict(sorted(slots.items()))


def adjacent_hard(template: dict[int, str]) -> list[tuple[int, int]]:
    """Pairs of consecutive days with two hard workouts (to warn, not forbid)."""
    return [(d, (d + 1) % 7) for d in range(7)
            if template.get(d) in HARD and template.get((d + 1) % 7) in HARD]
