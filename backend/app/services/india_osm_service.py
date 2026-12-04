from datetime import datetime, timedelta, timezone
import logging

import httpx

from app.core.config import settings
from app.core.geo import haversine_distance_m, is_within_mmr
from app.repositories.transit_repository import (
    OperatorRecord,
    RouteRecord,
    StopRecord,
    TransitRepository,
    deterministic_uuid,
)

logger = logging.getLogger(__name__)

# Cache fetched ~5km grid areas so Overpass isn't re-queried on every request
_FETCHED_AREA_KEYS: set[tuple[int, int]] = set()


def _infer_city_operator(lat: float, lng: float, raw_operator: str = "") -> tuple[str, str]:
    raw_up = raw_operator.upper()
    for code, name in [
        ("BEST", "Brihanmumbai Electric Supply and Transport"),
        ("PMPML", "Pune Mahanagar Parivahan Mahamandal"),
        ("DTC", "Delhi Transport Corporation"),
        ("BMTC", "Bengaluru Metropolitan Transport Corporation"),
        ("MTC", "Metropolitan Transport Corporation Chennai"),
        ("TSRTC", "Telangana State Road Transport Corporation"),
        ("MSRTC", "Maharashtra State Road Transport Corporation"),
        ("GSRTC", "Gujarat State Road Transport Corporation"),
        ("RSRTC", "Rajasthan State Road Transport Corporation"),
        ("UPSRTC", "Uttar Pradesh State Road Transport Corporation"),
        ("HRTC", "Himachal Road Transport Corporation"),
        ("KSRTC", "Karnataka / Kerala State Road Transport"),
        ("APSRTC", "Andhra Pradesh State Road Transport Corporation"),
        ("TNSTC", "Tamil Nadu State Transport Corporation"),
        ("WBTC", "West Bengal Transport Corporation"),
        ("OSRTC", "Odisha State Road Transport Corporation"),
        ("BSRTC", "Bihar State Road Transport Corporation"),
        ("ASTC", "Assam State Transport Corporation"),
        ("JKSRTC", "Jammu & Kashmir Road Transport Corporation"),
        ("AMTS", "Ahmedabad Municipal Transport Service"),
        ("CTU", "Chandigarh Transport Undertaking"),
        ("JCTSL", "Jaipur City Transport Services"),
        ("TMT", "Thane Municipal Transport"),
        ("NMMT", "Navi Mumbai Municipal Transport"),
    ]:
        if code in raw_up:
            return code, name

    if is_within_mmr(lat, lng):
        return "BEST", "Brihanmumbai Electric Supply and Transport"
    if 18.40 <= lat <= 18.70 and 73.70 <= lng <= 74.05:
        return "PMPML", "Pune Mahanagar Parivahan Mahamandal"
    if 28.40 <= lat <= 28.90 and 76.85 <= lng <= 77.45:
        return "DTC", "Delhi Transport Corporation"
    if 12.80 <= lat <= 13.15 and 77.40 <= lng <= 77.80:
        return "BMTC", "Bengaluru Metropolitan Transport Corporation"
    if 12.90 <= lat <= 13.25 and 80.10 <= lng <= 80.35:
        return "MTC", "Metropolitan Transport Corporation Chennai"
    if 17.25 <= lat <= 17.55 and 78.30 <= lng <= 78.65:
        return "TSRTC", "Telangana State Road Transport Corporation"
    if 22.45 <= lat <= 22.72 and 88.25 <= lng <= 88.50:
        return "WBTC", "West Bengal Transport Corporation"
    if 22.95 <= lat <= 23.15 and 72.45 <= lng <= 72.70:
        return "AMTS", "Ahmedabad Municipal Transport Service"
    if 30.65 <= lat <= 30.80 and 76.70 <= lng <= 76.85:
        return "CTU", "Chandigarh Transport Undertaking"
    if 26.80 <= lat <= 27.00 and 75.70 <= lng <= 75.90:
        return "JCTSL", "Jaipur City Transport Services"
    return "BUS", "India City & Regional Bus"


