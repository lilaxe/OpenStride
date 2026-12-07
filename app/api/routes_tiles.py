"""Map tiles (heat map background) served from the disk cache."""

from fastapi import APIRouter, Response

from app.maps.tiles import get_tile

router = APIRouter(prefix="/api/tiles")


@router.get("/{z}/{x}/{y}.png")
def tile(z: int, x: int, y: int):
    """PNG tile (z/x/y) of the base map, from the disk cache or downloaded."""
    data = get_tile(z, x, y)
    if data is None:
        return Response(status_code=404)
    # A tile almost never changes: the WebView can keep it for a long time.
    return Response(content=data, media_type="image/png", headers={"Cache-Control": "public, max-age=2592000"})
