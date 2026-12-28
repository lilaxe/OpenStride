"""Zones kept on this computer: paths and roads to draw tracks without connection (app.tracks.road_data), map images already seen
(app.maps.zones). PUT and DELETE only: a web page of elsewhere cannot send them."""

from typing import Annotated

from fastapi import APIRouter, HTTPException, Path

from app.maps import tiles, zones
from app.tracks import road_data

router = APIRouter(prefix="/api/offline")
Zone = Annotated[str, Path(pattern=rf"^{road_data.NAME.pattern}$")]


@router.get("")
def get_offline():
    """Everything kept, zone by zone: {"roads": road_data.state(), "images": zones.kept()}."""
    return {"roads": road_data.state(), "images": zones.kept()}


@router.get("/roads")
def get_roads():
    """The road data alone: quick, read while a download runs and before a way is asked for."""
    return road_data.state()


@router.get("/catalogue")
def get_catalogue():
    """{"zones": {name: bytes}}: those with paths to download."""
    return {"zones": road_data.catalogue()}


@router.put("/roads/{zone}")
def download_roads(zone: Zone):
    """Starts a download, or puts it behind the others."""
    try:
        road_data.download(zone)
    except road_data.DownloadError as e:
        raise HTTPException(409, str(e)) from e
    return road_data.state()


@router.delete("/roads/{zone}")
def delete_roads(zone: Zone):
    """Deletes the paths of a zone; its download stops."""
    road_data.delete(zone)
    return road_data.state()


@router.delete("/roads/{zone}/download")
def cancel_roads(zone: Zone):
    """Stops a download; what was there before it stays, and what it has just finished too."""
    road_data.cancel(zone)
    return road_data.state()


@router.delete("/images/{zone}/{kind}")
def delete_images(zone: Zone, kind: str):
    """Deletes the images of one map in one zone; they are downloaded again when a map shows them."""
    if kind not in tiles.LAYERS:
        raise HTTPException(404, "unknown map")
    zones.delete(zone, kind)
    return get_offline()
