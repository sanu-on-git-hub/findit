from app.core.config import settings
from app.integrations.base_adapter import BaseTransitAdapter, RawVehiclePing


class NmmtTransitAdapter(BaseTransitAdapter):
    """Adapter for Navi Mumbai Municipal Transport (NMMT) authorized feeds."""

    operator_code = "NMMT"
    operator_name = "Navi Mumbai Municipal Transport"

    def supports_live_gps(self) -> bool:
        return bool(settings.nmmt_feed_url)

    async def fetch_live_vehicle_positions(self) -> list[RawVehiclePing]:
        if not settings.nmmt_feed_url:
            return []
        return []
