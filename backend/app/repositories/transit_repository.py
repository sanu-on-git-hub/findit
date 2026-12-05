from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
import logging
import math
from pathlib import Path
from typing import Any, Optional
from uuid import NAMESPACE_URL, uuid5

from app.core.config import settings
from app.core.geo import haversine_distance_m

logger = logging.getLogger(__name__)

GRID_CELL_DEG = 0.01  # ~1.1 km latitude grid cells for fast nearby-stop lookups


def deterministic_uuid(key: str) -> str:
    return str(uuid5(NAMESPACE_URL, f"tracker.mumbai:{key}"))


def _grid_cell(lat: float, lng: float) -> tuple[int, int]:
    return (int(lat / GRID_CELL_DEG), int(lng / GRID_CELL_DEG))


@dataclass(frozen=True)
class OperatorRecord:
    id: str
    code: str
    name: str
    status: str
    live_gps_available: bool
    last_feed_sync_at: datetime


@dataclass(frozen=True)
class StopRecord:
    id: str
    operator_code: str
    external_id: str
    name: str
    lat: float
    lng: float


@dataclass(frozen=True)
class RouteRecord:
    id: str
    operator_code: str
    external_id: str
    route_number: str
    route_name: str
    direction_name: str
    stop_ids: tuple[str, ...]
    segment_minutes: tuple[int, ...]
    headway_minutes: int
    first_bus_hour_ist: int = 5
    last_bus_hour_ist: int = 23
    departure_minutes_ist: tuple[int, ...] = ()
    operating_days: tuple[str, ...] = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")
    runs_daily: bool = True


@dataclass(frozen=True)
class LiveVehicleRecord:
    vehicle_id: str
    operator_code: str
    vehicle_number: str
    route_id: str
    next_stop_id: str
    eta_minutes: int
    lat: float
    lng: float
    recorded_at: datetime
    speed_kmh: float = 22.0


@dataclass
class UserSavedPlaceRecord:
    id: str
    user_id: str
    label: str
    place_name: str
    lat: float
    lng: float
    created_at: datetime


@dataclass
class UserHistoryRecord:
    id: str
    user_id: str
    origin_name: str
    origin_lat: float
    origin_lng: float
    destination_name: str
    destination_lat: float
    destination_lng: float
    selected_route_summary: dict
    created_at: datetime


@dataclass(frozen=True)
class LandmarkRecord:
    id: str
    name: str
    subtitle: str
    lat: float
    lng: float


@dataclass
class InMemoryTransitStore:
    """Canonical Mumbai transit store with O(1) spatial grid and stop->route indexes."""

    operators: dict[str, OperatorRecord] = field(default_factory=dict)
    stops: dict[str, StopRecord] = field(default_factory=dict)
    routes: dict[str, RouteRecord] = field(default_factory=dict)
    live_vehicles: list[LiveVehicleRecord] = field(default_factory=list)
    landmarks: list[LandmarkRecord] = field(default_factory=list)
    saved_places: dict[str, list[UserSavedPlaceRecord]] = field(default_factory=dict)
    journey_history: dict[str, list[UserHistoryRecord]] = field(default_factory=dict)
    data_source_label: str = "starter-seed"

    # Precomputed indexes for city-scale performance
    stop_routes: dict[str, list[str]] = field(default_factory=dict)
    spatial_grid: dict[tuple[int, int], list[str]] = field(default_factory=dict)
    vehicles_by_route: dict[str, list[LiveVehicleRecord]] = field(default_factory=dict)

    def rebuild_indexes(self) -> None:
        stop_routes: dict[str, list[str]] = defaultdict(list)
        for route in self.routes.values():
            for sid in route.stop_ids:
                stop_routes[sid].append(route.id)
        self.stop_routes = dict(stop_routes)

        grid: dict[tuple[int, int], list[str]] = defaultdict(list)
        for stop in self.stops.values():
            grid[_grid_cell(stop.lat, stop.lng)].append(stop.id)
        self.spatial_grid = dict(grid)

        v_by_route: dict[str, list[LiveVehicleRecord]] = defaultdict(list)
        for veh in self.live_vehicles:
            v_by_route[veh.route_id].append(veh)
        self.vehicles_by_route = dict(v_by_route)


