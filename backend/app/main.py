import asyncio
from contextlib import asynccontextmanager, suppress

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api.v1 import api_v1_router
from app.core.config import settings
from app.repositories.transit_repository import TransitRepository, get_demo_store
from app.schemas.common import ErrorDetail, ErrorResponse, HealthResponse
from app.services.gtfs_store_loader import merge_additional_gtfs_feeds
from app.services.live_feed_sync_service import get_live_feed_sync_service


@asynccontextmanager
async def lifespan(_app: FastAPI):
    bg_task: asyncio.Task | None = None
    if settings.tracker_use_inmemory_demo:
        store = get_demo_store()
        if settings.additional_gtfs_paths.strip():
            merge_additional_gtfs_feeds(store, settings.additional_gtfs_paths)

    sync_svc = get_live_feed_sync_service()
    if settings.enable_background_live_sync and sync_svc.has_any_live_feed_configured():
        async def _poll_loop() -> None:
            repo = TransitRepository()
            while True:
                await sync_svc.sync_once(repo)
                await asyncio.sleep(max(10, settings.live_sync_interval_seconds))

        bg_task = asyncio.create_task(_poll_loop())
    try:
        yield
    finally:
        if bg_task is not None:
            bg_task.cancel()
            with suppress(asyncio.CancelledError):
                await bg_task


app = FastAPI(
    title="Findit — India Bus, Train, Metro & Monorail API",
    description="Destination-first, multi-operator bus discovery & travel guidance for BEST, TMT, and NMMT.",
    version="0.1.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.exception_handler(HTTPException)
async def http_exception_handler(_request: Request, exc: HTTPException) -> JSONResponse:
    body = ErrorResponse(
        error=ErrorDetail(
            code=f"HTTP_{exc.status_code}",
            message=str(exc.detail),
        )
    )
    return JSONResponse(status_code=exc.status_code, content=body.model_dump())


@app.get("/health", response_model=HealthResponse, tags=["health"])
def health_check() -> HealthResponse:
    store = get_demo_store()
    return HealthResponse(
        status="ok",
        app=settings.app_name,
        mode="inmemory-demo" if settings.tracker_use_inmemory_demo else "postgis",
        data_source=store.data_source_label,
        operators_loaded=len(store.operators),
        stops_loaded=len(store.stops),
        routes_loaded=len(store.routes),
    )


app.include_router(api_v1_router, prefix=settings.api_v1_prefix)
