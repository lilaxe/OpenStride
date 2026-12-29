"""App SQLite tables (SQLAlchemy). Schema created and completed at startup by init_db()."""

from sqlalchemy import BigInteger, Boolean, Column, Date, DateTime, Float, Integer, String, Text

from app.db.base import Base


class StravaToken(Base):
    """Ligne unique (id=1) : tokens OAuth Strava de l'utilisateur local."""

    __tablename__ = "strava_token"

    id = Column(Integer, primary_key=True)
    athlete_id = Column(Integer)
    firstname = Column(String)
    lastname = Column(String)
    profile_picture = Column(String)
    access_token = Column(String, nullable=False)
    refresh_token = Column(String, nullable=False)
    expires_at = Column(Integer, nullable=False)  # timestamp unix


class Activity(Base):
    """An activity, normalised to the Strava vocabulary (type "Run", workout_type 1 = race...)
    whatever the source. id = native source id (no auto-increment)."""

    __tablename__ = "activities"

    id = Column(Integer, primary_key=True, autoincrement=False)
    source = Column(String, nullable=True)  # "strava" | "garmin" ; NULL = strava (avant Garmin)
    name = Column(String)
    type = Column(String)
    sport_type = Column(String)

    start_date = Column(DateTime)  # UTC
    start_date_local = Column(DateTime)
    timezone = Column(String)

    distance_m = Column(Float)
    moving_time_s = Column(Integer)
    elapsed_time_s = Column(Integer)
    total_elevation_gain = Column(Float)
    # D- (2.0.0, app.fitness.elevation): value and its source "device" / "profile" / "estimated" / "none"
    elevation_loss_m = Column(Float, nullable=True)
    elevation_loss_source = Column(String, nullable=True)
    # D+ / D- read again on request (app.tracks.activity_climb): "profile" / "track", NULL = as recorded; the
    # recorded [D+, D-, D- source] is kept to return to it. A sync keeps the choice.
    elevation_choice = Column(String, nullable=True)
    elevation_recorded_json = Column(Text, nullable=True)
    # category chosen by the athlete (app.fitness.activity_category): run / trail / hike / other; the type of the
    # source kept as "type|sport_type" to return to it. A sync keeps the choice.
    category_override = Column(String, nullable=True)
    type_original = Column(String, nullable=True)

    average_speed = Column(Float)
    max_speed = Column(Float)
    average_heartrate = Column(Float, nullable=True)
    max_heartrate = Column(Float, nullable=True)
    average_cadence = Column(Float, nullable=True)
    suffer_score = Column(Float, nullable=True)
    workout_type = Column(Integer, nullable=True)

    # Geolocation + track: stored now for the heat map (feature 5), no re-sync needed
    start_lat = Column(Float, nullable=True)
    start_lng = Column(Float, nullable=True)
    summary_polyline = Column(Text, nullable=True)

    gear_id = Column(String, nullable=True)

    # Full source payload: features 2-4 can pick fields
    # not modelled here without re-syncing everything.
    raw_json = Column(Text)

    synced_at = Column(DateTime)

    # Weather cache (feature 2). The weather of a past day never changes: once
    # fetched it is permanent. weather_fetched_at distinguishes "never tried" (NULL)
    # from "tried, unavailable" (temp_c NULL but fetched_at set) so as not to hit
    # the API on every dashboard load for an activity without available data.
    weather_temp_c = Column(Float, nullable=True)
    weather_precip_mm = Column(Float, nullable=True)
    weather_wind_kmh = Column(Float, nullable=True)
    weather_code = Column(Integer, nullable=True)
    weather_fetched_at = Column(DateTime, nullable=True)


class DeletedActivity(Base):
    """Activity deleted by the athlete (app.fitness.deleted_activities): its row, to restore it; syncs leave it out."""

    __tablename__ = "deleted_activities"

    activity_id = Column(Integer, primary_key=True, autoincrement=False)
    name = Column(String)
    type = Column(String)
    start_date_local = Column(DateTime)
    distance_m = Column(Float)
    row_json = Column(Text, nullable=False)
    deleted_at = Column(DateTime, nullable=False)


