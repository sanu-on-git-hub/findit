from collections import defaultdict
import csv
from datetime import datetime, timedelta, timezone
import gzip
import io
import json
import logging
from pathlib import Path
import re
from typing import Any, Optional
import zipfile

import httpx

from app.core.geo import haversine_distance_m, is_within_mmr
from app.repositories.transit_repository import (
    InMemoryTransitStore,
    LandmarkRecord,
    OperatorRecord,
    RouteRecord,
    StopRecord,
    build_mumbai_seed_store,
    deterministic_uuid,
)

logger = logging.getLogger(__name__)

# Exclude rail/metro/ferry GTFS route_types so all bus types (3, 700-799, etc.) are included
NON_BUS_ROUTE_TYPES = {"0", "1", "2", "4", "5", "6", "7", "12", "100", "101", "102", "109", "400"}


def _normalize_operator_code(agency_id: str, agency_name: str, route_type: str = "") -> tuple[str, str]:
    combined = f"{agency_id} {agency_name}".lower()
    if route_type in {"1", "400"} or "metro" in combined or any(m in combined for m in ("dmrc", "bmrcl", "cmrl", "hmrl", "kmrl")):
        return "METRO", (agency_name or "Metro Rail").strip()
    if route_type == "12" or "monorail" in combined:
        return "MONO", (agency_name or "Monorail").strip()
    if route_type in {"2", "100", "101", "102", "103", "106", "109"} or "indian railways" in combined or "irctc" in combined:
        return "IR", (agency_name or "Indian Railways").strip()
    for tag, code, full in [
        ("best", "BEST", "Brihanmumbai Electric Supply and Transport"),
        ("brihanmumbai", "BEST", "Brihanmumbai Electric Supply and Transport"),
        ("tmt", "TMT", "Thane Municipal Transport"),
        ("thane", "TMT", "Thane Municipal Transport"),
        ("nmmt", "NMMT", "Navi Mumbai Municipal Transport"),
        ("navi mumbai", "NMMT", "Navi Mumbai Municipal Transport"),
        ("kdmt", "KDMT", "Kalyan-Dombivli Municipal Transport"),
        ("vvmt", "VVMT", "Vasai-Virar Municipal Transport"),
        ("mbmt", "MBMT", "Mira-Bhayandar Municipal Transport"),
        ("dtc", "DTC", "Delhi Transport Corporation"),
        ("dimts", "DTC", "Delhi Integrated Multi-Modal Transit"),
        ("bmtc", "BMTC", "Bengaluru Metropolitan Transport Corporation"),
        ("pmpml", "PMPML", "Pune Mahanagar Parivahan Mahamandal"),
        ("tsrtc", "TSRTC", "Telangana State Road Transport Corporation"),
        ("apsrtc", "APSRTC", "Andhra Pradesh State Road Transport Corporation"),
        ("ksrtc", "KSRTC", "Karnataka State Road Transport Corporation"),
        ("gsrtc", "GSRTC", "Gujarat State Road Transport Corporation"),
        ("msrtc", "MSRTC", "Maharashtra State Road Transport Corporation"),
        ("mtc", "MTC", "Metropolitan Transport Corporation Chennai"),
    ]:
        if tag in combined:
            return code, full
    code = (agency_id or agency_name or "BUS").strip().upper()[:12]
    return code, (agency_name or code).strip()


def _parse_gtfs_time_minutes(value: str) -> Optional[int]:
    parts = value.strip().split(":")
    if len(parts) < 2:
        return None
    try:
        hours = int(parts[0])
        minutes = int(parts[1])
        return hours * 60 + minutes
    except ValueError:
        return None


def _iter_csv_from_zip(zf: zipfile.ZipFile, filename: str):
    names = {Path(n).name: n for n in zf.namelist()}
    target = names.get(filename)
    if not target:
        return
    with zf.open(target, "r") as raw:
        text_stream = io.TextIOWrapper(raw, encoding="utf-8-sig", newline="")
        yield from csv.DictReader(text_stream)


