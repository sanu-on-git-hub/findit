from fastapi import APIRouter, Depends, Query

from app.api.deps import get_location_service
from app.schemas.transit import NearbyStopsResponse
from app.services.location_service import LocationService

router = APIRouter()


@router.get("/stops/nearby", response_model=NearbyStopsResponse)
async def get_nearby_stops(
    lat: float = Query(..., ge=-90.0, le=90.0),
    lng: float = Query(..., ge=-180.0, le=180.0),
    radius_m: int = Query(default=900, ge=100, le=10000),
    limit: int = Query(default=15, ge=1, le=50),
    mode: str = Query(
        default="all",
        pattern="^(all|bus|city_bus|express_bus|train|local|express_train|metro|mono)$",
    ),
    service: LocationService = Depends(get_location_service),
) -> NearbyStopsResponse:
    """Find bus, local train, metro & monorail stops near the commuter's current GPS position."""
    return await service.get_nearby_stops_async(
        lat=lat, lng=lng, radius_m=radius_m, limit=limit, mode=mode
    )
