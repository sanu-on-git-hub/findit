from datetime import datetime, timedelta, timezone
import logging
import time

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

# Cache successfully fetched ~5km grid areas, plus short retry cooldown for failed lookups
_FETCHED_AREA_KEYS: set[tuple[int, int]] = set()
_FAILED_AREA_RETRY_AT: dict[tuple[int, int], float] = {}
_FAILED_RETRY_COOLDOWN_SEC = 90.0

_OVERPASS_MIRRORS: tuple[str, ...] = (
    "https://overpass-api.de/api/interpreter",
    "https://overpass.kumi.systems/api/interpreter",
    "https://maps.mail.ru/osm/tools/overpass/api/interpreter",
    "https://overpass.openstreetmap.ru/api/interpreter",
)


def _infer_city_operator(lat: float, lng: float, raw_operator: str = "") -> tuple[str, str]:
    raw_up = raw_operator.upper()
    for code, name in [
        ("BEST", "Brihanmumbai Electric Supply and Transport"),
        ("PMPML", "Pune Mahanagar Parivahan Mahamandal"),
        ("DTC", "Delhi Transport Corporation"),
        ("BMTC", "Bengaluru Metropolitan Transport Corporation"),
        ("MTC", "Metropolitan Transport Corporation Chennai"),
        ("TGSRTC", "Telangana State Road Transport Corporation"),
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
        ("AICTSL", "Indore Atal City Transport Services (AICTSL)"),
        ("CITILINC", "Nashik Citilinc City Bus"),
        ("NMPL", "Nagpur Aapli Bus (NMPL)"),
        ("SITILINK", "Surat Sitilink BRTS & City Bus"),
        ("TMT", "Thane Municipal Transport"),
        ("NMMT", "Navi Mumbai Municipal Transport"),
    ]:
        if code in raw_up:
            return code, name

    if is_within_mmr(lat, lng):
        if 19.16 <= lat <= 19.30 and 72.93 <= lng <= 73.06:
            return "TMT", "Thane Municipal Transport"
        if 19.00 <= lat <= 19.16 and 72.97 <= lng <= 73.12:
            return "NMMT", "Navi Mumbai Municipal Transport"
        return "BEST", "Brihanmumbai Electric Supply and Transport"
    if 18.40 <= lat <= 18.72 and 73.68 <= lng <= 74.08:
        return "PMPML", "Pune Mahanagar Parivahan Mahamandal"
    if 28.35 <= lat <= 28.95 and 76.80 <= lng <= 77.55:
        return "DTC", "Delhi Transport Corporation"
    if 12.78 <= lat <= 13.18 and 77.40 <= lng <= 77.82:
        return "BMTC", "Bengaluru Metropolitan Transport Corporation"
    if 12.88 <= lat <= 13.28 and 80.08 <= lng <= 80.36:
        return "MTC", "Metropolitan Transport Corporation Chennai"
    if 17.22 <= lat <= 17.58 and 78.28 <= lng <= 78.68:
        return "TGSRTC", "Telangana State Road Transport Corporation"
    if 22.42 <= lat <= 22.74 and 88.24 <= lng <= 88.52:
        return "WBTC", "West Bengal Transport Corporation"
    if 22.92 <= lat <= 23.18 and 72.42 <= lng <= 72.74:
        return "AMTS", "Ahmedabad Municipal Transport Service"
    if 21.10 <= lat <= 21.26 and 72.74 <= lng <= 72.92:
        return "SITILINK", "Surat Sitilink BRTS & City Bus"
    if 21.05 <= lat <= 21.24 and 79.00 <= lng <= 79.18:
        return "NMPL", "Nagpur Aapli Bus (NMPL)"
    if 19.93 <= lat <= 20.08 and 73.70 <= lng <= 73.88:
        return "CITILINC", "Nashik Citilinc City Bus"
    if 22.64 <= lat <= 22.80 and 75.78 <= lng <= 75.96:
        return "AICTSL", "Indore Atal City Transport Services (AICTSL)"
    if 23.16 <= lat <= 23.34 and 77.32 <= lng <= 77.52:
        return "BCLL", "Bhopal City Link Limited (BCLL)"
    if 26.76 <= lat <= 26.94 and 80.84 <= lng <= 81.05:
        return "LCTSL", "Lucknow City Transport Services (LCTSL)"
    if 25.54 <= lat <= 25.66 and 85.04 <= lng <= 85.26:
        return "BSRTC", "Bihar State Road Transport Corporation"
    if 30.64 <= lat <= 30.82 and 76.68 <= lng <= 76.88:
        return "CTU", "Chandigarh Transport Undertaking"
    if 26.78 <= lat <= 27.02 and 75.68 <= lng <= 75.92:
        return "JCTSL", "Jaipur City Transport Services"
    return "BUS", "India City & Regional Bus"


