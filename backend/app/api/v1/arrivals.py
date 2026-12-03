from fastapi import APIRouter, Depends, HTTPException, Query, status

from app.api.deps import get_arrival_engine
from app.schemas.transit import StopArrivalsResponse
from app.services.arrival_engine import ArrivalEngine

router = APIRouter()


@router.get("/stops/{stop_id}/arrivals", response_model=StopArrivalsResponse)
def get_stop_arrivals(
    stop_id: str,
    window_min: int = Query(default=120, ge=5, le=360),
    engine: ArrivalEngine = Depends(get_arrival_engine),
) -> StopArrivalsResponse:
    """List upcoming bus arrivals for a stop with explicit live_gps or scheduled tags."""
    try:
        return engine.get_stop_arrivals(stop_id=stop_id, window_min=window_min)
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
