"""Every HTTP route called once or more, in order, on a seeded temporary database (subprocess:
see test_routes.py). Prints, per call: status, content type, structure of the JSON response (keys and
types), and the whole body of the calls marked `keep`.

No network: outgoing requests (weather, map tiles, Ollama, Strava, Garmin) fail at once, as when offline."""

import json
from datetime import timedelta
from pathlib import Path

import requests

from app.db.database import init_db
from tests.fitness._scenario import TODAY, seed, shape

MONDAY = TODAY - timedelta(days=TODAY.weekday())
NEXT_MONDAY = MONDAY + timedelta(days=7)
VARS = {
    "today": TODAY.isoformat(),
    "d10": (TODAY + timedelta(days=10)).isoformat(),
    "d11": (TODAY + timedelta(days=11)).isoformat(),
    "race_day": (TODAY + timedelta(days=16 * 7)).isoformat(),
    "past_day": (TODAY - timedelta(days=5)).isoformat(),
    "monday": MONDAY.isoformat(),
    "next_monday": NEXT_MONDAY.isoformat(),
    "year": TODAY.year, "month": TODAY.month,
}

PLAN = {"name": "Test plan", "params": {"goal": "10k", "race_date": "{race_day}", "race_km": 10, "runs_per_week": 4}}
BLOCKS = [{"label": "Warm-up", "duration_s": 600, "intensity": "easy"},
          {"label": "Reps", "reps": 4, "distance_m": 1000, "intensity": "threshold", "recovery_s": 90}]
WORKOUT = {"name": "Test workout", "category": "Threshold", "blocks": BLOCKS}
TRACK = {"activity": "hike", "points": [{"lat": 45.924, "lng": 6.869}, {"lat": 45.927, "lng": 6.872, "name": "Bench"}],
         "legs": [{"by": "path"}]}
EASY_WEEK = {"0": "E", "1": "Q", "2": "E", "3": "rest", "4": "E", "5": "L", "6": "rest"}


def c(id, method, path, json=None, save=None, keep=False, headers=None):
    return {"id": id, "m": method, "p": path, "json": json, "save": save or {}, "keep": keep, "headers": headers}