async def _fetch_nominatim_bus_stops(
    lat: float, lng: float, radius_m: int, *, include_rail: bool = False
) -> list[dict]:
    """Fast fallback query for bus stops/stands & railway stations via Nominatim bounded viewbox."""
    if not settings.enable_nominatim_geocoding:
        return []
    deg = max(0.025, min(0.08, radius_m / 111000.0))
    viewbox = f"{lng - deg:.5f},{lat + deg:.5f},{lng + deg:.5f},{lat - deg:.5f}"
    items: list[dict] = []
    seen_ids: set[int] = set()
    queries = ["bus stop", "bus stand"]
    if include_rail:
        queries.append("railway station")
    try:
        async with httpx.AsyncClient(
            timeout=3.5,
            headers={"User-Agent": "Findit-India-Transit/0.2"},
        ) as client:
            for q in queries:
                try:
                    resp = await client.get(
                        settings.nominatim_url,
                        params={
                            "q": q,
                            "format": "jsonv2",
                            "countrycodes": "in",
                            "viewbox": viewbox,
                            "bounded": 1,
                            "limit": 12,
                        },
                    )
                    resp.raise_for_status()
                    rows = resp.json()
                except Exception:
                    continue
                if not isinstance(rows, list):
                    continue
                for row in rows:
                    try:
                        pid = int(row.get("osm_id") or row.get("place_id") or 0)
                        rlat = float(row["lat"])
                        rlng = float(row["lon"])
                    except (KeyError, TypeError, ValueError):
                        continue
                    if not pid or pid in seen_ids:
                        continue
                    seen_ids.add(pid)
                    display = str(row.get("display_name") or "").split(",")[0].strip()
                    name = (row.get("name") or display or f"Bus Stop #{str(pid)[-4:]}").strip()
                    is_rail = "railway" in q or row.get("type") in {"station", "halt"}
                    is_station = "stand" in q or row.get("type") == "bus_station"
                    tags: dict[str, str] = {"name": name}
                    if is_rail:
                        tags["railway"] = "station"
                    elif is_station:
                        tags["amenity"] = "bus_station"
                    else:
                        tags["highway"] = "bus_stop"
                    items.append(
                        {
                            "type": "node",
                            "id": pid,
                            "lat": rlat,
                            "lon": rlng,
                            "tags": tags,
                        }
                    )
                if not include_rail and len(items) >= 6:
                    break
    except Exception:
        return items
    return items


