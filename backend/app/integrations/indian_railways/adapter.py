from datetime import datetime, timedelta, timezone
import logging
from typing import Any, Optional

import httpx

from app.core.config import settings
from app.integrations.base_adapter import BaseTransitAdapter, RawVehiclePing

logger = logging.getLogger(__name__)


class IndianRailwaysLiveAdapter(BaseTransitAdapter):
    """Configurable adapter for Live Indian Railways Running Status APIs (RapidAPI / RailRadar / Custom)."""

    operator_code = "IR"
    operator_name = "Indian Railways (Live API)"

    def __init__(self) -> None:
        self._cache: dict[str, tuple[datetime, dict[str, Any]]] = {}

    def supports_live_gps(self) -> bool:
        return bool(settings.ir_live_api_key and settings.ir_live_api_base_url)

    def _headers(self) -> dict[str, str]:
        headers: dict[str, str] = {"Accept": "application/json"}
        if settings.ir_live_api_key:
            headers["X-RapidAPI-Key"] = settings.ir_live_api_key
            headers["Authorization"] = f"Bearer {settings.ir_live_api_key}"
        if settings.ir_live_api_host:
            headers["X-RapidAPI-Host"] = settings.ir_live_api_host
        return headers

    async def fetch_live_train_status(
        self, train_number: str, start_day: int = 0
    ) -> Optional[dict[str, Any]]:
        """Fetch live running status for a 5-digit Indian Railways train number with 45s cache."""
        if not self.supports_live_gps():
            return None
        clean_num = "".join(ch for ch in train_number if ch.isdigit())[:5]
        if len(clean_num) < 4:
            return None

        now = datetime.now(timezone.utc)
        cached = self._cache.get(clean_num)
        if cached and (now - cached[0]).total_seconds() < 45:
            return cached[1]

        base = settings.ir_live_api_base_url.rstrip("/")
        # Support either template URL containing {train_no} or base + /liveTrainStatus
        url = (
            base.format(train_no=clean_num, trainNo=clean_num)
            if "{train_no}" in base or "{trainNo}" in base
            else f"{base}/liveTrainStatus"
        )
        params = {} if "{train" in base else {"trainNo": clean_num, "startDay": start_day}
        try:
            async with httpx.AsyncClient(timeout=8.0, headers=self._headers()) as client:
                resp = await client.get(url, params=params)
                resp.raise_for_status()
                raw = resp.json()
        except Exception as exc:
            logger.debug("IR live status failed for %s: %s", clean_num, exc)
            return None

        body = raw.get("data") if isinstance(raw.get("data"), dict) else raw
        normalized = {
            "train_number": clean_num,
            "train_name": body.get("train_name") or body.get("trainName") or f"Train {clean_num}",
            "current_station_name": body.get("current_station_name")
            or body.get("currentStationName")
            or body.get("curStnName")
            or "",
            "current_station_code": body.get("current_station_code")
            or body.get("currentStationCode")
            or body.get("curStn")
            or "",
            "delay_min": int(body.get("delay") or body.get("lateMins") or 0),
            "lat": body.get("lat") or body.get("latitude"),
            "lng": body.get("lng") or body.get("longitude"),
            "status_note": body.get("status_note")
            or body.get("new_message")
            or body.get("current_location_info")
            or "Live API synced",
            "upcoming_stations": body.get("upcoming_stations")
            or body.get("next_stoppage_info")
            or [],
            "synced_at": now.isoformat(),
        }
        self._cache[clean_num] = (now, normalized)
        return normalized

    async def fetch_live_vehicle_positions(self) -> list[RawVehiclePing]:
        """Adapts cached/active IR status entries into RawVehiclePing telemetry."""
        pings: list[RawVehiclePing] = []
        now = datetime.now(timezone.utc)
        for train_no, (ts, data) in self._cache.items():
            if now - ts > timedelta(minutes=10):
                continue
            lat, lng = data.get("lat"), data.get("lng")
            if lat is None or lng is None:
                continue
            try:
                pings.append(
                    RawVehiclePing(
                        external_vehicle_id=f"ir:{train_no}",
                        vehicle_number=train_no,
                        external_route_id=train_no,
                        external_trip_id=None,
                        lat=float(lat),
                        lng=float(lng),
                        speed_kmh=None,
                        heading=None,
                        recorded_at=now,
                    )
                )
            except (TypeError, ValueError):
                continue
        return pings
