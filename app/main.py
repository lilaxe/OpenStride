"""Entry point: FastAPI API + frontend files, served in a pywebview window."""

import logging
import os
import socket
import threading
from contextlib import asynccontextmanager

import uvicorn
import webview
from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app import reset
from app.api.routes_fitness import router as fitness_router
from app.api.routes_goals import router as goals_router
from app.api.routes_health import router as health_router
from app.api.routes_plan import router as plan_router
from app.api.routes_strava import router as strava_router
from app.api.routes_strength import router as strength_router
from app.api.routes_data import router as data_router
from app.api.routes_sync import router as sync_router
from app.api.routes_terrain import router as terrain_router
from app.api.routes_interruption import router as interruption_router
from app.api.routes_offline import router as offline_router
from app.api.routes_tiles import router as tiles_router
from app.api.routes_tracks import router as tracks_router
from app.api.routes_tuning import router as tuning_router
from app.api.routes_workouts import router as workouts_router
from app.config import APP_HOST, APP_PORT, BASE_DIR, DATA_DIR, PRIVATE_DIR
from app.db.database import SessionLocal, engine, init_db
from app.plan.saved import follow_all_in_background
from app.system import taskbar
from app.tracks import local_router

WEB_DIR = BASE_DIR / "app" / "web" / "static"
# The window keeps a disk cache (profile private/webview): without this header, an update
# of the CSS / JS does not show up. "no-cache" = revalidation on each load (304 if
# unchanged), negligible locally.
NO_CACHE = {"Cache-Control": "no-cache"}


class FrontendFiles(StaticFiles):
    """Frontend files, always revalidated with the server."""

    def file_response(self, *args, **kwargs):
        response = super().file_response(*args, **kwargs)
        response.headers.update(NO_CACHE)
        return response


def _backfill_races() -> None:
    """2.0.0 data of rows stored before it: D- of activities (fitness.elevation.backfill_losses), then season
    attributes of races (season.race_links.backfill_races, which copies the D- of the race run)."""
    from app.fitness.elevation import backfill_losses
    from app.season.race_links import backfill_races

    with SessionLocal() as db:
        backfill_losses(db)
        backfill_races(db)


init_db()
_backfill_races()


@asynccontextmanager
async def _lifespan(_app: FastAPI):
    follow_all_in_background()  # race times / level / history precomputed for the Plan tab, saved plans in step
    yield
    local_router.stop()


app = FastAPI(title="OpenStride", lifespan=_lifespan)
app.include_router(sync_router)
app.include_router(data_router)
app.include_router(strava_router)
app.include_router(fitness_router)
app.include_router(goals_router)
app.include_router(health_router)
app.include_router(tiles_router)
app.include_router(tracks_router)
app.include_router(offline_router)
app.include_router(workouts_router)
app.include_router(strength_router)
app.include_router(interruption_router)
app.include_router(plan_router)
app.include_router(tuning_router)
app.include_router(terrain_router)


app.mount("/static", FrontendFiles(directory=WEB_DIR), name="static")


APP_ORIGIN = f"http://{APP_HOST}:{APP_PORT}"


@app.post("/api/reset")
def reset_application(request: Request, x_openstride_reset: str = Header("")):
    """Back to the state of a fresh clone (app/reset.py): the window closes, then private/ is emptied
    except the backup and the demo folder, with the database and caches of OPENSTRIDE_DATA_DIR.
    Reopening the application starts from scratch.

    Header `X-OpenStride-Reset: confirm` required: a custom header makes a browser send a preflight
    request, which this server never accepts, so another web page cannot trigger a reset; a request
    carrying the Origin of another site is refused as well."""
    origin = request.headers.get("origin")
    if x_openstride_reset != "confirm" or (origin and origin not in (APP_ORIGIN, f"http://localhost:{APP_PORT}")):
        raise HTTPException(403, "reset refused: request not sent by the application")
    if reset.is_demo(DATA_DIR):
        raise HTTPException(409, "reset not available with the demo database (OPENSTRIDE_DATA_DIR=private/demo)")
    try:
        reset.request(DATA_DIR)
    except OSError as e:
        raise HTTPException(500, f"reset not possible: {e}") from e
    return {"closing": True}


