from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime
from typing import Optional


@dataclass(frozen=True)
class RawVehiclePing:
    external_vehicle_id: str
    vehicle_number: Optional[str]
    external_route_id: str
    external_trip_id: Optional[str]
    lat: float
    lng: float
    speed_kmh: Optional[float]
    heading: Optional[float]
    recorded_at: datetime


class BaseTransitAdapter(ABC):
    """Contract all Mumbai-region bus operator adapters must implement."""

    operator_code: str
    operator_name: str

    @abstractmethod
    async def fetch_live_vehicle_positions(self) -> list[RawVehiclePing]:
        """Fetch latest authorized GPS vehicle pings for this operator."""

    @abstractmethod
    def supports_live_gps(self) -> bool:
        """Return True when a live GPS endpoint is configured and authorized."""
