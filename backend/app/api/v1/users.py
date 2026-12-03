from datetime import datetime, timezone
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, status

from app.api.deps import get_transit_repository
from app.core.security import get_current_user_id
from app.repositories.transit_repository import (
    TransitRepository,
    UserHistoryRecord,
    UserSavedPlaceRecord,
)
from app.schemas.transit import (
    JourneyHistoryCreate,
    JourneyHistoryOut,
    SavedPlaceCreate,
    SavedPlaceOut,
)

router = APIRouter()


@router.get("/users/me/saved-places", response_model=list[SavedPlaceOut])
def list_saved_places(
    user_id: str = Depends(get_current_user_id),
    repo: TransitRepository = Depends(get_transit_repository),
) -> list[SavedPlaceOut]:
    """List saved daily commute destinations (Home, Office, College, custom)."""
    return [
        SavedPlaceOut(
            id=p.id,
            label=p.label,
            place_name=p.place_name,
            lat=p.lat,
            lng=p.lng,
            created_at=p.created_at,
        )
        for p in repo.get_saved_places(user_id)
    ]


@router.post("/users/me/saved-places", response_model=SavedPlaceOut, status_code=status.HTTP_201_CREATED)
def create_saved_place(
    payload: SavedPlaceCreate,
    user_id: str = Depends(get_current_user_id),
    repo: TransitRepository = Depends(get_transit_repository),
) -> SavedPlaceOut:
    record = UserSavedPlaceRecord(
        id=str(uuid4()),
        user_id=user_id,
        label=payload.label,
        place_name=payload.place_name,
        lat=payload.lat,
        lng=payload.lng,
        created_at=datetime.now(timezone.utc),
    )
    saved = repo.add_saved_place(record)
    return SavedPlaceOut(
        id=saved.id,
        label=saved.label,
        place_name=saved.place_name,
        lat=saved.lat,
        lng=saved.lng,
        created_at=saved.created_at,
    )


@router.delete("/users/me/saved-places/{place_id}", status_code=status.HTTP_204_NO_CONTENT)
def remove_saved_place(
    place_id: str,
    user_id: str = Depends(get_current_user_id),
    repo: TransitRepository = Depends(get_transit_repository),
) -> None:
    if not repo.delete_saved_place(user_id, place_id):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Saved place not found")


@router.get("/users/me/history", response_model=list[JourneyHistoryOut])
def list_journey_history(
    user_id: str = Depends(get_current_user_id),
    repo: TransitRepository = Depends(get_transit_repository),
) -> list[JourneyHistoryOut]:
    return [
        JourneyHistoryOut(
            id=h.id,
            origin_name=h.origin_name,
            origin_lat=h.origin_lat,
            origin_lng=h.origin_lng,
            destination_name=h.destination_name,
            destination_lat=h.destination_lat,
            destination_lng=h.destination_lng,
            selected_route_summary=h.selected_route_summary,
            created_at=h.created_at,
        )
        for h in repo.get_history(user_id)
    ]


@router.post("/users/me/history", response_model=JourneyHistoryOut, status_code=status.HTTP_201_CREATED)
def record_journey_history(
    payload: JourneyHistoryCreate,
    user_id: str = Depends(get_current_user_id),
    repo: TransitRepository = Depends(get_transit_repository),
) -> JourneyHistoryOut:
    record = UserHistoryRecord(
        id=str(uuid4()),
        user_id=user_id,
        origin_name=payload.origin_name,
        origin_lat=payload.origin_lat,
        origin_lng=payload.origin_lng,
        destination_name=payload.destination_name,
        destination_lat=payload.destination_lat,
        destination_lng=payload.destination_lng,
        selected_route_summary=payload.selected_route_summary,
        created_at=datetime.now(timezone.utc),
    )
    saved = repo.add_history(record)
    return JourneyHistoryOut(
        id=saved.id,
        origin_name=saved.origin_name,
        origin_lat=saved.origin_lat,
        origin_lng=saved.origin_lng,
        destination_name=saved.destination_name,
        destination_lat=saved.destination_lat,
        destination_lng=saved.destination_lng,
        selected_route_summary=saved.selected_route_summary,
        created_at=saved.created_at,
    )