async def ensure_india_osm_transit(
    repo: TransitRepository, lat: float, lng: float, radius_m: int = 1800
) -> int:
    """Discover real bus stops, railway/metro stations & routes anywhere in India via OpenStreetMap."""
    if not settings.enable_india_osm_overpass:
        return 0

    existing = repo.find_nearby_stops(lat=lat, lng=lng, radius_m=min(radius_m, 1400), limit=20)
    existing_bus_count = sum(
        1
        for s, _ in existing
        if s.operator_code not in {"WR", "CR", "HR", "TH", "RAIL", "IR", "METRO", "MONO"}
    )
    if len(existing) >= 15 and existing_bus_count >= 10:
        return 0

    area_key = (round(lat / 0.045), round(lng / 0.045))
    if area_key in _FETCHED_AREA_KEYS:
        return 0
    retry_after = _FAILED_AREA_RETRY_AT.get(area_key, 0.0)
    if retry_after > time.monotonic():
        return 0

    query_radius = max(radius_m, 3000)
    rail_radius = max(radius_m, 7000)
    rel_radius = min(query_radius, 1800)
    overpass_full_ql = (
        f"[out:json][timeout:6];"
        f"("
        f'nwr["highway"="bus_stop"](around:{query_radius},{lat},{lng});'
        f'nwr["amenity"="bus_station"](around:{max(query_radius, 3500)},{lat},{lng});'
        f'nwr["public_transport"~"platform|stop_position"](around:{min(query_radius, 2500)},{lat},{lng});'
        f'node["bus"="yes"](around:{min(query_radius, 2500)},{lat},{lng});'
        f'nwr["railway"~"station|halt"](around:{rail_radius},{lat},{lng});'
        f'nwr["station"~"subway|monorail"](around:{min(rail_radius, 5000)},{lat},{lng});'
        f'relation["route"="bus"](around:{rel_radius},{lat},{lng});'
        f");"
        f"(._;>;);"
        f"out center 380;"
    )
    overpass_fast_ql = (
        f"[out:json][timeout:6];"
        f"("
        f'nwr["highway"="bus_stop"](around:{query_radius},{lat},{lng});'
        f'nwr["amenity"="bus_station"](around:{max(query_radius, 3500)},{lat},{lng});'
        f'nwr["public_transport"~"platform|stop_position"](around:{min(query_radius, 2500)},{lat},{lng});'
        f'node["bus"="yes"](around:{min(query_radius, 2500)},{lat},{lng});'
        f'nwr["railway"~"station|halt"](around:{rail_radius},{lat},{lng});'
        f'nwr["station"~"subway|monorail"](around:{min(rail_radius, 5000)},{lat},{lng});'
        f");"
        f"out center 220;"
    )

    mirrors = [settings.overpass_url]
    for fallback_url in _OVERPASS_MIRRORS:
        if fallback_url not in mirrors:
            mirrors.append(fallback_url)

    elements: list[dict] | None = None
    async with httpx.AsyncClient(
        timeout=5.0,
        headers={"User-Agent": "Findit-India-Transit/0.2"},
    ) as client:
        for idx, url in enumerate(mirrors[:3]):
            ql = overpass_full_ql if idx == 0 else overpass_fast_ql
            try:
                resp = await client.post(url, data={"data": ql})
                resp.raise_for_status()
                payload = resp.json()
                elements = payload.get("elements", [])
                break
            except Exception as exc:
                logger.debug("Overpass mirror %s failed for (%.4f, %.4f): %s", url, lat, lng, exc)

    def _is_bus_el(el: dict) -> bool:
        t = el.get("tags") or {}
        return (
            t.get("highway") == "bus_stop"
            or t.get("amenity") == "bus_station"
            or t.get("public_transport") in {"platform", "stop_position"}
            or t.get("bus") == "yes"
        )

    close_bus_hits = 0
    if elements is not None:
        for e in elements:
            if not _is_bus_el(e):
                continue
            c = e.get("center") or {}
            elat = e.get("lat") if e.get("lat") is not None else c.get("lat")
            elng = e.get("lon") if e.get("lon") is not None else c.get("lon")
            if elat is not None and elng is not None:
                if haversine_distance_m(lat, lng, float(elat), float(elng)) <= 950:
                    close_bus_hits += 1

    if elements is None or close_bus_hits < 2:
        has_rail_el = elements is not None and any(
            (e.get("tags") or {}).get("railway") in {"station", "halt"}
            for e in elements
        )
        nom_items = await _fetch_nominatim_bus_stops(
            lat=lat, lng=lng, radius_m=query_radius, include_rail=not has_rail_el
        )
        if nom_items:
            elements = list(elements or []) + nom_items

    if elements is None:
        _FAILED_AREA_RETRY_AT[area_key] = time.monotonic() + _FAILED_RETRY_COOLDOWN_SEC
        return 0

    _FAILED_AREA_RETRY_AT.pop(area_key, None)
    if elements:
        _FETCHED_AREA_KEYS.add(area_key)

    now = datetime.now(timezone.utc)
    added_stops = 0
    osm_nodes: dict[int, StopRecord] = {}

    for el in elements:
        el_type = el.get("type")
        if el_type not in {"node", "way"}:
            continue
        tags = el.get("tags") or {}
        if "route" in tags and el_type != "node":
            continue

        center = el.get("center") or {}
        raw_lat = el.get("lat") if el.get("lat") is not None else center.get("lat")
        raw_lng = el.get("lon") if el.get("lon") is not None else center.get("lon")
        if raw_lat is None or raw_lng is None:
            continue
        n_lat = float(raw_lat)
        n_lng = float(raw_lng)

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

        name = (
            tags.get("name")
            or tags.get("name:en")
            or tags.get("loc_name")
            or tags.get("alt_name")
            or tags.get("official_name")
            or ""
        ).strip()
        if not name:
            is_bus_stop_tag = (
                tags.get("highway") == "bus_stop"
                or tags.get("amenity") == "bus_station"
                or tags.get("public_transport") in {"platform", "stop_position"}
            )
            if not is_bus_stop_tag:
                continue
            ref_tag = (tags.get("ref") or tags.get("addr:street") or "").strip()
            name = (
                f"{op_code} Bus Stop ({ref_tag})"
                if ref_tag
                else f"{op_code} Bus Stop #{str(el['id'])[-4:]}"
            )

        if op_code not in repo.store.operators:
            repo.store.operators[op_code] = OperatorRecord(
                id=deterministic_uuid(f"op:{op_code}"),
                code=op_code,
                name=op_name,
                status="active",
                live_gps_available=False,
                last_feed_sync_at=now - timedelta(minutes=2),
            )
        sid = (
            deterministic_uuid(f"osm-stop:{el['id']}")
            if el_type == "node"
            else deterministic_uuid(f"osm-stop:{el_type}:{el['id']}")
        )
        stop = StopRecord(
            id=sid,
            operator_code=op_code,
            external_id=f"osm:{el_type}:{el['id']}" if el_type != "node" else f"osm:{el['id']}",
            name=name,
            lat=n_lat,
            lng=n_lng,
        )
        repo.store.stops[sid] = stop
        if el_type == "node":
            osm_nodes[int(el["id"])] = stop
        else:
            osm_nodes[-int(el["id"])] = stop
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
            m_type = member.get("type")
            m_ref = int(member.get("ref", -1))
            lookup_key = m_ref if m_type == "node" else (-m_ref if m_type == "way" else None)
            if lookup_key is not None and lookup_key in osm_nodes:
                s = osm_nodes[lookup_key]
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
