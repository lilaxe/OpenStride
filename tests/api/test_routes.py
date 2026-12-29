"""All HTTP routes, called in sequence (tests/api/_scenario.py) on a seeded temporary database, offline:
status of each call, effect of the writes, and structure of every JSON response (keys and types, not
values) against a stored reference, to spot an unwanted change when refactoring.

Intended change of a response structure:
`UPDATE_SHAPES=1 .venv/Scripts/python -m pytest tests/api` rewrites route_shapes.json."""

import json
import os
import re
from pathlib import Path

import pytest

pytest.importorskip("sqlalchemy")

from tests.api._scenario import CALLS  # noqa: E402
from tests.fitness.conftest import run_scenario  # noqa: E402

REFERENCE = Path(__file__).with_name("route_shapes.json")

# Environment of the scenario: no source configured (the real private/.env must not leak in), and a VO2max factor,
# which adds `calibration_pct` to the level of the plans
ENV = {"ACTIVITY_SOURCE": "garmin", "GARMIN_API_KEY": "", "STRAVA_CLIENT_ID": "", "STRAVA_CLIENT_SECRET": "",
       "VO2MAX_FACTOR": "1.02"}

EXPECTED_STATUS = {
    "summary": 200,
    "summary_sport": 200,
    "summary_range": 200,
    "records": 200,
    "form": 200,
    "form_weeks_capped": 200,
    "prediction": 200,
    "prediction_history": 200,
    "recent": 200,
    "recent_range": 200,
    "vo2max": 200,
    "coach": 200,
    "environment": 200,
    "coach_prompt": 200,
    "coach_ai": 200,
    "coach_llm": 200,
    "coach_llm_put": 503,
    "coach_chat": 503,
    "coach_settings": 200,
    "coach_settings_put": 200,
    "coach_settings_after": 200,
    "coach_settings_invalid": 422,
    "physio": 200,
    "physio_auto": 200,
    "physio_put": 200,
    "physio_bad_rest": 422,
    "physio_after": 200,
    "physio_out_of_range": 422,
    "physio_bad_zones": 400,
    "nutrition": 200,
    "nutrition_unreadable": 400,
    "physio_reset": 200,
    "races": 200,
    "race_excluded": 200,
    "race_restored": 200,
    "race_manual": 200,
    "race_manual_invalid": 400,
    "race_manual_zero_time": 422,
    "race_manual_delete": 200,
    "race_manual_delete_missing": 404,
    "health": 200,
    "health_weeks": 200,
    "health_load": 200,
    "source_status": 200,
    "sync_progress": 200,
    "sync_not_connected": 400,
    "sync_weeks_out_of_range": 422,
    "import_without_filename": 422,
    "import_empty_file": 400,
    "activities": 200,
    "activities_page": 200,
    "activities_filtered": 200,
    "activities_wildcard": 200,
    "activity_detail": 200,
    "activity_detail_missing": 404,
    "activity_playback": 200,
    "activity_playback_missing": 200,
    "elevation": 422,  # no GPS in the scenario: the readings are in tests/tracks/test_activity_climb.py
    "elevation_missing": 404,
    "elevation_indoor": 422,
    "elevation_unknown": 422,
    "feedback_set": 200,
    "feedback_vertical": 200,
    "feedback_clear": 200,
    "feedback_vertical_kept": 200,
    "feedback_vertical_clear": 200,
    "mas_test_choices": 200,
    "mas_test_unread": 400,
    "mas_test_set": 200,
    "mas_test_level": 200,
    "mas_test_analysis": 200,
    "mas_test_unknown": 422,
    "mas_test_missing_activity": 404,
    "mas_test_removed": 200,
    "feedback_rpe_out_of_range": 422,
    "feedback_missing_activity": 404,
    "activity_delete": 200,
    "activity_delete_missing": 404,
    "activities_deleted": 200,
    "activity_restore": 200,
    "activity_restore_missing": 404,
    "version": 200,
    "storage": 200,
    "storage_clear_maps": 200,
    "offline": 200,
    "offline_roads": 200,
    "offline_catalogue_cut": 200,
    "offline_download_cut": 409,
    "offline_download_bad_zone": 422,
    "offline_delete_roads": 200,
    "offline_delete_images": 200,
    "offline_delete_unknown_map": 404,
    "backup_not_from_the_app": 403,
    "backup_wrong_file": 400,
    "strava_connect_unconfigured": 400,
    "strava_callback_denied": 307,
    "strava_callback_bad_state": 307,
    "tile_offline": 404,
    "layer_tile_offline": 404,
    "layer_tile_unknown": 404,
    "altitude_offline": 200,
    "goals": 200,
    "goals_mode_put": 200,
    "goals_mode_unknown": 400,
    "goals_event_add": 200,
    "goals_event_no_priority": 422,
    "goals_event_trail_no_climb": 422,
    "goals_event_edit": 200,
    "goals_event_edit_missing": 404,
    "goals_event_invalid": 422,
    "goals_event_add_trail": 200,
    "goals_event_bad_priority": 422,
    "goals_after_add": 200,
    "goals_season": 200, "goals_moves": 200, "goals_move": 200, "goals_estimates": 200,
    "goals_calendar": 200,
    "goals_calendar_bad_month": 400,
    "goals_calendar_year": 200,
    "goals_calendar_year_bad": 400,
    "goals_course_none": 200,
    "goals_course_bad_file": 400,
    "goals_course_read_bad_file": 400,
    "goals_course_delete_missing": 404,
    "goals_event_delete": 200,
    "goals_event_delete_missing": 404,
    "strength": 200,
    "strength_anatomy": 200,
    "strength_suggest": 200,
    "strength_log_empty": 200,
    "strength_log_add": 200,
    "strength_log_after": 200,
    "strength_log_invalid": 422,
    "strength_log_part": 200,
    "strength_log_sets": 200,
    "strength_log_part_invalid": 422,
    "strength_log_delete": 200,
    "strength_log_delete_missing": 404,
    "strength_tag_run": 400,
    "strength_tag_missing": 404,
    "strength_activity_missing": 404,
    "workouts": 200,
    "workouts_mas": 200,
    "workouts_vo2_out_of_range": 400,
    "workouts_mas_out_of_range": 400,
    "workout_preview": 200,
    "workout_preview_invalid": 422,
    "workout_fit": 200,
    "workout_custom_add": 200,
    "workout_custom_listed": 200,
    "workout_custom_delete": 200,
    "workout_custom_delete_missing": 404,
    "plan_generated": 200,
    "plan_maintenance": 200,
    "plan_invalid_runs": 422,
    "plan_print": 200,
    "plan_export": 200,
    "plan_library": 200,
    "plan_library_unknown_goal": 400,
    "plan_session_detail": 200,
    "saved_empty": 200,
    "saved_create_invalid": 422,
    "saved_create": 200,
    "saved_list": 200,
    "saved_get": 200,
    "saved_pause": 200,
    "saved_resume": 200,
    "saved_pause_missing": 404,
    "saved_print": 200,
    "saved_print_missing": 404,
    "saved_undo_nothing": 409,
    "saved_export": 200,
    "saved_refresh": 200,
    "saved_update_preview": 200,
    "saved_update": 200,
    "saved_update_keep": 200,
    "saved_update_keep_bad": 422,
    "saved_update_conflict": 409,
    "saved_versions": 200,
    "saved_version_view": 200,
    "saved_version_restore": 200,
    "saved_version_missing": 404,
    "saved_overrides_set": 200,
    "saved_overrides_extra": 200,
    "saved_overrides_reset": 200,
    "double_setting": 200,
    "double_setting_put": 200,
    "double_past_day": 400,
    "double_remove_none": 400,
    "double_setting_off": 200,
    "bike_alt_setting": 200,
    "bike_alt_setting_off": 200,
    "bike_alt_setting_bad": 422,
    "saved_adjust": 200,
    "saved_adjust_out_of_range": 422,
    "saved_week": 200,
    "saved_realign": 200,
    "saved_realign_unknown": 422,
    "saved_unwell": 200,
    "saved_unwell_off": 200,
    "saved_quality": 200,
    "saved_runs": 200,
    "saved_pattern": 200,
    "saved_pattern_delete": 200,
    "saved_options_preview": 200,
    "saved_options_invalid": 422,
    "saved_options": 200,
    "saved_options_conflict": 409,
    "saved_versions_after": 200,
    "saved_version_delete": 200,
    "saved_version_delete_current": 409,
    "saved_version_delete_missing": 404,
    "saved_versions_delete_old": 200,
    "saved_versions_pruned": 200,
    "saved_versions_renumber": 200,
    "saved_versions_renumbered": 200,
    "saved_missing_get": 404,
    "saved_missing_update": 404,
    "saved_missing_adjust": 404,
    "saved_delete": 200,
    "saved_delete_missing": 404,
    "saved_delete_all": 200,
    "tuning_get": 200,
    "tuning_put_invalid": 422,
    "tuning_put_unknown": 422,
    "tuning_put_bad_category": 422,
    "tuning_put": 200,
    "plan_tuned": 200,
    "saved_create_tuned": 200,
    "tuning_reset": 200,
    "terrain_get": 200,
    "terrain_put_invalid": 422,
    "terrain_put": 200,
    "terrain_get_after": 200,
    "terrain_reach": 200,
    "terrain_plans": 200,
    "terrain_reset": 200,
    "terrain_reach_default": 200,
    "tracks_empty": 200,
    "tracks_draw": 200,
    "tracks_draw_missing_leg": 422,
    "tracks_draw_unknown_activity": 422,
    "tracks_places_offline": 502,
    "tracks_places_coordinates": 200,
    "tracks_read_not_a_track": 400,
    "tracks_gpx_not_drawn": 422,
    "tracks_add": 200,
    "tracks_add_without_name": 422,
    "tracks_add_one_point": 422,
    "tracks_replace": 200,
    "tracks_list": 200,
    "tracks_get": 200,
    "tracks_delete": 200,
    "tracks_missing_get": 404,
    "tracks_missing_replace": 404,
    "tracks_missing_delete": 404,
    "interruption_get": 200,
    "interruption_put_invalid": 422,
    "interruption_put": 200,
    "plan_interrupted": 200,
    "interruption_delete": 200,
    "app_reset_no_header": 403,
    "app_reset_other_site": 403,
    "app_reset": 200,
    "plan_default": 200,
    "saved_get_tuned": 200,
    "saved_update_tuned": 200,
    "saved_get_tuned_after": 200,
    "saved_tuning_preview": 200,
    "saved_tuning_apply": 200,
    "saved_get_retuned": 200,
    "saved_tuning_missing": 404,
    "saved_target_time": 200,
    "saved_get_target": 200,
    "saved_delete_tuned": 200,
}