CALLS = [
    # --- Overview, Analysis, Load -------------------------------------------------------------
    c("summary", "GET", "/api/fitness/summary"),
    c("summary_sport", "GET", "/api/fitness/summary?weeks=8&sport=run"),
    c("summary_range", "GET", "/api/fitness/summary?start={past_day}&end={today}"),
    c("records", "GET", "/api/fitness/records"),
    c("form", "GET", "/api/fitness/form"),
    c("form_weeks_capped", "GET", "/api/fitness/form?weeks=9999"),
    c("prediction", "GET", "/api/fitness/prediction"),
    c("prediction_history", "GET", "/api/fitness/prediction/history?weeks=4"),
    c("recent", "GET", "/api/fitness/recent"),
    c("recent_range", "GET", "/api/fitness/recent?start={past_day}&end={today}"),
    c("vo2max", "GET", "/api/fitness/vo2max"),
    c("coach", "GET", "/api/fitness/coach"),
    c("environment", "GET", "/api/fitness/environment"),
    c("coach_prompt", "GET", "/api/fitness/coach/prompt"),
    c("coach_ai", "GET", "/api/fitness/coach/ai"),
    c("coach_llm", "GET", "/api/fitness/coach/llm", keep=True),
    c("coach_llm_put", "PUT", "/api/fitness/coach/llm", {"model": "none"}),
    c("coach_chat", "POST", "/api/fitness/coach/chat", {"messages": [{"role": "user", "content": "hello"}]}),
    c("coach_settings", "GET", "/api/fitness/coach/settings", keep=True),
    c("coach_settings_put", "PUT", "/api/fitness/coach/settings", {"bike": True}, keep=True),
    c("coach_settings_after", "GET", "/api/fitness/coach/settings", keep=True),
    c("coach_settings_invalid", "PUT", "/api/fitness/coach/settings", {"bike": "maybe"}),
    c("physio", "GET", "/api/fitness/physio-settings", keep=True),
    c("physio_auto", "GET", "/api/fitness/physio-settings/auto"),
    c("physio_put", "PUT", "/api/fitness/physio-settings", {"hr_max": 190, "hr_rest": 62, "zones": [120, 140, 160, 175], "weight_kg": 68}, keep=True),
    c("physio_bad_rest", "PUT", "/api/fitness/physio-settings", {"hr_rest": 119}),
    c("physio_after", "GET", "/api/fitness/physio-settings", keep=True),
    c("physio_out_of_range", "PUT", "/api/fitness/physio-settings", {"hr_max": 50}),
    c("physio_bad_zones", "PUT", "/api/fitness/physio-settings", {"zones": [160, 140, 120, 100]}),
    c("nutrition", "POST", "/api/fitness/nutrition", {"km": 12, "seconds": 3900, "gain_m": 100}),
    c("nutrition_unreadable", "POST", "/api/fitness/nutrition", {"blocks": [{"intensity": "nonsense"}]}),
    c("physio_reset", "PUT", "/api/fitness/physio-settings", {}),
    c("races", "GET", "/api/fitness/detected-races", keep=True),
    c("race_excluded", "PUT", "/api/fitness/detected-races/{race_id}", {"excluded": True}, keep=True),
    c("race_restored", "PUT", "/api/fitness/detected-races/{race_id}", {"excluded": False}, keep=True),
    c("race_manual", "POST", "/api/fitness/detected-races/manual",
      {"date": "{past_day}", "distance_km": 5, "time_s": 1260, "name": "5 km test"}, keep=True),
    c("race_manual_invalid", "POST", "/api/fitness/detected-races/manual",
      {"date": "{d10}", "distance_km": 5, "time_s": 1260}),
    c("race_manual_zero_time", "POST", "/api/fitness/detected-races/manual",
      {"date": "{past_day}", "distance_km": 5, "time_s": 0}),
    c("race_manual_delete", "DELETE", "/api/fitness/detected-races/manual/{manual_id}", keep=True),
    c("race_manual_delete_missing", "DELETE", "/api/fitness/detected-races/manual/99999"),
    # --- Health -------------------------------------------------------------------------------
    c("health", "GET", "/api/health"),
    c("health_weeks", "GET", "/api/health?weeks=4"),
    c("health_load", "GET", "/api/health/load"),
    # --- Database, sync -----------------------------------------------------------------------
    c("source_status", "GET", "/api/source/status", keep=True),
    c("sync_progress", "GET", "/api/sync/progress", keep=True),
    c("sync_not_connected", "POST", "/api/sync", keep=True),
    c("sync_weeks_out_of_range", "POST", "/api/sync?weeks=0"),
    c("import_without_filename", "POST", "/api/import"),
    c("import_empty_file", "POST", "/api/import?filename=run.gpx"),
    c("activities", "GET", "/api/activities", save={"activity_id": "0.id"}, keep=True),
    c("activities_page", "GET", "/api/activities?limit=3&offset=2", keep=True),
    c("activities_filtered", "GET", "/api/activities?q=zzz-no-match&type=Run", keep=True),
    c("activities_wildcard", "GET", "/api/activities?q=_", keep=True),
    c("activity_detail", "GET", "/api/activities/{activity_id}/detail"),
    c("activity_detail_missing", "GET", "/api/activities/1/detail"),
    c("activity_playback", "GET", "/api/activities/{activity_id}/playback"),
    c("activity_playback_missing", "GET", "/api/activities/1/playback"),
    c("elevation", "GET", "/api/activities/{activity_id}/elevation"),
    c("elevation_missing", "GET", "/api/activities/1/elevation"),
    c("elevation_indoor", "PUT", "/api/activities/{activity_id}/elevation", {"choice": "track"}),
    c("elevation_unknown", "PUT", "/api/activities/{activity_id}/elevation", {"choice": "nonsense"}),
    c("feedback_set", "PUT", "/api/activities/{activity_id}/feedback", {"rpe": 7, "pain": True}, keep=True),
    c("feedback_vertical", "PUT", "/api/activities/{activity_id}/feedback", {"vertical_m": 450}, keep=True),
    c("feedback_clear", "PUT", "/api/activities/{activity_id}/feedback", {"rpe": None, "pain": False}, keep=True),
    c("feedback_vertical_kept", "GET", "/api/activities/{activity_id}/detail", keep=True),
    c("feedback_vertical_clear", "PUT", "/api/activities/{activity_id}/feedback", {"vertical_m": None}, keep=True),
    c("mas_test_choices", "GET", "/api/activities/{activity_id}/mas-test", keep=True),
    c("mas_test_unread", "PUT", "/api/activities/{activity_id}/mas-test", {"test": "vameval"}),
    c("mas_test_set", "PUT", "/api/activities/{activity_id}/mas-test", {"test": "vameval", "mas_kmh": 17.5}, keep=True),
    c("mas_test_level", "GET", "/api/fitness/prediction", keep=True),
    c("mas_test_analysis", "GET", "/api/fitness/vo2max", keep=True),
    c("mas_test_unknown", "PUT", "/api/activities/{activity_id}/mas-test", {"test": "nonsense", "mas_kmh": 15}),
    c("mas_test_missing_activity", "GET", "/api/activities/1/mas-test"),
    c("mas_test_removed", "PUT", "/api/activities/{activity_id}/mas-test", {"test": None}, keep=True),
    c("feedback_rpe_out_of_range", "PUT", "/api/activities/{activity_id}/feedback", {"rpe": 11}),
    c("feedback_missing_activity", "PUT", "/api/activities/1/feedback", {"rpe": 5}),
    c("activity_delete", "DELETE", "/api/activities/{activity_id}"),
    c("activity_delete_missing", "DELETE", "/api/activities/{activity_id}"),
    c("activities_deleted", "GET", "/api/activities/deleted"),
    c("activity_restore", "POST", "/api/activities/{activity_id}/restore"),
    c("activity_restore_missing", "POST", "/api/activities/{activity_id}/restore"),
    c("version", "GET", "/api/version", keep=True),
    c("storage", "GET", "/api/storage", keep=True),
    c("storage_clear_maps", "DELETE", "/api/storage/maps", keep=True),
    c("offline", "GET", "/api/offline", keep=True),
    c("offline_roads", "GET", "/api/offline/roads", keep=True),
    c("offline_catalogue_cut", "GET", "/api/offline/catalogue", keep=True),
    c("offline_download_cut", "PUT", "/api/offline/roads/E0_N45"),
    c("offline_download_bad_zone", "PUT", "/api/offline/roads/paris"),
    c("offline_delete_roads", "DELETE", "/api/offline/roads/E0_N45", keep=True),
    c("offline_delete_images", "DELETE", "/api/offline/images/E0_N45/osm", keep=True),
    c("offline_delete_unknown_map", "DELETE", "/api/offline/images/E0_N45/nope"),
    c("backup_not_from_the_app", "POST", "/api/backup"),
    c("backup_wrong_file", "POST", "/api/backup", headers={"X-OpenStride-Restore": "confirm"}),
    c("strava_connect_unconfigured", "GET", "/api/strava/connect", keep=True),
    c("strava_callback_denied", "GET", "/api/strava/callback?error=access_denied", keep=True),
    c("strava_callback_bad_state", "GET", "/api/strava/callback?code=x&state=forged", keep=True),
    c("tile_offline", "GET", "/api/tiles/5/16/11.png"),
    c("layer_tile_offline", "GET", "/api/tiles/layer/dem/5/16/11"),
    c("layer_tile_unknown", "GET", "/api/tiles/layer/nope/5/16/11"),
    c("altitude_offline", "GET", "/api/tiles/altitude?lat=45.92&lng=6.87"),
    # --- Races --------------------------------------------------------------------------------
    c("goals", "GET", "/api/goals", save={"mode": "modes.0.key"}, keep=True),
    c("goals_mode_put", "PUT", "/api/goals/mode", {"mode": "{mode}"}, keep=True),
    c("goals_mode_unknown", "PUT", "/api/goals/mode", {"mode": "nonsense"}),
    c("goals_event_add", "POST", "/api/goals/events",
      {"name": "Test race", "event_date": "{race_day}", "distance_km": 10, "target": "sub 45", "priority": "A"},
      save={"event_id": "id"}, keep=True),
    c("goals_event_no_priority", "POST", "/api/goals/events",
      {"name": "Test race", "event_date": "{race_day}", "distance_km": 10}),
    c("goals_event_trail_no_climb", "POST", "/api/goals/events",
      {"name": "Trail x", "event_date": "{race_day}", "distance_km": 30, "priority": "B"}),
    c("goals_event_edit", "PUT", "/api/goals/events/{event_id}",
      {"name": "Test race edited", "event_date": "{race_day}", "distance_km": 21.1, "priority": "B"}, keep=True),
    c("goals_event_edit_missing", "PUT", "/api/goals/events/999999",
      {"name": "x", "event_date": "{race_day}", "priority": "C"}),
    c("goals_event_invalid", "POST", "/api/goals/events", {"name": "", "event_date": "{race_day}"}),
    c("goals_event_add_trail", "POST", "/api/goals/events",
      {"name": "Test trail", "event_date": "{race_day}", "distance_km": 45, "elevation_gain_m": 2200, "priority": "B",
       "target_kind": "finish", "cutoff_h": 10}, keep=True),
    c("goals_event_bad_priority", "POST", "/api/goals/events",
      {"name": "x", "event_date": "{race_day}", "priority": "Z"}),
    c("goals_after_add", "GET", "/api/goals", keep=True),
    c("goals_season", "GET", "/api/goals/season", keep=True),
    c("goals_moves", "GET", "/api/goals/moves", keep=True),
    c("goals_move", "GET", "/api/goals/events/{event_id}/move?day={race_day}", keep=True),
    c("goals_estimates", "GET", "/api/goals/estimates", keep=True),
    c("goals_calendar", "GET", "/api/goals/calendar?year={year}&month={month}", keep=True),
    c("goals_calendar_bad_month", "GET", "/api/goals/calendar?year={year}&month=13"),
    c("goals_calendar_year", "GET", "/api/goals/calendar/year?year={year}", keep=True),
    c("goals_calendar_year_bad", "GET", "/api/goals/calendar/year?year=1800"),
    c("goals_course_none", "GET", "/api/goals/events/{event_id}/course", keep=True),
    c("goals_course_bad_file", "PUT", "/api/goals/events/{event_id}/course?filename=a.pdf"),
    c("goals_course_read_bad_file", "POST", "/api/goals/course/read?filename=a.gpx"),
    c("goals_course_delete_missing", "DELETE", "/api/goals/events/{event_id}/course"),
    c("goals_event_delete", "DELETE", "/api/goals/events/{event_id}", keep=True),
    c("goals_event_delete_missing", "DELETE", "/api/goals/events/{event_id}"),
    # --- Strength -----------------------------------------------------------------------------
    c("strength", "GET", "/api/strength"),
    c("strength_anatomy", "GET", "/api/strength/anatomy"),
    c("strength_suggest", "GET", "/api/strength/suggest?level=beginner"),
    c("strength_log_empty", "GET", "/api/strength/log", keep=True),
    c("strength_log_add", "POST", "/api/strength/log", {"date": "{today}", "name": "Core", "minutes": 20},
      save={"entry_id": "id"}, keep=True),
    c("strength_log_after", "GET", "/api/strength/log", keep=True),
    c("strength_log_invalid", "POST", "/api/strength/log", {"date": "{today}", "name": "Core", "minutes": 0}),
    c("strength_log_part", "PUT", "/api/strength/log/{entry_id}", {"done_pct": 50}, keep=True),
    c("strength_log_sets", "PUT", "/api/strength/log/{entry_id}", {"done_pct": 40, "done_sets": {"squat-bw": 3}}, keep=True),
    c("strength_log_part_invalid", "PUT", "/api/strength/log/{entry_id}", {"done_pct": -1}),
    c("strength_log_delete", "DELETE", "/api/strength/log/{entry_id}", keep=True),
    c("strength_log_delete_missing", "DELETE", "/api/strength/log/{entry_id}"),
    c("strength_tag_run", "PUT", "/api/strength/activities/9000", {"strength": True}),
    c("strength_tag_missing", "PUT", "/api/strength/activities/1", {"strength": True}),
    c("strength_activity_missing", "GET", "/api/strength/activities/1"),
    # --- Workouts -----------------------------------------------------------------------------
    c("workouts", "GET", "/api/workouts"),
    c("workouts_mas", "GET", "/api/workouts?mas=15"),
    c("workouts_vo2_out_of_range", "GET", "/api/workouts?vo2=999"),
    c("workouts_mas_out_of_range", "GET", "/api/workouts?mas=99"),
    c("workout_preview", "POST", "/api/workouts/preview", WORKOUT, save={"rendered": "blocks"}, keep=True),
    c("workout_preview_invalid", "POST", "/api/workouts/preview", {**WORKOUT, "category": "nonsense"}),
    c("workout_fit", "POST", "/api/workouts/fit", {"name": "Test workout", "blocks": "{rendered}", "date": "{d10}"}),
    c("workout_custom_add", "POST", "/api/workouts/custom", WORKOUT, save={"workout_id": "db_id"}, keep=True),
    c("workout_custom_listed", "GET", "/api/workouts"),
    c("workout_custom_delete", "DELETE", "/api/workouts/custom/{workout_id}", keep=True),
    c("workout_custom_delete_missing", "DELETE", "/api/workouts/custom/{workout_id}"),
    # --- Plan ---------------------------------------------------------------------------------
    c("plan_generated", "GET", "/api/plan?goal=10k&race_date={race_day}&race_km=10"),
    c("plan_maintenance", "GET", "/api/plan?maintenance=true"),
    c("plan_invalid_runs", "GET", "/api/plan?runs_per_week=1"),
    c("plan_print", "GET", "/api/plan/print?goal=10k&race_date={race_day}&race_km=10"),
    c("plan_export", "GET", "/api/plan/export?goal=10k&race_date={race_day}&race_km=10"),
    c("plan_library", "GET", "/api/plan/library?goal=10k"),
    c("plan_library_unknown_goal", "GET", "/api/plan/library?goal=nonsense"),
    c("plan_session_detail", "POST", "/api/plan/session-detail", {"date": "{past_day}", "blocks": []}),
    c("saved_empty", "GET", "/api/plan/saved", keep=True),
    c("saved_create_invalid", "POST", "/api/plan/saved", {"name": "", "params": {}}),
    c("saved_create", "POST", "/api/plan/saved", PLAN, save={"plan_id": "id"}, keep=True),
    c("saved_list", "GET", "/api/plan/saved", keep=True),
    c("saved_get", "GET", "/api/plan/saved/{plan_id}"),
    c("saved_pause", "PUT", "/api/plan/saved/{plan_id}/auto-update?enabled=false", keep=True),
    c("saved_resume", "PUT", "/api/plan/saved/{plan_id}/auto-update?enabled=true", keep=True),
    c("saved_pause_missing", "PUT", "/api/plan/saved/99999/auto-update?enabled=false"),
    c("saved_print", "GET", "/api/plan/saved/{plan_id}/print"),
    c("saved_print_missing", "GET", "/api/plan/saved/9999/print"),
    c("saved_undo_nothing", "POST", "/api/plan/saved/{plan_id}/undo"),
    c("saved_export", "GET", "/api/plan/saved/{plan_id}/export"),
    c("saved_refresh", "POST", "/api/plan/saved/{plan_id}/refresh"),
    c("saved_update_preview", "GET", "/api/plan/saved/{plan_id}/update"),
    c("saved_update", "POST", "/api/plan/saved/{plan_id}/update", {}),
    c("saved_update_keep", "POST", "/api/plan/saved/{plan_id}/update", {"keep": ["{next_monday}"]}),
    c("saved_update_keep_bad", "POST", "/api/plan/saved/{plan_id}/update", {"keep": ["next week"]}),
    c("saved_update_conflict", "POST", "/api/plan/saved/{plan_id}/update", {"base_version": 999}),
    c("saved_versions", "GET", "/api/plan/saved/{plan_id}/versions", save={"version_id": "0.id"}, keep=True),
    c("saved_version_view", "GET", "/api/plan/saved/{plan_id}/versions/{version_id}"),
    c("saved_version_restore", "POST", "/api/plan/saved/{plan_id}/versions/{version_id}/restore"),
    c("saved_version_missing", "GET", "/api/plan/saved/{plan_id}/versions/99999"),
    c("saved_overrides_set", "POST", "/api/plan/saved/{plan_id}/overrides", {"set": {"{d10}": {"kind": "rest"}}}),
    c("saved_overrides_extra", "POST", "/api/plan/saved/{plan_id}/overrides",
      {"extra": {"{d11}": [{"kind": "E", "km": 5}]}}),
    c("saved_overrides_reset", "DELETE", "/api/plan/saved/{plan_id}/overrides"),
    c("double_setting", "GET", "/api/plan/double-threshold", keep=True),
    c("double_setting_put", "PUT", "/api/plan/double-threshold", {"enabled": True}, keep=True),
    c("double_past_day", "PUT", "/api/plan/saved/{plan_id}/double-threshold", {"day": "{past_day}"}),
    c("double_remove_none", "PUT", "/api/plan/saved/{plan_id}/double-threshold", {"day": "{d10}", "on": False}),
    c("double_setting_off", "PUT", "/api/plan/double-threshold", {"enabled": False}),
    c("bike_alt_setting", "GET", "/api/plan/bike-alternatives", keep=True),
    c("bike_alt_setting_off", "PUT", "/api/plan/bike-alternatives", {"enabled": False}, keep=True),
    c("bike_alt_setting_bad", "PUT", "/api/plan/bike-alternatives", {}),
    c("saved_adjust", "PUT", "/api/plan/saved/{plan_id}/adjust", {"level": 1}),
    c("saved_adjust_out_of_range", "PUT", "/api/plan/saved/{plan_id}/adjust", {"level": 5}),
    c("saved_week", "PUT", "/api/plan/saved/{plan_id}/week", {"monday": "{next_monday}", "adjust": -1}),
    c("saved_realign", "PUT", "/api/plan/saved/{plan_id}/realign", {"action": "soft"}),
    c("saved_realign_unknown", "PUT", "/api/plan/saved/{plan_id}/realign", {"action": "nonsense"}),
    c("saved_unwell", "PUT", "/api/plan/saved/{plan_id}/unwell", {"level": -1, "days": 3}),
    c("saved_unwell_off", "PUT", "/api/plan/saved/{plan_id}/unwell", {"level": 0}),
    c("saved_quality", "PUT", "/api/plan/saved/{plan_id}/quality", {"delta": -1}),
    c("saved_runs", "PUT", "/api/plan/saved/{plan_id}/runs", {"from": "{next_monday}", "runs": 5}),
    c("saved_pattern", "PUT", "/api/plan/saved/{plan_id}/pattern", {"from": "{next_monday}", "days": EASY_WEEK}),
    c("saved_pattern_delete", "DELETE", "/api/plan/saved/{plan_id}/pattern"),
    c("saved_options_preview", "POST", "/api/plan/saved/{plan_id}/update/options/preview",
      {"quality_delta": 1, "max_week_km": 40}, keep=True),
    c("saved_options_invalid", "POST", "/api/plan/saved/{plan_id}/update/options/preview", {"runs": 9}),
    c("saved_options", "POST", "/api/plan/saved/{plan_id}/update/options", {"quality_delta": 0}, keep=True),
    c("saved_options_conflict", "POST", "/api/plan/saved/{plan_id}/update/options", {"runs": 4, "base_version": 999}),
    c("saved_versions_after", "GET", "/api/plan/saved/{plan_id}/versions", save={"head_id": "0.id"}, keep=True),
    c("saved_version_delete", "DELETE", "/api/plan/saved/{plan_id}/versions/{version_id}", keep=True),
    c("saved_version_delete_current", "DELETE", "/api/plan/saved/{plan_id}/versions/{head_id}"),
    c("saved_version_delete_missing", "DELETE", "/api/plan/saved/{plan_id}/versions/99999"),
    c("saved_versions_delete_old", "DELETE", "/api/plan/saved/{plan_id}/versions", keep=True),
    c("saved_versions_pruned", "GET", "/api/plan/saved/{plan_id}/versions", keep=True),
    c("saved_versions_renumber", "POST", "/api/plan/saved/{plan_id}/versions/renumber", keep=True),
    c("saved_versions_renumbered", "GET", "/api/plan/saved/{plan_id}/versions", keep=True),
    c("saved_missing_get", "GET", "/api/plan/saved/99999"),
    c("saved_missing_update", "POST", "/api/plan/saved/99999/update", {}),
    c("saved_missing_adjust", "PUT", "/api/plan/saved/99999/adjust", {"level": 0}),
    c("saved_delete", "DELETE", "/api/plan/saved/{plan_id}", keep=True),
    c("saved_delete_missing", "DELETE", "/api/plan/saved/{plan_id}"),
    c("saved_delete_all", "DELETE", "/api/plan/saved", keep=True),
    # --- Tuning: a saved plan keeps the tuning it was created with ----------------------------------
    c("tuning_get", "GET", "/api/tuning", keep=True),
    c("tuning_put_invalid", "PUT", "/api/tuning", {"overrides": {"weekly_increase": 5}}),
    c("tuning_put_unknown", "PUT", "/api/tuning", {"overrides": {"nope": 1}}),
    c("tuning_put_bad_category", "PUT", "/api/tuning", {"overrides": {"quality_phases": {"10k": {"build": [["Fast"], []]}}}}),
    c("tuning_put", "PUT", "/api/tuning", {"overrides": {"taper_weeks": {"10k": 1}, "weekly_increase": 0.10,
                                "quality_phases": {"10k": {"specific": [["Race pace"], []]}},
                                "pace_zones": {"easy": [0.6, 0.65]}}}, keep=True),
    c("plan_tuned", "GET", "/api/plan?goal=10k&race_date={race_day}&race_km=10&runs_per_week=4", keep=True),
    c("saved_create_tuned", "POST", "/api/plan/saved", PLAN, save={"tuned_id": "id"}, keep=True),
    c("tuning_reset", "DELETE", "/api/tuning", keep=True),
    # --- Terrain profile (V2-4.1): defaults, a Paris profile, refusal, reset --------------------------
    c("terrain_get", "GET", "/api/terrain", keep=True),
    c("terrain_put_invalid", "PUT", "/api/terrain", {"profile": {"days": {"0": ["cliff"]}, "stairs_height_m": 0}}),
    c("terrain_put", "PUT", "/api/terrain", {"profile": {
        "days": {**{str(d): ["flat", "stairs", "treadmill"] for d in range(5)}, "5": ["nature"], "6": ["nature"]},
        "longest_climb_m": 50, "stairs_height_m": 36,
        "treadmill": {"incline_max_pct": 15, "decline_max_pct": 0}, "weekend_gain_m": [700, 400], "road_hills": False,
        "trips": [{"start": "{race_day}", "days": 2, "place": "Alps", "gain_m": 2500}]}}, keep=True),
    c("terrain_get_after", "GET", "/api/terrain", keep=True),
    c("terrain_reach", "GET", "/api/terrain/reach", keep=True),
    c("terrain_plans", "GET", "/api/terrain/plans", keep=True),
    c("terrain_reset", "DELETE", "/api/terrain", keep=True),
    c("terrain_reach_default", "GET", "/api/terrain/reach", keep=True),
    # --- Map: a track drawn offline (straight lines), saved, changed, written as GPX, deleted ------------
    c("tracks_empty", "GET", "/api/tracks", keep=True),
    c("tracks_draw", "POST", "/api/tracks/draw", TRACK, keep=True),
    c("tracks_draw_missing_leg", "POST", "/api/tracks/draw", {**TRACK, "legs": []}),
    c("tracks_draw_unknown_activity", "POST", "/api/tracks/draw", {**TRACK, "activity": "bike"}),
    c("tracks_places_offline", "GET", "/api/tracks/places?q=chamonix"),
    c("tracks_places_coordinates", "GET", "/api/tracks/places?q=45.92,%206.87", keep=True),
    c("tracks_read_not_a_track", "POST", "/api/tracks/read?filename=note.gpx", {"no": "track"}),
    c("tracks_gpx_not_drawn", "POST", "/api/tracks/gpx", {**TRACK, "name": "Test track"}),
    c("tracks_add", "POST", "/api/tracks", {**TRACK, "name": "Test track"}, save={"track_id": "id"}),
    c("tracks_add_without_name", "POST", "/api/tracks", {**TRACK, "name": "  "}),
    c("tracks_add_one_point", "POST", "/api/tracks", {"name": "Start", "activity": "run", "points": TRACK["points"][:1], "legs": []}),
    c("tracks_replace", "PUT", "/api/tracks/{track_id}", {**TRACK, "name": "Renamed", "activity": "trail"}),
    c("tracks_list", "GET", "/api/tracks", keep=True),
    c("tracks_get", "GET", "/api/tracks/{track_id}"),
    c("tracks_delete", "DELETE", "/api/tracks/{track_id}"),
    c("tracks_missing_get", "GET", "/api/tracks/{track_id}"),
    c("tracks_missing_replace", "PUT", "/api/tracks/{track_id}", {**TRACK, "name": "Late"}),
    c("tracks_missing_delete", "DELETE", "/api/tracks/{track_id}"),
    # --- Interruption (V2-5.5): declared, read back, carried by the plan, lifted ------------------------
    c("interruption_get", "GET", "/api/plan/interruption", keep=True),
    c("interruption_put_invalid", "PUT", "/api/plan/interruption", {"start": "{d10}", "end": "{today}", "allowed": ["running"]}),
    c("interruption_put", "PUT", "/api/plan/interruption", {"start": "{d10}", "end": "{d11}", "cause": "injury",
                                                              "allowed": ["bike", "stairs"]}, keep=True),
    c("plan_interrupted", "GET", "/api/plan?goal=10k&race_date={race_day}&race_km=10&runs_per_week=4", keep=True),
    c("interruption_delete", "DELETE", "/api/plan/interruption", keep=True),
    c("app_reset_no_header", "POST", "/api/reset"),
    c("app_reset_other_site", "POST", "/api/reset", headers={"X-OpenStride-Reset": "confirm", "Origin": "https://example.org"}),
    c("app_reset", "POST", "/api/reset", keep=True, headers={"X-OpenStride-Reset": "confirm"}),
    c("plan_default", "GET", "/api/plan?goal=10k&race_date={race_day}&race_km=10&runs_per_week=4", keep=True),
    c("saved_get_tuned", "GET", "/api/plan/saved/{tuned_id}", keep=True),
    c("saved_update_tuned", "POST", "/api/plan/saved/{tuned_id}/update", {}),
    c("saved_get_tuned_after", "GET", "/api/plan/saved/{tuned_id}", keep=True),
    c("saved_tuning_preview", "GET", "/api/plan/saved/{tuned_id}/update/tuning", keep=True),
    c("saved_tuning_apply", "POST", "/api/plan/saved/{tuned_id}/update/tuning", {}, keep=True),
    c("saved_get_retuned", "GET", "/api/plan/saved/{tuned_id}", keep=True),
    c("saved_tuning_missing", "GET", "/api/plan/saved/99999/update/tuning"),
    c("saved_target_time", "POST", "/api/plan/saved/{tuned_id}/update/options", {"target_s": 2400}),
    c("saved_get_target", "GET", "/api/plan/saved/{tuned_id}", keep=True),
    c("saved_delete_tuned", "DELETE", "/api/plan/saved/{tuned_id}"),
]


