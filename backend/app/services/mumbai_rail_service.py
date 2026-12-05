from datetime import datetime, timedelta, timezone
from typing import Optional

from app.repositories.transit_repository import (
    InMemoryTransitStore,
    OperatorRecord,
    RouteRecord,
    StopRecord,
    deterministic_uuid,
)

LOCAL_TRAIN_OPERATORS = frozenset({"WR", "CR", "HR", "TH", "RAIL"})
EXPRESS_TRAIN_OPERATORS = frozenset({"IR"})
METRO_OPERATORS = frozenset({"METRO"})
MONORAIL_OPERATORS = frozenset({"MONO"})
EXPRESS_BUS_OPERATORS = frozenset(
    {
        "MSRTC",
        "STATE BUS",
        "GSRTC",
        "RSRTC",
        "UPSRTC",
        "HRTC",
        "KSRTC",
        "APSRTC",
        "TNSTC",
        "OSRTC",
        "BSRTC",
        "ASTC",
        "JKSRTC",
        "PRTC",
    }
)
RAIL_OPERATOR_CODES = (
    LOCAL_TRAIN_OPERATORS
    | EXPRESS_TRAIN_OPERATORS
    | METRO_OPERATORS
    | MONORAIL_OPERATORS
)


def is_rail_operator(code: str) -> bool:
    return code.upper() in RAIL_OPERATOR_CODES


def transit_mode_for_operator(code: str, route_number: str = "") -> str:
    up = code.upper()
    r_up = route_number.upper()
    if up in METRO_OPERATORS:
        return "metro"
    if up in MONORAIL_OPERATORS:
        return "mono"
    if up in EXPRESS_TRAIN_OPERATORS or (up in LOCAL_TRAIN_OPERATORS and "EXP" in r_up):
        return "express_train"
    if up in LOCAL_TRAIN_OPERATORS:
        return "local"
    if up in EXPRESS_BUS_OPERATORS or "EXP" in r_up or "SHIVNERI" in r_up:
        return "express_bus"
    return "bus"


def matches_travel_mode(
    operator_code: str, travel_mode: str, route_number: str = ""
) -> bool:
    tm = (travel_mode or "all").lower()
    if tm == "all":
        return True
    actual = transit_mode_for_operator(operator_code, route_number)
    if tm == "bus":
        return actual in {"bus", "express_bus"}
    if tm == "city_bus":
        return actual == "bus"
    if tm == "train":
        return actual in {"local", "express_train", "metro", "mono"}
    return actual == tm


def _rail_stop_id(operator_code: str, station_name: str) -> str:
    slug = "".join(ch.lower() if ch.isalnum() else "-" for ch in station_name).strip("-")
    return deterministic_uuid(f"rail-stop:{operator_code.upper()}:{slug}")


