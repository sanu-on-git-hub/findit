import httpx

from app.core.config import settings
from app.integrations.base_adapter import BaseTransitAdapter, RawVehiclePing


class BestTransitAdapter(BaseTransitAdapter):
    """Adapter for Brihanmumbai Electric Supply and Transport (BEST) ITMS / GTFS-RT feeds."""

    operator_code = "BEST"
    operator_name = "Brihanmumbai Electric Supply and Transport"

    def supports_live_gps(self) -> bool:
        return bool(settings.best_gtfs_rt_url)

    async def fetch_live_vehicle_positions(self) -> list[RawVehiclePing]:
        if not settings.best_gtfs_rt_url:
            return []
        async with httpx.AsyncClient(timeout=10.0) as client:
            response = await client.get(settings.best_gtfs_rt_url)
            response.raise_for_status()
            payload = response.json()
        return self._parse_feed(payload)

    @staticmethod
    def _parse_feed(payload: dict) -> list[RawVehiclePing]:
        from datetime import datetime, timezone

        pings: list[RawVehiclePing] = []
        for entity in payload.get("entity", []):
            vehicle = entity.get("vehicle") or {}
            position = vehicle.get("position") or {}
            trip = vehicle.get("trip") or {}
            desc = vehicle.get("vehicle") or {}
            if "latitude" not in position or "longitude" not in position:
                continue
            ts = vehicle.get("timestamp")
            recorded_at = (
                datetime.fromtimestamp(int(ts), tz=timezone.utc)
                if ts is not None
                else datetime.now(timezone.utc)
            )
            pings.append(
                RawVehiclePing(
                    external_vehicle_id=str(desc.get("id") or entity.get("id", "")),
                    vehicle_number=desc.get("label"),
                    external_route_id=str(trip.get("route_id", "")),
                    external_trip_id=trip.get("trip_id"),
                    lat=float(position["latitude"]),
                    lng=float(position["longitude"]),
                    speed_kmh=position.get("speed"),
                    heading=position.get("bearing"),
                    recorded_at=recorded_at,
                )
            )
        return pings