def _read_csv_from_zip(zf: zipfile.ZipFile, filename: str) -> list[dict[str, Any]]:
    return [dict(row) for row in _iter_csv_from_zip(zf, filename)]


def download_mumbai_gtfs(url: str, dest_path: Path, timeout_sec: float = 25.0) -> bool:
    """Download a GTFS zip archive to dest_path atomically. Returns True on success."""
    try:
        dest_path.parent.mkdir(parents=True, exist_ok=True)
        tmp_path = dest_path.with_suffix(".tmp")
        with httpx.stream("GET", url, follow_redirects=True, timeout=timeout_sec) as resp:
            resp.raise_for_status()
            with tmp_path.open("wb") as out:
                for chunk in resp.iter_bytes():
                    out.write(chunk)
        if not zipfile.is_zipfile(tmp_path):
            tmp_path.unlink(missing_ok=True)
            return False
        tmp_path.replace(dest_path)
        return True
    except Exception as exc:
        logger.warning("Could not download GTFS from %s: %s", url, exc)
        return False


def _normalize_stop_phrase(text: str) -> str:
    cleaned = re.sub(r"\((up|down|e|w|east|west)\)", " ", (text or "").lower())
    cleaned = re.sub(r"\b(vai|via)\b.*$", " ", cleaned)
    cleaned = re.sub(r"\b(rly\.?\s*stn\.?|railway\s+station|bus\s+stn\.?|stn\.?)\b", " station ", cleaned)
    cleaned = re.sub(r"\b(depot|agar)\b", " depot ", cleaned)
    cleaned = re.sub(r"[^a-z0-9]+", " ", cleaned)
    return " ".join(cleaned.split())


def _match_gtfs_stop_id(
    phrase: str,
    op_code: str,
    op_exact: dict[tuple[str, str], str],
    global_exact: dict[str, str],
    stops_by_op: dict[str, list[tuple[str, str]]],
) -> Optional[str]:
    norm = _normalize_stop_phrase(phrase)
    if not norm or len(norm) < 3:
        return None
    if (op_code, norm) in op_exact:
        return op_exact[(op_code, norm)]
    # Substring match within same operator (prefer shortest close stop name)
    best_sid: Optional[str] = None
    best_len = 999
    for sid, snorm in stops_by_op.get(op_code, ()):
        if (norm in snorm or snorm in norm) and abs(len(snorm) - len(norm)) < best_len:
            best_sid = sid
            best_len = abs(len(snorm) - len(norm))
    if best_sid is not None:
        return best_sid
    if norm in global_exact:
        return global_exact[norm]
    return None