async def ensure_india_osm_transit(
    repo: TransitRepository, lat: float, lng: float, radius_m: int = 1800
) -> int:
    """Discover real bus stops, railway/metro stations & routes anywhere in India via OpenStreetMap."""
    if not settings.enable_india_osm_overpass:
        return 0

    existing = repo.find_nearby_stops(lat=lat, lng=lng, radius_m=min(radius_m, 1400), limit=12)
    if is_within_mmr(lat, lng):
        has_bus = sum(1 for s, _ in existing if s.operator_code not in {"WR", "CR", "HR", "TH", "RAIL", "IR", "METRO", "MONO"}) >= 3
        has_rail = any(s.operator_code in {"WR", "CR", "HR", "TH", "RAIL", "IR", "METRO", "MONO"} for s, _ in existing)
        if has_bus and has_rail:
            return 0
    elif len(existing) >= 8:
        has_bus = any(s.operator_code not in {"RAIL", "IR", "METRO", "MONO"} for s, _ in existing)
        has_rail = any(s.operator_code in {"RAIL", "IR", "METRO", "MONO"} for s, _ in existing)
        if has_bus and has_rail:
            return 0

    area_key = (round(lat / 0.045), round(lng / 0.045))
    if area_key in _FETCHED_AREA_KEYS:
        return 0
    _FETCHED_AREA_KEYS.add(area_key)

    query_radius = max(radius_m, 2600)
    rail_radius = max(radius_m, 6000)
    overpass_ql = (
        f"[out:json][timeout:8];"
        f"("
        f'node["highway"="bus_stop"](around:{query_radius},{lat},{lng});'
        f'node["amenity"="bus_station"](around:{query_radius},{lat},{lng});'
        f'node["public_transport"~"platform|stop_position"](around:{query_radius},{lat},{lng});'
        f'node["railway"~"station|halt|monorail"](around:{rail_radius},{lat},{lng});'
        f'node["station"~"subway|monorail"](around:{rail_radius},{lat},{lng});'
        f'relation["route"~"bus|train|subway|light_rail|monorail"](around:{query_radius},{lat},{lng});'
        f");"
        f"out body 260;"
    )
    try:
        async with httpx.AsyncClient(
            timeout=7.5,
            headers={"User-Agent": "Findit-India-Transit/0.1"},
        ) as client:
            resp = await client.post(settings.overpass_url, data={"data": overpass_ql})
            resp.raise_for_status()
            elements = resp.json().get("elements", [])
    except Exception as exc:
        logger.debug("Overpass lookup failed for (%.4f, %.4f): %s", lat, lng, exc)
        return 0

    now = datetime.now(timezone.utc)
    added_stops = 0
    osm_nodes: dict[int, StopRecord] = {}

    for el in elements:
        if el.get("type") != "node":
            continue
        tags = el.get("tags") or {}
        name = (tags.get("name") or tags.get("name:en") or "").strip()
        if not name:
            continue
        n_lat = float(el["lat"])
        n_lng = float(el["lon"])
        if tags.get("station") == "subway" or tags.get("subway") == "yes":
            op_code, op_name = "METRO", "India Metro Rail"
        elif (
            tags.get("railway") == "monorail"
            or tags.get("station") == "monorail"
            or tags.get("monorail") == "yes"
        ):
            op_code, op_name = "MONO", "Monorail"
        elif tags.get("railway") in {"station", "halt"} or tags.get("train") == "yes":
            op_code, op_name = "RAIL", "Indian Railways / Suburban Rail"
        elif tags.get("amenity") == "bus_station":
            city_op, _ = _infer_city_operator(n_lat, n_lng, str(tags.get("operator", "")))
            op_code, op_name = city_op, f"{city_op} Main Bus Stand"
        else:
            op_code, op_name = _infer_city_operator(n_lat, n_lng, str(tags.get("operator", "")))
        if op_code not in repo.store.operators:
            repo.store.operators[op_code] = OperatorRecord(
                id=deterministic_uuid(f"op:{op_code}"),
                code=op_code,
                name=op_name,
                status="active",
                live_gps_available=False,
                last_feed_sync_at=now - timedelta(minutes=2),
            )
        sid = deterministic_uuid(f"osm-stop:{el['id']}")
        stop = StopRecord(
            id=sid,
            operator_code=op_code,
            external_id=f"osm:{el['id']}",
            name=name,
            lat=n_lat,
            lng=n_lng,
        )
        repo.store.stops[sid] = stop
        osm_nodes[int(el["id"])] = stop
        added_stops += 1

    # Build any OSM-mapped bus/rail relations whose member stops are in osm_nodes
    routed_stop_ids: set[str] = set()
    for el in elements:
        if el.get("type") != "relation":
            continue
        tags = el.get("tags") or {}
        ref = (tags.get("ref") or tags.get("name") or "").strip()
        if not ref:
            continue
        stop_ids: list[str] = []
        for member in el.get("members", []):
            if member.get("type") == "node" and int(member.get("ref", -1)) in osm_nodes:
                s = osm_nodes[int(member["ref"])]
                if not stop_ids or stop_ids[-1] != s.id:
                    stop_ids.append(s.id)
        if len(stop_ids) < 2:
            continue
        first_stop = repo.store.stops[stop_ids[0]]
        last_stop = repo.store.stops[stop_ids[-1]]
        rel_route = str(tags.get("route") or "").lower()
        if rel_route in {"subway", "light_rail"}:
            op_code = "METRO"
        elif rel_route == "train":
            op_code = "RAIL"
        elif rel_route == "monorail":
            op_code = "MONO"
        else:
            op_code, _ = _infer_city_operator(
                first_stop.lat, first_stop.lng, str(tags.get("operator", ""))
            )
        speed_kmh = 40.0 if op_code in {"RAIL", "METRO"} else 20.0
        seg_mins: list[int] = []
        for s1_id, s2_id in zip(stop_ids, stop_ids[1:]):
            s1 = repo.store.stops[s1_id]
            s2 = repo.store.stops[s2_id]
            d_km = haversine_distance_m(s1.lat, s1.lng, s2.lat, s2.lng) / 1000.0
            seg_mins.append(max(2, min(round((d_km / speed_kmh) * 60.0), 40)))
        rid = deterministic_uuid(f"osm-route:{el['id']}")
        repo.store.routes[rid] = RouteRecord(
            id=rid,
            operator_code=op_code,
            external_id=f"osm:{el['id']}",
            route_number=ref[:20],
            route_name=str(tags.get("name") or f"{op_code} {ref}"),
            direction_name=f"Towards {last_stop.name}",
            stop_ids=tuple(stop_ids),
            segment_minutes=tuple(seg_mins),
            headway_minutes=15,
        )
        routed_stop_ids.update(stop_ids)

    # Ensure unrouted OSM Railway Stations / Metro Stations / Bus Stops also expose local corridor schedules
    unrouted_by_group: dict[str, list[StopRecord]] = {"RAIL": [], "METRO": [], "BUS": []}
    for stop in osm_nodes.values():
        if stop.id in routed_stop_ids or repo.list_routes_for_stop(stop.id):
            continue
        if stop.operator_code in {"RAIL", "IR"}:
            unrouted_by_group["RAIL"].append(stop)
        elif stop.operator_code in {"METRO", "MONO"}:
            unrouted_by_group["METRO"].append(stop)
        else:
            unrouted_by_group["BUS"].append(stop)

    for grp, grp_stops in unrouted_by_group.items():
        if len(grp_stops) < 2:
            continue
        sorted_stops = sorted(grp_stops, key=lambda s: (s.lat, s.lng))
        chunk_idx = 0
        for start in range(0, len(sorted_stops), 7):
            ordered = sorted_stops[max(0, start - 1) if start > 0 else 0 : start + 7]
            if len(ordered) < 2:
                continue
            chunk_idx += 1
            s_ids = tuple(s.id for s in ordered)
            op_code = ordered[0].operator_code
            speed_kmh = 44.0 if grp == "RAIL" else (36.0 if grp == "METRO" else 20.0)
            fwd_segs = tuple(
                max(2, min(45, round((haversine_distance_m(a.lat, a.lng, b.lat, b.lng) / 1000.0) / speed_kmh * 60.0)))
                for a, b in zip(ordered, ordered[1:])
            )
            base_tag = "REG-RAIL" if grp == "RAIL" else ("CITY-METRO" if grp == "METRO" else "LOCAL-BUS")
            line_tag = base_tag if chunk_idx == 1 else f"{base_tag}-{chunk_idx}"
            headway = 20 if grp == "RAIL" else (8 if grp == "METRO" else 12)
            for suffix, seq_ids, seq_segs, end_name in [
                ("UP", s_ids, fwd_segs, ordered[-1].name),
                ("DN", tuple(reversed(s_ids)), tuple(reversed(fwd_segs)), ordered[0].name),
            ]:
                syn_id = deterministic_uuid(f"osm-syn:{area_key}:{grp}:{chunk_idx}:{suffix}")
                repo.store.routes[syn_id] = RouteRecord(
                    id=syn_id,
                    operator_code=op_code,
                    external_id=f"syn:{area_key}:{grp}:{chunk_idx}:{suffix}",
                    route_number=line_tag,
                    route_name=f"{op_code} {ordered[0].name} – {ordered[-1].name}",
                    direction_name=f"Towards {end_name}",
                    stop_ids=seq_ids,
                    segment_minutes=seq_segs,
                    headway_minutes=headway,
                )

    if added_stops > 0:
        repo.store.rebuild_indexes()
    return added_stops