def fill(value, variables):
    """Replace `{name}` in every string of a JSON structure."""
    if isinstance(value, str):
        if value.startswith("{") and value.endswith("}") and not isinstance(variables.get(value[1:-1], ""), str):
            return variables[value[1:-1]]  # whole value = a saved structure, not text
        for k, v in variables.items():
            value = value.replace("{" + k + "}", str(v))
        return value
    if isinstance(value, list):
        return [fill(v, variables) for v in value]
    if isinstance(value, dict):
        return {fill(k, variables): fill(v, variables) for k, v in value.items()}
    return value


def pick(data, path):
    for part in path.split("."):
        data = data[int(part)] if isinstance(data, list) else data[part]
    return data


def offline(*args, **kwargs):
    raise requests.ConnectionError("network disabled by the test")


def run() -> list[dict]:
    from fastapi.testclient import TestClient

    from app.main import app
    from tests.fitness.frozen_date import freeze_app_clock

    freeze_app_clock()
    # the reset route writes its request in a temporary folder, never in the real private/, and
    # closes no window (this scenario runs in its own process: nothing to restore)
    import tempfile

    from app import reset

    reset_dir = tempfile.TemporaryDirectory()
    reset.PRIVATE_DIR = Path(reset_dir.name)
    reset.on_request = None

    requests.Session.request = offline
    client = TestClient(app, follow_redirects=False)  # no context manager: no startup warm-up thread
    race = client.get("/api/fitness/detected-races").json()["races"]
    variables = dict(VARS, race_id=race[0]["activity_id"] if race else 0)
    results = []
    for call in CALLS:
        resp = client.request(call["m"], fill(call["p"], variables), json=fill(call["json"], variables),
                              headers=call["headers"])
        ctype = resp.headers.get("content-type", "").split(";")[0]
        entry = {"id": call["id"], "status": resp.status_code, "type": ctype}
        if ctype == "application/json":
            data = resp.json()
            entry["shape"] = shape(data)
            if call["keep"]:
                entry["body"] = data
            if resp.status_code == 200:
                for name, path in call["save"].items():
                    variables[name] = pick(data, path)
                if call["id"] == "race_manual":
                    variables["manual_id"] = next(r for r in data["races"] if r["manual"])["manual_id"]
        else:
            entry["bytes"] = len(resp.content)
            entry["location"] = resp.headers.get("location")
        results.append(entry)
    assert reset.pending()  # the accepted reset wrote its request in the temporary folder
    reset_dir.cleanup()
    return results


if __name__ == "__main__":
    init_db()
    seed()
    print(json.dumps(run(), default=str))