@pytest.fixture(scope="module")
def calls(tmp_path_factory):
    results = run_scenario("tests/api/_scenario.py", tmp_path_factory.mktemp("api_db"), **ENV)
    return {r["id"]: r for r in results}


def body(calls, id):
    return calls[id]["body"]


def test_scenario_covers_the_table(calls):
    """The scenario and the table of expected statuses list the same calls, in the same order."""
    assert [c["id"] for c in CALLS] == list(calls) == list(EXPECTED_STATUS)


def test_status(calls):
    """Each call answers with its expected status: 200, refusals of invalid input (400, 422), reset not sent by the application (403), missing items (404), conflict (409), Ollama absent (503), redirects."""
    wrong = {id: calls[id] for id, status in EXPECTED_STATUS.items() if calls[id]["status"] != status}
    assert not wrong, wrong


def test_every_route_of_the_application_is_called():
    """A route added without a call in the scenario fails here."""
    from fastapi.routing import APIRoute

    from app.main import app

    called = {(c["m"], re.sub(r"\{[^/]+\}", "1", c["p"].split("?")[0])) for c in CALLS}
    uncovered = []
    for route in app.routes:
        if not isinstance(route, APIRoute) or not route.path.startswith("/api"):
            continue
        rx = re.compile("^" + re.sub(r"\{[^/]+\}", "[^/]+", route.path) + "$")
        for method in route.methods - {"HEAD", "OPTIONS"}:
            if not any(m == method and rx.match(p) for m, p in called):
                uncovered.append(f"{method} {route.path}")
    assert not uncovered, f"routes without a call in tests/api/_scenario.py: {uncovered}"


