from typing import Any, Optional

from fastapi import Depends

from app.core.database import get_session
from app.repositories.transit_repository import TransitRepository
from app.services.ai_service import AiAssistantService
from app.services.arrival_engine import ArrivalEngine
from app.services.location_service import LocationService
from app.services.route_engine import RouteEngine
from app.services.route_schedule_service import RouteScheduleService


def get_transit_repository(db: Optional[Any] = Depends(get_session)) -> TransitRepository:
    return TransitRepository(db=db)


def get_location_service(
    repo: TransitRepository = Depends(get_transit_repository),
) -> LocationService:
    return LocationService(repo)


def get_arrival_engine(
    repo: TransitRepository = Depends(get_transit_repository),
) -> ArrivalEngine:
    return ArrivalEngine(repo)


def get_route_engine(
    repo: TransitRepository = Depends(get_transit_repository),
    arrival_engine: ArrivalEngine = Depends(get_arrival_engine),
) -> RouteEngine:
    return RouteEngine(repo, arrival_engine)


def get_route_schedule_service(
    repo: TransitRepository = Depends(get_transit_repository),
) -> RouteScheduleService:
    return RouteScheduleService(repo)


def get_ai_service() -> AiAssistantService:
    return AiAssistantService()
