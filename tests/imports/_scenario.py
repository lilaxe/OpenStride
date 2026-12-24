"""Import scenario, run in a subprocess on a temporary database (OPENSTRIDE_DATA_DIR): prints a JSON report."""

import gzip
import io
import json
import zipfile
from datetime import datetime, timedelta

from app.db.database import SessionLocal, init_db
from app.db.models import Activity, ActivityLaps, ActivityStream
from app.imports.service import import_file, import_upload
from app.sources.sync_state import drop_imported_duplicates, purge_other_sources


def gpx(start: datetime, points: int = 120, hr: bool = True, name: str = "Morning run") -> bytes:
    """~3.6 m/s eastwards, one point per second, climbing 10 m."""
    rows = []
    for i in range(points):
        t = (start + timedelta(seconds=i)).strftime("%Y-%m-%dT%H:%M:%SZ")
        ext = f"<extensions><gpxtpx:TrackPointExtension><gpxtpx:hr>{140 + i % 5}</gpxtpx:hr></gpxtpx:TrackPointExtension></extensions>" if hr else ""
        rows.append(f'<trkpt lat="45.0" lon="{5.0 + i * 0.00005}"><ele>{200 + i * 10 / points:.1f}</ele><time>{t}</time>{ext}</trkpt>')
    return (f'<gpx xmlns="http://www.topografix.com/GPX/1/1" xmlns:gpxtpx="http://www.garmin.com/xmlschemas/TrackPointExtension/v1">'
            f'<trk><name>{name}</name><type>running</type><trkseg>{"".join(rows)}</trkseg></trk></gpx>').encode()


def tcx(start: datetime, points: int = 90) -> bytes:
    rows = []
    for i in range(points):
        t = (start + timedelta(seconds=i)).strftime("%Y-%m-%dT%H:%M:%SZ")
        rows.append(f"<Trackpoint><Time>{t}</Time><AltitudeMeters>100</AltitudeMeters><DistanceMeters>{i * 3.0}</DistanceMeters>"
                    f"<HeartRateBpm><Value>150</Value></HeartRateBpm></Trackpoint>")
    s = start.strftime("%Y-%m-%dT%H:%M:%SZ")
    return (f'<TrainingCenterDatabase xmlns="http://www.garmin.com/xmlschemas/TrainingCenterDatabase/v2"><Activities><Activity Sport="Running">'
            f'<Lap StartTime="{s}"><TotalTimeSeconds>{points}</TotalTimeSeconds><DistanceMeters>{points * 3.0}</DistanceMeters>'
            f'<Track>{"".join(rows)}</Track></Lap></Activity></Activities></TrainingCenterDatabase>').encode()


def main() -> dict:
    init_db()
    db = SessionLocal()
    day = datetime(2026, 5, 4, 7, 0, 0)
    out = {}

    first = import_file(db, "run.gpx", gpx(day))
    act = db.get(Activity, first["id"])
    stream = db.get(ActivityStream, act.id)
    out["gpx"] = {"status": first["status"], "id_negative": act.id < 0, "source": act.source, "type": act.type,
                  "distance_m": round(act.distance_m), "hr": round(act.average_heartrate), "gain": act.total_elevation_gain,
                  "polyline": bool(act.summary_polyline), "stream_hr": bool(stream.heartrate_json), "name": act.name,
                  "synced_at_none": act.synced_at is None, "loss": act.elevation_loss_m,
                  "loss_source": act.elevation_loss_source, "altitude_points": len(json.loads(stream.altitude_json or "[]")),
                  "time_points": len(json.loads(stream.time_json or "[]"))}
    out["same_file_again"] = import_file(db, "run.gpx", gpx(day))["status"]

    bare = import_file(db, "bare.gpx", gpx(day + timedelta(days=1), hr=False))
    bare_stream = db.get(ActivityStream, bare["id"])
    out["gpx_without_hr"] = {"status": bare["status"], "stream_row": bare_stream is not None, "stream_hr": bare_stream.heartrate_json}

    t = import_file(db, "run.tcx", tcx(day + timedelta(days=2)))
    t_act = db.get(Activity, t["id"])
    out["tcx"] = {"status": t["status"], "type": t_act.type, "distance_m": round(t_act.distance_m), "laps": bool(db.get(ActivityLaps, t_act.id).laps_json)}

    out["garbage"] = import_file(db, "x.fit", b"not a fit file")["status"]
    out["bad_extension"] = import_upload(db, "notes.txt", b"hello")[0]["status"]

    bundle = io.BytesIO()
    with zipfile.ZipFile(bundle, "w") as z:
        z.writestr("export/a.gpx", gpx(day + timedelta(days=3)))
        z.writestr("export/b.tcx.gz", gzip.compress(tcx(day + timedelta(days=4))))
        z.writestr("export/readme.txt", "ignored")
    out["zip"] = [r["status"] for r in import_upload(db, "export.zip", bundle.getvalue())]

    # a sync of another source never purges imports
    db.add(Activity(id=1, source="garmin", name="synced", type="Run", start_date=datetime(2026, 1, 1)))
    db.add(Activity(id=2, source="strava", name="other source", type="Run", start_date=datetime(2026, 1, 2)))
    db.commit()
    purged = purge_other_sources(db, "garmin")
    db.commit()
    out["purge"] = {"purged": purged, "imports_left": db.query(Activity).filter(Activity.source == "import").count()}

    # the same run synced afterwards: kept once (the synced one)
    db.add(Activity(id=3, source="garmin", name="same run", type="Run", start_date=day + timedelta(seconds=20)))
    db.commit()
    dropped = drop_imported_duplicates(db)
    db.commit()
    db.expire_all()  # bulk delete: forget the objects loaded before
    out["twin"] = {"dropped": dropped, "import_left": db.get(Activity, first["id"]) is not None,
                   "stream_left": db.get(ActivityStream, first["id"]) is not None}

    # a run synced first, then imported: refused as a duplicate
    out["import_after_sync"] = import_file(db, "run.gpx", gpx(day + timedelta(seconds=30)))["status"]

    # two recordings of a run (watch and phone): importing one again adds nothing
    pair = day + timedelta(days=10)
    db.add_all([Activity(id=i, source="garmin", name="twin", type="Run", start_date=pair + timedelta(seconds=i)) for i in (10, 11)])
    db.commit()
    out["import_with_two_twins"] = [import_file(db, "run.gpx", gpx(pair))["status"] for _ in range(2)]
    db.close()

    # HTTP route: raw body upload, then the Database tab list with its origin
    from fastapi.testclient import TestClient

    from app.main import app

    client = TestClient(app)
    new_day = datetime(2026, 6, 1, 7, 0, 0)
    up = client.post("/api/import?filename=route.gpx", content=gpx(new_day, name="Uploaded run"))
    again = client.post("/api/import?filename=route.gpx", content=gpx(new_day, name="Uploaded run"))
    bad = client.post("/api/import?filename=route.fit", content=b"garbage")
    rows = client.get("/api/activities?limit=200").json()
    by_name = {r["name"]: r for r in rows}
    out["route"] = {
        "upload": [up.status_code, up.json()["imported"], up.json()["results"][0]["status"]],
        "again": [again.status_code, again.json()["duplicates"]],
        "bad": [bad.status_code, bad.json()["errors"]],
        "origin_import": [by_name["Uploaded run"]["origin"], by_name["Uploaded run"]["source"]],
        "origin_sync": [by_name["synced"]["origin"], by_name["synced"]["source"]],
    }
    return out


if __name__ == "__main__":
    print(json.dumps(main()))
