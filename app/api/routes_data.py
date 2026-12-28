"""Data of the application: backup and restore, deleted activities, version."""

from datetime import date

from fastapi import APIRouter, Header, HTTPException, Request, Response
from fastapi.concurrency import run_in_threadpool

from app.api.deps import DbSession
from app.config import DATA_DIR
from app.db.models import Activity
from app.fitness import cache as fitness_cache
from app.fitness import deleted_activities
from app.maps import tiles
from app.season.race_links import backfill_races
from app.system import backup, version
from app.tracks import road_data

router = APIRouter(prefix="/api")


@router.get("/version")
def get_version():
    """Version of the application and the one published (app.system.version)."""
    return version.status()


@router.get("/storage")
def get_storage():
    """Bytes the application keeps on this computer: map tiles (app.maps.tiles), paths and roads (app.tracks.road_data), and the
    database with its side files."""
    database = sum(p.stat().st_size for p in DATA_DIR.glob("trainingapp.db*"))
    return {"maps": tiles.cache_bytes(), "roads": road_data.total_bytes(), "database": database}


@router.delete("/storage/maps")
def clear_maps():
    """Delete the map tiles kept on disk; they are downloaded again when a map shows them."""
    tiles.clear_cache()
    return get_storage()


@router.get("/backup")
def get_backup():
    """Backup file of the user's data (app.system.backup), downloaded by the browser."""
    return Response(backup.to_text(backup.export_data()), media_type="application/json",
                    headers={"Content-Disposition": f'attachment; filename="openstride-backup-{date.today()}.json"'})


@router.post("/backup")
async def restore_backup(request: Request, x_openstride_restore: str = Header("")):
    """Replace the user's data by those of a backup file (raw request body). The custom header stops another web page
    from doing it (see POST /api/reset); the state before is kept in the data folder."""
    if x_openstride_restore != "confirm":
        raise HTTPException(403, "restore refused: request not sent by the application")
    try:
        counts, before = await run_in_threadpool(backup.restore_from_interface, await request.body())
    except ValueError as e:
        raise HTTPException(400, str(e)) from e
    fitness_cache.invalidate()
    return {"restored": counts, "before": str(before)}


@router.get("/activities/deleted")
def get_deleted_activities(db: DbSession):
    return deleted_activities.listed(db)


@router.delete("/activities/{activity_id}")
def delete_activity(activity_id: int, db: DbSession):
    """Delete an activity: out of every computation and of the next syncs, until it is restored."""
    a = db.get(Activity, activity_id)
    if a is None:
        raise HTTPException(404, "activity not found")
    deleted_activities.delete(db, a)
    backfill_races(db)
    fitness_cache.invalidate()
    return {"deleted": activity_id}


@router.post("/activities/{activity_id}/restore")
def restore_activity(activity_id: int, db: DbSession):
    if not deleted_activities.restore(db, activity_id):
        raise HTTPException(404, "activity not among the deleted ones")
    backfill_races(db)
    fitness_cache.invalidate()
    return {"restored": activity_id}
