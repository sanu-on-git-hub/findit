from fastapi import APIRouter, Depends

from app.api.deps import get_transit_repository
from app.repositories.transit_repository import TransitRepository
from app.schemas.transit import OperatorOut, OperatorsResponse
from app.services.live_feed_sync_service import get_live_feed_sync_service

router = APIRouter()


@router.get("/feeds/status")
def get_feeds_status(repo: TransitRepository = Depends(get_transit_repository)) -> dict:
    """Report connected real-time GTFS-RT, Indian Railways Live API, OSM & Google Maps feed status."""
    return get_live_feed_sync_service().get_feed_status(repo)


@router.post("/feeds/sync")
async def trigger_feeds_sync(repo: TransitRepository = Depends(get_transit_repository)) -> dict:
    """Trigger an immediate poll of all configured GTFS-RT & live transit adapters."""
    sync_svc = get_live_feed_sync_service()
    ingested = await sync_svc.sync_once(repo)
    return {
        "ingested_pings": ingested,
        "status": sync_svc.get_feed_status(repo),
    }


@router.get("/operators", response_model=OperatorsResponse)
def list_operators(repo: TransitRepository = Depends(get_transit_repository)) -> OperatorsResponse:
    """List supported Mumbai-region bus operators and live GPS feed availability."""
    ops = repo.list_operators()
    return OperatorsResponse(
        operators=[
            OperatorOut(
                code=op.code,
                name=op.name,
                status=op.status,
                live_gps_available=op.live_gps_available,
                last_feed_sync_at=op.last_feed_sync_at,
            )
            for op in ops
        ]
    )