def build_mumbai_seed_store(now_utc: Optional[datetime] = None) -> InMemoryTransitStore:
    """Build a multi-operator Mumbai (BEST, TMT, NMMT) starter network graph."""
    now = now_utc or datetime.now(timezone.utc)
    store = InMemoryTransitStore(data_source_label="starter-seed")

    store.operators = {
        "BEST": OperatorRecord(
            id=deterministic_uuid("op:BEST"),
            code="BEST",
            name="Brihanmumbai Electric Supply and Transport",
            status="active",
            live_gps_available=True,
            last_feed_sync_at=now - timedelta(seconds=25),
        ),
        "TMT": OperatorRecord(
            id=deterministic_uuid("op:TMT"),
            code="TMT",
            name="Thane Municipal Transport",
            status="active",
            live_gps_available=False,
            last_feed_sync_at=now - timedelta(minutes=18),
        ),
        "NMMT": OperatorRecord(
            id=deterministic_uuid("op:NMMT"),
            code="NMMT",
            name="Navi Mumbai Municipal Transport",
            status="active",
            live_gps_available=True,
            last_feed_sync_at=now - timedelta(seconds=40),
        ),
    }

    stop_specs = [
        # Western / Andheri East / Powai corridor (BEST)
        ("BEST", "B_ANDHERI_E", "Andheri Station (E) / Agarkar Chowk", 19.1197, 72.8482),
        ("BEST", "B_CHAKALA", "Chakala / JB Nagar", 19.1120, 72.8602),
        ("BEST", "B_MIDC", "MIDC Central Road", 19.1185, 72.8698),
        ("BEST", "B_SEEPZ", "SEEPZ Bus Station", 19.1264, 72.8775),
        ("BEST", "B_JVLR_POWAI", "Powai Lake / IIT Main Gate", 19.1286, 72.9052),
        ("BEST", "B_KANJURMARG_W", "Gandhi Nagar / Kanjurmarg (W)", 19.1275, 72.9278),
        # Western Suburbs North (BEST)
        ("BEST", "B_ANDHERI_W", "Andheri Station (W)", 19.1197, 72.8452),
        ("BEST", "B_GOREGAON_E", "Goregaon Check Naka / Hub", 19.1645, 72.8555),
        ("BEST", "B_MALAD_E", "Malad Station (E) / Highway", 19.1869, 72.8562),
        ("BEST", "B_BORIVALI_W", "Borivali Station (W)", 19.2290, 72.8567),
        # Central / BKC / Dadar / CSMT corridor (BEST)
        ("BEST", "B_BANDRA_W", "Bandra Station (W)", 19.0544, 72.8402),
        ("BEST", "B_BANDRA_E", "Bandra Kurla Complex (BKC) Diamond Gate", 19.0653, 72.8669),
        ("BEST", "B_KURLA_W", "Kurla Station (W)", 19.0658, 72.8792),
        ("BEST", "B_GHATKOPAR_W", "Ghatkopar Station (W)", 19.0865, 72.9082),
        ("BEST", "B_SION", "Sion Circle", 19.0434, 72.8634),
        ("BEST", "B_DADAR_E", "Dadar TT Circle", 19.0185, 72.8479),
        ("BEST", "B_LOWER_PAREL", "Lower Parel / Peninsula Park", 18.9953, 72.8301),
        ("BEST", "B_WORLI", "Worli Sea Face / Acharya Atre Chowk", 19.0044, 72.8168),
        ("BEST", "B_CSMT", "Chhatrapati Shivaji Maharaj Terminus (CSMT)", 18.9398, 72.8355),
        ("BEST", "B_COLABA", "Regal Cinema / Colaba Causeway", 18.9228, 72.8318),
        ("BEST", "B_SANTA_E", "Santacruz Station (E)", 19.0816, 72.8419),
        ("BEST", "B_VILE_PARLE_E", "Vile Parle Station (E) / Domestic Airport", 19.0996, 72.8527),
        # Thane corridor (TMT)
        ("TMT", "T_THANE_W", "Thane Station (W) SATIS", 19.1860, 72.9759),
        ("TMT", "T_CADBURY", "Cadbury Junction (Thane)", 19.2054, 72.9693),
        ("TMT", "T_MAJIWADA", "Majiwada Naka", 19.2111, 72.9810),
        ("TMT", "T_MULUND_TN", "Mulund Check Naka", 19.1765, 72.9520),
        ("TMT", "T_IIT_POWAI", "IIT Market / Powai (TMT Stop)", 19.1281, 72.9060),
        ("TMT", "T_BORIVALI_E", "Borivali Station (E) / Nancy Colony", 19.2290, 72.8595),
        # Navi Mumbai -> Mumbai corridor (NMMT)
        ("NMMT", "N_VASHI", "Vashi Bus Station (Sector 9)", 19.0757, 72.9989),
        ("NMMT", "N_NERUL", "Nerul LP / Highway", 19.0338, 73.0182),
        ("NMMT", "N_PANVEL", "Panvel Bus Terminus", 18.9894, 73.1175),
        ("NMMT", "N_MANKHURD", "Mankhurd Station", 19.0485, 72.9317),
        ("NMMT", "N_CHEMBUR", "Chembur Diamond Garden", 19.0548, 72.9001),
        ("NMMT", "N_SION_N", "Sion Hospital / Circle (NMMT)", 19.0430, 72.8640),
        ("NMMT", "N_DADAR_N", "Dadar TT (NMMT Bay)", 19.0189, 72.8482),
        ("NMMT", "N_BKC_N", "BKC MMRDA Grounds", 19.0660, 72.8675),
    ]

    for op_code, ext_id, name, lat, lng in stop_specs:
        sid = deterministic_uuid(f"stop:{op_code}:{ext_id}")
        store.stops[sid] = StopRecord(
            id=sid,
            operator_code=op_code,
            external_id=ext_id,
            name=name,
            lat=lat,
            lng=lng,
        )

    def sid(op: str, ext: str) -> str:
        return deterministic_uuid(f"stop:{op}:{ext}")

    route_specs = [
        # BEST A-180 (Both directions)
        (
            "BEST",
            "R_A180_OUT",
            "A-180",
            "Andheri Station (E) - Kanjurmarg (W)",
            "Towards SEEPZ & Powai",
            (
                sid("BEST", "B_ANDHERI_E"),
                sid("BEST", "B_CHAKALA"),
                sid("BEST", "B_MIDC"),
                sid("BEST", "B_SEEPZ"),
                sid("BEST", "B_JVLR_POWAI"),
                sid("BEST", "B_KANJURMARG_W"),
            ),
            (5, 4, 4, 9, 6),
            10,
        ),
        (
            "BEST",
            "R_A180_IN",
            "A-180",
            "Kanjurmarg (W) - Andheri Station (E)",
            "Towards SEEPZ & Andheri (E)",
            (
                sid("BEST", "B_KANJURMARG_W"),
                sid("BEST", "B_JVLR_POWAI"),
                sid("BEST", "B_SEEPZ"),
                sid("BEST", "B_MIDC"),
                sid("BEST", "B_CHAKALA"),
                sid("BEST", "B_ANDHERI_E"),
            ),
            (6, 9, 4, 4, 5),
            10,
        ),
        # BEST 332
        (
            "BEST",
            "R_332_OUT",
            "332",
            "Andheri Station (E) - Kurla Station (W)",
            "Towards Kurla (W) via MIDC & BKC",
            (
                sid("BEST", "B_ANDHERI_E"),
                sid("BEST", "B_CHAKALA"),
                sid("BEST", "B_MIDC"),
                sid("BEST", "B_BANDRA_E"),
                sid("BEST", "B_KURLA_W"),
            ),
            (5, 4, 15, 5),
            12,
        ),
        # BEST C-305 (Both directions)
        (
            "BEST",
            "R_C305_OUT",
            "C-305",
            "Vile Parle (E) - CSMT",
            "Towards Dadar & CSMT via BKC",
            (
                sid("BEST", "B_VILE_PARLE_E"),
                sid("BEST", "B_SANTA_E"),
                sid("BEST", "B_BANDRA_E"),
                sid("BEST", "B_SION"),
                sid("BEST", "B_DADAR_E"),
                sid("BEST", "B_CSMT"),
                sid("BEST", "B_COLABA"),
            ),
            (6, 7, 9, 8, 18, 6),
            15,
        ),
        (
            "BEST",
            "R_C305_IN",
            "C-305",
            "Colaba / CSMT - Vile Parle (E)",
            "Towards Dadar, BKC & Airport",
            (
                sid("BEST", "B_COLABA"),
                sid("BEST", "B_CSMT"),
                sid("BEST", "B_DADAR_E"),
                sid("BEST", "B_SION"),
                sid("BEST", "B_BANDRA_E"),
                sid("BEST", "B_SANTA_E"),
                sid("BEST", "B_VILE_PARLE_E"),
            ),
            (6, 18, 8, 9, 7, 6),
            15,
        ),
        # BEST A-1
        (
            "BEST",
            "R_A1_OUT",
            "A-1",
            "BKC - Colaba Express",
            "Towards Lower Parel, Worli & CSMT",
            (
                sid("BEST", "B_BANDRA_E"),
                sid("BEST", "B_DADAR_E"),
                sid("BEST", "B_LOWER_PAREL"),
                sid("BEST", "B_WORLI"),
                sid("BEST", "B_CSMT"),
                sid("BEST", "B_COLABA"),
            ),
            (13, 7, 6, 15, 6),
            14,
        ),
        # BEST 202 / Western Express corridor
        (
            "BEST",
            "R_202_OUT",
            "202",
            "Borivali (W) - Bandra (W)",
            "Towards Malad, Goregaon, Andheri & Bandra",
            (
                sid("BEST", "B_BORIVALI_W"),
                sid("BEST", "B_MALAD_E"),
                sid("BEST", "B_GOREGAON_E"),
                sid("BEST", "B_ANDHERI_W"),
                sid("BEST", "B_BANDRA_W"),
            ),
            (11, 8, 13, 18),
            12,
        ),
        # BEST 310
        (
            "BEST",
            "R_310_OUT",
            "310",
            "Ghatkopar (W) - CSMT",
            "Towards Kurla, Sion, Dadar & CSMT",
            (
                sid("BEST", "B_GHATKOPAR_W"),
                sid("BEST", "B_KURLA_W"),
                sid("BEST", "B_SION"),
                sid("BEST", "B_DADAR_E"),
                sid("BEST", "B_CSMT"),
            ),
            (8, 8, 8, 18),
            12,
        ),
        # TMT 125
        (
            "TMT",
            "R_TMT125_OUT",
            "125 AC",
            "Thane Station (W) - IIT Powai",
            "Towards IIT Powai via Mulund",
            (
                sid("TMT", "T_THANE_W"),
                sid("TMT", "T_MULUND_TN"),
                sid("TMT", "T_IIT_POWAI"),
            ),
            (10, 14),
            18,
        ),
        # TMT 65
        (
            "TMT",
            "R_TMT65_OUT",
            "65",
            "Thane Station (W) - Borivali (E)",
            "Towards Borivali via Ghodbunder",
            (
                sid("TMT", "T_THANE_W"),
                sid("TMT", "T_CADBURY"),
                sid("TMT", "T_MAJIWADA"),
                sid("TMT", "T_BORIVALI_E"),
            ),
            (7, 5, 28),
            20,
        ),
        # NMMT 105
        (
            "NMMT",
            "R_NMMT105_OUT",
            "105 AC",
            "Panvel / Vashi - Dadar TT",
            "Towards Dadar TT via Chembur",
            (
                sid("NMMT", "N_PANVEL"),
                sid("NMMT", "N_NERUL"),
                sid("NMMT", "N_VASHI"),
                sid("NMMT", "N_MANKHURD"),
                sid("NMMT", "N_CHEMBUR"),
                sid("NMMT", "N_SION_N"),
                sid("NMMT", "N_DADAR_N"),
            ),
            (15, 11, 12, 9, 10, 8),
            15,
        ),
        # NMMT 100
        (
            "NMMT",
            "R_NMMT100_OUT",
            "100",
            "Vashi - BKC Express",
            "Towards BKC MMRDA Grounds",
            (
                sid("NMMT", "N_VASHI"),
                sid("NMMT", "N_MANKHURD"),
                sid("NMMT", "N_CHEMBUR"),
                sid("NMMT", "N_BKC_N"),
            ),
            (11, 8, 12),
            16,
        ),
    ]

    existing_nums = {(r_num, op_code) for op_code, ext_id, r_num, *_ in route_specs if ext_id.endswith("_IN")}
    for op_code, ext_id, r_num, r_name, dir_name, stop_ids, seg_mins, headway in route_specs:
        rid = deterministic_uuid(f"route:{op_code}:{ext_id}")
        store.routes[rid] = RouteRecord(
            id=rid,
            operator_code=op_code,
            external_id=ext_id,
            route_number=r_num,
            route_name=r_name,
            direction_name=dir_name,
            stop_ids=stop_ids,
            segment_minutes=seg_mins,
            headway_minutes=headway,
        )
        if ext_id.endswith("_OUT") and (r_num, op_code) not in existing_nums:
            rev_ext = ext_id.replace("_OUT", "_IN")
            rev_id = deterministic_uuid(f"route:{op_code}:{rev_ext}")
            origin_name = store.stops[stop_ids[0]].name
            store.routes[rev_id] = RouteRecord(
                id=rev_id,
                operator_code=op_code,
                external_id=rev_ext,
                route_number=r_num,
                route_name=r_name,
                direction_name=f"Towards {origin_name}",
                stop_ids=tuple(reversed(stop_ids)),
                segment_minutes=tuple(reversed(seg_mins)),
                headway_minutes=headway,
            )

    def rid(op: str, ext: str) -> str:
        return deterministic_uuid(f"route:{op}:{ext}")

    store.live_vehicles = [
        LiveVehicleRecord(
            vehicle_id=deterministic_uuid("veh:BEST:MH01CV4012"),
            operator_code="BEST",
            vehicle_number="MH-01-CV-4012",
            route_id=rid("BEST", "R_A180_OUT"),
            next_stop_id=sid("BEST", "B_ANDHERI_E"),
            eta_minutes=3,
            lat=19.1180,
            lng=72.8460,
            recorded_at=now - timedelta(seconds=20),
        ),
        LiveVehicleRecord(
            vehicle_id=deterministic_uuid("veh:BEST:MH01CV4088"),
            operator_code="BEST",
            vehicle_number="MH-01-CV-4088",
            route_id=rid("BEST", "R_A180_OUT"),
            next_stop_id=sid("BEST", "B_SEEPZ"),
            eta_minutes=5,
            lat=19.1225,
            lng=72.8730,
            recorded_at=now - timedelta(seconds=18),
        ),
        LiveVehicleRecord(
            vehicle_id=deterministic_uuid("veh:BEST:MH01DR2190"),
            operator_code="BEST",
            vehicle_number="MH-01-DR-2190",
            route_id=rid("BEST", "R_C305_OUT"),
            next_stop_id=sid("BEST", "B_BANDRA_E"),
            eta_minutes=4,
            lat=19.0695,
            lng=72.8620,
            recorded_at=now - timedelta(seconds=15),
        ),
        LiveVehicleRecord(
            vehicle_id=deterministic_uuid("veh:BEST:MH01DR1104"),
            operator_code="BEST",
            vehicle_number="MH-01-DR-1104",
            route_id=rid("BEST", "R_A1_OUT"),
            next_stop_id=sid("BEST", "B_BANDRA_E"),
            eta_minutes=6,
            lat=19.0675,
            lng=72.8645,
            recorded_at=now - timedelta(seconds=30),
        ),
        LiveVehicleRecord(
            vehicle_id=deterministic_uuid("veh:NMMT:MH43BP9021"),
            operator_code="NMMT",
            vehicle_number="MH-43-BP-9021",
            route_id=rid("NMMT", "R_NMMT105_OUT"),
            next_stop_id=sid("NMMT", "N_VASHI"),
            eta_minutes=5,
            lat=19.0770,
            lng=73.0010,
            recorded_at=now - timedelta(seconds=25),
        ),
        LiveVehicleRecord(
            vehicle_id=deterministic_uuid("veh:NMMT:MH43BP9055"),
            operator_code="NMMT",
            vehicle_number="MH-43-BP-9055",
            route_id=rid("NMMT", "R_NMMT100_OUT"),
            next_stop_id=sid("NMMT", "N_CHEMBUR"),
            eta_minutes=7,
            lat=19.0510,
            lng=72.9120,
            recorded_at=now - timedelta(seconds=35),
        ),
    ]

    store.landmarks = [
        LandmarkRecord("lm:seepz", "SEEPZ IT Park Gate, Andheri East", "Industrial & Office Hub, Mumbai", 19.1268, 72.8772),
        LandmarkRecord("lm:bkc", "Bandra Kurla Complex (BKC)", "Business District, Mumbai", 19.0653, 72.8673),
        LandmarkRecord("lm:csmt", "CSMT / Fort Heritage Precinct", "South Mumbai Terminus", 18.9398, 72.8355),
        LandmarkRecord("lm:powai", "IIT Bombay / Powai Lake", "Education & Tech Hub, Powai", 19.1334, 72.9133),
        LandmarkRecord("lm:dadar", "Dadar TT Circle", "Central Mumbai Interchange", 19.0185, 72.8479),
        LandmarkRecord("lm:thane", "Thane Station West (SATIS)", "Thane Transit Hub", 19.1860, 72.9759),
        LandmarkRecord("lm:vashi", "Vashi Sector 9 / Railway Station", "Navi Mumbai Transit Hub", 19.0757, 72.9989),
        LandmarkRecord("lm:andheri", "Andheri Railway Station (East)", "Western Suburbs Hub", 19.1197, 72.8482),
        LandmarkRecord("lm:airport", "Chhatrapati Shivaji Maharaj Airport (T1/T2)", "Domestic & International Terminals", 19.0974, 72.8745),
        LandmarkRecord("lm:borivali", "Borivali Station (East & West)", "North Western Suburbs Hub", 19.2290, 72.8575),
        LandmarkRecord("lm:lowerparel", "Lower Parel / Phoenix Palladium", "South-Central Office & Retail Hub", 18.9953, 72.8268),
        LandmarkRecord("lm:colaba", "Colaba / Gateway of India", "South Mumbai", 18.9220, 72.8347),
    ]

    store.saved_places["demo-mumbai-commuter"] = [
        UserSavedPlaceRecord(
            id=deterministic_uuid("saved:demo:home"),
            user_id="demo-mumbai-commuter",
            label="Home",
            place_name="Andheri Station (E) / Agarkar Chowk",
            lat=19.1197,
            lng=72.8482,
            created_at=now - timedelta(days=5),
        ),
        UserSavedPlaceRecord(
            id=deterministic_uuid("saved:demo:office"),
            user_id="demo-mumbai-commuter",
            label="Office",
            place_name="SEEPZ IT Park Gate, Andheri East",
            lat=19.1268,
            lng=72.8772,
            created_at=now - timedelta(days=5),
        ),
        UserSavedPlaceRecord(
            id=deterministic_uuid("saved:demo:college"),
            user_id="demo-mumbai-commuter",
            label="College",
            place_name="IIT Bombay / Powai Lake",
            lat=19.1286,
            lng=72.9052,
            created_at=now - timedelta(days=2),
        ),
    ]

    store.rebuild_indexes()
    return store