# --- effect of the writes ----------------------------------------------------------------------


def test_settings_are_stored(calls):
    """Coach and physiology settings are stored and read back."""
    assert body(calls, "coach_settings_after") == {"bike": True}
    assert body(calls, "physio")["hr_max"] is None
    assert body(calls, "physio_after") == {"hr_max": 190, "hr_rest": 62, "zones": [120, 140, 160, 175],
                                          "vo2max_pct": None, "weight_kg": 68}


def test_ollama_absent_is_reported_not_raised(calls):
    """Without Ollama the model list is empty and the writes answer 503, with no exception."""
    assert body(calls, "coach_llm")["models"] is None  # server unreachable
    assert calls["coach_llm_put"]["status"] == calls["coach_chat"]["status"] == 503


def test_detected_race_exclusion_and_manual_race(calls):
    """A detected race can be excluded and restored; a manual race is added, then deleted."""
    reference = body(calls, "races")["races"][0]
    assert reference["role"] == "reference" and reference["distance_km"] == 10.0
    assert body(calls, "race_excluded")["races"][0]["excluded"] is True
    assert body(calls, "race_restored")["races"][0]["excluded"] is False
    manual = [r for r in body(calls, "race_manual")["races"] if r["manual"]]
    assert len(manual) == 1 and manual[0]["time_s"] == 1260 and manual[0]["name"] == "5 km test"
    assert not any(r["manual"] for r in body(calls, "race_manual_delete")["races"])


