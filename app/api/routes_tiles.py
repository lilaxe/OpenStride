"""Map tiles served from the disk cache: 2D map background, and the named layers of the 3D map."""

from fastapi import APIRouter, Query, Response

from app.maps.altitude import altitudes
from app.maps.tiles import get_layer_tile, get_tile

router = APIRouter(prefix="/api/tiles")


@router.get("/{z}/{x}/{y}.png")
def tile(z: int, x: int, y: int):
    """PNG tile (z/x/y) of the base map, from the disk cache or downloaded."""
    data = get_tile(z, x, y)
    if data is None:
        return Response(status_code=404)
    # A tile almost never changes: the WebView can keep it for a long time.
    return Response(content=data, media_type="image/png", headers={"Cache-Control": "public, max-age=2592000"})


@router.get("/altitude")
def altitude(lat: float = Query(ge=-85, le=85), lng: float = Query(ge=-180, le=180)):
    """Altitude (m) of a place, read in the elevation tiles of the 3D map; None without its tile."""
    return {"altitude_m": altitudes([(lat, lng)])[0]}


@router.get("/layer/{layer}/{z}/{x}/{y}")
def layer_tile(layer: str, z: int, x: int, y: int):
    """Tile z/x/y of a named layer of the 3D map (app.maps.tiles.LAYERS: backgrounds, elevation, pistes).
    404 when there is none: the map leaves that square empty (or flat, for the elevation)."""
    hit = get_layer_tile(layer, z, x, y)
    if hit is None:
        return Response(status_code=404)
    data, media, own = hit
    # a fallback tile (layer without tile here, or not answering) is kept one day only: the layer's own
    # tile replaces it once available
    age = 2592000 if own else 86400
    return Response(content=data, media_type=media, headers={"Cache-Control": f"public, max-age={age}"})