class ActivityStream(Base):
    """Cache of an activity's streams (second-by-second HR / pace / time).

    Feature 2 (aerobic decoupling) only needs them for long runs -> no
    bulk fetch at sync (feature 1), on demand only (same principles
    as the weather cache: `fetched_at` set = "already tried", whether it succeeded or not,
    so as never to hit the API again for an activity without an HR sensor).
    """

    __tablename__ = "activity_streams"

    activity_id = Column(Integer, primary_key=True, autoincrement=False)
    time_json = Column(Text, nullable=True)  # seconds since start, JSON array
    heartrate_json = Column(Text, nullable=True)  # bpm, JSON array, same length as time
    distance_json = Column(Text, nullable=True)  # cumulative metres, JSON array
    altitude_json = Column(Text, nullable=True)  # metres, JSON array, same length as time (2.0.0)
    fetched_at = Column(DateTime, nullable=False)


class StrengthLog(Base):
    """Completed strength workout (strength log, see app.strength.journal)."""

    __tablename__ = "strength_log"

    id = Column(Integer, primary_key=True, autoincrement=True)
    date = Column(Date, nullable=False, index=True)
    session_id = Column(String, nullable=True)  # template workout (library); None = free workout
    name = Column(String, nullable=False)
    minutes = Column(Integer, nullable=True)
    created_at = Column(DateTime, nullable=False)
    # synced activity tagged as strength in the Overview tab (None = ticked in the plan or logged
    # from the Strength tab)
    activity_id = Column(Integer, nullable=True, index=True)
    done_pct = Column(Integer, nullable=True)  # part of the planned workout done; None = all of it
    done_sets = Column(Text, nullable=True)  # climbing circuit: {exercise id: sets done}, JSON; None = not entered
    done_equiv_m = Column(Float, nullable=True)  # unrounded energy equivalent at the time the sets were logged
    linked_manual = Column(Boolean, nullable=True)  # untagging the activity must preserve a manual log


class ActivityLaps(Base):
    """Cache of an activity's laps (original Garmin file), read on demand for the detail
    of a plan workout. `laps_json` NULL = already tried, no readable lap."""

    __tablename__ = "activity_laps"

    activity_id = Column(Integer, primary_key=True, autoincrement=False)
    laps_json = Column(Text, nullable=True)
    fetched_at = Column(DateTime, nullable=False)


class AthleteZones(Base):
    """Cache of the athlete's HR zones (id=1, single row).

    Refreshed periodically rather than on each call (the /athlete/zones endpoint
    almost never changes); `heart_rate_zones_json` remains usable even if a
    refresh fails (no loss of the last known value on network error).
    """

    __tablename__ = "athlete_zones"

    id = Column(Integer, primary_key=True)
    source = Column(String, nullable=True)  # source the zones come from; other source = refresh
    heart_rate_zones_json = Column(Text, nullable=True)  # [{"min":0,"max":125}, ...]
    fetched_at = Column(DateTime, nullable=False)


class AppSetting(Base):
    """App key/value settings (e.g. current training mode)."""

    __tablename__ = "app_settings"

    key = Column(String, primary_key=True)
    value = Column(Text, nullable=False)


class CustomWorkout(Base):
    """Workout created by the user. Blocks in the same format as the built-in
    library (app.workouts.library): symbolic intensities, paces recomputed."""

    __tablename__ = "custom_workouts"

    id = Column(Integer, primary_key=True, autoincrement=True)
    name = Column(String, nullable=False)
    category = Column(String, nullable=False)
    description = Column(Text, nullable=True)
    blocks_json = Column(Text, nullable=False)
    created_at = Column(DateTime, nullable=False)