def test_activity_feedback_set_then_cleared(calls):
    """The RPE and pain feedback of an activity is stored, then removed."""
    assert body(calls, "feedback_set")["rpe"] == 7 and body(calls, "feedback_set")["pain"] is True
    assert body(calls, "feedback_clear")["rpe"] is None


def test_mas_test_sets_the_level_and_can_be_removed(calls):
    """A run tagged as a test appears in the prediction and in Analysis, the calibration paused; the tag can be removed."""
    assert [t["key"] for t in body(calls, "mas_test_choices")["tests"]] == ["half_cooper", "cooper", "5k", "vameval", "other"]
    assert body(calls, "mas_test_set")["mas"] == 17.5
    prediction, tile = body(calls, "mas_test_level"), body(calls, "mas_test_analysis")
    assert prediction["mas_test"]["mas"] == 17.5 and prediction["calibration_pct"] == 0
    assert tile["level_source"]["mas_test"]["key"] == "vameval" and tile["mas"] == prediction["mas"]
    assert body(calls, "mas_test_removed")["test"] is None


def test_feedback_fields_are_changed_one_at_a_time(calls):
    """The indoor D+ is set without touching the RPE; clearing the RPE keeps the D+ (fields not sent are kept),
    the activity detail shows it, and clearing it removes the row."""
    vertical = body(calls, "feedback_vertical")
    assert vertical["vertical_m"] == 450 and vertical["rpe"] == 7
    assert body(calls, "feedback_clear")["vertical_m"] == 450
    assert body(calls, "feedback_vertical_kept")["vertical_m"] == 450
    cleared = body(calls, "feedback_vertical_clear")
    assert cleared["vertical_m"] is None and cleared["rpe"] is None