@app.get("/")
def index():
    return FileResponse(WEB_DIR / "index.html", headers=NO_CACHE)


LOG_FORMAT = "[openstride] %(asctime)s %(levelname)-7s %(name)s: %(message)s"
LOG_DATE_FORMAT = "%H:%M:%S"


# log_config=None: uvicorn messages go through the application logger (same prefix)
_server = uvicorn.Server(uvicorn.Config(app, host=APP_HOST, port=APP_PORT, log_level="warning", log_config=None))


def _run_server() -> None:
    _server.run()


def _port_free(host: str, port: int) -> bool:
    """The port is free (no other OpenStride instance nor other server on it)."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        try:
            s.bind((host, port))
        except OSError:
            return False
    return True


PORT_BUSY_HTML = f"""<!doctype html><meta charset="utf-8">
<body style="font-family:sans-serif;background:#161a18;color:#e8ece9;padding:32px;line-height:1.5">
<h2>Port {APP_PORT} already in use</h2>
<p>Another application, probably another OpenStride installation, is already running on
<code>http://{APP_HOST}:{APP_PORT}</code>. This window would show <b>its</b> data (plans, activities).</p>
<p>Close the other instance, or give this installation another port: line
<code>APP_PORT=8001</code> in <code>private/.env</code> (Strava: update the callback address).</p>
</body>"""


def _open_window(**window) -> None:
    """Application window, with its icon and its own taskbar button on Windows; returns once it is closed."""
    taskbar.name_process()
    taskbar.tag_window(webview.create_window(taskbar.NAME, **window))
    # WebView2 profile (localStorage: tab preferences) in private/ rather than in
    # a temporary folder outside the project, erased at each launch in private mode.
    webview.start(private_mode=False, storage_path=str(PRIVATE_DIR / "webview"),
                  icon=str(taskbar.ICON) if os.name == "nt" else None)


def main() -> None:
    """Start the API server in a thread, then open the application window."""
    # Everything written to the console (application logs, uvicorn warnings) starts with
    # "[openstride]"; uvicorn stays at warning.
    logging.basicConfig(level=logging.WARNING, format=LOG_FORMAT, datefmt=LOG_DATE_FORMAT)
    logging.getLogger("app").setLevel(logging.INFO)

    if not _port_free(APP_HOST, APP_PORT):
        # without this check, the server fails silently and the window shows the other instance
        logging.getLogger("app").error("Port %s already in use: dashboard not started", APP_PORT)
        _open_window(html=PORT_BUSY_HTML, width=700, height=360)
        return

    server_thread = threading.Thread(target=_run_server, daemon=True)
    server_thread.start()

    # plan workouts export (.zip): download allowed ("Save as" window)
    webview.settings["ALLOW_DOWNLOADS"] = True
    _open_window(url=f"http://{APP_HOST}:{APP_PORT}/", width=1100, height=800)
    if reset.requested_here:
        # window closed by a reset: the server stops (requests in progress, a sync included, end first) so
        # that nothing writes the database again, connections are released, then the WebView2 profile is
        # given a few seconds to be freed; whatever is still locked is deleted at the next start
        _server.should_exit = True
        server_thread.join(timeout=30)
        for worker in threading.enumerate():
            if worker.name == "plan-cache-warmup":  # Plan tab precomputation (app/plan/service.py)
                worker.join(timeout=30)
        engine.dispose()
        left = reset.apply(wait_s=10)
        log = logging.getLogger("app")
        if left:
            log.warning("Reset: %s still in use, deleted at the next start", ", ".join(p.name for p in left))
        else:
            log.info("Reset done: the next start is a fresh installation")


def _close_window_soon() -> None:
    """Closes the window shortly after the reset answer has left (app/reset.py)."""
    threading.Timer(0.5, lambda: [w.destroy() for w in list(webview.windows)]).start()


reset.on_request = _close_window_soon


if __name__ == "__main__":
    main()
