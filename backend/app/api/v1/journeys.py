from fastapi import APIRouter, Depends

from app.api.deps import get_route_engine
from app.schemas.transit import JourneyPlanRequest, JourneyPlanResponse
from app.services.route_engine import RouteEngine

router = APIRouter()


@router.post("/journeys/plan", response_model=JourneyPlanResponse)
async def plan_journey(
    payload: JourneyPlanRequest,
    engine: RouteEngine = Depends(get_route_engine),
) -> JourneyPlanResponse:
    """Compute One Way (Direct) and Master (Interchange / Pan-India) bus journeys."""
    return await engine.plan_journeys_async(payload)