class RaceEvent(Base):
    """Calendar race (target event, test...). Entered by the user."""

    __tablename__ = "race_events"

    id = Column(Integer, primary_key=True, autoincrement=True)
    name = Column(String, nullable=False)
    event_date = Column(Date, nullable=False)
    distance_km = Column(Float, nullable=True)
    target = Column(String, nullable=True)  # free text shown as entered: "sub 1h20", "finish"...
    # Season attributes (2.0.0, app.goals.races): NULL on rows created before them, filled by
    # goals.service.backfill_races at startup
    kind = Column(String, nullable=True)  # road / trail / other
    priority = Column(String, nullable=True)  # A / B / C
    elevation_gain_m = Column(Float, nullable=True)
    elevation_loss_m = Column(Float, nullable=True)
    target_kind = Column(String, nullable=True)  # time / finish
    target_s = Column(Integer, nullable=True)  # target time when target_kind == "time"
    cutoff_h = Column(Float, nullable=True)  # finish cut-off of the race, hours
    status = Column(String, nullable=True)  # planned / done / dns / dnf
    activity_id = Column(BigInteger, nullable=True)  # activity of the race once run
    from_plan = Column(Integer, nullable=True)  # 1: added when a plan with a race entered by hand was saved


class RaceCourse(Base):
    """Course of a race, read from a file (app.imports.course_file). A table of its own: the list of races, read by the
    plan at each computation, does not load the points."""

    __tablename__ = "race_courses"

    event_id = Column(Integer, primary_key=True, autoincrement=False)  # race_events.id
    file_name = Column(String, nullable=False)
    points_json = Column(Text, nullable=False)  # [[lat, lng, metres from the start, altitude or null]]
    distance_km = Column(Float, nullable=True)
    elevation_gain_m = Column(Float, nullable=True)
    elevation_loss_m = Column(Float, nullable=True)
    updated_at = Column(DateTime, nullable=False)


class MapTrack(Base):
    """Track saved in the Map tab (app.tracks): the points placed by the athlete, the legs between them, and the figures
    and outline shown in the list (read without loading the legs)."""

    __tablename__ = "map_tracks"

    id = Column(Integer, primary_key=True, autoincrement=True)
    name = Column(String, nullable=False)
    activity = Column(String, nullable=False)  # hike / run / trail / road / gravel / mtb
    points_json = Column(Text, nullable=False)  # [{"lat", "lng", "alt", "name"}], alt and name may be null
    legs_json = Column(Text, nullable=False)  # [{"by", "track", "ways", "error"}], see app.tracks
    outline_json = Column(Text, nullable=False)  # [[lat, lng]], a few dozen positions
    distance_km = Column(Float, nullable=False)
    elevation_gain_m = Column(Float, nullable=True)
    elevation_loss_m = Column(Float, nullable=True)
    time_s = Column(Integer, nullable=False)
    history = Column(Integer, nullable=True)  # 1: left unsaved, kept by a former version; no longer listed
    created_at = Column(DateTime, nullable=False)
    updated_at = Column(DateTime, nullable=False)


class SavedPlan(Base):
    """Saved preparation plan (Plan tab). `params_json`: plan settings
    (race resolved to date + distance); `payload_json`: full plan as
    generated at the last update (current version, see SavedPlanVersion). Past weeks
    stay frozen in it, the following ones are recomputed only on request (button
    "Update › From performed workouts"). `overrides_json`: user schedule changes
    (see app.plan.overrides), applied on top of the plan at display time."""

    __tablename__ = "saved_plans"

    id = Column(Integer, primary_key=True, autoincrement=True)
    name = Column(String, nullable=False)
    params_json = Column(Text, nullable=False)
    payload_json = Column(Text, nullable=False)
    created_at = Column(DateTime, nullable=False)
    updated_at = Column(DateTime, nullable=False)
    overrides_json = Column(Text, nullable=True)  # NULL = no change
    undo_json = Column(Text, nullable=True)  # changes before the last edits of the day (app.plan.saved_edits.undo)


