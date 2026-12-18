"""Quality workouts compared on their work (km at the effort intensity), not on their total
(app/workouts/render.py work_km, app/plan/sessions.py WORK_SHARE / Rotation.pick)."""

from app.plan import sessions as ss
from app.workouts.library import LIBRARY_BY_ID as L
from app.workouts.render import render_workout


def test_work_km_ignores_warm_up_cool_down_and_recoveries():
    """8 x 1000 m holds 8 km of work, whatever the warm-up / cool-down length (light_warmup) and the recoveries."""
    full = render_workout(L["threshold-8x1000"], 50)
    light = render_workout(ss.light_warmup(L["threshold-8x1000"]), 50)
    assert full["work_km"] == light["work_km"] == 8.0
    assert full["total_km"] > light["total_km"] > full["work_km"]


def test_pick_compares_work_with_the_category_target():
    """The selection shows the work km against the work target of the workout's category."""
    w = ss.Rotation(alternate_categories=False).pick([L["threshold-2x15"]], 50.0, 10.0)
    sel = w["selection"]
    assert sel["metric"] == "Work km" and sel["value"] == w["work_km"]
    assert sel["target"] == round(10.0 * ss.WORK_SHARE["Threshold"], 1)


def test_category_shares_follow_the_library():
    """Each WORK_SHARE is the median work / total km of the library workouts of its category at VDOT 50 (the
    value Help > Plan stage 4 shows): within 2 points, so a library change that moves it fails here."""
    from statistics import median

    from app.workouts.library import LIBRARY

    for category, share in ss.WORK_SHARE.items():
        rendered = [render_workout(w, 50) for w in LIBRARY if w.get("category") == category]
        ratios = [r["work_km"] / r["total_km"] for r in rendered if r["total_km"]]
        assert ratios, category
        assert abs(median(ratios) - share) <= 0.02, (category, round(median(ratios), 3), share)
