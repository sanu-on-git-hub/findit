from datetime import datetime, timezone
import logging
from typing import Any

from app.core.config import settings
from app.integrations.best.adapter import BestTransitAdapter
from app.integrations.delhi_otd.adapter import DelhiOtdAdapter
from app.integrations.indian_railways.adapter import IndianRailwaysLiveAdapter
from app.integrations.nmmt.adapter import NmmtTransitAdapter
from app.integrations.tmt.adapter import TmtTransitAdapter
from app.repositories.transit_repository import TransitRepository

logger = logging.getLogger(__name__)


class LiveFeedSyncService:
    """Coordinates external GTFS-RT bus feeds & Indian Railways live running status APIs."""

    def __init__(self) -> None:
        self.best = BestTransitAdapter()
        self.tmt = TmtTransitAdapter()
        self.nmmt = NmmtTransitAdapter()
        self.delhi_otd = DelhiOtdAdapter()
        self.indian_railways = IndianRailwaysLiveAdapter()
        self.last_sync_at: datetime | None = None
        self.last_sync_ingested: int = 0

    def has_any_live_feed_configured(self) -> bool:
        return any(
            [
                self.best.supports_live_gps(),
                self.tmt.supports_live_gps(),
                self.nmmt.supports_live_gps(),
                self.delhi_otd.supports_live_gps(),
                self.indian_railways.supports_live_gps(),
            ]
        )

    def get_feed_status(self, repo: TransitRepository) -> dict[str, Any]:
        store = repo.store
        return {
            "app": settings.app_name,
            "data_source": store.data_source_label,
            "stops_loaded": len(store.stops),
            "routes_loaded": len(store.routes),
            "operators_loaded": len(store.operators),
            "live_vehicles_active": len(store.live_vehicles),
            "last_external_sync_at": (
                self.last_sync_at.isoformat() if self.last_sync_at else None
            ),
            "last_external_pings_ingested": self.last_sync_ingested,
            "feeds": {
                "indian_railways_live_api": {
                    "configured": self.indian_railways.supports_live_gps(),
                    "provider": settings.ir_live_api_provider or "unconfigured",
                    "env_vars": ["IR_LIVE_API_KEY", "IR_LIVE_API_BASE_URL", "IR_LIVE_API_HOST"],
                },
                "delhi_otd_dtc_live_bus": {
                    "configured": self.delhi_otd.supports_live_gps(),
                    "env_vars": ["DELHI_OTD_API_KEY"],
                },
                "best_mumbai_gtfs_rt": {
                    "configured": self.best.supports_live_gps(),
                    "env_vars": ["BEST_GTFS_RT_URL"],
                },
                "tmt_thane_live_bus": {
                    "configured": self.tmt.supports_live_gps(),
                    "env_vars": ["TMT_FEED_URL"],
                },
                "nmmt_navi_mumbai_live_bus": {
                    "configured": self.nmmt.supports_live_gps(),
                    "env_vars": ["NMMT_FEED_URL"],
                },
                "additional_pan_india_gtfs_zips": {
                    "configured": bool(settings.additional_gtfs_paths.strip()),
                    "env_vars": ["ADDITIONAL_GTFS_PATHS"],
                },
                "openstreetmap_india_overpass": {
                    "configured": settings.enable_india_osm_overpass,
                    "requires_key": False,
                },
                "google_maps_places": {
                    "configured": bool(settings.google_maps_api_key),
                    "env_vars": ["GOOGLE_MAPS_API_KEY"],
                },
                "crowd_gps_telemetry": {
                    "configured": True,
                    "endpoint": "/api/v1/vehicles/telemetry",
                },
            },
        }

    async def sync_once(self, repo: TransitRepository) -> int:
        """Poll all configured live adapters and ingest GPS telemetry into the transit store."""
        adapters = [self.best, self.tmt, self.nmmt, self.delhi_otd, self.indian_railways]
        ingested = 0

        # Build fast lookup maps for external_route_id / route_number matching
        route_by_ext: dict[str, str] = {}
        route_by_op_num: dict[tuple[str, str], str] = {}
        for r in repo.store.routes.values():
            route_by_ext[r.external_id.upper()] = r.id
            route_by_op_num[(r.operator_code.upper(), r.route_number.upper())] = r.id

        for adapter in adapters:
            if not adapter.supports_live_gps():
                continue
            try:
                pings = await adapter.fetch_live_vehicle_positions()
            except Exception as exc:
                logger.warning("Live sync failed for %s: %s", adapter.operator_code, exc)
                continue

            for ping in pings:
                ext_key = ping.external_route_id.strip().upper()
                rid = (
                    route_by_ext.get(ext_key)
                    or route_by_op_num.get((adapter.operator_code.upper(), ext_key))
                )
                if rid is None and ext_key:
                    rid = next(
                        (
                            r.id
                            for r in repo.store.routes.values()
                            if r.operator_code.upper() == adapter.operator_code.upper()
                            and ext_key in r.route_number.upper()
                        ),
                        None,
                    )
                if rid is None:
                    continue
                rec = repo.upsert_live_vehicle_telemetry(
                    route_id=rid,
                    lat=ping.lat,
                    lng=ping.lng,
                    speed_kmh=ping.speed_kmh or 22.0,
                    vehicle_number=ping.vehicle_number or ping.external_vehicle_id,
                )
                if rec is not None:
                    ingested += 1

        self.last_sync_at = datetime.now(timezone.utc)
        self.last_sync_ingested = ingested
        return ingested


_sync_service_singleton: LiveFeedSyncService | None = None


def get_live_feed_sync_service() -> LiveFeedSyncService:
    global _sync_service_singleton
    if _sync_service_singleton is None:
        _sync_service_singleton = LiveFeedSyncService()
    return _sync_service_singleton
