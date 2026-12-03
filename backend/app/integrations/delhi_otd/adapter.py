from datetime import datetime, timezone
import struct
from typing import Any

import httpx

from app.core.config import settings
from app.integrations.base_adapter import BaseTransitAdapter, RawVehiclePing


def _read_varint(buf: bytes, idx: int) -> tuple[int, int]:
    shift = 0
    val = 0
    while idx < len(buf):
        b = buf[idx]
        idx += 1
        val |= (b & 0x7F) << shift
        if not (b & 0x80):
            return val, idx
        shift += 7
    raise ValueError("Truncated varint")


def _parse_proto_fields(buf: bytes) -> dict[int, list[Any]]:
    """Zero-dependency wire-level protobuf field reader for GTFS-RT feeds on Windows."""
    idx = 0
    fields: dict[int, list[Any]] = {}
    while idx < len(buf):
        key, idx = _read_varint(buf, idx)
        field_num = key >> 3
        wire_type = key & 0x07
        if wire_type == 0:
            val, idx = _read_varint(buf, idx)
        elif wire_type == 1:
            val = buf[idx : idx + 8]
            idx += 8
        elif wire_type == 2:
            length, idx = _read_varint(buf, idx)
            val = buf[idx : idx + length]
            idx += length
        elif wire_type == 5:
            val = buf[idx : idx + 4]
            idx += 4
        else:
            break
        fields.setdefault(field_num, []).append(val)
    return fields


def parse_gtfs_rt_protobuf(raw_bytes: bytes) -> list[RawVehiclePing]:
    """Decode standard GTFS-Realtime FeedMessage (field 2: entity -> field 4: vehicle) without native bindings."""
    pings: list[RawVehiclePing] = []
    feed = _parse_proto_fields(raw_bytes)
    for entity_bytes in feed.get(2, []):
        if not isinstance(entity_bytes, (bytes, bytearray)):
            continue
        ent = _parse_proto_fields(bytes(entity_bytes))
        raw_id = ent.get(1, [b""])[0]
        ent_id = raw_id.decode("utf-8", errors="ignore") if isinstance(raw_id, bytes) else ""
        for veh_bytes in ent.get(4, []):
            if not isinstance(veh_bytes, (bytes, bytearray)):
                continue
            veh = _parse_proto_fields(bytes(veh_bytes))
            trip_bytes = veh.get(1, [None])[0]
            pos_bytes = veh.get(2, [None])[0]
            ts_val = veh.get(5, [None])[0]
            desc_bytes = veh.get(8, [None])[0]

            if not isinstance(pos_bytes, (bytes, bytearray)):
                continue
            pos = _parse_proto_fields(bytes(pos_bytes))
            lat_b = pos.get(1, [None])[0]
            lng_b = pos.get(2, [None])[0]
            if not (isinstance(lat_b, bytes) and len(lat_b) == 4 and isinstance(lng_b, bytes) and len(lng_b) == 4):
                continue
            lat = struct.unpack("<f", lat_b)[0]
            lng = struct.unpack("<f", lng_b)[0]
            bearing_b = pos.get(3, [None])[0]
            speed_b = pos.get(5, [None])[0]
            bearing = struct.unpack("<f", bearing_b)[0] if isinstance(bearing_b, bytes) and len(bearing_b) == 4 else None
            # GTFS-RT speed is in m/s -> convert to km/h
            speed_mps = struct.unpack("<f", speed_b)[0] if isinstance(speed_b, bytes) and len(speed_b) == 4 else None
            speed_kmh = round(speed_mps * 3.6, 1) if speed_mps is not None and speed_mps >= 0 else None

            route_id = ""
            trip_id = None
            if isinstance(trip_bytes, (bytes, bytearray)):
                trip = _parse_proto_fields(bytes(trip_bytes))
                t1 = trip.get(1, [None])[0]
                t5 = trip.get(5, [None])[0]
                if isinstance(t1, bytes):
                    trip_id = t1.decode("utf-8", errors="ignore")
                if isinstance(t5, bytes):
                    route_id = t5.decode("utf-8", errors="ignore")

            veh_id = ent_id
            veh_label = None
            if isinstance(desc_bytes, (bytes, bytearray)):
                desc = _parse_proto_fields(bytes(desc_bytes))
                d1 = desc.get(1, [None])[0]
                d2 = desc.get(2, [None])[0]
                if isinstance(d1, bytes):
                    veh_id = d1.decode("utf-8", errors="ignore") or ent_id
                if isinstance(d2, bytes):
                    veh_label = d2.decode("utf-8", errors="ignore")

            recorded_at = (
                datetime.fromtimestamp(int(ts_val), tz=timezone.utc)
                if isinstance(ts_val, int) and ts_val > 0
                else datetime.now(timezone.utc)
            )
            pings.append(
                RawVehiclePing(
                    external_vehicle_id=veh_id or f"gtfsrt:{route_id}:{lat:.4f}",
                    vehicle_number=veh_label or veh_id,
                    external_route_id=route_id,
                    external_trip_id=trip_id,
                    lat=lat,
                    lng=lng,
                    speed_kmh=speed_kmh,
                    heading=bearing,
                    recorded_at=recorded_at,
                )
            )
    return pings


class DelhiOtdAdapter(BaseTransitAdapter):
    """Real-time DTC & Cluster bus adapter via Delhi Open Transit Data (otd.delhi.gov.in)."""

    operator_code = "DTC"
    operator_name = "Delhi Transport Corporation (Live GTFS-RT)"

    def supports_live_gps(self) -> bool:
        return bool(settings.delhi_otd_api_key and settings.delhi_otd_gtfs_rt_url)

    async def fetch_live_vehicle_positions(self) -> list[RawVehiclePing]:
        if not self.supports_live_gps():
            return []
        async with httpx.AsyncClient(timeout=10.0) as client:
            resp = await client.get(
                settings.delhi_otd_gtfs_rt_url,
                params={"key": settings.delhi_otd_api_key},
            )
            resp.raise_for_status()
            ctype = resp.headers.get("content-type", "").lower()
            if "json" in ctype or resp.content.lstrip().startswith(b"{"):
                from app.integrations.best.adapter import BestTransitAdapter

                return BestTransitAdapter._parse_feed(resp.json())
            return parse_gtfs_rt_protobuf(resp.content)