def _recover_untripped_routes(
    *,
    bus_routes_raw: dict[str, dict[str, Any]],
    tripped_raw_routes: set[str],
    sibling_templates: dict[tuple[str, str], list[RouteRecord]],
    agency_map: dict[str, tuple[str, str]],
    raw_stop_coords: dict[str, tuple[str, float, float]],
    stop_operator_votes: dict[str, str],
    store: InMemoryTransitStore,
    now: datetime,
    base_route_key_fn: Any,
) -> list[RouteRecord]:
    """Recover GTFS routes present in routes.txt that lack trips.txt rows."""
    untripped = [(rid, row) for rid, row in bus_routes_raw.items() if rid not in tripped_raw_routes]
    if not untripped:
        return []

    op_exact: dict[tuple[str, str], str] = {}
    global_exact: dict[str, str] = {}
    stops_by_op: dict[str, list[tuple[str, str]]] = defaultdict(list)
    for raw_sid, (sname, _, _) in raw_stop_coords.items():
        prefix = raw_sid.split("_", 1)[0].upper() if "_" in raw_sid else ""
        snorm = _normalize_stop_phrase(sname)
        if not snorm:
            continue
        if prefix:
            op_exact.setdefault((prefix, snorm), raw_sid)
            stops_by_op[prefix].append((raw_sid, snorm))
        global_exact.setdefault(snorm, raw_sid)

    recovered: list[RouteRecord] = []
    seen_route_keys: set[tuple[str, str, tuple[str, ...]]] = set()

    for raw_rid, r_row in untripped:
        aid = (r_row.get("agency_id") or "").strip()
        op_code, op_name = agency_map.get(aid) or next(iter(agency_map.values()))
        if op_code not in store.operators:
            store.operators[op_code] = OperatorRecord(
                id=deterministic_uuid(f"op:{op_code}"),
                code=op_code,
                name=op_name,
                status="active",
                live_gps_available=False,
                last_feed_sync_at=now - timedelta(minutes=1),
            )
        short_name = (r_row.get("route_short_name") or raw_rid).strip()
        long_name = (r_row.get("route_long_name") or short_name).strip()

        base_k = base_route_key_fn(short_name)
        clones = sibling_templates.get((op_code, base_k), [])
        if clones:
            for idx, tmpl in enumerate(clones[:2]):
                ext_id = f"{raw_rid}:sib{idx}"
                r_uuid = deterministic_uuid(f"gtfs-route:{op_code}:{ext_id}")
                recovered.append(
                    RouteRecord(
                        id=r_uuid,
                        operator_code=op_code,
                        external_id=ext_id,
                        route_number=short_name,
                        route_name=long_name or tmpl.route_name,
                        direction_name=tmpl.direction_name,
                        stop_ids=tmpl.stop_ids,
                        segment_minutes=tmpl.segment_minutes,
                        headway_minutes=tmpl.headway_minutes,
                        first_bus_hour_ist=tmpl.first_bus_hour_ist,
                        last_bus_hour_ist=tmpl.last_bus_hour_ist,
                        departure_minutes_ist=tmpl.departure_minutes_ist,
                        operating_days=tmpl.operating_days,
                        runs_daily=tmpl.runs_daily,
                    )
                )
            continue

        # Parse endpoint pair from long_name
        first_seg = long_name.split("⇆", 1)[0].strip() if "⇆" in long_name else long_name
        parts = re.split(r"\s*(?:⇆|<->|->|\bTo\b|\bto\b)\s*", first_seg, maxsplit=1)
        if len(parts) < 2 and "⇆" in long_name:
            parts = [p.strip() for p in long_name.split("⇆", 1)]
        if len(parts) < 2:
            continue
        o_raw = _match_gtfs_stop_id(parts[0], op_code, op_exact, global_exact, stops_by_op)
        d_raw = _match_gtfs_stop_id(parts[1], op_code, op_exact, global_exact, stops_by_op)
        if not o_raw or not d_raw or o_raw == d_raw:
            continue

        _, o_lat, o_lng = raw_stop_coords[o_raw]
        _, d_lat, d_lng = raw_stop_coords[d_raw]
        corridor_m = haversine_distance_m(o_lat, o_lng, d_lat, d_lng)
        if corridor_m < 250 or corridor_m > 65000:
            continue

        # Gather same-operator intermediate stops along the O->D vector
        dlat = d_lat - o_lat
        dlng = d_lng - o_lng
        denom = max(1e-9, dlat * dlat + dlng * dlng)
        mid_candidates: list[tuple[float, str]] = []
        for cand_sid, _ in stops_by_op.get(op_code, ()):
            if cand_sid in (o_raw, d_raw):
                continue
            _, clat, clng = raw_stop_coords[cand_sid]
            proj_t = ((clat - o_lat) * dlat + (clng - o_lng) * dlng) / denom
            if not (0.06 <= proj_t <= 0.94):
                continue
            p_lat = o_lat + proj_t * dlat
            p_lng = o_lng + proj_t * dlng
            if haversine_distance_m(clat, clng, p_lat, p_lng) <= 950:
                mid_candidates.append((proj_t, cand_sid))
        mid_candidates.sort(key=lambda item: item[0])

        seq_raw = [o_raw]
        last_lat, last_lng = o_lat, o_lng
        for _, msid in mid_candidates:
            _, mlat, mlng = raw_stop_coords[msid]
            if haversine_distance_m(last_lat, last_lng, mlat, mlng) >= 400 and len(seq_raw) < 16:
                seq_raw.append(msid)
                last_lat, last_lng = mlat, mlng
        seq_raw.append(d_raw)

        for direction_idx, ordered in enumerate((seq_raw, list(reversed(seq_raw)))):
            canon_ids = tuple(deterministic_uuid(f"gtfs-stop:{sid}") for sid in ordered)
            dedup_key = (op_code, short_name, canon_ids)
            if dedup_key in seen_route_keys:
                continue
            seen_route_keys.add(dedup_key)
            for sid in ordered:
                stop_operator_votes.setdefault(sid, op_code)
            segs: list[int] = []
            for s1, s2 in zip(ordered, ordered[1:]):
                _, lat1, lng1 = raw_stop_coords[s1]
                _, lat2, lng2 = raw_stop_coords[s2]
                km = haversine_distance_m(lat1, lng1, lat2, lng2) / 1000.0
                segs.append(max(2, min(40, round((km / 18.0) * 60.0))))
            last_name = raw_stop_coords[ordered[-1]][0]
            ext_id = f"{raw_rid}:rec{direction_idx}"
            recovered.append(
                RouteRecord(
                    id=deterministic_uuid(f"gtfs-route:{op_code}:{ext_id}"),
                    operator_code=op_code,
                    external_id=ext_id,
                    route_number=short_name,
                    route_name=long_name,
                    direction_name=f"Towards {last_name}",
                    stop_ids=canon_ids,
                    segment_minutes=tuple(segs),
                    headway_minutes=20,
                    first_bus_hour_ist=5,
                    last_bus_hour_ist=23,
                    runs_daily=True,
                )
            )

    return recovered


