from fastapi import APIRouter, Depends, HTTPException, Query, status

from app.api.deps import get_route_schedule_service, get_transit_repository
from app.repositories.transit_repository import TransitRepository
from app.schemas.transit import RailSearchResponse, RouteScheduleResponse
from app.services.arrival_engine import ArrivalEngine
from app.services.live_feed_sync_service import get_live_feed_sync_service
from app.services.route_schedule_service import RouteScheduleService

router = APIRouter()


@router.get("/rail/live/{train_number}")
async def get_live_train_status(
    train_number: str,
    repo: TransitRepository = Depends(get_transit_repository),
) -> dict:
    """Fetch live Indian Railways running status (uses IR Live API if configured, else live schedule sync)."""
    sync_svc = get_live_feed_sync_service()
    external = await sync_svc.indian_railways.fetch_live_train_status(train_number)
    if external is not None:
        return {"source": "indian_railways_live_api", **external}

    digits = "".join(ch for ch in train_number if ch.isdigit())
    matched = next(
        (
            r
            for r in repo.store.routes.values()
            if (digits and digits in r.route_number) or train_number.lower() in r.route_number.lower()
        ),
        None,
    )
    if matched is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Train '{train_number}' not found in loaded schedules (configure IR_LIVE_API_KEY for live lookup)",
        )
    live_list = ArrivalEngine(repo).compute_live_route_positions(matched)
    pos = live_list[0] if live_list else None
    return {
        "source": pos.tracking_mode if pos else "live_schedule_sync",
        "train_number": matched.route_number,
        "train_name": matched.route_name,
        "route_id": matched.id,
        "runs_daily": matched.runs_daily,
        "operating_days": list(matched.operating_days),
        "current_station_name": pos.current_stop_name if pos else "",
        "next_station_name": pos.next_stop_name if pos else "",
        "reached_at_ist": pos.reached_at_ist if pos else "",
        "next_arrival_ist": pos.next_arrival_ist if pos else "",
        "eta_minutes": pos.eta_minutes if pos else 0,
        "speed_kmh": pos.speed_kmh if pos else 0.0,
        "progress_percent": pos.progress_percent if pos else 0,
        "delay_min": 0,
    }


@router.get("/rail/search", response_model=RailSearchResponse)
async def search_rail_directory(
    q: str = Query(default="", max_length=120),
    mode: str = Query(default="train", max_length=32),
    operator_code: str | None = Query(default=None, max_length=20),
    limit: int = Query(default=100, ge=1, le=250),
    service: RouteScheduleService = Depends(get_route_schedule_service),
) -> RailSearchResponse:
    """m-Indicator+ India rail directory: search all trains by number/name/station & list matching stations."""
    return await service.search_rail_directory_async(
        query=q, mode=mode, operator_code=operator_code, limit=limit
    )


@router.get("/buses/search", response_model=RailSearchResponse)
async def search_bus_directory(
    q: str = Query(default="", max_length=120),
    mode: str = Query(default="bus", max_length=32),
    operator_code: str | None = Query(default=None, max_length=20),
    limit: int = Query(default=120, ge=1, le=250),
    service: RouteScheduleService = Depends(get_route_schedule_service),
) -> RailSearchResponse:
    """All-India Bus directory: search city buses, state roadways & bus stands across India."""
    return await service.search_bus_directory_async(
        query=q, mode=mode, operator_code=operator_code, limit=limit
    )


@router.get("/routes/{route_id}/schedule", response_model=RouteScheduleResponse)
def get_route_schedule(
    route_id: str,
    stop_id: str | None = Query(default=None),
    service: RouteScheduleService = Depends(get_route_schedule_service),
) -> RouteScheduleResponse:
    """Return full 24-hour timetable, operating days, stop timeline, and fare estimate for a route."""
    try:
        return service.get_route_schedule(route_id=route_id, stop_id=stop_id)
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
