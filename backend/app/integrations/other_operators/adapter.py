from app.integrations.base_adapter import BaseTransitAdapter, RawVehiclePing


class GenericGtfsRtAdapter(BaseTransitAdapter):
    """Reusable adapter template for additional MMR municipal operators (e.g., KDMT, MBMT)."""

    def __init__(self, operator_code: str, operator_name: str, feed_url: str = ""):
        self.operator_code = operator_code
        self.operator_name = operator_name
        self.feed_url = feed_url

    def supports_live_gps(self) -> bool:
        return bool(self.feed_url)

    async def fetch_live_vehicle_positions(self) -> list[RawVehiclePing]:
        return []
