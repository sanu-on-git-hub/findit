from fastapi import APIRouter, Depends, Query

from app.api.deps import get_route_engine
from app.schemas.transit import MasterHubRecoveryResponse
from app.services.route_engine import RouteEngine

router = APIRouter()


@router.get("/hubs/master", response_model=MasterHubRecoveryResponse)
async def get_master_hub_recovery(
    lat: float = Query(..., ge=-90.0, le=90.0),
    lng: float = Query(..., ge=-180.0, le=180.0),
    dest_lat: float | None = Query(default=None, ge=-90.0, le=90.0),
    dest_lng: float | None = Query(default=None, ge=-180.0, le=180.0),
    dest_name: str | None = Query(default=None, max_length=200),
    engine: RouteEngine = Depends(get_route_engine),
) -> MasterHubRecoveryResponse:
    """Locate nearest high-connectivity Master Bus Hubs and onward options anywhere in India."""
    return await engine.get_master_hub_recovery_async(
        lat=lat,
        lng=lng,
        dest_lat=dest_lat,
        dest_lng=dest_lng,
        dest_name=dest_name,
    )