def test_activity_list_is_newest_first_and_paginated(calls):
    """The activity list is newest first and paginated."""
    page = body(calls, "activities")
    dates = [a["start_date_local"] for a in page]
    assert dates == sorted(dates, reverse=True)
    assert len(body(calls, "activities_page")) == 3
    assert body(calls, "activities_page")[0]["id"] == page[2]["id"]  # offset 2


def test_activity_list_filters_by_name_and_type(calls):
    """The activity list filters on the name (contains) and the type: no name matching gives an empty list."""
    assert body(calls, "activities_filtered") == []


def test_activity_search_is_literal(calls):
    """A "_" or "%" typed in the activity search is a character, not a SQL wildcard: no name holds "_" here."""
    assert body(calls, "activities") and body(calls, "activities_wildcard") == []


def test_not_connected_source_gives_a_hint_instead_of_an_error(calls):
    """A source without key answers with a hint to configure it (status, sync, Strava connection), not with an error."""
    status = body(calls, "source_status")
    assert status["source"] == "garmin" and status["connected"] is False and "GARMIN_API_KEY" in status["hint"]
    assert "GARMIN_API_KEY" in body(calls, "sync_not_connected")["detail"]
    assert body(calls, "sync_progress")["running"] is False
    assert "STRAVA_CLIENT_ID" in body(calls, "strava_connect_unconfigured")["detail"]


def test_strava_callback_redirects_with_the_reason(calls):
    """The Strava callback redirects to the application with the reason of a refusal or of a forged state."""
    assert calls["strava_callback_denied"]["location"] == "/?strava_error=access_denied"
    assert calls["strava_callback_bad_state"]["location"] == "/?strava_error=invalid_state"


def test_track_drawn_offline(calls):
    """Without connection a track is drawn as a straight line that says so, saved, renamed, then deleted."""
    drawn = body(calls, "tracks_draw")
    assert drawn["legs"][0]["error"] == "routing service not reachable" and len(drawn["legs"][0]["track"]) > 2
    assert drawn["figures"]["distance_km"] == 0.41 and drawn["points"][1]["name"] == "Bench"
    assert body(calls, "tracks_places_coordinates")["places"][0]["lat"] == 45.92
    assert body(calls, "tracks_empty") == {"tracks": []}
    assert [(t["name"], t["activity"]) for t in body(calls, "tracks_list")["tracks"]] == [("Renamed", "trail")]


def test_race_edit_and_required_fields(calls):
    """A race is edited in place (name, distance, priority); a race without priority, or a trail without its D+,
    is refused; editing a missing race answers 404."""
    edited = body(calls, "goals_event_edit")
    assert edited["name"] == "Test race edited" and edited["distance_km"] == 21.1 and edited["priority"] == "B"
    assert edited["id"] == body(calls, "goals_event_add")["id"]


def test_trail_race_attributes(calls):
    """A trail race is stored with its season attributes: kind inferred from the climb, D- = D+, km-effort,
    priority and finish target; an unknown priority is refused."""
    e = body(calls, "goals_event_add_trail")
    assert (e["kind"], e["priority"], e["elevation_loss_m"], e["km_effort"]) == ("trail", "B", 2200, 67.0)
    assert e["target_kind"] == "finish" and e["cutoff_h"] == 10 and e["status"] == "planned"


def test_goal_event_lifecycle(calls):
    """Training mode change, race added with its days left, listed (with the trail race of the scenario), then deleted."""
    assert body(calls, "goals_mode_put")["mode"] == body(calls, "goals")["modes"][0]["key"]
    event = body(calls, "goals_event_add")
    assert event["name"] == "Test race" and event["distance_km"] == 10 and event["days_left"] == 16 * 7
    assert event["id"] in [e["id"] for e in body(calls, "goals_after_add")["events"]]
    assert body(calls, "goals_event_delete") == {"deleted": event["id"]}


def test_calendar_lists_the_month_and_the_year(calls):
    """The month and year calendars have the expected keys; the year has 12 months."""
    month = body(calls, "goals_calendar")
    assert set(month) == {"year", "month", "activities", "events"}
    year = body(calls, "goals_calendar_year")
    assert len(year["months"]) == 12 and year["days"]