def load_gtfs_zip_into_store(
    zip_path: Path,
    now_utc: Optional[datetime] = None,
    *,
    include_rail: bool = False,
    pan_india_bounds: bool = False,
    target_store: Optional[InMemoryTransitStore] = None,
) -> InMemoryTransitStore:
    """Parse a GTFS zip archive (stops, routes, trips, stop_times) into an indexed store."""
    now = now_utc or datetime.now(timezone.utc)
    if target_store is not None:
        store = target_store
    else:
        seed_defaults = build_mumbai_seed_store(now_utc=now)
        store = InMemoryTransitStore(
            landmarks=list(seed_defaults.landmarks),
            saved_places=dict(seed_defaults.saved_places),
            data_source_label=f"gtfs:{zip_path.name}",
        )

    with zipfile.ZipFile(zip_path, "r") as zf:
        agencies = _read_csv_from_zip(zf, "agency.txt")
        raw_stops = _read_csv_from_zip(zf, "stops.txt")
        raw_routes = _read_csv_from_zip(zf, "routes.txt")
        raw_trips = _read_csv_from_zip(zf, "trips.txt")
        raw_calendar = _read_csv_from_zip(zf, "calendar.txt")

        day_columns = [
            ("monday", "Mon"),
            ("tuesday", "Tue"),
            ("wednesday", "Wed"),
            ("thursday", "Thu"),
            ("friday", "Fri"),
            ("saturday", "Sat"),
            ("sunday", "Sun"),
        ]
        service_days: dict[str, tuple[str, ...]] = {}
        for row in raw_calendar:
            sid = (row.get("service_id") or "").strip()
            if not sid:
                continue
            days = tuple(lbl for col, lbl in day_columns if str(row.get(col, "")).strip() == "1")
            if days:
                service_days[sid] = days

        agency_map: dict[str, tuple[str, str]] = {}
        for row in agencies:
            aid = (row.get("agency_id") or "BEST").strip()
            aname = (row.get("agency_name") or aid).strip()
            code, full_name = _normalize_operator_code(aid, aname)
            agency_map[aid] = (code, full_name)
        if not agency_map:
            agency_map[""] = ("BEST", "Brihanmumbai Electric Supply and Transport")

        # Index raw stops first
        raw_stop_coords: dict[str, tuple[str, float, float]] = {}
        for row in raw_stops:
            sid = (row.get("stop_id") or "").strip()
            name = " ".join((row.get("stop_name") or "").split())
            if not sid or not name:
                continue
            try:
                lat = float(row["stop_lat"])
                lng = float(row["stop_lon"])
            except (KeyError, TypeError, ValueError):
                continue
            if pan_india_bounds:
                if not (6.0 <= lat <= 37.5 and 68.0 <= lng <= 98.0):
                    continue
            elif not is_within_mmr(lat, lng):
                continue
            raw_stop_coords[sid] = (name, lat, lng)
        raw_stops.clear()

        # Filter routes (bus-only by default, or bus + rail/metro when include_rail=True)
        bus_routes_raw: dict[str, dict[str, Any]] = {}
        for row in raw_routes:
            rtype = (row.get("route_type") or "").strip()
            if not include_rail and rtype in NON_BUS_ROUTE_TYPES:
                continue
            rid = (row.get("route_id") or "").strip()
            if rid:
                bus_routes_raw[rid] = row
        raw_routes.clear()

        # Group trips by (route_id, direction_id)
        trip_meta: dict[str, tuple[str, str, str, str]] = {}
        route_dir_trips: dict[tuple[str, str], list[str]] = defaultdict(list)
        for row in raw_trips:
            tid = (row.get("trip_id") or "").strip()
            rid = (row.get("route_id") or "").strip()
            if not tid or rid not in bus_routes_raw:
                continue
            direction = (row.get("direction_id") or "0").strip()
            headsign = (row.get("trip_headsign") or "").strip()
            service_id = (row.get("service_id") or "").strip()
            trip_meta[tid] = (rid, direction, headsign, service_id)
            route_dir_trips[(rid, direction)].append(tid)
        raw_trips.clear()

        # Stream stop_times row-by-row without buffering millions of CSV dicts in memory
        trip_stops_map: dict[str, list[tuple[int, str, Optional[int]]]] = defaultdict(list)
        for row in _iter_csv_from_zip(zf, "stop_times.txt"):
            tid = (row.get("trip_id") or "").strip()
            sid = (row.get("stop_id") or "").strip()
            if tid not in trip_meta or sid not in raw_stop_coords:
                continue
            try:
                seq = int(row.get("stop_sequence") or 0)
            except ValueError:
                continue
            dep_min = _parse_gtfs_time_minutes(row.get("departure_time") or row.get("arrival_time") or "")
            trip_stops_map[tid].append((seq, sid, dep_min))

    for tid in trip_stops_map:
        trip_stops_map[tid].sort(key=lambda item: item[0])

    # Group by (route_id, direction, first_stop, last_stop) so return directions are never dropped
    route_pattern_trips: dict[tuple[str, str, str, str], list[str]] = defaultdict(list)
    for (raw_rid, direction), trip_ids in route_dir_trips.items():
        for tid in trip_ids:
            seq_stops = trip_stops_map.get(tid, [])
            if len(seq_stops) < 2:
                continue
            first_sid = seq_stops[0][1]
            last_sid = seq_stops[-1][1]
            route_pattern_trips[(raw_rid, direction, first_sid, last_sid)].append(tid)

    # Track which operator serves each stop
    stop_operator_votes: dict[str, str] = {}
    built_routes: list[RouteRecord] = []
    tripped_raw_routes: set[str] = set()
    sibling_templates: dict[tuple[str, str], list[RouteRecord]] = defaultdict(list)

    def _base_route_key(short: str) -> str:
        cleaned = re.sub(r"\s+", "", (short or "").upper())
        return re.sub(r"(AC|EXP|LTD|-\d+)$", "", cleaned)

    for (raw_rid, direction, first_sid, last_sid), valid_trips in route_pattern_trips.items():
        tripped_raw_routes.add(raw_rid)

        # Pick longest trip as canonical stop sequence
        rep_tid = max(valid_trips, key=lambda t: len(trip_stops_map[t]))
        rep_seq = trip_stops_map[rep_tid]

        r_row = bus_routes_raw[raw_rid]
        aid = (r_row.get("agency_id") or "").strip()
        rtype = (r_row.get("route_type") or "").strip()
        op_code, op_name = agency_map.get(aid) or next(iter(agency_map.values()))
        if include_rail and rtype in NON_BUS_ROUTE_TYPES:
            op_code, op_name = _normalize_operator_code(aid, op_name, route_type=rtype)
        if op_code not in store.operators:
            store.operators[op_code] = OperatorRecord(
                id=deterministic_uuid(f"op:{op_code}"),
                code=op_code,
                name=op_name,
                status="active",
                live_gps_available=False,
                last_feed_sync_at=now - timedelta(minutes=1),
            )

        # Deduplicate consecutive identical stops if any
        ordered_raw_stops: list[tuple[str, Optional[int]]] = []
        for _, sid, dep_min in rep_seq:
            if not ordered_raw_stops or ordered_raw_stops[-1][0] != sid:
                ordered_raw_stops.append((sid, dep_min))
        if len(ordered_raw_stops) < 2:
            continue

        canonical_stop_ids: list[str] = []
        for raw_sid, _ in ordered_raw_stops:
            stop_operator_votes.setdefault(raw_sid, op_code)
            canonical_stop_ids.append(deterministic_uuid(f"gtfs-stop:{raw_sid}"))

        # Estimate segment minutes from representative trip timestamps or Haversine distance
        seg_minutes: list[int] = []
        for i in range(len(ordered_raw_stops) - 1):
            s1, t1 = ordered_raw_stops[i]
            s2, t2 = ordered_raw_stops[i + 1]
            if t1 is not None and t2 is not None and t2 > t1:
                seg_minutes.append(max(1, min(t2 - t1, 60)))
            else:
                _, lat1, lng1 = raw_stop_coords[s1]
                _, lat2, lng2 = raw_stop_coords[s2]
                dist_km = haversine_distance_m(lat1, lng1, lat2, lng2) / 1000.0
                est = round((dist_km / 18.0) * 60.0)
                seg_minutes.append(max(2, min(est, 45)))

        # Collect origin departure times across all trips in this direction
        dep_times = sorted(
            {
                trip_stops_map[t][0][2]
                for t in valid_trips
                if trip_stops_map[t][0][2] is not None
            }
        )
        headway = 15
        if len(dep_times) >= 2:
            diffs = [b - a for a, b in zip(dep_times, dep_times[1:]) if 3 <= b - a <= 90]
            if diffs:
                headway = max(5, round(sum(diffs) / len(diffs)))

        short_name = (r_row.get("route_short_name") or r_row.get("route_id") or "").strip()
        long_name = (r_row.get("route_long_name") or short_name).strip()
        _, _, headsign, rep_service_id = trip_meta[rep_tid]
        last_stop_name = raw_stop_coords[ordered_raw_stops[-1][0]][0]
        dir_label = headsign or f"Towards {last_stop_name}"
        op_days = service_days.get(
            rep_service_id, ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")
        )
        runs_daily = len(op_days) == 7

        ext_id = f"{raw_rid}:{direction}:{first_sid}->{last_sid}"
        route_uuid = deterministic_uuid(f"gtfs-route:{op_code}:{ext_id}")
        route_record = RouteRecord(
            id=route_uuid,
            operator_code=op_code,
            external_id=ext_id,
            route_number=short_name or raw_rid,
            route_name=long_name,
            direction_name=dir_label,
            stop_ids=tuple(canonical_stop_ids),
            segment_minutes=tuple(seg_minutes),
            headway_minutes=headway,
            departure_minutes_ist=tuple(dep_times),
            operating_days=op_days,
            runs_daily=runs_daily,
        )
        built_routes.append(route_record)
        base_k = _base_route_key(short_name or raw_rid)
        if base_k:
            sibling_templates[(op_code, base_k)].append(route_record)

    # Recover un-tripped routes from routes.txt (sibling cloning + endpoint corridor matching)
    built_routes.extend(
        _recover_untripped_routes(
            bus_routes_raw=bus_routes_raw,
            tripped_raw_routes=tripped_raw_routes,
            sibling_templates=sibling_templates,
            agency_map=agency_map,
            raw_stop_coords=raw_stop_coords,
            stop_operator_votes=stop_operator_votes,
            store=store,
            now=now,
            base_route_key_fn=_base_route_key,
        )
    )

    known_agency_codes = {code for code, _ in agency_map.values()}
    default_op_code = next(iter(agency_map.values()))[0]
    for raw_sid, (name, lat, lng) in raw_stop_coords.items():
        op_code = stop_operator_votes.get(raw_sid)
        if not op_code:
            prefix = raw_sid.split("_", 1)[0].upper() if "_" in raw_sid else ""
            op_code = prefix if prefix in known_agency_codes else default_op_code
            if op_code not in store.operators:
                store.operators[op_code] = OperatorRecord(
                    id=deterministic_uuid(f"op:{op_code}"),
                    code=op_code,
                    name=agency_map.get(prefix, (op_code, op_code))[1],
                    status="active",
                    live_gps_available=False,
                    last_feed_sync_at=now - timedelta(minutes=1),
                )
        canon_id = deterministic_uuid(f"gtfs-stop:{raw_sid}")
        store.stops[canon_id] = StopRecord(
            id=canon_id,
            operator_code=op_code,
            external_id=raw_sid,
            name=name,
            lat=lat,
            lng=lng,
        )

    for route in built_routes:
        store.routes[route.id] = route

    store.rebuild_indexes()
    logger.info(
        "Loaded GTFS archive %s: %d operators, %d bus stops, %d directional routes",
        zip_path.name,
        len(store.operators),
        len(store.stops),
        len(store.routes),
    )
    return store