_DEMO_STORE: Optional[InMemoryTransitStore] = None


def initialize_demo_store() -> InMemoryTransitStore:
    """Load compact Mumbai GTFS snapshot or raw zip if present (else auto-fetch/starter seed)."""
    from app.services.gtfs_store_loader import (
        download_mumbai_gtfs,
        load_compact_gtfs_into_store,
        load_gtfs_zip_into_store,
    )
    from app.services.mumbai_rail_service import inject_mumbai_rail_and_metro_network

    backend_root = Path(__file__).resolve().parents[2]
    compact_path = backend_root / "data" / "mumbai_gtfs_compact.json.gz"
    if compact_path.exists():
        try:
            loaded = load_compact_gtfs_into_store(compact_path)
            if loaded.stops and loaded.routes:
                inject_mumbai_rail_and_metro_network(loaded)
                loaded.rebuild_indexes()
                return loaded
        except Exception as exc:
            logger.warning("Failed loading compact GTFS snapshot %s (%s); falling back.", compact_path, exc)

    zip_path = Path(settings.gtfs_zip_path)
    if not zip_path.is_absolute():
        zip_path = backend_root / zip_path

    if not zip_path.exists() and settings.auto_fetch_mumbai_gtfs and settings.mumbai_gtfs_url:
        logger.info("Fetching Mumbai GTFS dataset from %s ...", settings.mumbai_gtfs_url)
        download_mumbai_gtfs(settings.mumbai_gtfs_url, zip_path)

    if zip_path.exists():
        try:
            loaded = load_gtfs_zip_into_store(zip_path)
            if loaded.stops and loaded.routes:
                inject_mumbai_rail_and_metro_network(loaded)
                loaded.rebuild_indexes()
                return loaded
        except Exception as exc:
            logger.warning("Failed loading GTFS zip %s (%s); using starter seed.", zip_path, exc)

    fallback = build_mumbai_seed_store()
    inject_mumbai_rail_and_metro_network(fallback)
    fallback.rebuild_indexes()
    return fallback