def test_strength_log_lifecycle(calls):
    """A strength workout is logged, listed, given the part done, then deleted."""
    assert body(calls, "strength_log_empty")["entries"] == []
    added = body(calls, "strength_log_add")
    assert [e["id"] for e in body(calls, "strength_log_after")["entries"]] == [added["id"]]
    assert body(calls, "strength_log_part")["done_pct"] == 50
    assert body(calls, "strength_log_sets")["done_sets"] == {"squat-bw": 3}
    assert body(calls, "strength_log_delete") == {"deleted": added["id"]}


def test_custom_workout_lifecycle_and_exports(calls):
    """A custom workout is added with its blocks, then deleted; the watch .fit file and the .zip archives of a plan are produced."""
    added = body(calls, "workout_custom_add")
    assert added["custom"] is True and added["source"] == "Custom" and len(added["blocks"]) == 2
    assert body(calls, "workout_custom_delete") == {"deleted": added["db_id"]}
    assert calls["workout_fit"]["type"] == "application/octet-stream" and calls["workout_fit"]["bytes"] > 100
    assert calls["plan_export"]["type"] == calls["saved_export"]["type"] == "application/zip"


def test_saved_plan_lifecycle(calls):
    """A saved plan is created, listed, versioned (version 1, then new versions after changes), then deleted."""
    assert body(calls, "saved_empty") == []
    created = body(calls, "saved_create")
    assert created["name"] == "Test plan" and created["params"]["goal"] == "10k"
    assert created["race_name"] == "Test plan"  # race entered by hand: named after the plan, in Calendar
    assert [p["id"] for p in body(calls, "saved_list")] == [created["id"]]
    assert body(calls, "saved_pause") == {"enabled": False}
    assert body(calls, "saved_resume") == {"enabled": True}
    first = body(calls, "saved_versions")
    assert [v["number"] for v in first] == [1] and first[0]["kind"] == "creation" and first[0]["current"]
    after = body(calls, "saved_versions_after")
    assert len(after) > len(first)  # the schedule changes and settings stored new versions
    assert sum(v["current"] for v in after) == 1
    deleted = body(calls, "saved_version_delete")["deleted"]
    assert deleted == first[0]["id"] and deleted != after[0]["id"]  # an old version, not the current one
    assert body(calls, "saved_versions_delete_old")["deleted"] == len(after) - 2
    pruned = body(calls, "saved_versions_pruned")
    assert [v["id"] for v in pruned] == [after[0]["id"]] and pruned[0]["current"]
    assert body(calls, "saved_versions_renumber") == {"current": 1}  # the only version left becomes v1
    renumbered = body(calls, "saved_versions_renumbered")
    assert [(v["id"], v["number"], v["current"]) for v in renumbered] == [(after[0]["id"], 1, True)]
    assert body(calls, "saved_delete") == {"deleted": created["id"]}
    assert body(calls, "saved_delete_all") == {"deleted": 0}


# --- tuning ---------------------------------------------------------------------------------------


TUNING = {"taper_weeks": {"10k": 1}, "quality_phases": {"10k": {"specific": [["Race pace"], []]}},
          "pace_zones": {"easy": [0.6, 0.65]}}  # tuning_put of the scenario


def _taper(payload):
    return payload["plan"]["meta"]["taper_weeks"]


def test_terrain_profile_is_stored_and_reset(calls):
    """Terrain: not described at first, with the starting points offered; a profile sent in the earlier shape is stored (places
    per weekday, sizes, limit, a trip) and read back; an invalid one is refused; reset forgets it."""
    first = body(calls, "terrain_get")
    assert first["is_default"] and all(m == ["nature"] for m in first["profile"]["days"].values())
    assert [s["key"] for s in first["scenarios"]] == ["mountain", "hills", "city"] and {m["key"] for m in first["means"]} >= {"stairs", "treadmill"}
    stored = body(calls, "terrain_get_after")["profile"]
    assert stored["days"]["0"] == ["stairs", "treadmill"] and stored["days"]["6"] == ["nature"]
    assert stored["stairs_height_m"] == 36 and stored["outing_m"]["nature"] == 700 and stored["climb_m"]["nature"] == 50
    assert stored["trips"][0]["days"] == 2 and stored["trips"][0]["gain_m"] == 2500
    assert body(calls, "terrain_reset")["is_default"]


