"""fitness/laps: effort laps, reps split by the watch's auto lap, comparison with the plan."""

from app.fitness.laps import compare, rep_groups


def _lap(duration_s, distance_m, avg_hr=None, intensity=None):
    return {"duration_s": duration_s, "distance_m": distance_m, "speed_ms": distance_m / duration_s,
            "avg_hr": avg_hr, "intensity": intensity}


# 3 x 8 min at threshold with a 1 km auto lap: each rep falls on 2 or 3 laps
SPLIT_RUN = [
    _lap(284, 1000, 108), _lap(287, 1000, 118), _lap(212, 738, 122),  # warm-up
    _lap(224, 1000, 145), _lap(226, 1000, 154), _lap(29, 124, 154),  # rep 1
    _lap(180, 591, 133),  # recovery
    _lap(226, 1000, 151), _lap(230, 1000, 155), _lap(25, 110, 156),  # rep 2
    _lap(180, 580, 134),  # recovery
    _lap(227, 1000, 150), _lap(157, 691, 162),  # rep 3
    _lap(295, 1000, 127), _lap(288, 1000, 135), _lap(60, 188, 131),  # cool-down
]
THRESHOLD_REP = {"label": "Thresh.", "intensity": "threshold", "distance_m": None, "duration_s": 480,
                 "pace_fast_s": 224, "pace_slow_s": 229}


def test_reps_split_by_auto_lap_are_merged():
    """Consecutive effort laps following an auto lap form one rep."""
    assert rep_groups(SPLIT_RUN) == [[3, 4, 5], [7, 8, 9], [11, 12]]


def test_split_rep_is_judged_on_its_total():
    """The verdict of a split rep uses the pace of the whole rep, given on its last lap."""
    laps, summary = compare(SPLIT_RUN, [THRESHOLD_REP] * 3)
    assert summary["done"] == 3 and summary["matched"] == 3 and summary["ok"] == 3
    assert [lap.get("rep") for lap in laps[3:6]] == [1, 1, 1]
    total = laps[5]["rep_total"]
    assert total["duration_s"] == 479 and total["distance_m"] == 2124
    assert total["status"] == "ok" and "status" not in laps[5]
    assert all(lap["effort"] for lap in laps[3:6]) and not laps[6]["effort"]


def test_separate_one_km_reps_stay_separate():
    """1 km reps separated by a recovery lap are distinct reps, judged lap by lap."""
    rep, rec = _lap(200, 1000, 160), _lap(120, 300, 130)
    laps = [_lap(300, 1000), rep, rec, rep, rec, rep, _lap(300, 1000)]
    out, summary = compare(laps, [{**THRESHOLD_REP, "pace_fast_s": 198, "pace_slow_s": 202}] * 3)
    assert rep_groups(laps) == [[1], [3], [5]]
    assert summary["ok"] == 3 and out[1]["status"] == "ok" and "rep_total" not in out[1]


def test_structured_step_split_by_auto_lap_is_one_rep():
    """Watch workout: an "active" step cut by the auto lap (trigger "distance") stays one rep,
    its short remainder included; steps ended otherwise are distinct reps."""
    def step(duration_s, distance_m, intensity, trigger):
        return {**_lap(duration_s, distance_m, intensity=intensity), "trigger": trigger}
    laps = [step(600, 2000, "warmup", "manual"),
            step(224, 1000, "active", "distance"), step(226, 1000, "active", "distance"),
            step(15, 65, "active", "time"),  # remainder under MIN_LAP_S
            step(180, 590, "recovery", "time"),
            step(200, 1000, "active", "manual"), step(200, 1000, "active", "time"),
            step(300, 1000, "cooldown", "distance")]
    assert rep_groups(laps) == [[1, 2, 3], [5], [6]]


def test_lap_trigger_overrides_the_distance_guess():
    """A 1000 m lap closed by hand is not an auto lap: the next fast lap is another rep."""
    rep = {**_lap(200, 1000, 160), "trigger": "manual"}
    laps = [_lap(300, 1000), rep, rep, _lap(300, 1000)]
    assert rep_groups(laps) == [[1], [2]]


def test_actual_watch_workout_3x8min():
    """Run of the screenshot (watch workout 3 x 8 min, 1 km auto lap): 3 reps, all on pace."""
    def step(duration_s, distance_m, intensity, trigger):
        return {**_lap(duration_s, distance_m, intensity=intensity), "trigger": trigger}
    laps = [step(283.9, 1000, "warmup", "distance"), step(287.2, 1000, "warmup", "distance"),
            step(212.2, 737.6, "warmup", "manual"),
            step(224.4, 1000, "active", "distance"), step(226.3, 1000, "active", "distance"),
            step(29.3, 124.2, "active", "time"), step(180, 590.9, "recovery", "time"),
            step(225.7, 1000, "active", "distance"), step(229.7, 1000, "active", "distance"),
            step(24.6, 110.1, "active", "time"), step(180, 579.7, "recovery", "time"),
            step(226.6, 1000, "active", "distance"), step(156.6, 690.9, "active", "manual"),
            step(294.7, 1000, "cooldown", "distance"), step(287.9, 1000, "cooldown", "distance"),
            step(60.4, 187.7, "cooldown", "session_end")]
    out, summary = compare(laps, [THRESHOLD_REP] * 3)
    assert rep_groups(laps) == [[3, 4, 5], [7, 8, 9], [11, 12]]
    assert summary["done"] == 3 and summary["ok"] == 3
    assert [round(lap["rep_total"]["distance_m"]) for lap in out if "rep_total" in lap] == [2124, 2110, 1691]


def test_slightly_slow_rep_counts_in_part():
    """km at pace: full credit within the range, linear decrease to nothing at 5 % slower than the range."""
    from app.fitness.laps import pace_km
    target = {"label": "MAS", "intensity": "mas", "distance_m": 1000, "duration_s": None,
              "pace_fast_s": 194, "pace_slow_s": 200}
    rec = _lap(120, 300)

    def run(rep_s):
        return [_lap(300, 1000), _lap(rep_s, 1000), rec, _lap(300, 1000)]
    assert pace_km(run(203), [target])["done_km"] == 1.0  # within the tolerance
    assert pace_km(run(208), [target])["done_km"] == 0.5  # 5 s past the limit, zero at 10 s
    assert pace_km(run(215), [target])["done_km"] == 0.0
