from fastapi import APIRouter

from app.api.v1 import (
    arrivals,
    assistant,
    hubs,
    journeys,
    locations,
    operators,
    routes,
    stops,
    users,
    vehicles,
)

api_v1_router = APIRouter()
api_v1_router.include_router(operators.router, tags=["operators"])
api_v1_router.include_router(stops.router, tags=["stops"])
api_v1_router.include_router(locations.router, tags=["locations"])
api_v1_router.include_router(arrivals.router, tags=["arrivals"])
api_v1_router.include_router(routes.router, tags=["routes"])
api_v1_router.include_router(vehicles.router, tags=["vehicles"])
api_v1_router.include_router(hubs.router, tags=["hubs"])
api_v1_router.include_router(journeys.router, tags=["journeys"])
api_v1_router.include_router(assistant.router, tags=["assistant"])
api_v1_router.include_router(users.router, tags=["users"])