def test_d_plus_within_reach_of_the_terrain(calls):
    """The next trail race is planned with the terrain as it is, outdoors only and with the place it lacks, all against the same
    D+ asked; the sessions of a bar add up to its figure; nothing without a terrain."""
    reach = body(calls, "terrain_reach")
    assert reach["race"]["id"] in [r["id"] for r in reach["races"]]
    assert reach["available"] and reach["race"]["planned"] and reach["runs"] >= 3
    cases = {c["case"]: c for c in reach["cases"]}
    assert list(cases) == ["mine", "terrain", "stair_machine"]  # both machines: only when neither is ticked
    assert reach["phase"] == "specific" and reach["target_m"] > 0
    for name, c in cases.items():
        assert 0 < c["placed_m"] == sum(p["gain_m"] for p in c["parts"]) and c["share"] == pytest.approx(c["placed_m"] / reach["target_m"], abs=0.001)
        assert {place for p in c["parts"] for place in p["places"]} <= {"nature", "trip"} | (set() if name == "terrain" else {"stairs", "treadmill", name})
    assert len(reach["week"]) == 7 and any(s["gain_m"] for day in reach["week"] for s in day)
    assert body(calls, "terrain_reach_default") == {"available": False, "reason": "terrain"}


def test_interruption_round_trip(calls):
    """Interruption (V2-5.5): none by default; an invalid one (running among the modes, end before the start) is
    refused whole; a valid one is stored, read back, carried by the plan (cross-training sessions, goal decision) and
    cleared again."""
    first = body(calls, "interruption_get")
    assert first["interruption"] is None and {m["key"] for m in first["modes"]} >= {"bike", "stairs", "strength"}
    assert "running" not in {m["key"] for m in first["modes"]}
    stored = body(calls, "interruption_put")["interruption"]
    assert stored["allowed"] == ["stairs", "bike"] and stored["cause"] == "injury" and stored["end"] > stored["start"]
    plan = body(calls, "plan_interrupted")["plan"]
    assert plan["interruption"]["declared"] == stored and plan["interruption"]["decision"]["outcome"]
    assert any(s["kind"] == "X" for w in plan["weeks"] for d in w["days"] for s in d["sessions"])
    assert body(calls, "interruption_delete")["interruption"] is None


def test_tuning_is_stored_and_reset(calls):
    """The tuning is stored (only the values that differ from the default), read back, and reset."""
    first = body(calls, "tuning_get")
    assert first["modified"] == 0 and len(first["params"]) >= 20 and set(first["groups"]) >= {"Macro phases", "Week budget"}
    assert all(p["definition"] and p["higher"] and p["lower"] and not p["modified"] for p in first["params"])
    assert first["matrix"]["phases"] == ["base", "build", "specific", "taper"] and not first["matrix"]["modified"]
    stored = body(calls, "tuning_put")  # weekly_increase 0.10 equals its default: dropped
    assert stored["modified"] == 3 and stored["matrix"]["modified"] and stored["zones"]["modified"]
    assert stored["matrix"]["value"]["10k"]["specific"] == [["Race pace"], []]
    taper = next(p for p in stored["params"] if p["key"] == "taper_weeks")
    assert taper["modified"] and taper["value"]["10k"] == 1 and taper["default"]["10k"] == 2
    assert body(calls, "tuning_reset")["modified"] == 0
    assert body(calls, "app_reset") == {"closing": True}