def merge_additional_gtfs_feeds(
    store: InMemoryTransitStore,
    raw_paths: str,
    cache_dir: Optional[Path] = None,
    now_utc: Optional[datetime] = None,
) -> int:
    """Load comma-separated Pan-India Bus & Rail GTFS zip files or URLs into target store."""
    if not raw_paths or not raw_paths.strip():
        return 0
    dest_dir = cache_dir or (Path(__file__).resolve().parents[2] / "data" / "feeds")
    loaded_count = 0
    for idx, entry in enumerate(raw_paths.split(",")):
        item = entry.strip()
        if not item:
            continue
        if item.startswith(("http://", "https://")):
            local_zip = dest_dir / f"extra_gtfs_{idx}.zip"
            if not local_zip.exists() and not download_mumbai_gtfs(item, local_zip):
                continue
        else:
            local_zip = Path(item)
            if not local_zip.is_absolute():
                local_zip = Path(__file__).resolve().parents[2] / item
        if not local_zip.exists() or not zipfile.is_zipfile(local_zip):
            continue
        try:
            load_gtfs_zip_into_store(
                local_zip,
                now_utc=now_utc,
                include_rail=True,
                pan_india_bounds=True,
                target_store=store,
            )
            loaded_count += 1
        except Exception as exc:
            logger.warning("Failed merging GTFS feed %s: %s", item, exc)
    return loaded_count