def get_demo_store() -> InMemoryTransitStore:
    global _DEMO_STORE
    if _DEMO_STORE is None:
        _DEMO_STORE = initialize_demo_store()
    return _DEMO_STORE


def reset_demo_store(store: Optional[InMemoryTransitStore] = None) -> InMemoryTransitStore:
    global _DEMO_STORE
    _DEMO_STORE = store or build_mumbai_seed_store()
    if not _DEMO_STORE.spatial_grid:
        _DEMO_STORE.rebuild_indexes()
    return _DEMO_STORE


class TransitRepository:
    """Unified repository serving PostGIS-backed queries or the indexed in-memory Mumbai store."""

    def __init__(self, db: Optional[Any] = None, store: Optional[InMemoryTransitStore] = None):
        self.db = db
        self.store = store or get_demo_store()
        if not self.store.spatial_grid and self.store.stops:
            self.store.rebuild_indexes()

    def list_operators(self) -> list[OperatorRecord]:
        if self.db is not None and not settings.tracker_use_inmemory_demo:
            from sqlalchemy import text

            rows = self.db.execute(
                text(
                    """
                    SELECT o.id::text, o.code, o.name, o.status,
                           EXISTS(SELECT 1 FROM data_feeds df WHERE df.operator_id = o.id AND df.feed_type = 'live_gps' AND df.status = 'healthy') AS live_gps_available,
                           (SELECT MAX(df.last_success_at) FROM data_feeds df WHERE df.operator_id = o.id) AS last_feed_sync_at
                    FROM operators o
                    ORDER BY o.code
                    """
                )
            ).mappings().all()
            if rows:
                return [
                    OperatorRecord(
                        id=r["id"],
                        code=r["code"],
                        name=r["name"],
                        status=r["status"],
                        live_gps_available=bool(r["live_gps_available"]),
                        last_feed_sync_at=r["last_feed_sync_at"] or datetime.now(timezone.utc),
                    )
                    for r in rows
                ]
        return sorted(self.store.operators.values(), key=lambda op: op.code)

    def find_nearby_stops(
        self, lat: float, lng: float, radius_m: int = 800, limit: int = 15
    ) -> list[tuple[StopRecord, float]]:
        if self.db is not None and not settings.tracker_use_inmemory_demo:
            from sqlalchemy import text

            rows = self.db.execute(
                text(
                    """
                    SELECT bs.id::text, o.code AS operator_code, bs.external_id, bs.name,
                           ST_Y(bs.location::geometry) AS lat,
                           ST_X(bs.location::geometry) AS lng,
                           ST_Distance(bs.location, ST_SetSRID(ST_MakePoint(:lng, :lat), 4326)::geography) AS dist_m
                    FROM bus_stops bs
                    JOIN operators o ON o.id = bs.operator_id
                    WHERE ST_DWithin(
                        bs.location,
                        ST_SetSRID(ST_MakePoint(:lng, :lat), 4326)::geography,
                        :radius_m
                    )
                    ORDER BY dist_m ASC
                    LIMIT :limit
                    """
                ),
                {"lat": lat, "lng": lng, "radius_m": radius_m, "limit": limit},
            ).mappings().all()
            if rows:
                return [
                    (
                        StopRecord(
                            id=r["id"],
                            operator_code=r["operator_code"],
                            external_id=r["external_id"],
                            name=r["name"],
                            lat=float(r["lat"]),
                            lng=float(r["lng"]),
                        ),
                        float(r["dist_m"]),
                    )
                    for r in rows
                ]

        # Fast spatial-grid lookup (checks only cells overlapping radius_m)
        cell_span = max(1, int(radius_m / 900) + 1)
        center_r, center_c = _grid_cell(lat, lng)
        matches: list[tuple[StopRecord, float]] = []
        for dr in range(-cell_span, cell_span + 1):
            for dc in range(-cell_span, cell_span + 1):
                for sid in self.store.spatial_grid.get((center_r + dr, center_c + dc), ()):
                    stop = self.store.stops[sid]
                    dist = haversine_distance_m(lat, lng, stop.lat, stop.lng)
                    if dist <= radius_m:
                        matches.append((stop, dist))

        matches.sort(key=lambda item: item[1])
        return matches[:limit]

    def get_stop(self, stop_id: str) -> Optional[StopRecord]:
        return self.store.stops.get(stop_id)

    def get_route(self, route_id: str) -> Optional[RouteRecord]:
        return self.store.routes.get(route_id)

    def find_master_hubs(
        self, lat: float, lng: float, radius_m: int = 6000, limit: int = 5
    ) -> list[tuple[StopRecord, float, int]]:
        """Find nearby high-connectivity bus hubs ranked by route count and proximity."""
        nearby = self.find_nearby_stops(lat=lat, lng=lng, radius_m=radius_m, limit=120)
        scored: list[tuple[float, StopRecord, float, int]] = []
        for stop, dist in nearby:
            route_count = len(self.store.stop_routes.get(stop.id, ()))
            if route_count == 0:
                continue
            # Prefer hubs with many routes within reasonable reach
            score = route_count * 4.0 - (dist / 450.0)
            scored.append((score, stop, dist, route_count))
        scored.sort(key=lambda item: item[0], reverse=True)
        return [(s, d, c) for _, s, d, c in scored[:limit]]

    def list_routes_for_stop(self, stop_id: str) -> list[RouteRecord]:
        route_ids = self.store.stop_routes.get(stop_id, ())
        return [self.store.routes[rid] for rid in route_ids if rid in self.store.routes]

    def list_all_routes(self, operator_codes: Optional[list[str]] = None) -> list[RouteRecord]:
        routes = list(self.store.routes.values())
        if operator_codes:
            allowed = {code.upper() for code in operator_codes}
            routes = [r for r in routes if r.operator_code.upper() in allowed]
        return routes

    def list_live_vehicles_for_route(self, route_id: str) -> list[LiveVehicleRecord]:
        return self.store.vehicles_by_route.get(route_id, [])

    def upsert_live_vehicle_telemetry(
        self,
        route_id: str,
        lat: float,
        lng: float,
        speed_kmh: float,
        vehicle_number: str = "CROWD-LIVE",
    ) -> Optional[LiveVehicleRecord]:
        """Update or insert a live GPS telemetry ping from an onboard commuter or feed."""
        route = self.store.routes.get(route_id)
        if route is None:
            return None

        # Project live coordinate onto every ordered segment with cos(lat) scaling + forward tie-break
        vid = deterministic_uuid(f"crowd:{route_id}:{vehicle_number}")
        now = datetime.now(timezone.utc)
        prev_idx = 0
        for existing in self.store.vehicles_by_route.get(route_id, ()):
            if (
                existing.vehicle_id == vid
                and (now - existing.recorded_at).total_seconds() <= 300
                and existing.next_stop_id in route.stop_ids
            ):
                prev_idx = max(0, route.stop_ids.index(existing.next_stop_id) - 1)
                break

        cos_lat = math.cos(math.radians(lat))
        best_seg_idx = 0
        best_t = 0.0
        best_score = float("inf")
        best_perp_dist = float("inf")
        n_stops = len(route.stop_ids)
        for idx in range(max(0, n_stops - 1)):
            c_stop = self.store.stops.get(route.stop_ids[idx])
            f_stop = self.store.stops.get(route.stop_ids[idx + 1])
            if c_stop is None or f_stop is None:
                continue
            vx = (f_stop.lng - c_stop.lng) * cos_lat
            vy = f_stop.lat - c_stop.lat
            denom = vx * vx + vy * vy
            t = 0.0
            if denom > 1e-12:
                t = max(
                    0.0,
                    min(
                        1.0,
                        (((lng - c_stop.lng) * cos_lat) * vx + (lat - c_stop.lat) * vy) / denom,
                    ),
                )
            proj_lat = c_stop.lat + t * (f_stop.lat - c_stop.lat)
            proj_lng = c_stop.lng + t * (f_stop.lng - c_stop.lng)
            perp = haversine_distance_m(lat, lng, proj_lat, proj_lng)
            # Soft penalty on backward segments when a loop/bidirectional route visits nearby stops
            score = perp + (75.0 if idx < prev_idx else 0.0)
            if score < best_score:
                best_score = score
                best_perp_dist = perp
                best_seg_idx = idx
                best_t = t

        if n_stops >= 2:
            if best_t >= 0.94 and best_seg_idx + 2 < n_stops:
                next_idx = best_seg_idx + 2
                curr_idx = best_seg_idx + 1
            else:
                next_idx = min(best_seg_idx + 1, n_stops - 1)
                curr_idx = best_seg_idx
        else:
            curr_idx = 0
            next_idx = 0

        curr_stop = self.store.stops.get(route.stop_ids[curr_idx])
        next_stop = self.store.stops.get(route.stop_ids[next_idx])
        dist_to_next_m = (
            haversine_distance_m(lat, lng, next_stop.lat, next_stop.lng)
            if next_stop is not None
            else best_perp_dist
        )
        road_dist_km = max(0.05, (dist_to_next_m / 1000.0) * 1.15)
        seg_min = route.segment_minutes[curr_idx] if curr_idx < len(route.segment_minutes) else 5
        seg_km = (
            max(0.2, (haversine_distance_m(curr_stop.lat, curr_stop.lng, next_stop.lat, next_stop.lng) / 1000.0) * 1.15)
            if (curr_stop is not None and next_stop is not None)
            else 1.5
        )
        sched_kmh = max(12.0, min(95.0, seg_km / (max(1, seg_min) / 60.0)))
        eff_speed = (
            max(8.0, speed_kmh * 0.75 + sched_kmh * 0.25)
            if speed_kmh >= 4.0
            else max(8.0, sched_kmh * 0.7)
        )
        eta_min = max(1, round((road_dist_km / eff_speed) * 60.0))

        record = LiveVehicleRecord(
            vehicle_id=vid,
            operator_code=route.operator_code,
            vehicle_number=vehicle_number,
            route_id=route_id,
            next_stop_id=route.stop_ids[next_idx],
            eta_minutes=eta_min,
            lat=lat,
            lng=lng,
            recorded_at=now,
            speed_kmh=speed_kmh,
        )
        self.store.live_vehicles = [
            v for v in self.store.live_vehicles if v.vehicle_id != vid
        ] + [record]
        route_list = [
            v for v in self.store.vehicles_by_route.get(route_id, []) if v.vehicle_id != vid
        ] + [record]
        self.store.vehicles_by_route[route_id] = route_list
        return record

    def list_landmarks(self) -> list[LandmarkRecord]:
        return list(self.store.landmarks)

    def list_stops(self) -> list[StopRecord]:
        return list(self.store.stops.values())

    def get_saved_places(self, user_id: str) -> list[UserSavedPlaceRecord]:
        return list(self.store.saved_places.get(user_id, []))

    def add_saved_place(self, record: UserSavedPlaceRecord) -> UserSavedPlaceRecord:
        self.store.saved_places.setdefault(record.user_id, []).append(record)
        return record

    def delete_saved_place(self, user_id: str, place_id: str) -> bool:
        places = self.store.saved_places.get(user_id, [])
        filtered = [p for p in places if p.id != place_id]
        if len(filtered) == len(places):
            return False
        self.store.saved_places[user_id] = filtered
        return True

    def get_history(self, user_id: str) -> list[UserHistoryRecord]:
        return sorted(
            self.store.journey_history.get(user_id, []),
            key=lambda h: h.created_at,
            reverse=True,
        )

    def add_history(self, record: UserHistoryRecord) -> UserHistoryRecord:
        self.store.journey_history.setdefault(record.user_id, []).append(record)
        return record
