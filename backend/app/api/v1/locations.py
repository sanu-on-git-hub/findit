from fastapi import APIRouter, Depends, Query

from app.api.deps import get_location_service
from app.core.security import get_current_user_id
from app.schemas.transit import LocationSearchResponse, LocationSearchResult
from app.services.location_service import LocationService

router = APIRouter()


@router.get("/locations/search", response_model=LocationSearchResponse)
async def search_locations(
    q: str = Query(default="", max_length=120),
    lat: float | None = Query(default=None, ge=-90.0, le=90.0),
    lng: float | None = Query(default=None, ge=-180.0, le=180.0),
    mode: str | None = Query(default=None, max_length=32),
    limit: int = Query(default=10, ge=1, le=25),
    user_id: str = Depends(get_current_user_id),
    service: LocationService = Depends(get_location_service),
) -> LocationSearchResponse:
    """Search destinations across saved places, landmarks, mode-filtered stops/stations, trains/buses, and OSM Nominatim."""
    return await service.search_locations_with_geocoding(
        query=q, lat=lat, lng=lng, user_id=user_id, limit=limit, mode=mode
    )


@router.get("/locations/reverse", response_model=LocationSearchResult)
async def reverse_geocode_location(
    lat: float = Query(..., ge=-90.0, le=90.0),
    lng: float = Query(..., ge=-180.0, le=180.0),
    service: LocationService = Depends(get_location_service),
) -> LocationSearchResult:
    """Resolve raw GPS coordinates to a readable locality and nearest bus stop."""
    return await service.reverse_geocode(lat=lat, lng=lng)