def export_compact_gtfs_snapshot(store: InMemoryTransitStore, out_path: Path) -> Path:
    """Serialize an InMemoryTransitStore into a compressed compact GTFS JSON snapshot."""
    payload = {
        "data_source_label": store.data_source_label,
        "operators": [
            {
                "id": op.id,
                "code": op.code,
                "name": op.name,
                "status": op.status,
                "live_gps_available": op.live_gps_available,
            }
            for op in store.operators.values()
        ],
        "stops": [
            [st.id, st.operator_code, st.external_id, st.name, round(st.lat, 6), round(st.lng, 6)]
            for st in store.stops.values()
        ],
        "routes": [
            [
                r.id,
                r.operator_code,
                r.external_id,
                r.route_number,
                r.route_name,
                r.direction_name,
                list(r.stop_ids),
                list(r.segment_minutes),
                r.headway_minutes,
                r.first_bus_hour_ist,
                r.last_bus_hour_ist,
                list(r.departure_minutes_ist),
                list(r.operating_days),
                r.runs_daily,
            ]
            for r in store.routes.values()
        ],
        "landmarks": [
            [l.id, l.name, l.subtitle, round(l.lat, 6), round(l.lng, 6)]
            for l in store.landmarks
        ],
    }
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_bytes(
        gzip.compress(json.dumps(payload, separators=(",", ":")).encode("utf-8"), compresslevel=9)
    )
    return out_path


