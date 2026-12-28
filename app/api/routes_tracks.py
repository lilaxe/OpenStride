"""Tracks of the Map tab: way between the points, place search, GPX files, saved tracks (app.tracks)."""

import re
import unicodedata
from datetime import date
from typing import Annotated, Literal
from urllib.parse import quote

from fastapi import APIRouter, HTTPException, Query, Request, Response
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, Field, model_validator

from app.api.deps import DbSession
from app.fitness.ride_speed import ride_speed_kmh
from app.fitness.running_tolerance import easy_speed_kmh
from app.imports.parse import ImportFileError
from app.tracks import gpx, legs as track_legs, places, store
from app.tracks.routing import BIKES
from app.tracks.summary import summary

router = APIRouter(prefix="/api/tracks")

Lat = Annotated[float, Field(ge=-85, le=85)]
Lng = Annotated[float, Field(ge=-180, le=180)]
Place = tuple[Lat, Lng, float | None]
MAX_POINTS = 100


class Point(BaseModel):
    """Point placed by the athlete; its name when it comes from the place search."""
    lat: Lat
    lng: Lng
    alt: float | None = None
    name: Annotated[str, Field(max_length=places.MAX_NAME)] | None = None


class Leg(BaseModel):
    by: Literal["path", "line", "file"]
    track: Annotated[list[Place], Field(min_length=2, max_length=60_000)] | None = None  # None: to draw; 400 km of paths
    ways: dict[str, int] | None = None
    error: str | None = None
    rough: bool = False  # drawn while the usual service was busy


class Track(BaseModel):
    activity: Literal["hike", "run", "trail", "road", "gravel", "mtb"]
    points: Annotated[list[Point], Field(min_length=1, max_length=MAX_POINTS)]
    legs: list[Leg]

    @model_validator(mode="after")
    def one_leg_between_two_points(self):
        if len(self.legs) != len(self.points) - 1:
            raise ValueError("one leg between two points")
        return self


class NamedTrack(Track):
    name: Annotated[str, Field(min_length=1, max_length=80, pattern=r"\S")]


def _speed(db, activity: str) -> float:
    today = date.today()
    return ride_speed_kmh(db, activity, today) if activity in BIKES else easy_speed_kmh(db, today)


def _drawn(db, track: Track) -> dict:
    """The track with all its legs, and its figures."""
    pins, legs = track_legs.complete(track.activity, [[p.lat, p.lng, p.alt] for p in track.points],
                                     [leg.model_dump(mode="json") for leg in track.legs])
    points = [{"lat": lat, "lng": lng, "alt": alt, "name": p.name} for (lat, lng, alt), p in zip(pins, track.points)]
    return {"activity": track.activity, "points": points, "legs": legs,
            "figures": summary(track.activity, legs, _speed(db, track.activity))}


@router.post("/draw")
def draw(track: Track, db: DbSession):
    """Draws the legs whose `track` is null; a leg without a way is a straight line with its `error`."""
    return _drawn(db, track)


@router.get("/places")
def find_places(q: str = Query(min_length=2, max_length=120), lat: float | None = Query(None, ge=-90, le=90),
                lng: float | None = Query(None, ge=-180, le=180)):
    """Places by name or coordinates; those around lat / lng first."""
    try:
        return {"places": places.search(q, (lat, lng) if lat is not None and lng is not None else None)}
    except places.SearchError as e:
        raise HTTPException(502, str(e)) from e


@router.post("/read")
async def read_file(request: Request, db: DbSession, filename: str = Query(min_length=1, max_length=255)):
    """Track of a file (.gpx, .tcx, .fit, .kml; raw request body), its way kept as it is; nothing is saved."""
    try:
        read = await run_in_threadpool(gpx.read, filename, await request.body())
    except ImportFileError as e:
        raise HTTPException(400, str(e)) from e
    figures = await run_in_threadpool(lambda: summary("run", read["legs"], _speed(db, "run")))
    return {**read, "figures": figures}


def _file(name: str, activity: str, legs: list[dict]) -> Response:
    plain = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()
    plain = re.sub(r"[^A-Za-z0-9 ._+-]+", "", plain).strip(" .") or "track"
    clean = re.sub(r'[\\/:*?"<>|\x00-\x1f]+', "", name).strip(" .") or "track"
    return Response(gpx.write(name, activity, track_legs.whole(legs)), media_type="application/gpx+xml",
                    headers={"Content-Disposition": f"attachment; filename=\"{plain}.gpx\"; filename*=UTF-8''{quote(clean)}.gpx"})


@router.post("/gpx")
def write_gpx(track: NamedTrack):
    """GPX file of a track, saved or not."""
    if any(leg.track is None for leg in track.legs) or not track.legs:
        raise HTTPException(422, "track not drawn")
    return _file(track.name, track.activity, [leg.model_dump(mode="json") for leg in track.legs])


@router.get("")
def list_tracks(db: DbSession):
    return {"tracks": store.listed(db)}


@router.post("")
def add_track(track: NamedTrack, db: DbSession):
    return _save(db, track)


@router.put("/{track_id}")
def replace_track(track_id: int, track: NamedTrack, db: DbSession):
    return _save(db, track, track_id)


def _save(db, track: NamedTrack, track_id: int | None = None) -> dict:
    if len(track.points) < 2:
        raise HTTPException(422, "a track needs two points")
    drawn = _drawn(db, track)
    saved = store.save(db, track.name.strip(), track.activity, drawn["points"], drawn["legs"], drawn["figures"], track_id)
    if saved is None:
        raise HTTPException(404, "track not found")
    return {**saved, "figures": drawn["figures"]}


@router.get("/{track_id}")
def get_track(track_id: int, db: DbSession):
    """A saved track with its legs; its time follows the current level of the athlete."""
    track = store.get(db, track_id)
    if track is None:
        raise HTTPException(404, "track not found")
    return {**track, "figures": summary(track["activity"], track["legs"], _speed(db, track["activity"]))}


@router.delete("/{track_id}")
def delete_track(track_id: int, db: DbSession):
    if not store.delete(db, track_id):
        raise HTTPException(404, "track not found")
    return {"deleted": track_id}
