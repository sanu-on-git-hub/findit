from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status

from app.api.deps import get_arrival_engine
from app.schemas.transit import StopArrivalsResponse
from app.services.arrival_engine import ArrivalEngine

router = APIRouter()


@router.get("/stops/{stop_id}/arrivals", response_model=StopArrivalsResponse)
def get_stop_arrivals(
    stop_id: str,
    window_min: int = Query(default=1440, ge=5, le=1440),
    dest_lat: Optional[float] = Query(default=None, ge=-90, le=90),
    dest_lng: Optional[float] = Query(default=None, ge=-180, le=180),
    dest_stop_id: Optional[str] = Query(default=None),
    dest_name: Optional[str] = Query(default=None),
    engine: ArrivalEngine = Depends(get_arrival_engine),
) -> StopArrivalsResponse:
    """List upcoming bus arrivals for a stop, optionally matched & highlighted for a destination."""
    try:
        return engine.get_stop_arrivals(
            stop_id=stop_id,
            window_min=window_min,
            dest_lat=dest_lat,
            dest_lng=dest_lng,
            dest_stop_id=dest_stop_id,
            dest_name=dest_name,
        )
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