def load_compact_gtfs_into_store(
    compact_path: Path,
    now_utc: Optional[datetime] = None,
) -> InMemoryTransitStore:
    """Load pre-compiled compact gzip JSON GTFS snapshot into an indexed store in <0.5s with low RAM."""
    now = now_utc or datetime.now(timezone.utc)
    with gzip.open(compact_path, "rt", encoding="utf-8") as fh:
        payload = json.load(fh)

    seed_defaults = build_mumbai_seed_store(now_utc=now)
    store = InMemoryTransitStore(
        landmarks=[
            LandmarkRecord(*row) for row in payload.get("landmarks", [])
        ] or list(seed_defaults.landmarks),
        saved_places=dict(seed_defaults.saved_places),
        data_source_label=str(payload.get("data_source_label") or f"gtfs:{compact_path.name}"),
    )
    for op in payload.get("operators", []):
        code = str(op["code"])
        store.operators[code] = OperatorRecord(
            id=str(op["id"]),
            code=code,
            name=str(op["name"]),
            status=str(op.get("status", "active")),
            live_gps_available=bool(op.get("live_gps_available", False)),
            last_feed_sync_at=now - timedelta(minutes=2),
        )
    for row in payload.get("stops", []):
        sid, op_code, ext_id, name, lat, lng = row
        store.stops[sid] = StopRecord(
            id=sid,
            operator_code=op_code,
            external_id=ext_id,
            name=name,
            lat=float(lat),
            lng=float(lng),
        )
    for row in payload.get("routes", []):
        (
            rid, op_code, ext_id, route_num, route_name, dir_name,
            stop_ids, seg_mins, headway, first_hr, last_hr, dep_mins, op_days, runs_daily
        ) = row
        store.routes[rid] = RouteRecord(
            id=rid,
            operator_code=op_code,
            external_id=ext_id,
            route_number=route_num,
            route_name=route_name,
            direction_name=dir_name,
            stop_ids=tuple(stop_ids),
            segment_minutes=tuple(int(m) for m in seg_mins),
            headway_minutes=int(headway),
            first_bus_hour_ist=int(first_hr),
            last_bus_hour_ist=int(last_hr),
            departure_minutes_ist=tuple(int(d) for d in dep_mins),
            operating_days=tuple(op_days),
            runs_daily=bool(runs_daily),
        )
    store.rebuild_indexes()
    logger.info(
        "Loaded compact GTFS snapshot %s: %d operators, %d bus stops, %d directional routes",
        compact_path.name,
        len(store.operators),
        len(store.stops),
        len(store.routes),
    )
    return store