class SavedPlanVersion(Base):
    """Version of a saved plan: generated plan + schedule changes at a given
    time (see app.plan.versions). The most recent (`number` max) is the current version,
    copied into SavedPlan; restoring an old version creates a new one."""

    __tablename__ = "saved_plan_versions"

    id = Column(Integer, primary_key=True, autoincrement=True)
    plan_id = Column(Integer, nullable=False, index=True)
    number = Column(Integer, nullable=False)  # 1, 2, 3... par plan
    kind = Column(String, nullable=False)  # creation | migration | update | restore
    summary = Column(Text, nullable=False)  # short summary of the changes
    details_json = Column(Text, nullable=True)  # detail of the changes (weeks, workouts)
    payload_json = Column(Text, nullable=False)
    overrides_json = Column(Text, nullable=True)
    created_at = Column(DateTime, nullable=False)
    # plan computation date (a restore keeps that of the restored version): runs
    # completed after it are "new" for this plan
    computed_at = Column(DateTime, nullable=False)


class DailyWellness(Base):
    """Health data of one day (resting HR, HRV, sleep, Body Battery, stress, steps...), one row
    per date. Provided by the sources that have them (Garmin); all columns are
    optional: a day without the watch on the wrist only has what was measured.
    `date` = wake-up day for sleep and HRV (night of 27 to 28 -> 28)."""

    __tablename__ = "daily_wellness"

    date = Column(Date, primary_key=True)
    source = Column(String, nullable=False)

    resting_hr = Column(Integer, nullable=True)  # bpm

    hrv_last_night = Column(Integer, nullable=True)  # ms, overnight average
    hrv_weekly_avg = Column(Integer, nullable=True)
    hrv_balanced_low = Column(Integer, nullable=True)  # bounds of the "balanced" zone (personal baseline)
    hrv_balanced_upper = Column(Integer, nullable=True)
    hrv_status = Column(String, nullable=True)  # BALANCED / UNBALANCED / LOW / POOR

    sleep_s = Column(Integer, nullable=True)
    deep_sleep_s = Column(Integer, nullable=True)
    rem_sleep_s = Column(Integer, nullable=True)
    light_sleep_s = Column(Integer, nullable=True)
    awake_sleep_s = Column(Integer, nullable=True)  # awakenings during the night
    sleep_score = Column(Integer, nullable=True)  # 0-100
    sleep_respiration = Column(Float, nullable=True)  # breaths / min, overnight average

    body_battery_max = Column(Integer, nullable=True)  # ~ level on waking
    body_battery_min = Column(Integer, nullable=True)
    stress_avg = Column(Integer, nullable=True)  # 0-100

    steps = Column(Integer, nullable=True)
    steps_goal = Column(Integer, nullable=True)
    floors_ascended = Column(Integer, nullable=True)
    active_kcal = Column(Integer, nullable=True)  # calories burned excluding resting metabolism
    intensity_moderate_min = Column(Integer, nullable=True)
    intensity_vigorous_min = Column(Integer, nullable=True)  # comptent double (recommandation OMS)

    fetched_at = Column(DateTime, nullable=False)


class ActivityFeedback(Base):
    """Feedback on a completed workout, entered by the user: session RPE (1-10, Foster 2001),
    reported pain (see app.plan.feedback), the D+ of an indoor session, a MAS test. Key = id of the synced activity."""

    __tablename__ = "activity_feedback"

    activity_id = Column(Integer, primary_key=True)
    rpe = Column(Integer, nullable=True)
    pain = Column(Boolean, nullable=False, default=False)
    # D+ entered for a session recorded without elevation (stairs, treadmill incline; 2.0.0, app.fitness.elevation)
    vertical_m = Column(Integer, nullable=True)
    # MAS test chosen for a run (key of app.fitness.mas_test.PROTOCOLS) and the MAS it gave (km/h)
    mas_test = Column(String, nullable=True)
    mas_test_kmh = Column(Float, nullable=True)
    updated_at = Column(DateTime, nullable=False)

    def is_empty(self) -> bool:
        """Nothing entered any more: the row can go."""
        return self.rpe is None and not self.pain and not self.vertical_m and not self.mas_test