def test_tuned_plan_follows_the_tuning_and_saved_plan_keeps_its_own(calls):
    """A plan uses the tuning in force; a plan saved then keeps it (and its update follows it) when the tuning is reset."""
    tuned, default = body(calls, "plan_tuned"), body(calls, "plan_default")
    assert _taper(tuned) < _taper(default) and tuned["plan"]["tuning"]["overrides"] == TUNING
    assert "tuning" not in default["plan"]
    assert next(s for s in tuned["sectors"] if s["key"] == "easy")["pct_mas"] == [0.6, 0.65]  # the tuned zone, not the default one
    assert next(s for s in default["sectors"] if s["key"] == "easy")["pct_mas"] == [0.65, 0.7]
    created = body(calls, "saved_create_tuned")
    assert created["params"]["tuning"] == TUNING
    for id in ("saved_get_tuned", "saved_get_tuned_after"):  # after the reset, and after an update
        assert _taper(body(calls, id)) == _taper(tuned), id


def test_generation_options_update_only_the_upcoming_weeks(calls):
    """Generation options: the preview names what changes and stores nothing; applying them stores the option in the plan."""
    preview = body(calls, "saved_options_preview")
    assert preview["possible"] and "quality workouts 1 → 3" in preview["label"] and "weekly cap none → 40 km" in preview["label"]
    applied = body(calls, "saved_options")  # back to 2 quality workouts (1 set by saved_quality)
    assert applied["update"]["possible"]
    assert applied["plan"]["update_state"]["options"]["quality_delta"] == 0
    assert "quality_delta" not in applied["plan"]["saved"]["params"]
    assert "max_week_km" not in applied["plan"]["saved"]["params"]  # the preview stored nothing


def test_changed_tuning_is_detected_and_the_plan_regenerated_with_it(calls):
    """Tuning reset after saving: the plan says so and lists the values; regenerating takes the current tuning, then no change is left."""
    state = body(calls, "saved_get_tuned_after")["update_state"]["tuning"]
    assert state["changed"] and any(c["label"] == "Taper weeks" for c in state["changes"])
    preview = body(calls, "saved_tuning_preview")
    assert preview["possible"] and preview["changes"] == state["changes"]
    applied = body(calls, "saved_tuning_apply")
    assert applied["update"]["possible"]
    after = body(calls, "saved_get_retuned")
    assert not after["update_state"]["tuning"]["changed"] and after["saved"]["params"]["tuning"] == {}


# --- structure of the responses ------------------------------------------------------------------


def _same_shape(a, b):
    """Equal structures; a field that is null on one side (a trend without a previous period) matches any type."""
    if a == "null" or b == "null":
        return True
    if isinstance(a, dict) and isinstance(b, dict):
        return a.keys() == b.keys() and all(_same_shape(a[k], b[k]) for k in a)
    if isinstance(a, list) and isinstance(b, list):
        return len(a) == len(b) and all(_same_shape(x, y) for x, y in zip(a, b))
    return a == b


def test_response_structure_unchanged(calls):
    """Keys and types of every JSON response equal the stored reference (route_shapes.json)."""
    shapes = {id: {"status": r["status"], "type": r["type"], "shape": r.get("shape")} for id, r in calls.items()}
    if os.environ.get("UPDATE_SHAPES"):
        REFERENCE.write_text(json.dumps(shapes, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    assert REFERENCE.exists(), "no reference: run once with UPDATE_SHAPES=1"
    reference = json.loads(REFERENCE.read_text(encoding="utf-8"))
    changed = [id for id in shapes if not _same_shape(shapes[id], reference.get(id))]
    assert not changed, f"response structure changed: {changed} (UPDATE_SHAPES=1 if intended)"


def test_target_time_of_a_saved_plan(calls):
    """10 km in 40 min asked on a plan without a target: the target, the options and the race pace follow."""
    before, after = body(calls, "saved_get_retuned"), body(calls, "saved_get_target")
    assert after["target"]["seconds"] == after["update_state"]["options"]["target_s"] == 2400
    paces = [{w.get("race_pace_s") for w in p["plan"]["weeks"]} for p in (before, after)]
    assert 240 in paces[1] - paces[0], paces
