from datetime import datetime, timezone
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status

from app.api.deps import get_route_engine, get_transit_repository
from app.repositories.transit_repository import TransitRepository
from app.schemas.transit import (
    CatchDetectResponse,
    LiveVehicleOut,
    RouteLiveVehiclesResponse,
    VehicleTelemetryIn,
)
from app.services.arrival_engine import ArrivalEngine, classify_traffic
from app.services.route_engine import RouteEngine

router = APIRouter()


@router.post("/vehicles/telemetry", response_model=LiveVehicleOut)
def ingest_vehicle_telemetry(
    payload: VehicleTelemetryIn,
    repo: TransitRepository = Depends(get_transit_repository),
) -> LiveVehicleOut:
    """Ingest live GPS speed & position ping from an onboard rider or authorized vehicle."""
    rec = repo.upsert_live_vehicle_telemetry(
        route_id=payload.route_id,
        lat=payload.lat,
        lng=payload.lng,
        speed_kmh=payload.speed_kmh,
        vehicle_number=payload.vehicle_number,
    )
    if rec is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Route not found"
        )
    route = repo.get_route(rec.route_id)
    if route is not None:
        live = ArrivalEngine(repo).compute_live_route_positions(route, now_utc=rec.recorded_at)
        matched = next((v for v in live if v.vehicle_id == rec.vehicle_id), None)
        if matched is not None:
            return matched

    stop = repo.get_stop(rec.next_stop_id)
    t_level, _, t_label = classify_traffic(
        rec.speed_kmh, rec.recorded_at, operator_code=route.operator_code if route else ""
    )
    return LiveVehicleOut(
        vehicle_id=rec.vehicle_id,
        operator_code=rec.operator_code,
        vehicle_number=rec.vehicle_number,
        route_id=rec.route_id,
        next_stop_id=rec.next_stop_id,
        next_stop_name=stop.name if stop else "Next stop",
        eta_minutes=rec.eta_minutes,
        lat=rec.lat,
        lng=rec.lng,
        speed_kmh=round(rec.speed_kmh, 1),
        traffic_level=t_level,
        traffic_label=t_label,
        recorded_at=rec.recorded_at,
        tracking_mode="live_gps",
    )


@router.get("/routes/{route_id}/live", response_model=RouteLiveVehiclesResponse)
def get_route_live_vehicles(
    route_id: str,
    repo: TransitRepository = Depends(get_transit_repository),
) -> RouteLiveVehiclesResponse:
    """List live tracked buses currently running on a route with real-time traffic speed."""
    route = repo.get_route(route_id)
    if route is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Route not found"
        )
    now = datetime.now(timezone.utc)
    out = ArrivalEngine(repo).compute_live_route_positions(route, now_utc=now)
    worst_level = "clear"
    worst_label = "Smooth Flow"
    for v in out:
        if v.traffic_level == "heavy" or (v.traffic_level == "moderate" and worst_level == "clear"):
            worst_level = v.traffic_level
            worst_label = v.traffic_label

    return RouteLiveVehiclesResponse(
        route_id=route_id,
        vehicles=out,
        traffic_level=worst_level,
        traffic_label=worst_label,
    )


@router.get("/vehicles/catch-detect", response_model=CatchDetectResponse)
def catch_detect_vehicle(
    q: str = Query(..., min_length=1),
    lat: Optional[float] = Query(default=None, ge=-90.0, le=90.0),
    lng: Optional[float] = Query(default=None, ge=-180.0, le=180.0),
    dest_lat: Optional[float] = Query(default=None, ge=-90.0, le=90.0),
    dest_lng: Optional[float] = Query(default=None, ge=-180.0, le=180.0),
    dest_name: Optional[str] = Query(default=None),
    engine: RouteEngine = Depends(get_route_engine),
) -> CatchDetectResponse:
    """Auto-detect which bus/train trip & stop a commuter caught by route number/name + GPS/time, plus mid-route transfers."""
    return engine.detect_caught_vehicle_and_transfers(
        query=q,
        lat=lat,
        lng=lng,
        dest_lat=dest_lat,
        dest_lng=dest_lng,
        dest_name=dest_name,
    )