def inject_mumbai_rail_and_metro_network(
    store: InMemoryTransitStore, now_utc: Optional[datetime] = None
) -> None:
    """Inject Mumbai Suburban Railway (WR, CR, HR, TH) and Metro Line 1 into store."""
    now = now_utc or datetime.now(timezone.utc)

    rail_operators = [
        OperatorRecord(
            id=deterministic_uuid("op:WR"),
            code="WR",
            name="Western Railway (Mumbai Suburban Local)",
            status="active",
            live_gps_available=False,
            last_feed_sync_at=now - timedelta(minutes=1),
        ),
        OperatorRecord(
            id=deterministic_uuid("op:CR"),
            code="CR",
            name="Central Railway (Mumbai Suburban Local)",
            status="active",
            live_gps_available=False,
            last_feed_sync_at=now - timedelta(minutes=1),
        ),
        OperatorRecord(
            id=deterministic_uuid("op:HR"),
            code="HR",
            name="Harbour Line (Mumbai Suburban Local)",
            status="active",
            live_gps_available=False,
            last_feed_sync_at=now - timedelta(minutes=1),
        ),
        OperatorRecord(
            id=deterministic_uuid("op:TH"),
            code="TH",
            name="Trans-Harbour Line (Thane - Navi Mumbai)",
            status="active",
            live_gps_available=False,
            last_feed_sync_at=now - timedelta(minutes=1),
        ),
        OperatorRecord(
            id=deterministic_uuid("op:METRO"),
            code="METRO",
            name="Mumbai Metro (Lines 1, 2A, 3 & 7)",
            status="active",
            live_gps_available=False,
            last_feed_sync_at=now - timedelta(minutes=1),
        ),
        OperatorRecord(
            id=deterministic_uuid("op:MONO"),
            code="MONO",
            name="Mumbai Monorail (Chembur - Jacob Circle)",
            status="active",
            live_gps_available=False,
            last_feed_sync_at=now - timedelta(minutes=1),
        ),
        OperatorRecord(
            id=deterministic_uuid("op:IR"),
            code="IR",
            name="Indian Railways (Express & Interstate)",
            status="active",
            live_gps_available=False,
            last_feed_sync_at=now - timedelta(minutes=1),
        ),
        OperatorRecord(
            id=deterministic_uuid("op:MSRTC"),
            code="MSRTC",
            name="MSRTC Express & Interstate Bus (Shivneri / ST)",
            status="active",
            live_gps_available=False,
            last_feed_sync_at=now - timedelta(minutes=1),
        ),
        OperatorRecord(
            id=deterministic_uuid("op:MBMT"),
            code="MBMT",
            name="Mira-Bhayandar Municipal Transport",
            status="active",
            live_gps_available=False,
            last_feed_sync_at=now - timedelta(minutes=1),
        ),
    ]
    for op in rail_operators:
        store.operators.setdefault(op.code, op)

    def ensure_stations(
        op_code: str, stations: list[tuple[str, float, float]]
    ) -> list[str]:
        sids: list[str] = []
        for st_name, lat, lng in stations:
            sid = _rail_stop_id(op_code, st_name)
            if sid not in store.stops:
                suffix = (
                    "Metro Station"
                    if op_code == "METRO"
                    else (
                        "Monorail Station"
                        if op_code == "MONO"
                        else (
                            "Bus Terminal (MSRTC)"
                            if op_code == "MSRTC"
                            else (
                                "Bus Stop"
                                if op_code in {"BEST", "TMT", "NMMT", "KDMT", "VVMT", "MBMT"}
                                else (
                                    "Jn / Express (IR)"
                                    if op_code == "IR"
                                    else f"Station ({op_code})"
                                )
                            )
                        )
                    )
                )
                full_name = st_name if suffix in st_name else f"{st_name} {suffix}"
                store.stops[sid] = StopRecord(
                    id=sid,
                    operator_code=op_code,
                    external_id=f"{op_code.lower()}:{st_name.lower().replace(' ', '_')}",
                    name=full_name,
                    lat=lat,
                    lng=lng,
                )
            sids.append(sid)
        return sids

    def add_bidirectional_line(
        op_code: str,
        route_number: str,
        stations: list[tuple[str, float, float]],
        segment_minutes: tuple[int, ...],
        headway_minutes: int,
        first_hour: int = 4,
        last_hour: int = 23,
        route_name: Optional[str] = None,
        departure_minutes_ist: Optional[tuple[int, ...]] = None,
        runs_daily: bool = True,
        operating_days: tuple[str, ...] = ("Daily",),
    ) -> None:
        stop_ids = tuple(ensure_stations(op_code, stations))
        origin_name = stations[0][0]
        dest_name = stations[-1][0]
        fwd_name = route_name or f"{origin_name} ↔ {dest_name}"
        rev_name = route_name or f"{dest_name} ↔ {origin_name}"

        fwd = RouteRecord(
            id=deterministic_uuid(f"rail-route:{op_code}:{route_number}:fwd"),
            operator_code=op_code,
            external_id=f"{op_code}-{route_number}-FWD",
            route_number=route_number,
            route_name=fwd_name,
            direction_name=f"Towards {dest_name}",
            stop_ids=stop_ids,
            segment_minutes=segment_minutes,
            headway_minutes=headway_minutes,
            first_bus_hour_ist=first_hour,
            last_bus_hour_ist=last_hour,
            departure_minutes_ist=departure_minutes_ist or (),
            runs_daily=runs_daily,
            operating_days=operating_days,
        )
        rev = RouteRecord(
            id=deterministic_uuid(f"rail-route:{op_code}:{route_number}:rev"),
            operator_code=op_code,
            external_id=f"{op_code}-{route_number}-REV",
            route_number=route_number,
            route_name=rev_name,
            direction_name=f"Towards {origin_name}",
            stop_ids=tuple(reversed(stop_ids)),
            segment_minutes=tuple(reversed(segment_minutes)),
            headway_minutes=headway_minutes,
            first_bus_hour_ist=first_hour,
            last_bus_hour_ist=last_hour,
            departure_minutes_ist=departure_minutes_ist or (),
            runs_daily=runs_daily,
            operating_days=operating_days,
        )
        store.routes[fwd.id] = fwd
        store.routes[rev.id] = rev

    # 1. Western Railway (WR) Slow & Fast Local
    wr_slow = [
        ("Churchgate", 18.9355, 72.8273),
        ("Marine Lines", 18.9438, 72.8240),
        ("Charni Road", 18.9517, 72.8185),
        ("Grant Road", 18.9633, 72.8161),
        ("Mumbai Central", 18.9707, 72.8195),
        ("Mahalaxmi", 18.9826, 72.8243),
        ("Lower Parel", 18.9958, 72.8303),
        ("Prabhadevi", 19.0079, 72.8357),
        ("Dadar West", 19.0180, 72.8432),
        ("Matunga Road", 19.0273, 72.8464),
        ("Mahim", 19.0410, 72.8468),
        ("Bandra", 19.0544, 72.8407),
        ("Khar Road", 19.0695, 72.8403),
        ("Santacruz", 19.0825, 72.8414),
        ("Vile Parle", 19.0994, 72.8438),
        ("Andheri", 19.1197, 72.8464),
        ("Jogeshwari", 19.1363, 72.8489),
        ("Ram Mandir", 19.1516, 72.8501),
        ("Goregaon", 19.1646, 72.8493),
        ("Malad", 19.1870, 72.8484),
        ("Kandivali", 19.2041, 72.8515),
        ("Borivali", 19.2291, 72.8573),
        ("Dahisar", 19.2500, 72.8594),
        ("Mira Road", 19.2813, 72.8562),
        ("Bhayandar", 19.3114, 72.8527),
        ("Naigaon", 19.3516, 72.8465),
        ("Vasai Road", 19.3818, 72.8323),
        ("Nallasopara", 19.4173, 72.8189),
        ("Virar", 19.4559, 72.8120),
    ]
    add_bidirectional_line(
        "WR",
        "WR-SLOW",
        wr_slow,
        (2, 2, 2, 2, 3, 3, 2, 2, 2, 3, 3, 3, 3, 3, 4, 3, 2, 2, 3, 3, 4, 3, 4, 4, 4, 4, 4, 5),
        headway_minutes=5,
    )

    wr_fast = [
        ("Churchgate", 18.9355, 72.8273),
        ("Mumbai Central", 18.9707, 72.8195),
        ("Dadar West", 19.0180, 72.8432),
        ("Bandra", 19.0544, 72.8407),
        ("Andheri", 19.1197, 72.8464),
        ("Borivali", 19.2291, 72.8573),
        ("Bhayandar", 19.3114, 72.8527),
        ("Vasai Road", 19.3818, 72.8323),
        ("Virar", 19.4559, 72.8120),
    ]
    add_bidirectional_line(
        "WR",
        "WR-FAST",
        wr_fast,
        (7, 8, 6, 9, 13, 10, 8, 9),
        headway_minutes=7,
    )
    add_bidirectional_line(
        "WR",
        "WR-AC-FAST",
        wr_fast,
        (7, 8, 6, 9, 12, 10, 8, 9),
        headway_minutes=20,
        first_hour=6,
        last_hour=22,
        route_name="WR AC Fast Local (Churchgate ↔ Virar)",
    )
    add_bidirectional_line(
        "WR",
        "WR-DAHANU",
        [
            ("Churchgate", 18.9355, 72.8273),
            ("Mumbai Central", 18.9707, 72.8195),
            ("Dadar West", 19.0180, 72.8432),
            ("Andheri", 19.1197, 72.8464),
            ("Borivali", 19.2291, 72.8573),
            ("Vasai Road", 19.3818, 72.8323),
            ("Virar", 19.4559, 72.8120),
            ("Vaitarna", 19.5127, 72.8012),
            ("Saphale", 19.5772, 72.8208),
            ("Kelve Road", 19.6319, 72.7755),
            ("Palghar", 19.6967, 72.7699),
            ("Umroli", 19.7478, 72.7618),
            ("Boisar", 19.8034, 72.7568),
            ("Vangaon", 19.8732, 72.7536),
            ("Dahanu Road", 19.9901, 72.7429),
        ],
        (7, 8, 15, 13, 18, 9, 8, 7, 6, 7, 6, 6, 7, 9),
        headway_minutes=45,
        route_name="WR Dahanu Road Shuttle Local",
    )

    # 2. Central Railway (CR) Main Line Slow & Fast Local
    cr_slow = [
        ("CSMT", 18.9398, 72.8355),
        ("Masjid", 18.9513, 72.8384),
        ("Sandhurst Road", 18.9609, 72.8405),
        ("Byculla", 18.9756, 72.8331),
        ("Chinchpokli", 18.9866, 72.8323),
        ("Currey Road", 18.9942, 72.8330),
        ("Parel", 19.0085, 72.8375),
        ("Dadar Central", 19.0178, 72.8436),
        ("Matunga", 19.0278, 72.8502),
        ("Sion", 19.0462, 72.8632),
        ("Kurla", 19.0652, 72.8794),
        ("Vidyavihar", 19.0799, 72.8975),
        ("Ghatkopar", 19.0868, 72.9082),
        ("Vikhroli", 19.1112, 72.9277),
        ("Kanjurmarg", 19.1286, 72.9288),
        ("Bhandup", 19.1425, 72.9378),
        ("Nahur", 19.1544, 72.9465),
        ("Mulund", 19.1726, 72.9565),
        ("Thane", 19.1860, 72.9758),
        ("Kalwa", 19.1965, 72.9977),
        ("Mumbra", 19.1905, 73.0235),
        ("Diva", 19.1887, 73.0424),
        ("Kopar", 19.2102, 73.0778),
        ("Dombivli", 19.2183, 73.0867),
        ("Thakurli", 19.2254, 73.0994),
        ("Kalyan", 19.2352, 73.1306),
    ]
    add_bidirectional_line(
        "CR",
        "CR-SLOW",
        cr_slow,
        (2, 2, 3, 2, 2, 2, 2, 2, 3, 4, 3, 3, 4, 3, 3, 2, 3, 4, 4, 5, 4, 4, 3, 3, 4),
        headway_minutes=5,
    )
    add_bidirectional_line(
        "CR",
        "CR-KASARA",
        [
            ("CSMT", 18.9398, 72.8355),
            ("Dadar Central", 19.0178, 72.8436),
            ("Kurla", 19.0652, 72.8794),
            ("Ghatkopar", 19.0868, 72.9082),
            ("Thane", 19.1860, 72.9758),
            ("Dombivli", 19.2183, 73.0867),
            ("Kalyan", 19.2352, 73.1306),
            ("Shahad", 19.2450, 73.1574),
            ("Ambivli", 19.2673, 73.1731),
            ("Titwala", 19.2952, 73.2044),
            ("Khadavli", 19.3596, 73.2226),
            ("Vasind", 19.4036, 73.2683),
            ("Asangaon", 19.4404, 73.3095),
            ("Atgaon", 19.4995, 73.3324),
            ("Thansit", 19.5419, 73.3688),
            ("Khardi", 19.5891, 73.3935),
            ("Umbermali", 19.6227, 73.4285),
            ("Kasara", 19.6494, 73.4730),
        ],
        (14, 7, 5, 14, 15, 7, 4, 4, 5, 7, 6, 7, 7, 6, 6, 5, 6),
        headway_minutes=20,
        route_name="CR Kasara Main Line Local",
    )
    add_bidirectional_line(
        "CR",
        "CR-KARJAT",
        [
            ("CSMT", 18.9398, 72.8355),
            ("Dadar Central", 19.0178, 72.8436),
            ("Kurla", 19.0652, 72.8794),
            ("Thane", 19.1860, 72.9758),
            ("Dombivli", 19.2183, 73.0867),
            ("Kalyan", 19.2352, 73.1306),
            ("Vithalwadi", 19.2266, 73.1497),
            ("Ulhasnagar", 19.2178, 73.1642),
            ("Ambernath", 19.2093, 73.1850),
            ("Badlapur", 19.1668, 73.2359),
            ("Vangani", 19.1066, 73.2712),
            ("Shelu", 19.0480, 73.2981),
            ("Neral", 19.0269, 73.3186),
            ("Bhivpuri Road", 18.9693, 73.3304),
            ("Karjat", 18.9107, 73.3235),
            ("Palasdhari", 18.8825, 73.3347),
            ("Kelavli", 18.8592, 73.3372),
            ("Dolavli", 18.8384, 73.3396),
            ("Lowjee", 18.8124, 73.3441),
            ("Khopoli", 18.7866, 73.3465),
        ],
        (14, 7, 17, 14, 7, 3, 3, 4, 8, 8, 6, 5, 7, 7, 5, 4, 4, 4, 5),
        headway_minutes=20,
        route_name="CR Karjat–Khopoli Local",
    )
    add_bidirectional_line(
        "CR",
        "CR-DIVA-VASAI",
        [
            ("Diva", 19.1887, 73.0424),
            ("Kopar", 19.2102, 73.0778),
            ("Bhiwandi Road", 19.2661, 73.0596),
            ("Kharbao", 19.3204, 72.9631),
            ("Kaman Road", 19.3519, 72.9052),
            ("Juchandra", 19.3666, 72.8758),
            ("Vasai Road", 19.3818, 72.8323),
        ],
        (7, 11, 14, 10, 6, 7),
        headway_minutes=45,
        route_name="CR Diva – Bhiwandi – Vasai Road MEMU",
    )
    add_bidirectional_line(
        "CR",
        "CR-DIVA-PANVEL",
        [
            ("Diva", 19.1887, 73.0424),
            ("Dativali", 19.1528, 73.0581),
            ("Nilaje", 19.1235, 73.0762),
            ("Taloja Panchnand", 19.0772, 73.0938),
            ("Navade Road", 19.0425, 73.0964),
            ("Kalamboli", 19.0195, 73.1032),
            ("Panvel", 18.9894, 73.1204),
        ],
        (6, 6, 8, 6, 5, 6),
        headway_minutes=45,
        route_name="CR Diva – Taloja – Panvel MEMU",
    )
    add_bidirectional_line(
        "CR",
        "CR-AC-LOCAL",
        [
            ("CSMT", 18.9398, 72.8355),
            ("Dadar Central", 19.0178, 72.8436),
            ("Kurla", 19.0652, 72.8794),
            ("Ghatkopar", 19.0868, 72.9082),
            ("Thane", 19.1860, 72.9758),
            ("Dombivli", 19.2183, 73.0867),
            ("Kalyan", 19.2352, 73.1306),
            ("Badlapur", 19.1668, 73.2359),
        ],
        (13, 7, 5, 14, 14, 7, 17),
        headway_minutes=30,
        first_hour=6,
        last_hour=22,
        route_name="CR AC Fast Local (CSMT ↔ Badlapur)",
    )

    cr_fast = [
        ("CSMT", 18.9398, 72.8355),
        ("Byculla", 18.9756, 72.8331),
        ("Dadar Central", 19.0178, 72.8436),
        ("Kurla", 19.0652, 72.8794),
        ("Ghatkopar", 19.0868, 72.9082),
        ("Mulund", 19.1726, 72.9565),
        ("Thane", 19.1860, 72.9758),
        ("Dombivli", 19.2183, 73.0867),
        ("Kalyan", 19.2352, 73.1306),
    ]
    add_bidirectional_line(
        "CR",
        "CR-FAST",
        cr_fast,
        (6, 7, 7, 5, 11, 4, 13, 6),
        headway_minutes=7,
    )

    # 3. Harbour Line (HR): CSMT - Panvel, CSMT - Goregaon & Nerul/Belapur - Uran
    hr_panvel = [
        ("CSMT", 18.9398, 72.8355),
        ("Masjid", 18.9513, 72.8384),
        ("Sandhurst Road", 18.9609, 72.8405),
        ("Dockyard Road", 18.9665, 72.8442),
        ("Reay Road", 18.9778, 72.8437),
        ("Cotton Green", 18.9862, 72.8434),
        ("Sewri", 18.9985, 72.8548),
        ("Wadala Road", 19.0158, 72.8594),
        ("GTB Nagar", 19.0384, 72.8644),
        ("Chunabhatti", 19.0518, 72.8686),
        ("Kurla", 19.0652, 72.8794),
        ("Tilak Nagar", 19.0679, 72.8919),
        ("Chembur", 19.0626, 72.9006),
        ("Govandi", 19.0553, 72.9154),
        ("Mankhurd", 19.0485, 72.9327),
        ("Vashi", 19.0637, 72.9986),
        ("Sanpada", 19.0663, 73.0094),
        ("Juinagar", 19.0558, 73.0185),
        ("Nerul", 19.0335, 73.0176),
        ("Seawoods", 19.0223, 73.0185),
        ("Belapur CBD", 19.0189, 73.0398),
        ("Kharghar", 19.0258, 73.0596),
        ("Mansarovar", 19.0160, 73.0804),
        ("Khandeshwar", 19.0076, 73.0954),
        ("Panvel", 18.9894, 73.1204),
    ]
    add_bidirectional_line(
        "HR",
        "HR-PANVEL",
        hr_panvel,
        (2, 2, 3, 2, 2, 2, 3, 4, 3, 3, 3, 3, 3, 3, 8, 2, 3, 4, 3, 4, 4, 3, 3, 5),
        headway_minutes=8,
    )
    add_bidirectional_line(
        "HR",
        "HR-URAN",
        [
            ("Nerul", 19.0335, 73.0176),
            ("Seawoods", 19.0223, 73.0185),
            ("Bamandongri", 18.9693, 73.0252),
            ("Kharkopar", 18.9522, 73.0124),
            ("Gavan", 18.9401, 72.9905),
            ("Shemtikhar", 18.9218, 72.9718),
            ("Nhava Sheva", 18.9022, 72.9526),
            ("Dronagiri", 18.8851, 72.9372),
            ("Uran", 18.8770, 72.9286),
        ],
        (3, 8, 4, 4, 4, 4, 4, 4),
        headway_minutes=30,
        route_name="HR Nerul / Belapur – Kharkopar – Uran Line",
    )

    hr_west = [
        ("CSMT", 18.9398, 72.8355),
        ("Wadala Road", 19.0158, 72.8594),
        ("Kings Circle", 19.0297, 72.8571),
        ("Mahim", 19.0410, 72.8468),
        ("Bandra", 19.0544, 72.8407),
        ("Khar Road", 19.0695, 72.8403),
        ("Santacruz", 19.0825, 72.8414),
        ("Vile Parle", 19.0994, 72.8438),
        ("Andheri", 19.1197, 72.8464),
        ("Jogeshwari", 19.1363, 72.8489),
        ("Ram Mandir", 19.1516, 72.8501),
        ("Goregaon", 19.1646, 72.8493),
    ]
    add_bidirectional_line(
        "HR",
        "HR-WEST",
        hr_west,
        (13, 3, 4, 4, 3, 3, 3, 4, 4, 3, 3),
        headway_minutes=12,
    )

    # 4. Trans-Harbour Line (TH): Thane - Vashi / Panvel
    th_line = [
        ("Thane", 19.1860, 72.9758),
        ("Digha Gaon", 19.1763, 72.9990),
        ("Airoli", 19.1583, 72.9994),
        ("Rabale", 19.1369, 73.0019),
        ("Ghansoli", 19.1182, 73.0033),
        ("Kopar Khairane", 19.1030, 73.0108),
        ("Turbhe", 19.0762, 73.0165),
        ("Sanpada", 19.0663, 73.0094),
        ("Vashi", 19.0637, 72.9986),
    ]
    add_bidirectional_line(
        "TH",
        "TH-VASHI",
        th_line,
        (4, 3, 3, 3, 3, 4, 3, 3),
        headway_minutes=10,
    )

    th_panvel = [
        ("Thane", 19.1860, 72.9758),
        ("Digha Gaon", 19.1763, 72.9990),
        ("Airoli", 19.1583, 72.9994),
        ("Rabale", 19.1369, 73.0019),
        ("Ghansoli", 19.1182, 73.0033),
        ("Kopar Khairane", 19.1030, 73.0108),
        ("Turbhe", 19.0762, 73.0165),
        ("Juinagar", 19.0558, 73.0185),
        ("Nerul", 19.0335, 73.0176),
        ("Seawoods", 19.0223, 73.0185),
        ("Belapur CBD", 19.0189, 73.0398),
        ("Kharghar", 19.0258, 73.0596),
        ("Mansarovar", 19.0160, 73.0804),
        ("Khandeshwar", 19.0076, 73.0954),
        ("Panvel", 18.9894, 73.1204),
    ]
    add_bidirectional_line(
        "TH",
        "TH-PANVEL",
        th_panvel,
        (4, 3, 3, 3, 3, 4, 4, 4, 3, 4, 4, 3, 3, 5),
        headway_minutes=14,
    )

    # 5. Mumbai Metro Line 1 (Versova - Andheri - Ghatkopar)
    metro_line1 = [
        ("Versova", 19.1304, 72.8213),
        ("DN Nagar", 19.1260, 72.8309),
        ("Azad Nagar", 19.1235, 72.8364),
        ("Andheri", 19.1197, 72.8468),
        ("WEH", 19.1154, 72.8567),
        ("Chakala", 19.1112, 72.8634),
        ("Airport Road", 19.1101, 72.8744),
        ("Marol Naka", 19.1086, 72.8832),
        ("Saki Naka", 19.1045, 72.8884),
        ("Asalpha", 19.0972, 72.8959),
        ("Jagruti Nagar", 19.0919, 72.9022),
        ("Ghatkopar", 19.0866, 72.9081),
    ]
    add_bidirectional_line(
        "METRO",
        "M1",
        metro_line1,
        (2, 2, 2, 2, 2, 2, 2, 2, 2, 2, 2),
        headway_minutes=5,
        first_hour=5,
        last_hour=23,
    )

    # 6. Mumbai Metro Line 2A (Yellow): Dahisar (E) - Kandivali W - Malad W - Andheri (W)
    metro_line2a = [
        ("Dahisar East", 19.2509, 72.8632),
        ("Kandarpada", 19.2426, 72.8453),
        ("Eksar", 19.2335, 72.8414),
        ("Borivali West", 19.2287, 72.8396),
        ("Kandivali West", 19.2054, 72.8357),
        ("Dahanukarwadi", 19.1965, 72.8351),
        ("Malad West", 19.1856, 72.8352),
        ("Lower Malad", 19.1743, 72.8364),
        ("Bangur Nagar", 19.1670, 72.8361),
        ("Goregaon West", 19.1604, 72.8362),
        ("Oshiwara", 19.1466, 72.8354),
        ("DN Nagar", 19.1260, 72.8309),
    ]
    add_bidirectional_line(
        "METRO",
        "M2A",
        metro_line2a,
        (4, 2, 2, 3, 2, 2, 2, 2, 2, 3, 4),
        headway_minutes=8,
        first_hour=6,
        last_hour=23,
    )

    # 7. Mumbai Metro Line 7 (Red): Dahisar (E) - Magathane - Goregaon E - Gundavali (Andheri E)
    metro_line7 = [
        ("Dahisar East", 19.2509, 72.8632),
        ("Ovaripada", 19.2422, 72.8637),
        ("Devipada", 19.2266, 72.8654),
        ("Magathane", 19.2188, 72.8661),
        ("Poisar", 19.2078, 72.8659),
        ("Akurli", 19.1994, 72.8648),
        ("Kurar", 19.1897, 72.8636),
        ("Dindoshi", 19.1763, 72.8617),
        ("Aarey", 19.1684, 72.8602),
        ("Goregaon East", 19.1602, 72.8588),
        ("Jogeshwari East", 19.1394, 72.8562),
        ("Mogra", 19.1302, 72.8555),
        ("Gundavali (Andheri E)", 19.1182, 72.8548),
    ]
    add_bidirectional_line(
        "METRO",
        "M7",
        metro_line7,
        (2, 3, 2, 2, 2, 2, 3, 2, 2, 3, 2, 3),
        headway_minutes=8,
        first_hour=6,
        last_hour=23,
    )

    # 8. Mumbai Metro Line 3 (Aqua Underground): Aarey JVLR - SEEPZ - Airport - BKC - Dadar - CSMT - Cuffe Parade
    metro_line3 = [
        ("Aarey JVLR", 19.1391, 72.8758),
        ("SEEPZ", 19.1268, 72.8772),
        ("MIDC Andheri", 19.1189, 72.8768),
        ("Marol Naka", 19.1086, 72.8832),
        ("CSMIA T2 Airport", 19.0998, 72.8744),
        ("Sahar Road", 19.0942, 72.8639),
        ("CSMIA T1 Airport", 19.0916, 72.8537),
        ("Santacruz Metro", 19.0815, 72.8505),
        ("BKC Metro", 19.0653, 72.8669),
        ("Dharavi", 19.0442, 72.8529),
        ("Dadar Metro", 19.0209, 72.8404),
        ("Siddhivinayak", 19.0168, 72.8304),
        ("Worli", 19.0056, 72.8208),
        ("Mahalaxmi Metro", 18.9834, 72.8240),
        ("Mumbai Central Metro", 18.9702, 72.8199),
        ("Grant Road Metro", 18.9628, 72.8165),
        ("CSMT Metro", 18.9401, 72.8350),
        ("Churchgate Metro", 18.9351, 72.8279),
        ("Cuffe Parade", 18.9135, 72.8214),
    ]
    add_bidirectional_line(
        "METRO",
        "M3",
        metro_line3,
        (2, 2, 2, 3, 2, 2, 3, 3, 4, 3, 2, 2, 3, 2, 2, 4, 2, 4),
        headway_minutes=6,
        first_hour=6,
        last_hour=23,
    )

    # 9. Mumbai Monorail Line 1: Chembur - Wadala - Dadar E - Lower Parel - Jacob Circle
    monorail_line1 = [
        ("Chembur", 19.0623, 72.9001),
        ("VNP & RC Marg", 19.0545, 72.8936),
        ("Fertilizer Township", 19.0454, 72.8888),
        ("Bharat Petroleum", 19.0357, 72.8837),
        ("Mysore Colony", 19.0308, 72.8794),
        ("Bhakti Park", 19.0298, 72.8712),
        ("Wadala Depot", 19.0252, 72.8662),
        ("GTB Nagar Mono", 19.0342, 72.8628),
        ("Antop Hill", 19.0254, 72.8595),
        ("Acharya Atre Nagar", 19.0195, 72.8576),
        ("Wadala Bridge", 19.0149, 72.8548),
        ("Dadar East Mono", 19.0168, 72.8473),
        ("Naigaon Mono", 19.0084, 72.8439),
        ("Ambedkar Nagar", 19.0029, 72.8398),
        ("Mint Colony", 18.9990, 72.8358),
        ("Lower Parel Mono", 18.9950, 72.8321),
        ("Sant Gadge Maharaj Chowk", 18.9838, 72.8266),
    ]
    add_bidirectional_line(
        "MONO",
        "MONO-1",
        monorail_line1,
        (3, 3, 3, 2, 2, 2, 3, 2, 2, 2, 3, 2, 2, 2, 2, 3),
        headway_minutes=15,
        first_hour=6,
        last_hour=23,
    )

    # 9b. Mira-Bhayandar (MBMT) & Outer MMR Local Bus Corridors
    add_bidirectional_line(
        "MBMT",
        "10",
        [
            ("Bhayandar Station West", 19.3106, 72.8520),
            ("Maxus Mall Bhayandar", 19.3075, 72.8458),
            ("Rais High School", 19.3025, 72.8380),
            ("Dongri Village", 19.2930, 72.8050),
            ("Pali Chowk", 19.2802, 72.7945),
            ("Uttan Chowk / Velankanni", 19.2768, 72.7875),
        ],
        (5, 5, 10, 6, 5),
        headway_minutes=12,
        first_hour=5,
        last_hour=23,
        route_name="MBMT 10 (Bhayandar West ↔ Maxus Mall ↔ Dongri ↔ Uttan)",
    )
    add_bidirectional_line(
        "MBMT",
        "12",
        [
            ("Bhayandar Station East", 19.3109, 72.8535),
            ("Jesal Park", 19.3155, 72.8602),
            ("Navghar Naka", 19.3055, 72.8615),
            ("Golden Nest Circle", 19.2995, 72.8632),
            ("Indralok Phase 3", 19.2952, 72.8685),
            ("Shivar Garden", 19.2888, 72.8722),
            ("Mira Road Station East", 19.2814, 72.8562),
            ("Shanti Park Mira Road", 19.2798, 72.8675),
            ("Silver Park", 19.2845, 72.8780),
            ("Kashimira Bus Stop", 19.2812, 72.8858),
            ("Dahisar Check Naka", 19.2572, 72.8655),
            ("Borivali Station East", 19.2289, 72.8568),
        ],
        (4, 5, 4, 4, 5, 6, 5, 5, 4, 7, 10),
        headway_minutes=8,
        first_hour=5,
        last_hour=23,
        route_name="MBMT 12 (Bhayandar East ↔ Golden Nest ↔ Mira Road ↔ Kashimira ↔ Borivali)",
    )
    add_bidirectional_line(
        "MBMT",
        "14",
        [
            ("Mira Road Station East", 19.2814, 72.8562),
            ("Naya Nagar Mira Road", 19.2862, 72.8620),
            ("Pleasant Park", 19.2852, 72.8712),
            ("Hatkesh / GCC Club", 19.2898, 72.8810),
            ("Kashimira Highway", 19.2812, 72.8858),
            ("Ghodbunder Village", 19.2835, 72.9052),
            ("Fountain Hotel Ghodbunder", 19.2830, 72.9195),
            ("Gaimukh Ghodbunder", 19.2820, 72.9362),
            ("Kasarvadavali", 19.2682, 72.9672),
            ("Majiwada Junction", 19.2108, 72.9802),
            ("Thane Station West SATIS", 19.1860, 72.9756),
        ],
        (4, 4, 5, 4, 6, 5, 6, 7, 11, 9),
        headway_minutes=12,
        first_hour=5,
        last_hour=23,
        route_name="MBMT 14 (Mira Road ↔ Hatkesh ↔ Fountain ↔ Ghodbunder ↔ Thane)",
    )
    add_bidirectional_line(
        "MBMT",
        "21",
        [
            ("Bhayandar Station West", 19.3106, 72.8520),
            ("Gorai Khadi / Pagoda Jetty Rd", 19.2420, 72.7905),
            ("Manori Tar", 19.2185, 72.7852),
            ("Penkarpada", 19.2662, 72.8772),
            ("Dahisar Check Naka", 19.2572, 72.8655),
        ],
        (16, 10, 15, 6),
        headway_minutes=25,
        first_hour=6,
        last_hour=22,
        route_name="MBMT 21 (Bhayandar West ↔ Gorai Creek ↔ Manori ↔ Dahisar)",
    )
    add_bidirectional_line(
        "KDMT",
        "71",
        [
            ("Badlapur East Bus Stand", 19.1668, 73.2355),
            ("Katrap Badlapur", 19.1742, 73.2268),
            ("Ambernath Station East", 19.2050, 73.1860),
            ("Wimco Naka Ambernath", 19.2090, 73.1782),
            ("Shanti Nagar Ulhasnagar", 19.2155, 73.1650),
            ("Sector 17 Ulhasnagar", 19.2220, 73.1562),
            ("Vithalwadi Bus Stop", 19.2338, 73.1362),
            ("Kalyan Station West Depot", 19.2356, 73.1304),
        ],
        (5, 10, 5, 6, 5, 6, 5),
        headway_minutes=10,
        first_hour=5,
        last_hour=23,
        route_name="KDMT 71 (Badlapur ↔ Ambernath ↔ Ulhasnagar ↔ Kalyan)",
    )
    add_bidirectional_line(
        "NMMT",
        "60",
        [
            ("Karjat ST Bus Stand", 18.9102, 73.3235),
            ("Neral Bus Stand", 19.0268, 73.3185),
            ("Chowk Phata", 18.9380, 73.2285),
            ("Panvel Bus Station ST", 18.9894, 73.1175),
            ("Kalamboli Circle", 19.0332, 73.0992),
            ("Kharghar Three Star", 19.0410, 73.0650),
            ("CBD Belapur Bus Station", 19.0185, 73.0385),
            ("Vashi Bus Station", 19.0650, 72.9998),
        ],
        (18, 16, 18, 8, 8, 8, 12),
        headway_minutes=20,
        first_hour=5,
        last_hour=22,
        route_name="NMMT 60 (Karjat ↔ Neral ↔ Panvel ↔ Belapur ↔ Vashi)",
    )
    add_bidirectional_line(
        "MSRTC",
        "MMR-KASARA",
        [
            ("Kasara Bus Stand", 19.6495, 73.4730),
            ("Khardi ST Bus Stand", 19.5205, 73.3680),
            ("Atgaon Bus Stop", 19.5002, 73.3260),
            ("Asangaon Phata", 19.4425, 73.3095),
            ("Shahapur Bus Stand", 19.4540, 73.3292),
            ("Padgha Highway", 19.3540, 73.1950),
            ("Bhiwandi Bypass", 19.2813, 73.0483),
            ("Kalyan Station ST Stand", 19.2356, 73.1304),
            ("Thane Vandana ST Depot", 19.1930, 72.9685),
        ],
        (18, 8, 10, 5, 16, 18, 14, 22),
        headway_minutes=20,
        first_hour=5,
        last_hour=23,
        route_name="MSRTC MMR North (Kasara ↔ Shahapur ↔ Bhiwandi ↔ Kalyan ↔ Thane)",
    )
    add_bidirectional_line(
        "MSRTC",
        "MMR-ALIBAUG",
        [
            ("Alibaug ST Bus Stand", 18.6414, 72.8722),
            ("Wadkhal Naka", 18.7385, 73.0320),
            ("Pen ST Bus Stand", 18.7376, 73.0965),
            ("Karnala Phata", 18.8885, 73.1165),
            ("Panvel ST Terminal", 18.9894, 73.1175),
            ("Vashi Highway Plz", 19.0650, 72.9998),
            ("Dadar East Asiad ST", 19.0185, 72.8479),
        ],
        (22, 12, 22, 16, 22, 25),
        headway_minutes=20,
        first_hour=5,
        last_hour=23,
        route_name="MSRTC Raigad-Mumbai (Alibaug ↔ Pen ↔ Panvel ↔ Vashi ↔ Dadar)",
    )
    add_bidirectional_line(
        "VVMT",
        "309",
        [
            ("Palghar ST Bus Stand", 19.6967, 72.7699),
            ("Boisar Char Rasta", 19.8018, 72.7568),
            ("Safala / Saphale Naka", 19.5750, 72.8255),
            ("Virar West ST Stand", 19.4559, 72.8114),
            ("Nallasopara Link Rd", 19.4150, 72.8180),
            ("Vasai Bus Depot", 19.3830, 72.8315),
        ],
        (22, 25, 18, 10, 12),
        headway_minutes=20,
        first_hour=5,
        last_hour=22,
        route_name="VVMT 309 (Palghar ↔ Boisar ↔ Saphale ↔ Virar ↔ Vasai)",
    )

    # 10. Indian Railways (IR) Express & Interstate Trains (with Train Names, Timings & Operating Days)
    add_bidirectional_line(
        "IR",
        "12127-EXP",
        [
            ("CSMT Express", 18.9398, 72.8355),
            ("Dadar Express", 19.0178, 72.8436),
            ("Thane Express", 19.1860, 72.9758),
            ("Kalyan Express", 19.2352, 73.1306),
            ("Lonavala", 18.7557, 73.4091),
            ("Pune", 18.5289, 73.8745),
        ],
        (12, 25, 18, 65, 62),
        headway_minutes=90,
        first_hour=5,
        last_hour=23,
        route_name="12127 Mumbai–Pune Intercity Express",
        departure_minutes_ist=(385, 600, 840, 1080, 1260),
        runs_daily=True,
    )
    add_bidirectional_line(
        "IR",
        "12123-EXP",
        [
            ("CSMT Express", 18.9398, 72.8355),
            ("Dadar Express", 19.0178, 72.8436),
            ("Karjat", 18.9107, 73.3235),
            ("Lonavala", 18.7557, 73.4091),
            ("Pune", 18.5289, 73.8745),
        ],
        (12, 52, 34, 62),
        headway_minutes=180,
        route_name="12123 Deccan Queen Express",
        departure_minutes_ist=(430, 1030, 1340),
        runs_daily=True,
    )
    add_bidirectional_line(
        "IR",
        "12951-RAJ",
        [
            ("Mumbai Central Express", 18.9707, 72.8195),
            ("Borivali Express", 19.2291, 72.8573),
            ("Vasai Road Express", 19.3818, 72.8323),
            ("Vapi (Gujarat)", 20.3714, 72.9056),
            ("Surat (Gujarat)", 21.2049, 72.8411),
            ("Vadodara", 22.3106, 73.1812),
            ("Ahmedabad", 23.0265, 72.6008),
            ("New Delhi", 28.6429, 77.2191),
        ],
        (32, 20, 95, 75, 85, 75, 558),
        headway_minutes=240,
        first_hour=5,
        last_hour=23,
        route_name="12951 Mumbai Rajdhani Express",
        departure_minutes_ist=(420, 1020, 1380),
        runs_daily=True,
    )
    add_bidirectional_line(
        "IR",
        "12953-AK",
        [
            ("Mumbai Central Express", 18.9707, 72.8195),
            ("Borivali Express", 19.2291, 72.8573),
            ("Surat (Gujarat)", 21.2049, 72.8411),
            ("Vadodara", 22.3106, 73.1812),
            ("New Delhi", 28.6429, 77.2191),
        ],
        (34, 155, 85, 710),
        headway_minutes=300,
        route_name="12953 August Kranti Rajdhani Express",
        departure_minutes_ist=(510, 1030, 1310),
        runs_daily=True,
    )
    add_bidirectional_line(
        "IR",
        "22221-CSMT",
        [
            ("CSMT Express", 18.9398, 72.8355),
            ("Dadar Express", 19.0178, 72.8436),
            ("Kalyan Express", 19.2352, 73.1306),
            ("Nashik Road", 19.9467, 73.8427),
            ("Bhopal Jn", 23.2689, 77.4135),
            ("Agra Cantt", 27.1578, 77.9896),
            ("New Delhi", 28.6429, 77.2191),
        ],
        (12, 42, 120, 410, 290, 165),
        headway_minutes=360,
        route_name="22221 CSMT–Nizamuddin Rajdhani",
        departure_minutes_ist=(360, 960, 1280),
        runs_daily=False,
        operating_days=("Mon", "Wed", "Fri", "Sat"),
    )
    add_bidirectional_line(
        "IR",
        "12903-GOLD",
        [
            ("Mumbai Central Express", 18.9707, 72.8195),
            ("Borivali Express", 19.2291, 72.8573),
            ("Surat (Gujarat)", 21.2049, 72.8411),
            ("Vadodara", 22.3106, 73.1812),
            ("New Delhi", 28.6429, 77.2191),
            ("Amritsar Jn", 31.6331, 74.8673),
        ],
        (35, 165, 95, 845, 420),
        headway_minutes=360,
        route_name="12903 Golden Temple Mail",
        departure_minutes_ist=(480, 1125, 1410),
        runs_daily=True,
    )
    add_bidirectional_line(
        "IR",
        "12925-PASCHIM",
        [
            ("Bandra Terminus", 19.0628, 72.8413),
            ("Borivali Express", 19.2291, 72.8573),
            ("Surat (Gujarat)", 21.2049, 72.8411),
            ("Vadodara", 22.3106, 73.1812),
            ("New Delhi", 28.6429, 77.2191),
            ("Chandigarh", 30.7016, 76.8220),
        ],
        (32, 180, 105, 930, 220),
        headway_minutes=360,
        route_name="12925 Paschim Superfast Express",
        departure_minutes_ist=(685, 1185, 1365),
        runs_daily=True,
    )
    add_bidirectional_line(
        "IR",
        "12109-EXP",
        [
            ("CSMT Express", 18.9398, 72.8355),
            ("Dadar Express", 19.0178, 72.8436),
            ("Thane Express", 19.1860, 72.9758),
            ("Kalyan Express", 19.2352, 73.1306),
            ("Igatpuri", 19.6967, 73.5625),
            ("Nashik Road", 19.9467, 73.8427),
        ],
        (12, 25, 18, 82, 42),
        headway_minutes=110,
        first_hour=5,
        last_hour=23,
        route_name="12109 Panchavati Express",
        departure_minutes_ist=(390, 720, 1095, 1350),
        runs_daily=True,
    )
    add_bidirectional_line(
        "IR",
        "22119-TEJAS",
        [
            ("CSMT Express", 18.9398, 72.8355),
            ("Dadar Express", 19.0178, 72.8436),
            ("Thane Express", 19.1860, 72.9758),
            ("Panvel Express", 18.9894, 73.1204),
            ("Ratnagiri", 16.9902, 73.3120),
            ("Madgaon (Goa)", 15.2693, 73.9693),
        ],
        (12, 26, 38, 220, 210),
        headway_minutes=180,
        first_hour=5,
        last_hour=23,
        route_name="22119 Tejas Superfast Express",
        departure_minutes_ist=(350, 750, 1140, 1390),
        runs_daily=False,
        operating_days=("Tue", "Thu", "Sat"),
    )
    add_bidirectional_line(
        "IR",
        "12701-EXP",
        [
            ("CSMT Express", 18.9398, 72.8355),
            ("Dadar Express", 19.0178, 72.8436),
            ("Thane Express", 19.1860, 72.9758),
            ("Kalyan Express", 19.2352, 73.1306),
            ("Pune", 18.5289, 73.8745),
            ("Solapur", 17.6599, 75.9064),
            ("Secunderabad (Hyderabad)", 17.4344, 78.5013),
            ("Bengaluru City", 12.9781, 77.5697),
        ],
        (12, 25, 18, 130, 210, 230, 540),
        headway_minutes=180,
        route_name="12701 Hussain Sagar / Udyan Express",
        departure_minutes_ist=(485, 890, 1290),
        runs_daily=True,
    )

    # 11. MSRTC Express & Interstate Buses (Shivneri / Intercity ST)
    add_bidirectional_line(
        "MSRTC",
        "SHIVNERI-EXP",
        [
            ("Dadar East ST", 19.0168, 72.8473),
            ("Sion Circle ST", 19.0434, 72.8634),
            ("Vashi ST", 19.0637, 72.9986),
            ("Panvel ST", 18.9894, 73.1204),
            ("Lonavala ST", 18.7557, 73.4091),
            ("Pune Shivajinagar ST", 18.5308, 73.8475),
        ],
        (14, 24, 26, 60, 75),
        headway_minutes=30,
        first_hour=5,
        last_hour=23,
    )
    add_bidirectional_line(
        "MSRTC",
        "MSRTC-SURAT-EXP",
        [
            ("Borivali ST", 19.2291, 72.8573),
            ("Mira Road ST", 19.2813, 72.8562),
            ("Vasai Bypass ST", 19.3818, 72.8323),
            ("Vapi ST (Gujarat)", 20.3714, 72.9056),
            ("Surat ST (Gujarat)", 21.2015, 72.8415),
        ],
        (18, 22, 130, 120),
        headway_minutes=60,
        first_hour=5,
        last_hour=23,
    )
    add_bidirectional_line(
        "MSRTC",
        "MSRTC-NASHIK-EXP",
        [
            ("Dadar East ST", 19.0168, 72.8473),
            ("Thane Vandana ST", 19.1932, 72.9688),
            ("Igatpuri ST", 19.6967, 73.5625),
            ("Nashik CBS", 19.9975, 73.7898),
        ],
        (45, 115, 65),
        headway_minutes=45,
        first_hour=5,
        last_hour=23,
    )
    add_bidirectional_line(
        "MSRTC",
        "MSRTC-GOA-EXP",
        [
            ("Mumbai Central ST", 18.9707, 72.8195),
            ("Sion Circle ST", 19.0434, 72.8634),
            ("Vashi ST", 19.0637, 72.9986),
            ("Panvel ST", 18.9894, 73.1204),
            ("Chiplun ST", 17.5323, 73.5162),
            ("Panaji ST (Goa)", 15.4909, 73.8278),
        ],
        (22, 24, 26, 260, 310),
        headway_minutes=120,
        first_hour=5,
        last_hour=23,
    )

    # 12. Pan-India Indian Railways Express Trunk Corridors
    add_bidirectional_line(
        "IR",
        "12301-RAJDHANI",
        [
            ("Howrah Jn (Kolkata)", 22.5839, 88.3426),
            ("Dhanbad", 23.7905, 86.4295),
            ("Patna Jn", 25.6039, 85.1376),
            ("Varanasi Jn", 25.3272, 82.9869),
            ("Kanpur Central", 26.4539, 80.3512),
            ("New Delhi", 28.6429, 77.2191),
        ],
        (210, 230, 145, 220, 290),
        headway_minutes=180,
        first_hour=5,
        last_hour=23,
    )
    add_bidirectional_line(
        "IR",
        "12002-SHATABDI",
        [
            ("New Delhi", 28.6429, 77.2191),
            ("Gurgaon", 28.4894, 77.0110),
            ("Jaipur Jn", 26.9196, 75.7878),
            ("Agra Cantt", 27.1578, 77.9896),
            ("Gwalior", 26.2124, 78.1772),
            ("Bhopal Jn", 23.2689, 77.4135),
        ],
        (35, 195, 145, 78, 225),
        headway_minutes=150,
        first_hour=5,
        last_hour=23,
    )
    add_bidirectional_line(
        "IR",
        "12007-SHATABDI",
        [
            ("Chennai Central", 13.0827, 80.2750),
            ("Katpadi (Vellore)", 12.9718, 79.1381),
            ("Bengaluru City", 12.9781, 77.5697),
            ("Mysuru Jn", 12.3168, 76.6458),
        ],
        (105, 195, 125),
        headway_minutes=120,
        first_hour=5,
        last_hour=23,
    )
    add_bidirectional_line(
        "IR",
        "12759-CHARMINAR",
        [
            ("Secunderabad (Hyderabad)", 17.4344, 78.5013),
            ("Kazipet", 17.9734, 79.5117),
            ("Vijayawada Jn", 16.5186, 80.6199),
            ("Ongole", 15.5057, 80.0499),
            ("Chennai Central", 13.0827, 80.2750),
        ],
        (110, 145, 115, 220),
        headway_minutes=150,
        first_hour=5,
        last_hour=23,
    )
    add_bidirectional_line(
        "IR",
        "12617-MANGALA",
        [
            ("Ernakulam Jn (Kochi)", 9.9693, 76.2907),
            ("Kozhikode", 11.2476, 75.7810),
            ("Mangaluru", 12.8639, 74.8424),
            ("Madgaon (Goa)", 15.2693, 73.9693),
            ("Pune", 18.5289, 73.8745),
        ],
        (195, 210, 270, 390),
        headway_minutes=180,
        first_hour=5,
        last_hour=23,
    )

    # 13. Pan-India City Metro Rapid Lines (Delhi, Bengaluru, Chennai, Hyderabad, Kolkata)
    add_bidirectional_line(
        "METRO",
        "DMRC-YELLOW",
        [
            ("Kashmere Gate Metro", 28.6675, 77.2282),
            ("New Delhi Metro", 28.6429, 77.2219),
            ("Rajiv Chowk (CP)", 28.6328, 77.2197),
            ("Hauz Khas Metro", 28.5433, 77.2066),
            ("Huda City Centre (Gurgaon)", 28.4593, 77.0725),
        ],
        (6, 4, 18, 22),
        headway_minutes=5,
        first_hour=5,
        last_hour=23,
    )
    add_bidirectional_line(
        "METRO",
        "BMRCL-PURPLE",
        [
            ("Whitefield Metro", 12.9964, 77.7611),
            ("Indiranagar Metro", 12.9784, 77.6408),
            ("MG Road Metro (Bengaluru)", 12.9756, 77.6066),
            ("Majestic Metro (Bengaluru)", 12.9757, 77.5728),
            ("Kengeri Metro", 12.9077, 77.4762),
        ],
        (22, 8, 9, 21),
        headway_minutes=6,
        first_hour=5,
        last_hour=23,
    )
    add_bidirectional_line(
        "METRO",
        "CMRL-BLUE",
        [
            ("Chennai Central Metro", 13.0819, 80.2735),
            ("Thousand Lights Metro", 13.0581, 80.2572),
            ("Guindy Metro", 13.0094, 80.2132),
            ("Chennai Airport Metro", 12.9810, 80.1636),
        ],
        (8, 12, 10),
        headway_minutes=7,
        first_hour=5,
        last_hour=23,
    )
    add_bidirectional_line(
        "METRO",
        "HMRL-RED",
        [
            ("Miyapur Metro", 17.4963, 78.3729),
            ("Ameerpet Metro", 17.4357, 78.4446),
            ("Nampally Metro", 17.3921, 78.4694),
            ("LB Nagar Metro", 17.3493, 78.5502),
        ],
        (16, 12, 20),
        headway_minutes=6,
        first_hour=5,
        last_hour=23,
    )
    add_bidirectional_line(
        "METRO",
        "KMRC-BLUE",
        [
            ("Dakshineswar Metro", 22.6522, 88.3578),
            ("Esplanade Metro (Kolkata)", 22.5646, 88.3516),
            ("Park Street Metro", 22.5535, 88.3507),
            ("Kavi Subhash Metro", 22.4720, 88.3976),
        ],
        (22, 3, 24),
        headway_minutes=7,
        first_hour=6,
        last_hour=23,
    )

    # 14. Additional Pan-India Express Rail & Interstate Bus Hubs
    add_bidirectional_line(
        "IR",
        "12289-DURONTO",
        [
            ("CSMT Express", 18.9398, 72.8355),
            ("Kalyan Express", 19.2352, 73.1306),
            ("Nashik Road", 19.9467, 73.8427),
            ("Bhusawal Jn", 21.0416, 75.7880),
            ("Nagpur Jn", 21.1502, 79.0882),
            ("Bilaspur Jn", 22.0626, 82.1670),
            ("Howrah Jn (Kolkata)", 22.5839, 88.3426),
        ],
        (48, 120, 175, 290, 320, 490),
        headway_minutes=210,
        first_hour=5,
        last_hour=23,
    )
    add_bidirectional_line(
        "IR",
        "12004-SWARNA",
        [
            ("New Delhi", 28.6429, 77.2191),
            ("Aligarh Jn", 27.8935, 78.0802),
            ("Kanpur Central", 26.4539, 80.3512),
            ("Lucknow Charbagh", 26.8317, 80.9191),
            ("Ayodhya Cantt", 26.7745, 82.1380),
            ("Patna Jn", 25.6039, 85.1376),
            ("Guwahati", 26.1822, 91.7510),
        ],
        (95, 195, 55, 115, 240, 720),
        headway_minutes=180,
        first_hour=5,
        last_hour=23,
    )
    add_bidirectional_line(
        "IR",
        "12005-KALKA",
        [
            ("New Delhi", 28.6429, 77.2191),
            ("Ambala Cantt", 30.3398, 76.8286),
            ("Chandigarh", 30.7016, 76.8220),
            ("Ludhiana Jn", 30.9130, 75.8473),
            ("Jalandhar City", 31.3316, 75.5880),
            ("Amritsar Jn", 31.6331, 74.8673),
        ],
        (135, 32, 65, 48, 62),
        headway_minutes=150,
        first_hour=5,
        last_hour=23,
    )
    add_bidirectional_line(
        "IR",
        "12841-COROMANDEL",
        [
            ("Howrah Jn (Kolkata)", 22.5839, 88.3426),
            ("Kharagpur Jn", 22.3396, 87.3250),
            ("Bhubaneswar", 20.2666, 85.8436),
            ("Visakhapatnam", 17.7219, 83.2896),
            ("Vijayawada Jn", 16.5186, 80.6199),
            ("Chennai Central", 13.0827, 80.2750),
        ],
        (95, 245, 340, 265, 330),
        headway_minutes=180,
        first_hour=5,
        last_hour=23,
    )
    add_bidirectional_line(
        "IR",
        "12625-KERALA-EXP",
        [
            ("Thiruvananthapuram Central", 8.4875, 76.9525),
            ("Ernakulam Jn (Kochi)", 9.9693, 76.2907),
            ("Coimbatore Jn", 10.9968, 76.9669),
            ("Tirupati", 13.6285, 79.4192),
            ("Bhopal Jn", 23.2689, 77.4135),
            ("Indore Jn", 22.7177, 75.8682),
            ("New Delhi", 28.6429, 77.2191),
        ],
        (210, 185, 320, 780, 195, 560),
        headway_minutes=210,
        first_hour=5,
        last_hour=23,
    )
    add_bidirectional_line(
        "STATE BUS",
        "GSRTC-VOLVO-EXP",
        [
            ("Ahmedabad Paldi ST", 23.0124, 72.5637),
            ("Vadodara CBS", 22.3100, 73.1782),
            ("Surat ST (Gujarat)", 21.2015, 72.8415),
            ("Rajkot ST", 22.2974, 70.8022),
        ],
        (115, 145, 240),
        headway_minutes=60,
        first_hour=5,
        last_hour=23,
    )
    add_bidirectional_line(
        "STATE BUS",
        "KSRTC-AIRAVAT-EXP",
        [
            ("Bengaluru Majestic Bus Stand", 12.9767, 77.5713),
            ("Mysuru Suburban ST", 12.3133, 76.6537),
            ("Coimbatore Omni ST", 11.0168, 76.9685),
            ("Kochi Vyttila Hub", 9.9658, 76.3188),
        ],
        (180, 210, 195),
        headway_minutes=60,
        first_hour=5,
        last_hour=23,
        route_name="KSRTC Airavat Club Class Volvo AC",
    )

    # 15. Vande Bharat, Shatabdi, Garib Rath & Cross-India Rajdhani Express
    add_bidirectional_line(
        "IR",
        "20901-VB",
        [
            ("Mumbai Central Express", 18.9707, 72.8195),
            ("Borivali Express", 19.2291, 72.8573),
            ("Surat (Gujarat)", 21.2049, 72.8411),
            ("Vadodara", 22.3106, 73.1812),
            ("Ahmedabad", 23.0265, 72.6008),
        ],
        (25, 130, 72, 68),
        headway_minutes=240,
        route_name="20901 Vande Bharat Express (Mumbai–Ahmedabad)",
        departure_minutes_ist=(360, 840, 1200),
        runs_daily=False,
        operating_days=("Mon", "Tue", "Thu", "Fri", "Sat", "Sun"),
    )
    add_bidirectional_line(
        "IR",
        "22225-VB",
        [
            ("CSMT Express", 18.9398, 72.8355),
            ("Dadar Express", 19.0178, 72.8436),
            ("Kalyan Express", 19.2352, 73.1306),
            ("Pune", 18.5289, 73.8745),
            ("Solapur", 17.6599, 75.9064),
        ],
        (11, 35, 115, 175),
        headway_minutes=360,
        route_name="22225 CSMT–Solapur Vande Bharat Express",
        departure_minutes_ist=(390, 965),
        runs_daily=False,
        operating_days=("Mon", "Tue", "Thu", "Fri", "Sat", "Sun"),
    )
    add_bidirectional_line(
        "IR",
        "12909-GARIB",
        [
            ("Bandra Terminus", 19.0628, 72.8413),
            ("Borivali Express", 19.2291, 72.8573),
            ("Surat (Gujarat)", 21.2049, 72.8411),
            ("Vadodara", 22.3106, 73.1812),
            ("New Delhi", 28.6429, 77.2191),
        ],
        (26, 155, 82, 710),
        headway_minutes=360,
        route_name="12909 Garib Rath AC Express (Mumbai–Delhi)",
        departure_minutes_ist=(1050,),
        runs_daily=False,
        operating_days=("Tue", "Thu", "Sun"),
    )
    add_bidirectional_line(
        "IR",
        "22691-RAJ",
        [
            ("Bengaluru City", 12.9781, 77.5697),
            ("Secunderabad (Hyderabad)", 17.4344, 78.5013),
            ("Nagpur Jn", 21.1502, 79.0882),
            ("Bhopal Jn", 23.2689, 77.4135),
            ("New Delhi", 28.6429, 77.2191),
        ],
        (610, 480, 320, 495),
        headway_minutes=480,
        route_name="22691 Bengaluru–Delhi Rajdhani Express",
        departure_minutes_ist=(1200,),
        runs_daily=True,
    )
    add_bidirectional_line(
        "IR",
        "12957-RAJ",
        [
            ("Ahmedabad", 23.0265, 72.6008),
            ("Jaipur Jn", 26.9196, 75.7878),
            ("Gurgaon", 28.4894, 77.0110),
            ("New Delhi", 28.6429, 77.2191),
        ],
        (510, 210, 42),
        headway_minutes=480,
        route_name="12957 Swarna Jayanti Rajdhani Express",
        departure_minutes_ist=(1065,),
        runs_daily=True,
    )

    # 16. Complete Vande Bharat Network + Major Pan-India Express, Mail, Shatabdi & Regional EMUs
    add_bidirectional_line(
        "IR",
        "20607-VB",
        [
            ("Chennai Central", 13.0827, 80.2750),
            ("Katpadi (Vellore)", 12.9718, 79.1381),
            ("Bengaluru City", 12.9781, 77.5697),
            ("Mysuru Jn", 12.3168, 76.6458),
        ],
        (95, 165, 115),
        headway_minutes=480,
        route_name="20607 Vande Bharat Express (Chennai–Mysuru)",
        departure_minutes_ist=(350, 780),
        runs_daily=False,
        operating_days=("Mon", "Tue", "Thu", "Fri", "Sat", "Sun"),
    )
    add_bidirectional_line(
        "IR",
        "22436-VB",
        [
            ("New Delhi", 28.6429, 77.2191),
            ("Kanpur Central", 26.4539, 80.3512),
            ("Prayagraj Jn", 25.4448, 81.8295),
            ("Varanasi Jn", 25.3272, 82.9869),
        ],
        (248, 110, 122),
        headway_minutes=480,
        route_name="22436 Vande Bharat Express (Delhi–Varanasi)",
        departure_minutes_ist=(360, 900),
        runs_daily=False,
        operating_days=("Mon", "Tue", "Wed", "Fri", "Sat", "Sun"),
    )
    add_bidirectional_line(
        "IR",
        "20171-VB",
        [
            ("Bhopal Jn", 23.2689, 77.4135),
            ("Jhansi Jn", 25.4484, 78.5562),
            ("Gwalior", 26.2124, 78.1772),
            ("Agra Cantt", 27.1578, 77.9896),
            ("New Delhi", 28.6429, 77.2191),
        ],
        (175, 58, 74, 155),
        headway_minutes=480,
        route_name="20171 Bhopal–New Delhi Vande Bharat Express",
        departure_minutes_ist=(340, 880),
        runs_daily=False,
        operating_days=("Mon", "Tue", "Wed", "Thu", "Fri", "Sun"),
    )
    add_bidirectional_line(
        "IR",
        "22301-VB",
        [
            ("Howrah Jn (Kolkata)", 22.5839, 88.3426),
            ("Bolpur Shantiniketan", 23.6688, 87.6904),
            ("Malda Town", 25.0029, 88.1337),
            ("New Jalpaiguri (Siliguri)", 26.6841, 88.4422),
        ],
        (115, 130, 205),
        headway_minutes=480,
        route_name="22301 Howrah–NJP Vande Bharat Express",
        departure_minutes_ist=(355,),
        runs_daily=False,
        operating_days=("Mon", "Tue", "Thu", "Fri", "Sat", "Sun"),
    )
    add_bidirectional_line(
        "IR",
        "20977-VB",
        [
            ("Ajmer Jn", 26.4567, 74.6378),
            ("Jaipur Jn", 26.9196, 75.7878),
            ("Gurgaon", 28.4894, 77.0110),
            ("New Delhi", 28.6429, 77.2191),
        ],
        (110, 175, 40),
        headway_minutes=480,
        route_name="20977 Ajmer–Jaipur–Delhi Vande Bharat Express",
        departure_minutes_ist=(380, 1120),
        runs_daily=False,
        operating_days=("Mon", "Tue", "Thu", "Fri", "Sat", "Sun"),
    )
    add_bidirectional_line(
        "IR",
        "20701-VB",
        [
            ("Secunderabad (Hyderabad)", 17.4344, 78.5013),
            ("Nalgonda", 17.0575, 79.2684),
            ("Guntur Jn", 16.3007, 80.4428),
            ("Ongole", 15.5057, 80.0499),
            ("Tirupati", 13.6285, 79.4192),
        ],
        (95, 125, 85, 195),
        headway_minutes=480,
        route_name="20701 Secunderabad–Tirupati Vande Bharat Express",
        departure_minutes_ist=(375,),
        runs_daily=False,
        operating_days=("Mon", "Wed", "Thu", "Fri", "Sat", "Sun"),
    )
    add_bidirectional_line(
        "IR",
        "20833-VB",
        [
            ("Visakhapatnam", 17.7219, 83.2896),
            ("Rajahmundry", 16.9891, 81.7877),
            ("Vijayawada Jn", 16.5186, 80.6199),
            ("Secunderabad (Hyderabad)", 17.4344, 78.5013),
        ],
        (135, 115, 255),
        headway_minutes=480,
        route_name="20833 Vizag–Secunderabad Vande Bharat Express",
        departure_minutes_ist=(345, 900),
        runs_daily=False,
        operating_days=("Mon", "Tue", "Wed", "Thu", "Fri", "Sat"),
    )
    add_bidirectional_line(
        "IR",
        "20641-VB",
        [
            ("Bengaluru City", 12.9781, 77.5697),
            ("Tumakuru", 13.3409, 77.1010),
            ("Davangere", 14.4644, 75.9218),
            ("Hubballi Jn", 15.3458, 75.1469),
            ("Dharwad", 15.4589, 75.0078),
        ],
        (55, 175, 125, 28),
        headway_minutes=480,
        route_name="20641 Bengaluru–Hubballi–Dharwad Vande Bharat",
        departure_minutes_ist=(345,),
        runs_daily=False,
        operating_days=("Mon", "Wed", "Thu", "Fri", "Sat", "Sun"),
    )
    add_bidirectional_line(
        "IR",
        "12137-PNJB",
        [
            ("CSMT Express", 18.9398, 72.8355),
            ("Dadar Express", 19.0178, 72.8436),
            ("Kalyan Express", 19.2352, 73.1306),
            ("Nashik Road", 19.9467, 73.8427),
            ("Bhusawal Jn", 21.0416, 75.7880),
            ("Bhopal Jn", 23.2689, 77.4135),
            ("Jhansi Jn", 25.4484, 78.5562),
            ("Agra Cantt", 27.1578, 77.9896),
            ("New Delhi", 28.6429, 77.2191),
        ],
        (15, 45, 130, 175, 360, 220, 185, 195),
        headway_minutes=480,
        route_name="12137 Punjab Mail (Mumbai–Delhi)",
        departure_minutes_ist=(1175,),
        runs_daily=True,
    )
    add_bidirectional_line(
        "IR",
        "11057-ASR",
        [
            ("CSMT Express", 18.9398, 72.8355),
            ("Dadar Express", 19.0178, 72.8436),
            ("Thane Express", 19.1860, 72.9758),
            ("Nashik Road", 19.9467, 73.8427),
            ("Bhopal Jn", 23.2689, 77.4135),
            ("New Delhi", 28.6429, 77.2191),
            ("Ambala Cantt", 30.3398, 76.8286),
            ("Amritsar Jn", 31.6331, 74.8673),
        ],
        (16, 28, 175, 510, 620, 210, 225),
        headway_minutes=480,
        route_name="11057 CSMT–Amritsar Express",
        departure_minutes_ist=(1410,),
        runs_daily=True,
    )
    add_bidirectional_line(
        "IR",
        "12125-PRAGATI",
        [
            ("CSMT Express", 18.9398, 72.8355),
            ("Dadar Express", 19.0178, 72.8436),
            ("Panvel Express", 18.9894, 73.1204),
            ("Karjat", 18.9107, 73.3235),
            ("Lonavala", 18.7557, 73.4091),
            ("Pune", 18.5289, 73.8745),
        ],
        (14, 48, 32, 30, 58),
        headway_minutes=360,
        route_name="12125 Pragati Express (Mumbai–Pune)",
        departure_minutes_ist=(985,),
        runs_daily=True,
    )
    add_bidirectional_line(
        "IR",
        "17411-MAHA",
        [
            ("CSMT Express", 18.9398, 72.8355),
            ("Dadar Express", 19.0178, 72.8436),
            ("Kalyan Express", 19.2352, 73.1306),
            ("Pune", 18.5289, 73.8745),
            ("Satara", 17.6805, 74.0183),
            ("Kolhapur", 16.7050, 74.2433),
        ],
        (14, 45, 145, 155, 195),
        headway_minutes=480,
        route_name="17411 Mahalaxmi Express (Mumbai–Kolhapur)",
        departure_minutes_ist=(1220,),
        runs_daily=True,
    )
    add_bidirectional_line(
        "IR",
        "11301-UDYAN",
        [
            ("CSMT Express", 18.9398, 72.8355),
            ("Dadar Express", 19.0178, 72.8436),
            ("Kalyan Express", 19.2352, 73.1306),
            ("Pune", 18.5289, 73.8745),
            ("Solapur", 17.6599, 75.9064),
            ("Bengaluru City", 12.9781, 77.5697),
        ],
        (15, 45, 145, 225, 760),
        headway_minutes=480,
        route_name="11301 Udyan Express (Mumbai–Bengaluru)",
        departure_minutes_ist=(490,),
        runs_daily=True,
    )
    add_bidirectional_line(
        "IR",
        "12809-HWH",
        [
            ("CSMT Express", 18.9398, 72.8355),
            ("Dadar Express", 19.0178, 72.8436),
            ("Kalyan Express", 19.2352, 73.1306),
            ("Bhusawal Jn", 21.0416, 75.7880),
            ("Nagpur Jn", 21.1502, 79.0882),
            ("Raipur Jn", 21.2568, 81.6296),
            ("Bilaspur Jn", 22.0626, 82.1670),
            ("Tatanagar Jn", 22.7689, 86.2028),
            ("Howrah Jn (Kolkata)", 22.5839, 88.3426),
        ],
        (15, 44, 305, 315, 265, 95, 295, 235),
        headway_minutes=480,
        route_name="12809 Mumbai–Howrah Mail via Nagpur",
        departure_minutes_ist=(1270,),
        runs_daily=True,
    )
    add_bidirectional_line(
        "IR",
        "12141-PPTA",
        [
            ("Kurla LTT Express", 19.0689, 72.8919),
            ("Thane Express", 19.1860, 72.9758),
            ("Nashik Road", 19.9467, 73.8427),
            ("Bhusawal Jn", 21.0416, 75.7880),
            ("Jabalpur Jn", 23.1645, 79.9511),
            ("Prayagraj Jn", 25.4448, 81.8295),
            ("Patna Jn", 25.6039, 85.1376),
        ],
        (22, 165, 175, 345, 275, 260),
        headway_minutes=480,
        route_name="12141 LTT–Patliputra (Patna) SF Express",
        departure_minutes_ist=(1415,),
        runs_daily=True,
    )
    add_bidirectional_line(
        "IR",
        "12955-JP",
        [
            ("Mumbai Central Express", 18.9707, 72.8195),
            ("Borivali Express", 19.2291, 72.8573),
            ("Surat (Gujarat)", 21.2049, 72.8411),
            ("Vadodara", 22.3106, 73.1812),
            ("Kota Jn", 25.2229, 75.8794),
            ("Jaipur Jn", 26.9196, 75.7878),
        ],
        (34, 170, 95, 395, 210),
        headway_minutes=480,
        route_name="12955 Mumbai–Jaipur Superfast Express",
        departure_minutes_ist=(1145,),
        runs_daily=True,
    )
    add_bidirectional_line(
        "IR",
        "12961-AVANTIKA",
        [
            ("Mumbai Central Express", 18.9707, 72.8195),
            ("Borivali Express", 19.2291, 72.8573),
            ("Surat (Gujarat)", 21.2049, 72.8411),
            ("Vadodara", 22.3106, 73.1812),
            ("Ujjain Jn", 23.1793, 75.7849),
            ("Indore Jn", 22.7177, 75.8682),
        ],
        (34, 165, 95, 330, 80),
        headway_minutes=480,
        route_name="12961 Avantika Express (Mumbai–Indore)",
        departure_minutes_ist=(1255,),
        runs_daily=True,
    )
    add_bidirectional_line(
        "IR",
        "12009-SHATABDI",
        [
            ("Mumbai Central Express", 18.9707, 72.8195),
            ("Borivali Express", 19.2291, 72.8573),
            ("Vapi (Gujarat)", 20.3714, 72.9056),
            ("Surat (Gujarat)", 21.2049, 72.8411),
            ("Vadodara", 22.3106, 73.1812),
            ("Ahmedabad", 23.0265, 72.6008),
        ],
        (28, 95, 65, 80, 78),
        headway_minutes=480,
        route_name="12009 Mumbai–Ahmedabad Shatabdi Express",
        departure_minutes_ist=(380,),
        runs_daily=False,
        operating_days=("Mon", "Tue", "Wed", "Thu", "Fri", "Sat"),
    )
    add_bidirectional_line(
        "IR",
        "16345-NETRAVATI",
        [
            ("Kurla LTT Express", 19.0689, 72.8919),
            ("Thane Express", 19.1860, 72.9758),
            ("Panvel Express", 18.9894, 73.1204),
            ("Ratnagiri", 16.9902, 73.3120),
            ("Madgaon (Goa)", 15.2693, 73.9693),
            ("Mangaluru", 12.8639, 74.8424),
            ("Kozhikode", 11.2476, 75.7810),
            ("Ernakulam Jn (Kochi)", 9.9693, 76.2907),
            ("Thiruvananthapuram Central", 8.4875, 76.9525),
        ],
        (22, 42, 235, 220, 310, 210, 195, 240),
        headway_minutes=480,
        route_name="16345 Netravati Express (Mumbai–Kerala)",
        departure_minutes_ist=(700,),
        runs_daily=True,
    )
    add_bidirectional_line(
        "IR",
        "12627-KARNATAKA",
        [
            ("Bengaluru City", 12.9781, 77.5697),
            ("Daund / Solapur", 17.6599, 75.9064),
            ("Pune", 18.5289, 73.8745),
            ("Bhopal Jn", 23.2689, 77.4135),
            ("Jhansi Jn", 25.4484, 78.5562),
            ("Agra Cantt", 27.1578, 77.9896),
            ("New Delhi", 28.6429, 77.2191),
        ],
        (680, 220, 610, 210, 175, 195),
        headway_minutes=480,
        route_name="12627 Karnataka Express (Bengaluru–New Delhi)",
        departure_minutes_ist=(1160,),
        runs_daily=True,
    )
    add_bidirectional_line(
        "IR",
        "12621-TNEXP",
        [
            ("Chennai Central", 13.0827, 80.2750),
            ("Vijayawada Jn", 16.5186, 80.6199),
            ("Nagpur Jn", 21.1502, 79.0882),
            ("Bhopal Jn", 23.2689, 77.4135),
            ("Jhansi Jn", 25.4484, 78.5562),
            ("Agra Cantt", 27.1578, 77.9896),
            ("New Delhi", 28.6429, 77.2191),
        ],
        (360, 560, 320, 200, 170, 180),
        headway_minutes=480,
        route_name="12621 Tamil Nadu Express (Chennai–New Delhi)",
        departure_minutes_ist=(1320,),
        runs_daily=True,
    )
    add_bidirectional_line(
        "IR",
        "12723-TELANGANA",
        [
            ("Secunderabad (Hyderabad)", 17.4344, 78.5013),
            ("Kazipet", 17.9734, 79.5117),
            ("Nagpur Jn", 21.1502, 79.0882),
            ("Bhopal Jn", 23.2689, 77.4135),
            ("Jhansi Jn", 25.4484, 78.5562),
            ("New Delhi", 28.6429, 77.2191),
        ],
        (110, 370, 315, 195, 320),
        headway_minutes=480,
        route_name="12723 Telangana Express (Hyderabad–Delhi)",
        departure_minutes_ist=(385,),
        runs_daily=True,
    )
    add_bidirectional_line(
        "IR",
        "12309-PATRAJ",
        [
            ("Patna Jn", 25.6039, 85.1376),
            ("Prayagraj Jn", 25.4448, 81.8295),
            ("Kanpur Central", 26.4539, 80.3512),
            ("New Delhi", 28.6429, 77.2191),
        ],
        (250, 130, 310),
        headway_minutes=480,
        route_name="12309 Patna–New Delhi Rajdhani Express",
        departure_minutes_ist=(1150,),
        runs_daily=True,
    )
    add_bidirectional_line(
        "IR",
        "12801-PURUSH",
        [
            ("Puri", 19.8135, 85.8312),
            ("Bhubaneswar", 20.2666, 85.8436),
            ("Cuttack", 20.4648, 85.9012),
            ("Tatanagar Jn", 22.7689, 86.2028),
            ("Gaya Jn", 24.8054, 84.9990),
            ("Prayagraj Jn", 25.4448, 81.8295),
            ("Kanpur Central", 26.4539, 80.3512),
            ("New Delhi", 28.6429, 77.2191),
        ],
        (70, 38, 345, 290, 260, 145, 330),
        headway_minutes=480,
        route_name="12801 Purushottam Express (Puri–Delhi)",
        departure_minutes_ist=(1315,),
        runs_daily=True,
    )
    add_bidirectional_line(
        "IR",
        "12839-MASHWH",
        [
            ("Howrah Jn (Kolkata)", 22.5839, 88.3426),
            ("Kharagpur Jn", 22.3396, 87.3250),
            ("Bhubaneswar", 20.2666, 85.8436),
            ("Visakhapatnam", 17.7219, 83.2896),
            ("Vijayawada Jn", 16.5186, 80.6199),
            ("Chennai Central", 13.0827, 80.2750),
        ],
        (105, 270, 380, 295, 360),
        headway_minutes=480,
        route_name="12839 Howrah–Chennai Mail",
        departure_minutes_ist=(1425,),
        runs_daily=True,
    )
    # Regional Suburban EMU Networks (Pune, Chennai, Hyderabad, Kolkata) & City Metros
    add_bidirectional_line(
        "RAIL",
        "PUNE-LONAVALA-EMU",
        [
            ("Pune Jn Local", 18.5289, 73.8745),
            ("Shivajinagar", 18.5323, 73.8453),
            ("Pimpri", 18.6279, 73.7997),
            ("Chinchwad", 18.6403, 73.7824),
            ("Talegaon", 18.7351, 73.6758),
            ("Lonavala Local", 18.7557, 73.4091),
        ],
        (6, 16, 5, 16, 32),
        headway_minutes=25,
        route_name="Pune–Lonavala Suburban Local EMU",
    )
    add_bidirectional_line(
        "RAIL",
        "MAS-TAMBARAM-EMU",
        [
            ("Chennai Beach", 13.0919, 80.2921),
            ("Chennai Egmore", 13.0732, 80.2609),
            ("Guindy Local", 13.0087, 80.2127),
            ("Tambaram", 12.9255, 80.1173),
        ],
        (10, 18, 22),
        headway_minutes=12,
        route_name="Chennai Suburban Local (Beach ↔ Tambaram)",
    )
    add_bidirectional_line(
        "METRO",
        "DMRC-BLUE",
        [
            ("Dwarka Sec 21 Metro", 28.5522, 77.0582),
            ("Janakpuri West Metro", 28.6290, 77.0777),
            ("Karol Bagh Metro", 28.6441, 77.1886),
            ("Rajiv Chowk (CP)", 28.6328, 77.2197),
            ("Mandi House Metro", 28.6255, 77.2342),
            ("Noida Sec 18 Metro", 28.5708, 77.3261),
            ("Noida Electronic City Metro", 28.6289, 77.3746),
        ],
        (16, 18, 8, 5, 16, 14),
        headway_minutes=5,
        route_name="Delhi Metro Blue Line (Dwarka ↔ Noida)",
    )
    add_bidirectional_line(
        "METRO",
        "PUNE-PURPLE",
        [
            ("PCMC Metro", 18.6298, 73.7997),
            ("Kasamwadi / Bhosari Metro", 18.6105, 73.8165),
            ("Shivajinagar Metro", 18.5323, 73.8453),
            ("Civil Court Metro", 18.5284, 73.8548),
            ("Swargate Metro", 18.5018, 73.8636),
        ],
        (5, 12, 4, 9),
        headway_minutes=8,
        route_name="Pune Metro Purple Line (PCMC ↔ Swargate)",
    )

    # 17. All-India City Buses & Interstate Express Bus Corridors
    for b_code, b_name in [
        ("DTC", "Delhi Transport Corporation (DTC City Bus)"),
        ("BMTC", "Bengaluru Metropolitan Transport Corporation (BMTC)"),
        ("PMPML", "Pune Mahanagar Parivahan (PMPML City Bus)"),
        ("MTC", "Metropolitan Transport Corporation Chennai (MTC)"),
        ("TSRTC", "Telangana State Road Transport (TSRTC)"),
        ("STATE BUS", "All-India State Roadways Interstate Express"),
    ]:
        if b_code not in store.operators:
            store.operators[b_code] = OperatorRecord(
                id=deterministic_uuid(f"op:{b_code}"),
                code=b_code,
                name=b_name,
                status="active",
                live_gps_available=False,
                last_feed_sync_at=now - timedelta(minutes=1),
            )

    add_bidirectional_line(
        "MSRTC",
        "MSRTC-KOLHAPUR-EXP",
        [
            ("Dadar East ST", 19.0168, 72.8473),
            ("Panvel ST", 18.9894, 73.1204),
            ("Pune Swargate ST", 18.5018, 73.8636),
            ("Satara ST", 17.6805, 74.0183),
            ("Kolhapur CBS ST", 16.7050, 74.2433),
        ],
        (50, 140, 130, 150),
        headway_minutes=60,
        route_name="MSRTC Shivshahi AC (Mumbai ↔ Kolhapur)",
    )
    add_bidirectional_line(
        "MSRTC",
        "MSRTC-SHIRDI-EXP",
        [
            ("Dadar East ST", 19.0168, 72.8473),
            ("Thane Vandana ST", 19.1932, 72.9688),
            ("Igatpuri ST", 19.6967, 73.5625),
            ("Sinnar ST", 19.8450, 73.9980),
            ("Shirdi ST", 19.7645, 74.4762),
        ],
        (45, 115, 55, 75),
        headway_minutes=90,
        route_name="MSRTC Mumbai ↔ Shirdi Express",
    )
    add_bidirectional_line(
        "STATE BUS",
        "RSRTC-VOLVO-EXP",
        [
            ("Delhi Kashmere Gate ISBT", 28.6675, 77.2282),
            ("Gurgaon IFFCO Chowk ST", 28.4776, 77.0725),
            ("Neemrana ST", 27.9889, 76.3834),
            ("Jaipur Sindhi Camp ST", 26.9221, 75.7980),
            ("Ajmer CBS ST", 26.4499, 74.6399),
            ("Udaipur ST", 24.5713, 73.6915),
        ],
        (55, 115, 130, 145, 290),
        headway_minutes=60,
        route_name="RSRTC Goldline Volvo AC (Delhi ↔ Jaipur ↔ Udaipur)",
    )
    add_bidirectional_line(
        "STATE BUS",
        "UPSRTC-JANRATH-EXP",
        [
            ("Delhi Anand Vihar ISBT", 28.6469, 77.3160),
            ("Agra ISBT", 27.2116, 77.9682),
            ("Kanpur Jhakarkati ST", 26.4499, 80.3420),
            ("Lucknow Alambagh ISBT", 26.8147, 80.8962),
            ("Prayagraj Civil Lines ST", 25.4484, 81.8322),
            ("Varanasi Cantt ST", 25.3272, 82.9869),
        ],
        (195, 275, 95, 225, 160),
        headway_minutes=60,
        route_name="UPSRTC Janrath AC (Delhi ↔ Lucknow ↔ Varanasi)",
    )
    add_bidirectional_line(
        "STATE BUS",
        "HRTC-HIMSUTA-EXP",
        [
            ("Delhi Kashmere Gate ISBT", 28.6675, 77.2282),
            ("Panipat ST", 29.3909, 76.9635),
            ("Ambala Cantt ST", 30.3398, 76.8286),
            ("Chandigarh ISBT Sec 17", 30.7398, 76.7827),
            ("Amritsar ISBT", 31.6340, 74.8810),
        ],
        (95, 125, 45, 240),
        headway_minutes=60,
        route_name="HRTC / PRTC Volvo AC (Delhi ↔ Chandigarh ↔ Amritsar)",
    )
    add_bidirectional_line(
        "STATE BUS",
        "APSRTC-GARUDA-EXP",
        [
            ("Hyderabad MGBS Bus Stand", 17.3782, 78.4810),
            ("Suryapet ST", 17.1399, 79.6239),
            ("Vijayawada PNBS ST", 16.5105, 80.6177),
            ("Rajahmundry ST", 17.0005, 81.8040),
            ("Visakhapatnam RTC ST", 17.7245, 83.3068),
        ],
        (135, 145, 175, 220),
        headway_minutes=75,
        route_name="APSRTC / TSRTC Garuda AC (Hyderabad ↔ Vizag)",
    )
    add_bidirectional_line(
        "STATE BUS",
        "TNSTC-SETC-EXP",
        [
            ("Chennai Kilambakkam / CMBT", 13.0674, 80.2054),
            ("Katpadi / Vellore ST", 12.9165, 79.1325),
            ("Hosur ST", 12.7409, 77.8253),
            ("Bengaluru Majestic Bus Stand", 12.9767, 77.5713),
        ],
        (140, 165, 65),
        headway_minutes=45,
        route_name="KSRTC / SETC Express (Chennai ↔ Bengaluru)",
    )
    add_bidirectional_line(
        "STATE BUS",
        "OSRTC-WBTC-EXP",
        [
            ("Kolkata Esplanade Bus Terminus", 22.5646, 88.3516),
            ("Kharagpur Chowringhee ST", 22.3460, 87.2320),
            ("Balasore ST", 21.4934, 86.9135),
            ("Cuttack Badambadi ST", 20.4539, 85.8825),
            ("Bhubaneswar Baramunda ISBT", 20.2788, 85.7989),
            ("Puri ST", 19.8135, 85.8312),
        ],
        (130, 125, 185, 35, 75),
        headway_minutes=90,
        route_name="OSRTC / WBTC Intercity Volvo (Kolkata ↔ Puri)",
    )
    add_bidirectional_line(
        "STATE BUS",
        "AICTSL-CHARTED-EXP",
        [
            ("Indore AICTSL Bus Stand", 22.7177, 75.8682),
            ("Dewas ST", 22.9676, 76.0534),
            ("Bhopal ISBT", 23.2313, 77.4412),
        ],
        (45, 165),
        headway_minutes=30,
        route_name="AICTSL Charted AC Bus (Indore ↔ Bhopal)",
    )
    # Metro City Local Bus Routes (Delhi DTC, Bengaluru BMTC, Pune PMPML, Hyderabad TSRTC, Chennai MTC)
    add_bidirectional_line(
        "DTC",
        "AC-764",
        [
            ("New Delhi Rly Bus Stand", 28.6429, 77.2191),
            ("Connaught Place Stop", 28.6315, 77.2167),
            ("AIIMS Bus Stop", 28.5672, 77.2100),
            ("Hauz Khas Bus Stop", 28.5433, 77.2066),
            ("Dwarka Sec 21 Bus Stand", 28.5522, 77.0582),
        ],
        (8, 18, 10, 34),
        headway_minutes=12,
        route_name="DTC AC-764 (New Delhi ↔ CP ↔ Dwarka)",
    )
    add_bidirectional_line(
        "BMTC",
        "KIA-7A",
        [
            ("Bengaluru Majestic Bus Stand", 12.9767, 77.5713),
            ("MG Road Bus Stop", 12.9756, 77.6066),
            ("Indiranagar Bus Stop", 12.9784, 77.6408),
            ("Whitefield Bus Stand", 12.9964, 77.7611),
        ],
        (15, 14, 32),
        headway_minutes=12,
        route_name="BMTC Vajra AC KIA-7A (Majestic ↔ Whitefield)",
    )
    add_bidirectional_line(
        "PMPML",
        "AC-BRTS-1",
        [
            ("Pune Station Bus Stand", 18.5289, 73.8745),
            ("Shivajinagar Bus Stand", 18.5308, 73.8475),
            ("Swargate Bus Stand", 18.5018, 73.8636),
            ("Hinjewadi Phase 2 ST", 18.5913, 73.7389),
        ],
        (12, 14, 40),
        headway_minutes=15,
        route_name="PMPML e-Bus (Pune Station ↔ Hinjewadi)",
    )
    add_bidirectional_line(
        "MTC",
        "MTC-21G",
        [
            ("Chennai Broadway ST", 13.0882, 80.2836),
            ("Chennai Central Bus Stop", 13.0827, 80.2750),
            ("Thousand Lights Bus Stop", 13.0581, 80.2572),
            ("Guindy Bus Stand", 13.0094, 80.2132),
            ("Tambaram Bus Stand", 12.9255, 80.1173),
        ],
        (6, 14, 18, 28),
        headway_minutes=12,
        route_name="MTC Chennai 21G (Broadway ↔ Tambaram)",
    )
    add_bidirectional_line(
        "TSRTC",
        "TSRTC-127K",
        [
            ("Secunderabad Bus Stand", 17.4344, 78.5013),
            ("Ameerpet Bus Stop", 17.4357, 78.4446),
            ("HITEC City Bus Stand", 17.4435, 78.3772),
            ("Gachibowli Bus Stand", 17.4401, 78.3489),
        ],
        (18, 24, 14),
        headway_minutes=12,
        route_name="TSRTC Metro Deluxe (Secunderabad ↔ Gachibowli)",
    )

    # 18. Pan-India Tier-2 & Tier-3 Rail & Express Bus Corridors (zero-setup complete India coverage)
    add_bidirectional_line(
        "IR",
        "12055-DDN",
        [
            ("New Delhi", 28.6429, 77.2191),
            ("Ghaziabad Jn", 28.6512, 77.4280),
            ("Haridwar Jn", 29.9457, 78.1642),
            ("Dehradun", 30.3165, 78.0322),
        ],
        (32, 200, 95),
        headway_minutes=360,
        route_name="12055 Dehradun Jan Shatabdi Express",
        departure_minutes_ist=(920, 410),
        runs_daily=True,
    )
    add_bidirectional_line(
        "IR",
        "12005-KLK",
        [
            ("New Delhi", 28.6429, 77.2191),
            ("Ambala Cantt", 30.3435, 76.8286),
            ("Chandigarh Jn", 30.7016, 76.8214),
            ("Shimla", 31.1048, 77.1734),
        ],
        (145, 40, 250),
        headway_minutes=360,
        route_name="12005 New Delhi–Chandigarh–Shimla Express",
        departure_minutes_ist=(440, 1035),
        runs_daily=True,
    )
    add_bidirectional_line(
        "IR",
        "12425-JAT",
        [
            ("New Delhi", 28.6429, 77.2191),
            ("Ludhiana Jn", 30.9120, 75.8490),
            ("Jammu Tawi", 32.7076, 74.8728),
        ],
        (235, 255),
        headway_minutes=480,
        route_name="12425 New Delhi–Jammu Tawi Rajdhani",
        departure_minutes_ist=(1240,),
        runs_daily=True,
    )
    add_bidirectional_line(
        "IR",
        "12555-GKP",
        [
            ("New Delhi", 28.6429, 77.2191),
            ("Kanpur Central", 26.4539, 80.3514),
            ("Lucknow Charbagh", 26.8318, 80.9218),
            ("Gorakhpur Jn", 26.7606, 83.3732),
            ("Muzaffarpur Jn", 26.1209, 85.3910),
            ("Darbhanga Jn", 26.1542, 85.8918),
        ],
        (310, 85, 260, 290, 95),
        headway_minutes=360,
        route_name="12555 Gorakhdham–Darbhanga Superfast",
        departure_minutes_ist=(980, 1210),
        runs_daily=True,
    )
    add_bidirectional_line(
        "IR",
        "12020-RNC",
        [
            ("Ranchi Jn", 23.3497, 85.3347),
            ("Dhanbad Jn", 23.7957, 86.4304),
            ("Asansol Jn", 23.6739, 86.9524),
            ("Howrah Jn (Kolkata)", 22.5839, 88.3426),
        ],
        (215, 65, 165),
        headway_minutes=360,
        route_name="12020 Ranchi–Dhanbad–Howrah Shatabdi",
        departure_minutes_ist=(825, 365),
        runs_daily=True,
    )
    add_bidirectional_line(
        "IR",
        "12833-HWH",
        [
            ("Nagpur Jn", 21.1519, 79.0882),
            ("Durg Jn", 21.1904, 81.2849),
            ("Raipur Jn", 21.2564, 81.6296),
            ("Bilaspur Jn", 22.0797, 82.1391),
            ("Tatanagar Jn", 22.7703, 86.2029),
            ("Howrah Jn (Kolkata)", 22.5839, 88.3426),
        ],
        (235, 45, 95, 345, 240),
        headway_minutes=360,
        route_name="12833 Central–Howrah Express",
        departure_minutes_ist=(1070, 1435),
        runs_daily=True,
    )
    add_bidirectional_line(
        "IR",
        "18309-SBP",
        [
            ("Sambalpur Jn", 21.4669, 83.9812),
            ("Cuttack Jn", 20.4625, 85.8830),
            ("Bhubaneswar", 20.2666, 85.8436),
        ],
        (285, 40),
        headway_minutes=240,
        route_name="18309 Sambalpur–Bhubaneswar Intercity",
        departure_minutes_ist=(360, 840),
        runs_daily=True,
    )
    add_bidirectional_line(
        "IR",
        "12343-SGUJ",
        [
            ("Sealdah (Kolkata)", 22.5675, 88.3705),
            ("Malda Town", 25.0108, 88.1411),
            ("New Jalpaiguri (Siliguri)", 26.6852, 88.4418),
        ],
        (335, 240),
        headway_minutes=360,
        route_name="12343 Darjeeling Mail (Kolkata ↔ Siliguri)",
        departure_minutes_ist=(1325,),
        runs_daily=True,
    )
    add_bidirectional_line(
        "IR",
        "12465-JU",
        [
            ("Jaipur Jn", 26.9196, 75.7878),
            ("Ajmer Jn", 26.4557, 74.6378),
            ("Jodhpur Jn", 26.2838, 73.0226),
            ("Bikaner Jn", 28.0159, 73.3189),
        ],
        (120, 210, 255),
        headway_minutes=300,
        route_name="12465 Jaipur–Jodhpur–Bikaner Intercity Express",
        departure_minutes_ist=(360, 720, 1080),
        runs_daily=True,
    )
    add_bidirectional_line(
        "IR",
        "12964-UDZ",
        [
            ("Hazrat Nizamuddin (Delhi)", 28.5877, 77.2508),
            ("Kota Jn", 25.2138, 75.8648),
            ("Udaipur City", 24.5764, 73.6947),
        ],
        (375, 290),
        headway_minutes=360,
        route_name="12964 Mewar Superfast (Delhi ↔ Kota ↔ Udaipur)",
        departure_minutes_ist=(1105,),
        runs_daily=True,
    )
    add_bidirectional_line(
        "IR",
        "12192-JBP",
        [
            ("New Delhi", 28.6429, 77.2191),
            ("Agra Cantt", 27.1591, 77.9899),
            ("Gwalior Jn", 26.2183, 78.1828),
            ("Bhopal Jn", 23.2689, 77.4136),
            ("Jabalpur Jn", 23.1686, 79.9498),
        ],
        (135, 95, 310, 275),
        headway_minutes=360,
        route_name="12192 Shridham Superfast (Delhi ↔ Gwalior ↔ Jabalpur)",
        departure_minutes_ist=(845, 1140),
        runs_daily=True,
    )
    add_bidirectional_line(
        "IR",
        "12962-UJN",
        [
            ("Mumbai Central", 18.9696, 72.8193),
            ("Surat", 21.2049, 72.8407),
            ("Vadodara Jn", 22.3106, 73.1812),
            ("Ratlam Jn", 23.3315, 75.0367),
            ("Ujjain Jn", 23.1765, 75.7885),
            ("Indore Jn", 22.7177, 75.8682),
        ],
        (195, 105, 220, 85, 70),
        headway_minutes=360,
        route_name="12962 Avantika Superfast (Mumbai ↔ Ujjain ↔ Indore)",
        departure_minutes_ist=(1255,),
        runs_daily=True,
    )
    add_bidirectional_line(
        "IR",
        "17057-NED",
        [
            ("CSMT Mumbai", 18.9398, 72.8355),
            ("Kalyan Jn", 19.2351, 73.1305),
            ("Nashik Road", 19.9510, 73.8421),
            ("Aurangabad", 19.8620, 75.3119),
            ("Nanded Jn", 19.1604, 77.3197),
            ("Secunderabad Jn", 17.4344, 78.5013),
        ],
        (60, 175, 195, 240, 285),
        headway_minutes=360,
        route_name="17057 Devagiri Express (Mumbai ↔ Aurangabad ↔ Nanded)",
        departure_minutes_ist=(1290,),
        runs_daily=True,
    )
    add_bidirectional_line(
        "IR",
        "12105-AMI",
        [
            ("CSMT Mumbai", 18.9398, 72.8355),
            ("Nashik Road", 19.9510, 73.8421),
            ("Jalgaon Jn", 21.0077, 75.5626),
            ("Akola Jn", 20.7002, 77.0082),
            ("Amravati", 20.9228, 77.7796),
            ("Nagpur Jn", 21.1519, 79.0882),
        ],
        (220, 200, 145, 75, 155),
        headway_minutes=360,
        route_name="12105 Vidarbha Express (Mumbai ↔ Jalgaon ↔ Akola ↔ Amravati)",
        departure_minutes_ist=(1145,),
        runs_daily=True,
    )
    add_bidirectional_line(
        "IR",
        "11029-SLI",
        [
            ("CSMT Mumbai", 18.9398, 72.8355),
            ("Pune Jn", 18.5289, 73.8745),
            ("Satara", 17.6805, 74.0183),
            ("Sangli", 16.8524, 74.5815),
            ("Kolhapur", 16.7050, 74.2433),
        ],
        (225, 165, 125, 65),
        headway_minutes=300,
        route_name="11029 Koyna Express (Mumbai ↔ Pune ↔ Sangli ↔ Kolhapur)",
        departure_minutes_ist=(520,),
        runs_daily=True,
    )
    add_bidirectional_line(
        "IR",
        "12635-MDU",
        [
            ("Chennai Egmore", 13.0732, 80.2609),
            ("Tiruchirappalli (Trichy) Jn", 10.7905, 78.6856),
            ("Madurai Jn", 9.9195, 78.1103),
        ],
        (315, 130),
        headway_minutes=300,
        route_name="12635 Vaigai Superfast (Chennai ↔ Trichy ↔ Madurai)",
        departure_minutes_ist=(825,),
        runs_daily=True,
    )
    add_bidirectional_line(
        "IR",
        "12677-CBE",
        [
            ("KSR Bengaluru", 12.9784, 77.5714),
            ("Salem Jn", 11.6643, 78.1132),
            ("Coimbatore Jn", 10.9968, 76.9668),
            ("Thrissur", 10.5200, 76.2100),
            ("Ernakulam Jn (Kochi)", 9.9690, 76.2909),
        ],
        (205, 145, 115, 75),
        headway_minutes=300,
        route_name="12677 Ernakulam Intercity (Bengaluru ↔ Salem ↔ Thrissur)",
        departure_minutes_ist=(370,),
        runs_daily=True,
    )
    add_bidirectional_line(
        "IR",
        "16603-CLT",
        [
            ("Ernakulam Jn (Kochi)", 9.9690, 76.2909),
            ("Thrissur", 10.5200, 76.2100),
            ("Kozhikode", 11.2468, 75.7804),
            ("Mangaluru Central", 12.8634, 74.8427),
        ],
        (75, 140, 235),
        headway_minutes=240,
        route_name="16603 Maveli Express (Kochi ↔ Kozhikode ↔ Mangaluru)",
        departure_minutes_ist=(1170,),
        runs_daily=True,
    )
    add_bidirectional_line(
        "IR",
        "12779-UBL",
        [
            ("KSR Bengaluru", 12.9784, 77.5714),
            ("Hubballi Jn", 15.3647, 75.1240),
            ("Belagavi", 15.8497, 74.4977),
            ("Pune Jn", 18.5289, 73.8745),
        ],
        (430, 125, 360),
        headway_minutes=360,
        route_name="12779 Rani Chennamma Express (Bengaluru ↔ Hubballi ↔ Belagavi)",
        departure_minutes_ist=(1260,),
        runs_daily=True,
    )
    add_bidirectional_line(
        "IR",
        "12760-WGL",
        [
            ("Secunderabad Jn", 17.4344, 78.5013),
            ("Warangal", 17.9689, 79.5941),
            ("Vijayawada Jn", 16.5186, 80.6199),
            ("Nellore", 14.4426, 79.9865),
            ("Chennai Central", 13.0827, 80.2750),
        ],
        (135, 195, 225, 165),
        headway_minutes=360,
        route_name="12760 Charminar Superfast (Hyderabad ↔ Warangal ↔ Nellore ↔ Chennai)",
        departure_minutes_ist=(1095,),
        runs_daily=True,
    )
    add_bidirectional_line(
        "IR",
        "16115-PDY",
        [
            ("Chennai Egmore", 13.0732, 80.2609),
            ("Puducherry", 11.9265, 79.8270),
        ],
        (215,),
        headway_minutes=240,
        route_name="16115 Chennai–Puducherry Express",
        departure_minutes_ist=(420, 1085),
        runs_daily=True,
    )

    # All-India Tier-2 State Roadways Intercity Buses
    add_bidirectional_line(
        "STATE BUS",
        "STATE-UK-DEL",
        [
            ("Delhi Kashmiri Gate ISBT", 28.6675, 77.2282),
            ("Haridwar ST", 29.9457, 78.1642),
            ("Dehradun ISBT", 30.2896, 77.9977),
        ],
        (255, 85),
        headway_minutes=45,
        route_name="UTC Volvo / Express (Delhi ↔ Haridwar ↔ Dehradun)",
    )
    add_bidirectional_line(
        "STATE BUS",
        "STATE-HR-SML",
        [
            ("Delhi Kashmiri Gate ISBT", 28.6675, 77.2282),
            ("Chandigarh ISBT 43", 30.7155, 76.7436),
            ("Shimla ISBT", 31.1048, 77.1520),
        ],
        (295, 210),
        headway_minutes=60,
        route_name="HRTC Himsuta Volvo (Delhi ↔ Chandigarh ↔ Shimla)",
    )
    add_bidirectional_line(
        "STATE BUS",
        "STATE-RJ-JDH",
        [
            ("Jaipur Sindhi Camp ST", 26.9221, 75.7989),
            ("Ajmer ST", 26.4499, 74.6399),
            ("Jodhpur Paota ST", 26.2923, 73.0355),
            ("Bikaner ST", 28.0229, 73.3119),
        ],
        (145, 235, 260),
        headway_minutes=45,
        route_name="RSRTC Express (Jaipur ↔ Jodhpur ↔ Bikaner)",
    )
    add_bidirectional_line(
        "STATE BUS",
        "STATE-RJ-UDZ",
        [
            ("Jaipur Sindhi Camp ST", 26.9221, 75.7989),
            ("Kota Nayapura ST", 25.1972, 75.8442),
            ("Udaipur Udiapole ST", 24.5764, 73.6912),
        ],
        (275, 285),
        headway_minutes=60,
        route_name="RSRTC Deluxe (Jaipur ↔ Kota ↔ Udaipur)",
    )
    add_bidirectional_line(
        "STATE BUS",
        "STATE-UP-GKP",
        [
            ("Lucknow Alambagh ISBT", 26.8124, 80.8994),
            ("Gorakhpur Bus Stand", 26.7570, 83.3770),
        ],
        (315,),
        headway_minutes=45,
        route_name="UPSRTC Janrath AC (Lucknow ↔ Gorakhpur)",
    )
    add_bidirectional_line(
        "MSRTC",
        "MSRTC-MARATHWADA",
        [
            ("Pune Shivajinagar ST", 18.5308, 73.8475),
            ("Aurangabad CBS", 19.8824, 75.3203),
            ("Nanded ST", 19.1538, 77.3130),
        ],
        (285, 310),
        headway_minutes=60,
        route_name="MSRTC Shivshahi (Pune ↔ Aurangabad ↔ Nanded)",
    )
    add_bidirectional_line(
        "MSRTC",
        "MSRTC-VIDARBHA",
        [
            ("Jalgaon CBS", 21.0077, 75.5626),
            ("Akola ST", 20.7002, 77.0082),
            ("Amravati ST", 20.9320, 77.7523),
            ("Nagpur Ganeshpeth ST", 21.1458, 79.0942),
        ],
        (195, 115, 165),
        headway_minutes=60,
        route_name="MSRTC Vidarbha Express (Jalgaon ↔ Akola ↔ Amravati ↔ Nagpur)",
    )
    add_bidirectional_line(
        "STATE BUS",
        "STATE-TN-SOUTH",
        [
            ("Chennai CMBT ST", 13.0694, 80.2054),
            ("Puducherry Bus Stand", 11.9328, 79.8214),
            ("Trichy Central ST", 10.7995, 78.6820),
            ("Madurai Mattuthavani ST", 9.9465, 78.1558),
        ],
        (195, 225, 155),
        headway_minutes=45,
        route_name="SETC TN Ultra Deluxe (Chennai ↔ Puducherry ↔ Trichy ↔ Madurai)",
    )
    add_bidirectional_line(
        "STATE BUS",
        "STATE-KL-NORTH",
        [
            ("Kochi Vyttila Hub", 9.9672, 76.3183),
            ("Thrissur Sakthan ST", 10.5174, 76.2158),
            ("Kozhikode KSRTC ST", 11.2588, 75.7804),
        ],
        (105, 175),
        headway_minutes=30,
        route_name="KSRTC Minnal AC (Kochi ↔ Thrissur ↔ Kozhikode)",
    )
    add_bidirectional_line(
        "STATE BUS",
        "STATE-KA-NORTH",
        [
            ("Bengaluru Majestic ST", 12.9767, 77.5713),
            ("Hubballi Old ST", 15.3519, 75.1376),
            ("Belagavi CBT", 15.8597, 74.5145),
        ],
        (430, 125),
        headway_minutes=45,
        route_name="KSRTC Airavat Club (Bengaluru ↔ Hubballi ↔ Belagavi)",
    )

    # 19. Pan-India State Roadways & City Bus Corridors (GSRTC, RSRTC, UPSRTC, HRTC, KSRTC, APSRTC, TNSTC, WBTC, OSRTC, BSRTC, ASTC, JKSRTC, AMTS, CTU, JCTSL)
    for b_code, b_name in [
        ("GSRTC", "Gujarat State Road Transport Corporation (GSRTC Volvo/Express)"),
        ("RSRTC", "Rajasthan State Road Transport Corporation (RSRTC)"),
        ("UPSRTC", "Uttar Pradesh State Road Transport (UPSRTC Janrath/Volvo)"),
        ("HRTC", "Himachal Road Transport Corporation (HRTC Himsuta)"),
        ("KSRTC", "Karnataka & Kerala State Road Transport (KSRTC Airavat/Minnal)"),
        ("APSRTC", "Andhra Pradesh State Road Transport (APSRTC Amaravati/Garuda)"),
        ("TNSTC", "Tamil Nadu State Express Transport (TNSTC / SETC)"),
        ("WBTC", "West Bengal Transport Corporation (WBTC AC/Volvo)"),
        ("OSRTC", "Odisha State Road Transport Corporation (OSRTC)"),
        ("BSRTC", "Bihar State Road Transport Corporation (BSRTC)"),
        ("ASTC", "Assam State Transport Corporation (ASTC)"),
        ("JKSRTC", "Jammu & Kashmir Road Transport Corporation (JKSRTC)"),
        ("AMTS", "Ahmedabad BRTS & AMTS City Bus"),
        ("CTU", "Chandigarh Transport Undertaking (CTU AC)"),
        ("JCTSL", "Jaipur City Transport Services (JCTSL)"),
    ]:
        if b_code not in store.operators:
            store.operators[b_code] = OperatorRecord(
                id=deterministic_uuid(f"op:{b_code}"),
                code=b_code,
                name=b_name,
                status="active",
                live_gps_available=False,
                last_feed_sync_at=now - timedelta(minutes=1),
            )

    # Metro & Capital City Bus Networks (Ahmedabad, Kolkata, Chandigarh, Jaipur, Delhi Airport/Outer, Bengaluru Airport, Hyderabad Pushpak, Chennai OMR)
    add_bidirectional_line(
        "AMTS",
        "BRTS-R1",
        [
            ("Lal Darwaza AMTS ST", 23.0225, 72.5801),
            ("Kalupur Railway Bus Stand", 23.0273, 72.6009),
            ("Nehrunagar BRTS", 23.0235, 72.5446),
            ("Iskcon Cross Road BRTS", 23.0279, 72.5067),
            ("Bopal Approach ST", 23.0338, 72.4631),
        ],
        (10, 18, 14, 15),
        headway_minutes=8,
        route_name="Ahmedabad Janmarg BRTS R1 (Kalupur ↔ Iskcon ↔ Bopal)",
    )
    add_bidirectional_line(
        "WBTC",
        "WBTC-AC9",
        [
            ("Howrah Bus Terminus", 22.5839, 88.3426),
            ("Esplanade Bus Stand", 22.5646, 88.3522),
            ("Ultadanga Bus Stand", 22.5944, 88.3879),
            ("Salt Lake Karunamoyee ST", 22.5833, 88.4198),
            ("Newtown Bus Stand", 22.5867, 88.4748),
        ],
        (14, 18, 12, 16),
        headway_minutes=12,
        route_name="WBTC Volvo AC-9 (Howrah ↔ Esplanade ↔ Salt Lake ↔ Newtown)",
    )
    add_bidirectional_line(
        "CTU",
        "CTU-AC-1",
        [
            ("Chandigarh ISBT 17", 30.7398, 76.7821),
            ("PGIMER Bus Stop", 30.7649, 76.7751),
            ("Sector 22 Market ST", 30.7317, 76.7736),
            ("Chandigarh ISBT 43", 30.7155, 76.7436),
            ("Zirakpur Bus Stand", 30.6425, 76.8173),
        ],
        (12, 10, 12, 18),
        headway_minutes=10,
        route_name="CTU Electric AC-1 (ISBT 17 ↔ PGIMER ↔ ISBT 43 ↔ Zirakpur)",
    )
    add_bidirectional_line(
        "JCTSL",
        "JCTSL-AC2",
        [
            ("Jaipur Sindhi Camp ST", 26.9221, 75.7989),
            ("Ajmeri Gate Bus Stop", 26.9154, 75.8189),
            ("Tonk Phatak ST", 26.8768, 75.7995),
            ("Malviya Nagar JCTSL", 26.8549, 75.8243),
            ("Sanganer Airport ST", 26.8242, 75.8122),
        ],
        (10, 14, 12, 14),
        headway_minutes=12,
        route_name="JCTSL AC-2 Low Floor (Sindhi Camp ↔ Tonk Rd ↔ Airport)",
    )
    add_bidirectional_line(
        "DTC",
        "DTC-OMS",
        [
            ("Delhi Kashmiri Gate ISBT", 28.6675, 77.2282),
            ("Anand Vihar ISBT", 28.6469, 77.3160),
            ("AIIMS Bus Stop", 28.5672, 77.2100),
            ("Dhaula Kuan Bus Stand", 28.5919, 77.1616),
            ("Gurugram IFFCO Chowk ST", 28.4774, 77.0725),
        ],
        (24, 28, 16, 24),
        headway_minutes=15,
        route_name="DTC AC Outer Mudrika (ISBT ↔ Anand Vihar ↔ AIIMS ↔ Gurugram)",
    )
    add_bidirectional_line(
        "BMTC",
        "BMTC-KIA9",
        [
            ("Bengaluru Majestic ST", 12.9767, 77.5713),
            ("Mekhri Circle ST", 13.0125, 77.5837),
            ("Hebbal Bus Stand", 13.0354, 77.5988),
            ("Yelahanka ST", 13.1007, 77.5963),
            ("Kempegowda Int'l Airport (KIA)", 13.1986, 77.7066),
        ],
        (16, 12, 14, 28),
        headway_minutes=15,
        route_name="BMTC Vayu Vajra KIA-9 (Majestic ↔ Hebbal ↔ Bengaluru Airport)",
    )
    add_bidirectional_line(
        "TSRTC",
        "TSRTC-PUSHPAK",
        [
            ("Hyderabad MGBS Bus Stand", 17.3782, 78.4810),
            ("Jubilee Hills Check Post ST", 17.4285, 78.4150),
            ("Gachibowli Bus Stand", 17.4401, 78.3489),
            ("Shamshabad RGI Airport ST", 17.2403, 78.4294),
        ],
        (24, 18, 28),
        headway_minutes=20,
        route_name="TSRTC Pushpak AC Airport Liner (MGBS ↔ Gachibowli ↔ RGIA)",
    )
    add_bidirectional_line(
        "MTC",
        "MTC-AC-570",
        [
            ("Chennai CMBT ST", 13.0694, 80.2054),
            ("Guindy Bus Stand", 13.0094, 80.2132),
            ("Adyar Bus Depot", 13.0012, 80.2565),
            ("Sholinganallur OMR ST", 12.9010, 80.2279),
        ],
        (22, 16, 28),
        headway_minutes=15,
        route_name="MTC AC-570 (Koyambedu CMBT ↔ Guindy ↔ Adyar ↔ OMR)",
    )

    # Pan-India State Roadways Express & Volvo Corridors
    add_bidirectional_line(
        "MSRTC",
        "MSRTC-GOA-EXP",
        [
            ("Mumbai Central ST", 18.9696, 72.8193),
            ("Panvel ST", 18.9894, 73.1204),
            ("Chiplun ST", 17.5323, 73.5177),
            ("Kudal ST", 16.0135, 73.6889),
            ("Panaji Kadamba ST (Goa)", 15.4926, 73.8380),
        ],
        (80, 225, 195, 110),
        headway_minutes=90,
        route_name="MSRTC Shivshahi AC (Mumbai ↔ Chiplun ↔ Panaji Goa)",
    )
    add_bidirectional_line(
        "MSRTC",
        "MSRTC-BLR-EXP",
        [
            ("Pune Swargate ST", 18.5018, 73.8636),
            ("Kolhapur ST", 16.7050, 74.2433),
            ("Belagavi CBT", 15.8597, 74.5145),
            ("Hubballi Old ST", 15.3519, 75.1376),
            ("Bengaluru Majestic ST", 12.9767, 77.5713),
        ],
        (240, 125, 115, 420),
        headway_minutes=60,
        route_name="MSRTC–KSRTC Interstate Volvo (Pune ↔ Kolhapur ↔ Bengaluru)",
    )
    add_bidirectional_line(
        "GSRTC",
        "GSRTC-GJ-EXP",
        [
            ("Ahmedabad Gita Mandir ST", 23.0124, 72.5912),
            ("Vadodara Central ST", 22.3106, 73.1812),
            ("Bharuch Bus Stand", 21.7051, 72.9959),
            ("Surat Central ST", 21.2049, 72.8407),
            ("Vapi GSRTC ST", 20.3893, 72.9106),
            ("Borivali Nanavati Bus Stand", 19.2290, 72.8567),
        ],
        (135, 95, 85, 130, 195),
        headway_minutes=30,
        route_name="GSRTC Volvo AC (Ahmedabad ↔ Vadodara ↔ Surat ↔ Mumbai)",
    )
    add_bidirectional_line(
        "GSRTC",
        "GSRTC-SAURASHTRA",
        [
            ("Ahmedabad Gita Mandir ST", 23.0124, 72.5912),
            ("Rajkot Central ST", 22.2973, 70.8022),
            ("Jamnagar GSRTC ST", 22.4707, 70.0577),
            ("Dwarka Bus Stand", 22.2442, 68.9685),
        ],
        (255, 115, 165),
        headway_minutes=45,
        route_name="GSRTC Saurashtra Express (Ahmedabad ↔ Rajkot ↔ Dwarka)",
    )
    add_bidirectional_line(
        "RSRTC",
        "RSRTC-DEL-JP",
        [
            ("Delhi Bikaner House ST", 28.6105, 77.2295),
            ("Gurugram IFFCO Chowk ST", 28.4774, 77.0725),
            ("Jaipur Sindhi Camp ST", 26.9221, 75.7989),
            ("Ajmer ST", 26.4499, 74.6399),
        ],
        (45, 270, 135),
        headway_minutes=30,
        route_name="RSRTC Goldline Volvo AC (Delhi ↔ Jaipur ↔ Ajmer)",
    )
    add_bidirectional_line(
        "UPSRTC",
        "UPSRTC-LKO-EXP",
        [
            ("Delhi Anand Vihar ISBT", 28.6469, 77.3160),
            ("Agra ISBT", 27.2156, 77.9684),
            ("Kanpur Jhakarkati ISBT", 26.4446, 80.3264),
            ("Lucknow Alambagh ISBT", 26.8124, 80.8994),
        ],
        (210, 260, 105),
        headway_minutes=40,
        route_name="UPSRTC Janrath Volvo (Delhi ↔ Agra ↔ Kanpur ↔ Lucknow)",
    )
    add_bidirectional_line(
        "UPSRTC",
        "UPSRTC-BSB",
        [
            ("Lucknow Alambagh ISBT", 26.8124, 80.8994),
            ("Ayodhya Dham ST", 26.7922, 82.1998),
            ("Prayagraj Civil Lines ST", 25.4484, 81.8344),
            ("Varanasi Cantt ISBT", 25.3274, 82.9866),
        ],
        (165, 185, 155),
        headway_minutes=45,
        route_name="UPSRTC AC Shatabdi (Lucknow ↔ Ayodhya ↔ Prayagraj ↔ Varanasi)",
    )
    add_bidirectional_line(
        "HRTC",
        "HRTC-MANALI",
        [
            ("Delhi Kashmiri Gate ISBT", 28.6675, 77.2282),
            ("Chandigarh ISBT 43", 30.7155, 76.7436),
            ("Mandi ISBT", 31.7088, 76.9320),
            ("Kullu Bus Stand", 31.9579, 77.1095),
            ("Manali ISBT", 32.2396, 77.1887),
        ],
        (275, 225, 120, 85),
        headway_minutes=60,
        route_name="HRTC Himsuta Volvo AC (Delhi ↔ Chandigarh ↔ Kullu ↔ Manali)",
    )
    add_bidirectional_line(
        "KSRTC",
        "KSRTC-MYS",
        [
            ("Bengaluru Majestic ST", 12.9767, 77.5713),
            ("Bengaluru Satellite ST", 12.9535, 77.5439),
            ("Mandya Bus Stand", 12.5218, 76.8951),
            ("Mysuru Suburb Bus Stand", 12.3106, 76.6524),
        ],
        (20, 105, 60),
        headway_minutes=15,
        route_name="KSRTC Airavat / Flybus (Bengaluru ↔ Mandya ↔ Mysuru)",
    )
    add_bidirectional_line(
        "KSRTC",
        "KSRTC-TVM",
        [
            ("Kochi Vyttila Hub", 9.9672, 76.3183),
            ("Alappuzha KSRTC ST", 9.4981, 76.3388),
            ("Kollam KSRTC ST", 8.8932, 76.6141),
            ("Thiruvananthapuram Thampanoor ST", 8.4875, 76.9525),
        ],
        (95, 125, 115),
        headway_minutes=30,
        route_name="KSRTC Swift Garuda AC (Kochi ↔ Alappuzha ↔ Trivandrum)",
    )
    add_bidirectional_line(
        "APSRTC",
        "APSRTC-VIZAG",
        [
            ("Hyderabad MGBS Bus Stand", 17.3782, 78.4810),
            ("Suryapet Bus Stand", 17.1394, 79.6239),
            ("Vijayawada PNBS Bus Stand", 16.5105, 80.6177),
            ("Rajahmundry RTC ST", 17.0005, 81.8040),
            ("Visakhapatnam Dwaraka ST", 17.7289, 83.3069),
        ],
        (165, 165, 195, 225),
        headway_minutes=45,
        route_name="APSRTC Amaravati Volvo AC (Hyderabad ↔ Vijayawada ↔ Vizag)",
    )
    add_bidirectional_line(
        "APSRTC",
        "APSRTC-TPTY",
        [
            ("Chennai CMBT ST", 13.0694, 80.2054),
            ("Tirupati Central ST", 13.6288, 79.4192),
            ("Nellore APSRTC ST", 14.4426, 79.9865),
            ("Vijayawada PNBS Bus Stand", 16.5105, 80.6177),
        ],
        (195, 155, 295),
        headway_minutes=30,
        route_name="APSRTC Garuda Express (Chennai ↔ Tirupati ↔ Vijayawada)",
    )
    add_bidirectional_line(
        "TNSTC",
        "TNSTC-CBE",
        [
            ("Chennai CMBT ST", 13.0694, 80.2054),
            ("Vellore New ST", 12.9317, 79.1380),
            ("Salem New Bus Stand", 11.6744, 78.1419),
            ("Erode Central ST", 11.3410, 77.7172),
            ("Coimbatore Gandhipuram CBS", 11.0168, 76.9674),
        ],
        (170, 210, 85, 115),
        headway_minutes=40,
        route_name="TNSTC / SETC AC (Chennai ↔ Vellore ↔ Salem ↔ Coimbatore)",
    )
    add_bidirectional_line(
        "OSRTC",
        "OSRTC-PURI",
        [
            ("Esplanade Bus Stand", 22.5646, 88.3522),
            ("Balasore ST", 21.4942, 86.9317),
            ("Cuttack Badambadi ST", 20.4602, 85.8878),
            ("Bhubaneswar Baramunda ISBT", 20.2753, 85.7995),
            ("Puri Bus Stand", 19.8135, 85.8312),
        ],
        (240, 195, 45, 75),
        headway_minutes=60,
        route_name="OSRTC Volvo / Royal Cruiser (Kolkata ↔ Cuttack ↔ Bhubaneswar ↔ Puri)",
    )
    add_bidirectional_line(
        "BSRTC",
        "BSRTC-RNC",
        [
            ("Patna Mithapur ISBT", 25.5882, 85.1342),
            ("Gaya Bus Stand", 24.7914, 85.0002),
            ("Hazaribagh ST", 23.9925, 85.3637),
            ("Ranchi Khadgara ST", 23.3646, 85.3441),
        ],
        (135, 165, 120),
        headway_minutes=45,
        route_name="BSRTC Pink / Express AC (Patna ↔ Gaya ↔ Hazaribagh ↔ Ranchi)",
    )
    add_bidirectional_line(
        "WBTC",
        "WBTC-SGUJ",
        [
            ("Esplanade Bus Stand", 22.5646, 88.3522),
            ("Malda NBSTC ST", 25.0096, 88.1411),
            ("Siliguri Tenzing Norgay ST", 26.7156, 88.4265),
        ],
        (375, 295),
        headway_minutes=60,
        route_name="WBTC–NBSTC Rocket Volvo (Kolkata ↔ Malda ↔ Siliguri)",
    )
    add_bidirectional_line(
        "ASTC",
        "ASTC-NE",
        [
            ("Guwahati Paltan Bazar ASTC", 26.1818, 91.7510),
            ("Shillong Police Bazar ST", 25.5788, 91.8933),
            ("Silchar ISBT", 24.8333, 92.7789),
        ],
        (180, 290),
        headway_minutes=60,
        route_name="ASTC Volvo Express (Guwahati ↔ Shillong ↔ Silchar)",
    )
    add_bidirectional_line(
        "JKSRTC",
        "JKSRTC-LEH",
        [
            ("Jammu General Bus Stand", 32.7357, 74.8691),
            ("Srinagar Lal Chowk ST", 34.0725, 74.8075),
            ("Kargil Bus Stand", 34.5539, 76.1349),
            ("Leh Main Bus Stand", 34.1526, 77.5771),
        ],
        (420, 315, 295),
        headway_minutes=90,
        route_name="JKSRTC Highway Deluxe (Jammu ↔ Srinagar ↔ Kargil ↔ Leh)",
    )

    # 20. Major Mumbai Suburban & Pan-India City Bus Hubs (BEST, TMT, PMPML, BMTC, DTC, TGSRTC, MTC)
    for b_code, b_name in [
        ("BEST", "BEST Undertaking (Brihanmumbai City Bus)"),
        ("TMT", "Thane Municipal Transport (TMT)"),
        ("PMPML", "Pune Mahanagar Parivahan Mahamandal Ltd (PMPML)"),
        ("BMTC", "Bengaluru Metropolitan Transport Corporation (BMTC)"),
        ("DTC", "Delhi Transport Corporation & Cluster Bus"),
        ("TGSRTC", "Telangana State Road Transport City Bus (TGSRTC)"),
        ("MTC", "Metropolitan Transport Corporation Chennai (MTC)"),
    ]:
        if b_code not in store.operators:
            store.operators[b_code] = OperatorRecord(
                id=deterministic_uuid(f"op:{b_code}"),
                code=b_code,
                name=b_name,
                status="active",
                live_gps_available=False,
                last_feed_sync_at=now - timedelta(minutes=1),
            )

    # Mumbai Western Suburban Bus Arterial (Dahisar ↔ Borivali ↔ Kandivali ↔ Andheri ↔ Juhu ↔ Bandra ↔ Worli ↔ Dadar W)
    add_bidirectional_line(
        "BEST",
        "BEST-W1",
        [
            ("Dahisar Check Naka Bus Stn", 19.2564, 72.8639),
            ("Borivali E Bus Depot", 19.2292, 72.8588),
            ("Kandivali W Bus Stn", 19.2054, 72.8456),
            ("Goregaon Oshiwara Depot", 19.1528, 72.8384),
            ("Lokhandwala Complex Bus Stn", 19.1436, 72.8266),
            ("Juhu Tara Rd Bus Stop", 19.1045, 72.8264),
            ("Santacruz W Bus Depot", 19.0825, 72.8371),
            ("Bandra Reclamation Bus Stn", 19.0488, 72.8268),
            ("Dadar W Kabutar Khana", 19.0199, 72.8414),
            ("Worli Depot BEST", 19.0074, 72.8165),
        ],
        (10, 9, 14, 7, 13, 8, 12, 12, 9),
        headway_minutes=12,
        route_name="BEST AC-202 / 83 Ltd (Dahisar ↔ Bandra ↔ Worli)",
    )
    # Mumbai Eastern & Cross-Suburban Bus Arterial (Mulund ↔ Bhandup ↔ Vikhroli ↔ Saki Naka ↔ Marol ↔ Matunga ↔ Parel ↔ Wadala ↔ Chembur)
    add_bidirectional_line(
        "BEST",
        "BEST-E1",
        [
            ("Mulund W Check Naka Bus Stn", 19.1797, 72.9482),
            ("Bhandup Station W Bus Stn", 19.1435, 72.9371),
            ("Vikhroli Bus Depot", 19.1112, 72.9278),
            ("Saki Naka Bus Stop", 19.1041, 72.8878),
            ("Marol Naka Bus Depot", 19.1194, 72.8825),
            ("Chembur Naka Bus Stn", 19.0545, 72.8994),
            ("Wadala Truck Terminal / Depot", 19.0185, 72.8681),
            ("Parel ST Bus Depot", 19.0005, 72.8419),
            ("Matunga Circle Bus Stop", 19.0273, 72.8529),
            ("Dharavi Depot Bus Stn", 19.0419, 72.8551),
        ],
        (12, 11, 14, 7, 16, 13, 9, 10, 8),
        headway_minutes=14,
        route_name="BEST 302 / 398 Ltd (Mulund ↔ Vikhroli ↔ Saki Naka ↔ Parel)",
    )
    # Pune PMPML Core City & IT Corridors
    add_bidirectional_line(
        "PMPML",
        "PMPML-P1",
        [
            ("Wakad Hinjewadi Ph1", 18.5913, 73.7389),
            ("Kothrud Depot PMPML", 18.5074, 73.8077),
            ("Swargate PMPML Bus Stn", 18.5018, 73.8636),
            ("Hadapsar Gadital Bus Stn", 18.5089, 73.9260),
        ],
        (24, 16, 22),
        headway_minutes=12,
        route_name="PMPML BRTS Metro Feeder (Wakad ↔ Kothrud ↔ Swargate ↔ Hadapsar)",
    )
    # Bengaluru BMTC Vajra / City Hubs
    add_bidirectional_line(
        "BMTC",
        "BMTC-B1",
        [
            ("Bengaluru Majestic ST", 12.9767, 77.5713),
            ("Koramangala Water Tank BMTC", 12.9344, 77.6244),
            ("HSR Layout BDA BMTC", 12.9121, 77.6446),
            ("Electronic City Wipro BMTC", 12.8452, 77.6602),
            ("Banashankari TTMC BMTC", 12.9255, 77.5468),
        ],
        (18, 12, 22, 26),
        headway_minutes=12,
        route_name="BMTC Vajra AC 356/500 (Majestic ↔ Koramangala ↔ HSR ↔ Electronic City)",
    )
    # Delhi DTC Neighborhood Hubs
    add_bidirectional_line(
        "DTC",
        "DTC-D1",
        [
            ("Rohini Sector 18 DTC", 28.7383, 77.1417),
            ("Karol Bagh Terminal DTC", 28.6519, 77.1905),
            ("Lajpat Nagar DTC Bus Stn", 28.5677, 77.2433),
            ("Saket J-Block DTC Bus Stn", 28.5245, 77.2066),
        ],
        (28, 22, 16),
        headway_minutes=14,
        route_name="DTC Electric AC Low-Floor (Rohini ↔ Karol Bagh ↔ Lajpat Nagar ↔ Saket)",
    )
    # Hyderabad TGSRTC City Bus Hubs
    add_bidirectional_line(
        "TGSRTC",
        "TGSRTC-H1",
        [
            ("Kukatpally JNTU Bus Stn", 17.4933, 78.3914),
            ("Madhapur Hi-Tech Bus Stn", 17.4486, 78.3908),
            ("Banjara Hills Rd 1 Bus Stn", 17.4156, 78.4347),
            ("Secunderabad Rathifile Bus Stn", 17.4344, 78.5013),
        ],
        (16, 18, 22),
        headway_minutes=15,
        route_name="TGSRTC Metro Express (Kukatpally ↔ Madhapur ↔ Banjara Hills ↔ Secunderabad)",
    )
    # Chennai MTC Neighborhood Hubs
    add_bidirectional_line(
        "MTC",
        "MTC-C1",
        [
            ("Anna Nagar West MTC Depot", 13.0891, 80.2095),
            ("T Nagar Panagal Park MTC", 13.0418, 80.2341),
            ("Velachery Vijayanagar MTC", 12.9792, 80.2214),
        ],
        (22, 24),
        headway_minutes=15,
        route_name="MTC AC Volvo (Anna Nagar ↔ T Nagar ↔ Velachery)",
    )

    # 21. Extended All-India Rail (Konkan / Trunk Express), Metro & Tier-2 City Bus Corridors
    for op_code, op_name in [
        ("AICTSL", "Indore Atal City Transport Services (iBus BRTS)"),
        ("CITILINC", "Nashik Citilinc City Bus"),
        ("NMPL", "Nagpur Aapli Bus (NMPL)"),
        ("SITILINK", "Surat Sitilink BRTS & City Bus"),
        ("BCLL", "Bhopal City Link Limited (MyBus BRTS)"),
        ("LCTSL", "Lucknow City Transport Services (LCTSL)"),
        ("TGSRTC", "Telangana State Road Transport Corporation"),
    ]:
        if op_code not in store.operators:
            store.operators[op_code] = OperatorRecord(
                id=deterministic_uuid(f"op:{op_code}"),
                code=op_code,
                name=op_name,
                status="active",
                live_gps_available=False,
                last_feed_sync_at=now - timedelta(minutes=1),
            )

    # Tier-1 & Tier-2 City Bus Corridors (Indore, Nashik, Nagpur, Surat, Bhopal, Lucknow, Ahmedabad, Chandigarh, Jaipur, Kolkata, Kochi)
    add_bidirectional_line(
        "AICTSL",
        "AICTSL-IBUS",
        [
            ("Dewas Naka iBus BRTS", 22.7720, 75.9026),
            ("Vijay Nagar Square iBus", 22.7533, 75.8937),
            ("Indore Railway Stn iBus", 22.7177, 75.8685),
            ("Rajwada Bus Stop", 22.7186, 75.8544),
            ("Bhawarkuan iBus BRTS", 22.6902, 75.8655),
        ],
        (10, 14, 7, 12),
        headway_minutes=8,
        route_name="Indore iBus BRTS Corridor (Dewas Naka ↔ Vijay Nagar ↔ Rajwada ↔ Bhawarkuan)",
    )
    add_bidirectional_line(
        "CITILINC",
        "CITILINC-101",
        [
            ("Nashik Road Railway Stn ST", 19.9479, 73.8414),
            ("Dwarka Circle Citilinc", 19.9922, 73.7979),
            ("CBS Nashik Citilinc", 20.0024, 73.7824),
            ("Panchavati Nimani ST", 20.0110, 73.7924),
            ("Satpur MIDC Bus Stn", 20.0063, 73.7290),
        ],
        (18, 9, 8, 18),
        headway_minutes=12,
        route_name="Nashik Citilinc AC (Nashik Rd ↔ CBS ↔ Panchavati ↔ Satpur)",
    )
    add_bidirectional_line(
        "NMPL",
        "NMPL-1",
        [
            ("Sitabuldi Morbhavan Bus Stn", 21.1434, 79.0806),
            ("Dharampeth Shankar Nagar Bus Stn", 21.1391, 79.0593),
            ("Nagpur Airport Bus Stn", 21.0922, 79.0472),
            ("MIHAN Khapri Terminal", 21.0616, 79.0427),
        ],
        (10, 16, 12),
        headway_minutes=15,
        route_name="Nagpur Aapli Bus EV (Sitabuldi ↔ Airport ↔ MIHAN)",
    )
    add_bidirectional_line(
        "SITILINK",
        "SITILINK-B1",
        [
            ("Surat Railway Station BRTS", 21.2054, 72.8408),
            ("Athwa Gate Sitilink", 21.1820, 72.8116),
            ("Adajan Gam BRTS", 21.1992, 72.7932),
            ("Vesu VIP Road BRTS", 21.1418, 72.7709),
        ],
        (14, 12, 18),
        headway_minutes=10,
        route_name="Surat Sitilink BRTS (Railway Stn ↔ Athwa ↔ Adajan ↔ Vesu)",
    )
    add_bidirectional_line(
        "BCLL",
        "BCLL-SR1",
        [
            ("Bairagarh Sant Hirdaram ST", 23.2683, 77.3396),
            ("New Market TT Nagar BCLL", 23.2356, 77.4004),
            ("MP Nagar Zone 1 BCLL", 23.2332, 77.4343),
            ("Rani Kamlapati Stn BRTS", 23.2217, 77.4388),
        ],
        (20, 12, 8),
        headway_minutes=12,
        route_name="Bhopal BCLL Red Line (Bairagarh ↔ New Market ↔ MP Nagar ↔ Rani Kamlapati)",
    )
    add_bidirectional_line(
        "LCTSL",
        "LCTSL-101",
        [
            ("Alambagh ISBT Bus Stn", 26.8147, 80.8962),
            ("Charbagh Railway Stn Bus", 26.8317, 80.9191),
            ("Hazratganj GPO Bus Stn", 26.8467, 80.9462),
            ("Gomti Nagar Vibhuti Khand", 26.8617, 81.0067),
        ],
        (10, 12, 20),
        headway_minutes=12,
        route_name="Lucknow City AC Bus (Alambagh ↔ Charbagh ↔ Hazratganj ↔ Gomti Nagar)",
    )
    add_bidirectional_line(
        "AMTS",
        "AMTS-BRTS",
        [
            ("Naroda Gam Janmarg BRTS", 23.0686, 72.6536),
            ("Kalupur Railway Stn BRTS", 23.0268, 72.6009),
            ("Lal Darwaja AMTS Terminus", 23.0247, 72.5806),
            ("Paldi AMTS BRTS", 23.0120, 72.5624),
            ("Satellite Shivranjani BRTS", 23.0247, 72.5318),
        ],
        (18, 8, 9, 12),
        headway_minutes=10,
        route_name="Ahmedabad Janmarg BRTS / AMTS (Naroda ↔ Kalupur ↔ Lal Darwaja ↔ Satellite)",
    )
    add_bidirectional_line(
        "CTU",
        "CTU-201",
        [
            ("Chandigarh Sector 17 ISBT", 30.7398, 76.7827),
            ("Chandigarh Sector 43 ISBT", 30.7159, 76.7438),
            ("Mohali Phase 7 CTU", 30.7046, 76.7179),
            ("Panchkula Bus Stand CTU", 30.6942, 76.8606),
        ],
        (15, 12, 28),
        headway_minutes=12,
        route_name="CTU AC Electric City Bus (Sec 17 ↔ Sec 43 ↔ Mohali ↔ Panchkula)",
    )
    add_bidirectional_line(
        "JCTSL",
        "JCTSL-AC1",
        [
            ("Sindhi Camp JCTSL Bus Stn", 26.9221, 75.7980),
            ("Badi Chaupar JCTSL", 26.9234, 75.8267),
            ("Malviya Nagar Gaurav Tower", 26.8549, 75.8053),
            ("Mansarovar Metro JCTSL", 26.8794, 75.7501),
        ],
        (12, 22, 18),
        headway_minutes=15,
        route_name="Jaipur JCTSL AC Low-Floor (Sindhi Camp ↔ Badi Chaupar ↔ Malviya Nagar ↔ Mansarovar)",
    )
    add_bidirectional_line(
        "WBTC",
        "WBTC-AC12",
        [
            ("Howrah Maidan WBTC Terminus", 22.5825, 88.3388),
            ("Esplanade Bus Stand", 22.5646, 88.3522),
            ("Park Street WBTC Bus Stop", 22.5535, 88.3507),
            ("Salt Lake Sec-V WBTC Hub", 22.5735, 88.4331),
        ],
        (12, 10, 26),
        headway_minutes=12,
        route_name="Kolkata WBTC AC Volvo (Howrah ↔ Esplanade ↔ Park Street ↔ Salt Lake Sec-V)",
    )
    add_bidirectional_line(
        "KSRTC",
        "KSRTC-KOCHI-C1",
        [
            ("Aluva KSRTC Bus Stn", 10.1076, 76.3516),
            ("Edappally Lulu Mall Bus Stop", 10.0261, 76.3125),
            ("Ernakulam MG Road Bus Stn", 9.9746, 76.2833),
            ("Kochi Vyttila Hub", 9.9672, 76.3183),
        ],
        (22, 16, 12),
        headway_minutes=12,
        route_name="Kochi Low-Floor AC City Bus (Aluva ↔ Edappally ↔ MG Road ↔ Vyttila)",
    )

    # Major Missing Pan-India Rail Corridors (Konkan Railway, Howrah-Mumbai Mail, Netravati Kerala Exp, Karnataka Exp) + City Metros
    add_bidirectional_line(
        "IR",
        "20101-KONKAN-VB",
        [
            ("CSMT Express", 18.9398, 72.8355),
            ("Thane Express", 19.1860, 72.9759),
            ("Panvel Express", 18.9894, 73.1204),
            ("Chiplun Express", 17.5323, 73.5177),
            ("Ratnagiri Express", 16.9902, 73.3120),
            ("Kudal Express", 16.0124, 73.6869),
            ("Madgaon (Goa)", 15.2720, 73.9581),
        ],
        (35, 35, 165, 95, 125, 95),
        headway_minutes=240,
        route_name="20101 CSMT – Madgaon (Goa) Vande Bharat / Konkan Express",
        departure_minutes_ist=(325, 420, 945, 1380),
    )
    add_bidirectional_line(
        "IR",
        "12809-HWH-MAIL",
        [
            ("CSMT Express", 18.9398, 72.8355),
            ("Kalyan Jn Express", 19.2351, 73.1305),
            ("Nashik Road Express", 19.9479, 73.8414),
            ("Nagpur Jn", 21.1498, 79.0882),
            ("Raipur Jn", 21.2568, 81.6296),
            ("Bilaspur Jn", 22.0797, 82.1409),
            ("Tatanagar Jn", 22.7695, 86.2102),
            ("Howrah Jn (Kolkata)", 22.5839, 88.3426),
        ],
        (55, 165, 520, 250, 95, 380, 235),
        headway_minutes=360,
        route_name="12809 CSMT Mumbai – Nagpur – Bilaspur – Howrah Mail SF",
        departure_minutes_ist=(490, 1270),
    )
    add_bidirectional_line(
        "IR",
        "16345-NETRAVATI",
        [
            ("Mumbai LTT Express", 19.0695, 72.8914),
            ("Panvel Express", 18.9894, 73.1204),
            ("Ratnagiri Express", 16.9902, 73.3120),
            ("Madgaon (Goa)", 15.2720, 73.9581),
            ("Mangaluru Jn", 12.8615, 74.8832),
            ("Kozhikode Calicut", 11.2471, 75.7804),
            ("Ernakulam Jn (Kochi)", 9.9690, 76.2909),
            ("Thiruvananthapuram Central", 8.4875, 76.9525),
        ],
        (55, 255, 200, 290, 195, 185, 225),
        headway_minutes=360,
        route_name="16345 Netravati Express (Mumbai LTT ↔ Goa ↔ Mangaluru ↔ Kochi ↔ Trivandrum)",
        departure_minutes_ist=(700,),
    )
    add_bidirectional_line(
        "IR",
        "12627-KARNATAKA",
        [
            ("New Delhi", 28.6429, 77.2191),
            ("Agra Cantt", 27.1583, 77.9894),
            ("Bhopal Jn", 23.2683, 77.4126),
            ("Solapur Jn", 17.6599, 75.9064),
            ("Bengaluru City", 12.9781, 77.5697),
        ],
        (165, 370, 610, 620),
        headway_minutes=360,
        route_name="12627 Karnataka SF Express (New Delhi ↔ Bhopal ↔ Solapur ↔ Bengaluru)",
        departure_minutes_ist=(1220,),
    )
    add_bidirectional_line(
        "METRO",
        "PUNE-METRO-AQUA",
        [
            ("Vanaz Metro", 18.5105, 73.8079),
            ("Deccan Gymkhana Metro", 18.5158, 73.8415),
            ("Civil Court Interchange Metro", 18.5314, 73.8548),
            ("Pune Railway Stn Metro", 18.5289, 73.8745),
            ("Ramwadi Metro", 18.5529, 73.9163),
        ],
        (8, 5, 4, 11),
        headway_minutes=7,
        route_name="Pune Metro Aqua Line (Vanaz ↔ Civil Court ↔ Pune Station ↔ Ramwadi)",
    )
    add_bidirectional_line(
        "METRO",
        "AHM-METRO-BLUE",
        [
            ("Thaltej Gam Metro", 23.0496, 72.5015),
            ("Old High Court Metro", 23.0389, 72.5675),
            ("Kalupur Railway Metro", 23.0268, 72.6009),
            ("Vastral Gam Metro", 22.9997, 72.6626),
        ],
        (14, 7, 15),
        headway_minutes=10,
        route_name="Ahmedabad Metro East–West Corridor (Thaltej ↔ Old High Court ↔ Kalupur ↔ Vastral)",
    )
    add_bidirectional_line(
        "METRO",
        "KOCHI-METRO-1",
        [
            ("Aluva Metro", 10.1098, 76.3496),
            ("Edappally Metro", 10.0253, 76.3087),
            ("MG Road Kochi Metro", 9.9746, 76.2833),
            ("Vyttila Metro", 9.9672, 76.3183),
            ("Tripunithura Terminal Metro", 9.9486, 76.3490),
        ],
        (16, 12, 8, 9),
        headway_minutes=8,
        route_name="Kochi Metro Line 1 (Aluva ↔ Edappally ↔ MG Road ↔ Vyttila ↔ Tripunithura)",
    )
