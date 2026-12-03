from app.core.config import settings
from app.integrations.base_adapter import BaseTransitAdapter, RawVehiclePing


class TmtTransitAdapter(BaseTransitAdapter):
    """Adapter for Thane Municipal Transport (TMT) schedule & authorized GPS feeds."""

    operator_code = "TMT"
    operator_name = "Thane Municipal Transport"

    def supports_live_gps(self) -> bool:
        return bool(settings.tmt_feed_url)

    async def fetch_live_vehicle_positions(self) -> list[RawVehiclePing]:
        if not settings.tmt_feed_url:
            return []
        return []
