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
(race_calendar.week_slots), applied after this layout.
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


def _quality_days(template: dict[int, str], chosen: list[int], taken: set[int]) -> list[int]:
    """Days of the quality workouts, in order: the chosen ones, then for each other one the free day least adjacent to the
    hard workouts already placed, the template's one on a tie."""
    template_q = {d for d, k in template.items() if k in QUALITY}
    n_q = sum(1 for k in template.values() if k in QUALITY)
    days = [d for d in chosen if d not in taken][:n_q]
    while len(days) < n_q:
        hard = {*taken, *days}
        days.append(min((d for d in range(7) if d not in hard),
                        key=lambda d: (((d - 1) % 7 in hard) + ((d + 1) % 7 in hard), d not in template_q, d)))
    return sorted(days)


def custom_template(template: dict[int, str], long_day: int | None = None,
                    quality_days: list[int] | None = None, easy_days: list[int] | None = None) -> dict[int, str]:
    """Reorganised template (day -> workout); unchanged without a choice."""
    quality_days = [d for d in (quality_days or []) if d != long_day]
    easy_days = easy_days or []
    if long_day is None and not quality_days and not easy_days:
        return template
    slots: dict[int, str] = {}
    own_long = next((d for d, k in template.items() if k == "L"), None)
    if own_long is not None:
        slots[own_long if long_day is None else long_day] = "L"
    # the 1st quality of the week is the main one
    slots.update(zip(_quality_days(template, quality_days, set(slots)), QUALITY, strict=False))
    for d in easy_days:  # easy runs on the chosen days (a day taken by a hard workout is skipped)
        if len(slots) < len(template) and d not in slots:
            slots[d] = "E"
    for _ in range(len(template) - len(slots)):  # the other easy runs spread one by one
        slots[max((d for d in range(7) if d not in slots), key=lambda d: _easy_score(d, slots))] = "E"
    return dict(sorted(slots.items()))


def adjacent_hard(template: dict[int, str]) -> list[tuple[int, int]]:
    """Pairs of consecutive days with two hard workouts (to warn, not forbid)."""
    return [(d, (d + 1) % 7) for d in range(7)
            if template.get(d) in HARD and template.get((d + 1) % 7) in HARD]
