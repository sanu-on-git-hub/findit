from datetime import datetime, timedelta, timezone

from app.repositories.transit_repository import TransitRepository, build_mumbai_seed_store
from app.schemas.common import Coordinate, NamedCoordinate
from app.schemas.transit import JourneyPlanRequest
from app.services.arrival_engine import ArrivalEngine
from app.services.mumbai_rail_service import inject_mumbai_rail_and_metro_network
from app.services.route_engine import RouteEngine


def test_mumbai_rail_and_metro_direct_and_interchange_routes() -> None:
    fixed_now = datetime(2026, 11, 28, 4, 30, 0, tzinfo=timezone.utc)  # 10:00 AM IST
    store = build_mumbai_seed_store(now_utc=fixed_now)
    inject_mumbai_rail_and_metro_network(store, now_utc=fixed_now)
    store.rebuild_indexes()

    repo = TransitRepository(store=store)
    arrival = ArrivalEngine(repo)
    planner = RouteEngine(repo, arrival)

    # 1. Direct Western Railway Local Train: Andheri -> Dadar West
    wr_plan = planner.plan_journeys(
        JourneyPlanRequest(
            origin=Coordinate(lat=19.1197, lng=72.8464),
            destination=NamedCoordinate(lat=19.0180, lng=72.8432, name="Dadar West"),
            operator_codes=["WR"],
        ),
        now_utc=fixed_now,
    )
    assert len(wr_plan.one_way_options) >= 1
    top_wr = wr_plan.one_way_options[0]
    assert top_wr.traffic_level == "clear"
    assert top_wr.total_estimated_fare_inr == 0
    bus_leg = next(leg for leg in top_wr.legs if leg.type == "bus")
    assert bus_leg.operator_code == "WR"
    assert bus_leg.route_number in ("WR-FAST", "WR-SLOW")

    # 2. Direct Mumbai Metro Line 1: Andheri -> Ghatkopar
    metro_plan = planner.plan_journeys(
        JourneyPlanRequest(
            origin=Coordinate(lat=19.1197, lng=72.8468),
            destination=NamedCoordinate(lat=19.0866, lng=72.9081, name="Ghatkopar"),
            operator_codes=["METRO"],
        ),
        now_utc=fixed_now,
    )
    assert len(metro_plan.one_way_options) >= 1
    metro_leg = next(leg for leg in metro_plan.one_way_options[0].legs if leg.type == "bus")
    assert metro_leg.operator_code == "METRO"
    assert metro_leg.route_number == "M1"

    # 3. Metro Line 3 (Aqua): BKC -> CSMT & Monorail MONO-1: Chembur -> Dadar East
    m3_plan = planner.plan_journeys(
        JourneyPlanRequest(
            origin=Coordinate(lat=19.0653, lng=72.8669),
            destination=NamedCoordinate(lat=18.9401, lng=72.8350, name="CSMT Metro"),
            travel_mode="metro",
        ),
        now_utc=fixed_now,
    )
    assert len(m3_plan.one_way_options) >= 1
    assert any(
        leg.route_number == "M3"
        for opt in m3_plan.one_way_options
        for leg in opt.legs
        if leg.type == "bus"
    )

    mono_plan = planner.plan_journeys(
        JourneyPlanRequest(
            origin=Coordinate(lat=19.0623, lng=72.9001),
            destination=NamedCoordinate(lat=19.0168, lng=72.8473, name="Dadar East Mono"),
            travel_mode="mono",
        ),
        now_utc=fixed_now,
    )
    assert len(mono_plan.one_way_options) >= 1
    assert any(
        leg.operator_code == "MONO" and leg.route_number == "MONO-1"
        for opt in mono_plan.one_way_options
        for leg in opt.legs
        if leg.type == "bus"
    )

    # 4. Multimodal Master Transfer: Western Railway (Andheri) -> Metro / Central Railway to Thane
    multi_plan = planner.plan_journeys(
        JourneyPlanRequest(
            origin=Coordinate(lat=19.1197, lng=72.8464),
            destination=NamedCoordinate(lat=19.1860, lng=72.9758, name="Thane Station"),
            max_transfers=1,
        ),
        now_utc=fixed_now,
    )
    assert len(multi_plan.master_options) >= 1


def test_nearby_stops_mode_filters_find_nearest_local_metro_mono() -> None:
    from app.services.location_service import LocationService

    fixed_now = datetime(2026, 11, 28, 4, 30, 0, tzinfo=timezone.utc)
    store = build_mumbai_seed_store(now_utc=fixed_now)
    inject_mumbai_rail_and_metro_network(store, now_utc=fixed_now)
    store.rebuild_indexes()
    repo = TransitRepository(store=store)
    loc = LocationService(repo)

    # Dadar TT is near CR/WR local, M3 metro, and Dadar East monorail
    res_local = loc.get_nearby_stops(19.0185, 72.8479, radius_m=1500, limit=5, mode="local")
    assert res_local.stops
    assert all(s.operator_code in ("WR", "CR", "HR", "TH", "RAIL") for s in res_local.stops)

    res_metro = loc.get_nearby_stops(19.0185, 72.8479, radius_m=1500, limit=5, mode="metro")
    assert res_metro.stops
    assert all(s.operator_code == "METRO" for s in res_metro.stops)

    res_mono = loc.get_nearby_stops(19.0185, 72.8479, radius_m=1500, limit=5, mode="mono")
    assert res_mono.stops
    assert all(s.operator_code == "MONO" for s in res_mono.stops)

    res_all = loc.get_nearby_stops(19.0185, 72.8479, radius_m=1200, limit=8, mode="all")
    ops = {s.operator_code for s in res_all.stops}
    assert "MONO" in ops or "METRO" in ops
    assert "WR" in ops or "CR" in ops


def test_interstate_express_train_bus_and_past_upcoming_arrivals() -> None:
    fixed_now = datetime(2026, 11, 28, 4, 30, 0, tzinfo=timezone.utc)  # 10:00 AM IST
    store = build_mumbai_seed_store(now_utc=fixed_now)
    inject_mumbai_rail_and_metro_network(store, now_utc=fixed_now)
    store.rebuild_indexes()
    repo = TransitRepository(store=store)
    arrival = ArrivalEngine(repo)
    planner = RouteEngine(repo, arrival)

    # Interstate Express Train: Mumbai Dadar -> Pune
    exp_train = planner.plan_journeys(
        JourneyPlanRequest(
            origin=Coordinate(lat=19.0178, lng=72.8436),
            destination=NamedCoordinate(lat=18.5289, lng=73.8745, name="Pune Jn"),
            travel_mode="express_train",
        ),
        now_utc=fixed_now,
    )
    assert len(exp_train.one_way_options) >= 1
    leg_t = next(l for l in exp_train.one_way_options[0].legs if l.type == "bus")
    assert leg_t.operator_code == "IR"

    # Interstate Express Bus: Dadar -> Nashik
    exp_bus = planner.plan_journeys(
        JourneyPlanRequest(
            origin=Coordinate(lat=19.0168, lng=72.8473),
            destination=NamedCoordinate(lat=19.9975, lng=73.7898, name="Nashik CBS"),
            travel_mode="express_bus",
        ),
        now_utc=fixed_now,
    )
    assert len(exp_bus.one_way_options) >= 1
    leg_b = next(l for l in exp_bus.one_way_options[0].legs if l.type == "bus")
    assert leg_b.operator_code == "MSRTC"

    # Past + Upcoming arrivals at WR Dadar station
    wr_dadar = next(
        s for s in store.stops.values()
        if s.operator_code == "WR" and "Dadar" in s.name
    )
    board = arrival.get_stop_arrivals(wr_dadar.id, window_min=120, now_utc=fixed_now)
    assert len(board.arrivals) >= 6
    assert len(board.past_arrivals) >= 4
    assert board.arrivals == sorted(board.arrivals, key=lambda a: a.eta_minutes)
    assert board.arrivals[0].eta_minutes >= 0 and board.arrivals[0].arrival_time_ist
    assert board.past_arrivals[0].eta_minutes < 0 and board.past_arrivals[0].status == "past"


def test_pan_india_rail_metro_and_findit_rebrand() -> None:
    from app.core.config import settings

    assert settings.app_name == "Findit"

    fixed_now = datetime(2026, 11, 28, 4, 30, 0, tzinfo=timezone.utc)
    store = build_mumbai_seed_store(now_utc=fixed_now)
    inject_mumbai_rail_and_metro_network(store, now_utc=fixed_now)
    store.rebuild_indexes()
    repo = TransitRepository(store=store)
    arrival = ArrivalEngine(repo)
    planner = RouteEngine(repo, arrival)

    # 1. Delhi Metro Yellow Line: Rajiv Chowk -> Hauz Khas
    dmrc = planner.plan_journeys(
        JourneyPlanRequest(
            origin=Coordinate(lat=28.6328, lng=77.2197),
            destination=NamedCoordinate(lat=28.5433, lng=77.2066, name="Hauz Khas Metro"),
            travel_mode="metro",
        ),
        now_utc=fixed_now,
    )
    assert len(dmrc.one_way_options) >= 1
    assert any(
        leg.route_number == "DMRC-YELLOW"
        for opt in dmrc.one_way_options
        for leg in opt.legs
        if leg.type == "bus"
    )

    # 2. Pan-India Express Rail: New Delhi -> Jaipur Jn
    ir_north = planner.plan_journeys(
        JourneyPlanRequest(
            origin=Coordinate(lat=28.6429, lng=77.2191),
            destination=NamedCoordinate(lat=26.9196, lng=75.7878, name="Jaipur Jn"),
            travel_mode="express_train",
        ),
        now_utc=fixed_now,
    )
    assert len(ir_north.one_way_options) >= 1
    leg_ir = next(l for l in ir_north.one_way_options[0].legs if l.type == "bus")
    assert leg_ir.operator_code == "IR"

    # 3. Mode-aware Pan-India Fallback outside seeded stations (Silchar -> Imphal with express_train & all)
    fb_train = planner.plan_journeys(
        JourneyPlanRequest(
            origin=Coordinate(lat=24.8333, lng=92.7789),
            destination=NamedCoordinate(lat=24.8170, lng=93.9368, name="Imphal"),
            travel_mode="express_train",
        ),
        now_utc=fixed_now,
    )
    assert len(fb_train.one_way_options) >= 1
    fb_leg = next(l for l in fb_train.one_way_options[0].legs if l.type == "bus")
    assert fb_leg.operator_code == "IR"

    fb_all = planner.plan_journeys(
        JourneyPlanRequest(
            origin=Coordinate(lat=24.8333, lng=92.7789),
            destination=NamedCoordinate(lat=24.8170, lng=93.9368, name="Imphal"),
            travel_mode="all",
        ),
        now_utc=fixed_now,
    )
    assert len(fb_all.one_way_options) >= 1 and len(fb_all.master_options) >= 1
    all_ops = {
        leg.operator_code
        for opt in fb_all.options
        for leg in opt.legs
        if leg.type == "bus"
    }
    assert "IR" in all_ops and "STATE BUS" in all_ops


def test_accurate_indian_fares_and_extended_pan_india_network() -> None:
    from app.services.fare_service import estimate_bus_fare_inr

    # BEST Non-AC & AC slabs
    assert estimate_bus_fare_inr("BEST", "203", 4.0)[0] == 5
    assert estimate_bus_fare_inr("BEST", "A-180", 8.5)[0] == 13

    # Trains, Local & Metro do NOT show ticket prices (returns 0)
    assert estimate_bus_fare_inr("WR", "WR-FAST", 14.0)[0] == 0
    assert estimate_bus_fare_inr("IR", "12951-RAJ", 190.0)[0] == 0
    assert estimate_bus_fare_inr("METRO", "M3", 25.0)[0] == 0

    # DTC, BMTC, MSRTC Shivneri AC vs Non-AC Express bus slabs
    assert estimate_bus_fare_inr("DTC", "AC-764", 8.0)[0] == 15
    assert estimate_bus_fare_inr("BMTC", "KIA-7A", 12.0)[0] == 40
    shiv_fare, _ = estimate_bus_fare_inr("MSRTC", "SHIVNERI-EXP", 150.0)
    st_fare, _ = estimate_bus_fare_inr("MSRTC", "EXPRESS", 150.0)
    assert shiv_fare > st_fare and 380 <= shiv_fare <= 480 and 180 <= st_fare <= 240

    # Extended Pan-India IR trunks (Chandigarh -> New Delhi, Lucknow -> Patna)
    fixed_now = datetime(2026, 11, 28, 4, 30, 0, tzinfo=timezone.utc)
    store = build_mumbai_seed_store(now_utc=fixed_now)
    inject_mumbai_rail_and_metro_network(store, now_utc=fixed_now)
    store.rebuild_indexes()
    repo = TransitRepository(store=store)
    planner = RouteEngine(repo, ArrivalEngine(repo))

    lko_pat = planner.plan_journeys(
        JourneyPlanRequest(
            origin=Coordinate(lat=26.8317, lng=80.9191),
            destination=NamedCoordinate(lat=25.6039, lng=85.1376, name="Patna Jn"),
            travel_mode="express_train",
        ),
        now_utc=fixed_now,
    )
    assert len(lko_pat.one_way_options) >= 1
    assert any(
        leg.route_number == "12004-SWARNA"
        for opt in lko_pat.one_way_options
        for leg in opt.legs
        if leg.type == "bus"
    )


def test_mumbai_to_delhi_midnight_past_upcoming_and_mode_filtered_search() -> None:
    from app.services.location_service import LocationService

    # 00:52 AM IST (late night midnight rollover test!)
    midnight_ist = datetime(2026, 11, 30, 19, 22, 0, tzinfo=timezone.utc)
    store = build_mumbai_seed_store(now_utc=midnight_ist)
    inject_mumbai_rail_and_metro_network(store, now_utc=midnight_ist)
    store.rebuild_indexes()
    repo = TransitRepository(store=store)
    arrival = ArrivalEngine(repo)
    planner = RouteEngine(repo, arrival)
    loc = LocationService(repo)

    # 1. Mumbai Central -> New Delhi Express Trains at 00:52 AM IST
    m_to_del = planner.plan_journeys(
        JourneyPlanRequest(
            origin=Coordinate(lat=18.9707, lng=72.8195),
            destination=NamedCoordinate(lat=28.6429, lng=77.2191, name="New Delhi"),
            travel_mode="express_train",
        ),
        now_utc=midnight_ist,
    )
    assert len(m_to_del.one_way_options) >= 3
    assert len(m_to_del.past_options) >= 2
    assert m_to_del.past_options[0].is_past is True
    assert any(
        (opt.route_title or "").startswith("12951") and opt.departure_time_ist and opt.arrival_time_ist
        for opt in m_to_del.one_way_options
    )
    # Check duration does NOT include overnight sleep wait, and non-daily 22221 CSMT->Delhi also works
    top_raj = next(o for o in m_to_del.one_way_options if "12951" in (o.route_title or ""))
    assert 850 <= top_raj.total_duration_min <= 1100

    csmt_to_del = planner.plan_journeys(
        JourneyPlanRequest(
            origin=Coordinate(lat=18.9398, lng=72.8355),
            destination=NamedCoordinate(lat=28.6429, lng=77.2191, name="New Delhi"),
            travel_mode="express_train",
        ),
        now_utc=midnight_ist,
    )
    assert any(opt.runs_daily is False and "22221" in (opt.route_title or "") for opt in csmt_to_del.one_way_options)

    # 2. Search bar filtering strictly separates Bus stops vs Railway stations
    bus_search = loc.search_locations(query="Dadar", mode="bus", limit=10)
    assert bus_search.results
    assert all("Railway" not in r.subtitle and "Metro" not in r.subtitle for r in bus_search.results)

    train_search = loc.search_locations(query="Rajdhani", mode="train", limit=10)
    assert train_search.results
    assert any("12951" in r.subtitle for r in train_search.results)
    assert all("Bus Stop" not in r.subtitle and "Bus Stand" not in r.subtitle for r in train_search.results)


def test_rail_directory_search_all_trains_and_stations() -> None:
    from app.services.route_schedule_service import RouteScheduleService

    fixed_now = datetime(2026, 11, 28, 4, 30, 0, tzinfo=timezone.utc)
    store = build_mumbai_seed_store(now_utc=fixed_now)
    inject_mumbai_rail_and_metro_network(store, now_utc=fixed_now)
    store.rebuild_indexes()
    repo = TransitRepository(store=store)
    sched_svc = RouteScheduleService(repo)

    vb = sched_svc.search_rail_directory(query="Vande Bharat", now_utc=fixed_now)
    assert len(vb.routes) >= 2
    assert any("20901" in r.route_number for r in vb.routes)

    all_trains = sched_svc.search_rail_directory(query="", mode="train", limit=160, now_utc=fixed_now)
    assert len(all_trains.routes) >= 80
    assert len(all_trains.stations) >= 50
    assert any(r.next_departure_ist for r in all_trains.routes)
    assert any("20607" in r.route_number or "22436" in r.route_number for r in all_trains.routes)


def test_andheri_to_delhi_matches_real_mumbai_express_trains_via_15km_hub() -> None:
    fixed_now = datetime(2026, 11, 28, 4, 30, 0, tzinfo=timezone.utc)
    store = build_mumbai_seed_store(now_utc=fixed_now)
    inject_mumbai_rail_and_metro_network(store, now_utc=fixed_now)
    store.rebuild_indexes()
    repo = TransitRepository(store=store)
    planner = RouteEngine(repo, ArrivalEngine(repo))

    plan = planner.plan_journeys(
        JourneyPlanRequest(
            origin=Coordinate(lat=19.1197, lng=72.8482),
            destination=NamedCoordinate(lat=28.6429, lng=77.2191, name="New Delhi"),
            travel_mode="express_train",
        ),
        now_utc=fixed_now,
    )
    titles = " | ".join(opt.route_title or "" for opt in plan.one_way_options)
    assert "12951" in titles and "12953" in titles and "22221" in titles and "12137" in titles


def test_real_time_live_positions_and_pan_india_buses() -> None:
    fixed_now = datetime(2026, 11, 28, 11, 45, 0, tzinfo=timezone.utc)  # 17:15 IST (peak active time)
    store = build_mumbai_seed_store(now_utc=fixed_now)
    inject_mumbai_rail_and_metro_network(store, now_utc=fixed_now)
    store.rebuild_indexes()
    repo = TransitRepository(store=store)
    arrival = ArrivalEngine(repo)
    planner = RouteEngine(repo, arrival)

    # 1. Live position tracking for an active Mumbai Rajdhani (12951-RAJ departs 17:00 = 1020 min)
    raj_route = next(r for r in store.routes.values() if r.route_number == "12951-RAJ" and "New Delhi" in r.direction_name)
    live_list = arrival.compute_live_route_positions(raj_route, now_utc=fixed_now)
    assert live_list
    v = live_list[0]
    assert v.current_stop_name and v.next_stop_name
    assert v.reached_at_ist and v.next_arrival_ist
    assert v.speed_kmh > 0 and 1 <= v.progress_percent <= 99

    # 2. All-India City & Express Buses return accurate bus pricing (DTC Delhi, RSRTC Delhi->Jaipur)
    dtc_plan = planner.plan_journeys(
        JourneyPlanRequest(
            origin=Coordinate(lat=28.6429, lng=77.2191),
            destination=NamedCoordinate(lat=28.5433, lng=77.2066, name="Hauz Khas"),
            travel_mode="city_bus",
        ),
        now_utc=fixed_now,
    )
    assert len(dtc_plan.one_way_options) >= 1
    assert dtc_plan.one_way_options[0].total_estimated_fare_inr in (15, 25)

    # 3. Upcoming buses in line (Missed Bus 1 scenario: next_departures_ist + follow-up cards)
    andheri_seepz = planner.plan_journeys(
        JourneyPlanRequest(
            origin=Coordinate(lat=19.1197, lng=72.8482),
            destination=NamedCoordinate(lat=19.1268, lng=72.8772, name="SEEPZ Gate"),
            travel_mode="bus",
        ),
        now_utc=fixed_now,
    )
    assert len(andheri_seepz.one_way_options) >= 1
    assert len(andheri_seepz.upcoming_options) >= 3
    assert any(len(opt.next_departures_ist) >= 2 for opt in andheri_seepz.one_way_options)
    assert any("-next-" in opt.option_id for opt in andheri_seepz.upcoming_options)


def test_gtfs_rt_protobuf_parser_and_live_feed_sync_status() -> None:
    import struct
    from app.integrations.delhi_otd.adapter import parse_gtfs_rt_protobuf
    from app.services.live_feed_sync_service import LiveFeedSyncService

    def _varint(n: int) -> bytes:
        out = bytearray()
        while True:
            b = n & 0x7F
            n >>= 7
            if n:
                out.append(b | 0x80)
            else:
                out.append(b)
                return bytes(out)

    def _bytes_field(num: int, data: bytes) -> bytes:
        return _varint((num << 3) | 2) + _varint(len(data)) + data

    # Build a valid minimal GTFS-RT FeedMessage protobuf (route "AC-764", vehicle "DL-1PC-8821", 28.63, 77.21)
    trip_msg = _bytes_field(1, b"T1") + _bytes_field(5, b"AC-764")
    pos_msg = (
        _varint((1 << 3) | 5) + struct.pack("<f", 28.6315)
        + _varint((2 << 3) | 5) + struct.pack("<f", 77.2167)
        + _varint((5 << 3) | 5) + struct.pack("<f", 8.0)  # 8 m/s = 28.8 km/h
    )
    desc_msg = _bytes_field(1, b"VEH-1") + _bytes_field(2, b"DL-1PC-8821")
    veh_msg = _bytes_field(1, trip_msg) + _bytes_field(2, pos_msg) + _bytes_field(8, desc_msg)
    ent_msg = _bytes_field(1, b"ENT-1") + _bytes_field(4, veh_msg)
    feed_msg = _bytes_field(2, ent_msg)

    pings = parse_gtfs_rt_protobuf(feed_msg)
    assert len(pings) == 1
    assert pings[0].external_route_id == "AC-764"
    assert pings[0].vehicle_number == "DL-1PC-8821"
    assert abs(pings[0].lat - 28.6315) < 0.01
    assert pings[0].speed_kmh == 28.8

    store = build_mumbai_seed_store()
    repo = TransitRepository(store=store)
    status = LiveFeedSyncService().get_feed_status(repo)
    assert "indian_railways_live_api" in status["feeds"]
    assert "delhi_otd_dtc_live_bus" in status["feeds"]
    assert status["feeds"]["crowd_gps_telemetry"]["configured"] is True


def test_pan_india_fallback_registers_live_schedule_and_tier2_corridors() -> None:
    from app.services.route_schedule_service import RouteScheduleService

    fixed_now = datetime(2026, 11, 28, 11, 45, 0, tzinfo=timezone.utc)  # 17:15 IST
    store = build_mumbai_seed_store(now_utc=fixed_now)
    inject_mumbai_rail_and_metro_network(store, now_utc=fixed_now)
    store.rebuild_indexes()
    repo = TransitRepository(store=store)
    arrival = ArrivalEngine(repo)
    planner = RouteEngine(repo, arrival)
    schedules = RouteScheduleService(repo)

    # 1. Unseeded Pan-India city pair (Port Blair -> Diglipur) registers route_id, live positions & 24h schedule
    fb = planner.plan_journeys(
        JourneyPlanRequest(
            origin=Coordinate(lat=11.6234, lng=92.7265),
            destination=NamedCoordinate(lat=13.2550, lng=92.9800, name="Diglipur"),
            travel_mode="bus",
        ),
        now_utc=fixed_now,
    )
    assert len(fb.options) >= 1
    assert len(fb.past_options) >= 1
    bus_opt = fb.options[0]
    assert len(bus_opt.next_departures_ist) >= 2
    fb_leg = next(l for l in bus_opt.legs if l.type == "bus")
    assert fb_leg.route_id in store.routes

    live_vehicles = arrival.compute_live_route_positions(
        store.routes[fb_leg.route_id], now_utc=fixed_now
    )
    assert len(live_vehicles) >= 1
    assert live_vehicles[0].next_stop_name

    sched = schedules.get_route_schedule(fb_leg.route_id, now_utc=fixed_now)
    assert len(sched.stops) >= 2
    assert len(sched.departures_24h) >= 4

    # 2. Staged pre-departure status uses "Departs HH:MM" and progress_percent == 0 when next trip hasn't started yet
    gap_now = datetime(2026, 11, 28, 7, 30, 0, tzinfo=timezone.utc)  # 13:00 IST (16115-PDY morning run finished 10:35, next at 18:05)
    pdy_route = next(
        r for r in store.routes.values()
        if r.route_number == "16115-PDY" and "Puducherry" in r.direction_name
    )
    staged_list = arrival.compute_live_route_positions(pdy_route, now_utc=gap_now)
    assert staged_list and staged_list[0].progress_percent == 0
    assert staged_list[0].reached_at_ist.startswith("Departs ")

    # 3. Tier-2 Pan-India Rail & Express Bus direct corridors (Jodhpur -> Bikaner, Trichy -> Madurai, Dehradun link)
    rj_train = planner.plan_journeys(
        JourneyPlanRequest(
            origin=Coordinate(lat=26.2838, lng=73.0226),
            destination=NamedCoordinate(lat=28.0159, lng=73.3189, name="Bikaner Jn"),
            travel_mode="express_train",
        ),
        now_utc=fixed_now,
    )
    assert any(
        leg.operator_code == "IR" and leg.route_number == "12465-JU"
        for opt in rj_train.one_way_options
        for leg in opt.legs
        if leg.type == "bus"
    )
    assert rj_train.one_way_options[0].total_estimated_fare_inr == 0

    tn_bus = planner.plan_journeys(
        JourneyPlanRequest(
            origin=Coordinate(lat=10.7995, lng=78.6820),
            destination=NamedCoordinate(lat=9.9465, lng=78.1558, name="Madurai ST"),
            travel_mode="express_bus",
        ),
        now_utc=fixed_now,
    )
    assert any(
        leg.operator_code == "STATE BUS" and leg.route_number == "STATE-TN-SOUTH"
        for opt in tn_bus.one_way_options
        for leg in opt.legs
        if leg.type == "bus"
    )
    assert tn_bus.one_way_options[0].total_estimated_fare_inr > 0


def test_pan_india_bus_directory_and_accurate_gps_segment_projection() -> None:
    from app.services.route_schedule_service import RouteScheduleService

    now_live = datetime.now(timezone.utc)
    store = build_mumbai_seed_store(now_utc=now_live)
    inject_mumbai_rail_and_metro_network(store, now_utc=now_live)
    store.rebuild_indexes()
    repo = TransitRepository(store=store)
    arrival = ArrivalEngine(repo)
    schedules = RouteScheduleService(repo)

    # 1. All-India Bus directory lists State Roadways & City Buses with accurate INR fares
    all_buses = schedules.search_bus_directory(query="", mode="bus", limit=200, now_utc=now_live)
    ops_loaded = {r.operator_code for r in all_buses.routes}
    for expected_op in ("GSRTC", "RSRTC", "UPSRTC", "HRTC", "KSRTC", "APSRTC", "TNSTC", "WBTC", "ASTC", "JKSRTC", "AMTS"):
        assert expected_op in ops_loaded
    assert all(r.estimated_full_fare_inr > 0 for r in all_buses.routes)
    assert len(all_buses.stations) >= 20

    gsrtc_hits = schedules.search_bus_directory(query="Surat", mode="express_bus", limit=20, now_utc=now_live)
    assert any(r.operator_code == "GSRTC" and r.route_number == "GSRTC-GJ-EXP" for r in gsrtc_hits.routes)

    # 2. High-accuracy segment projection on live telemetry ping (midpoint along GSRTC segment 0 -> progress_percent > 0 & ETA dynamic)
    gsrtc_route = next(
        r for r in store.routes.values()
        if r.route_number == "GSRTC-GJ-EXP" and "Borivali" in r.direction_name
    )
    s0 = store.stops[gsrtc_route.stop_ids[0]]
    s1 = store.stops[gsrtc_route.stop_ids[1]]
    mid_lat = (s0.lat + s1.lat) * 0.5
    mid_lng = (s0.lng + s1.lng) * 0.5
    rec = repo.upsert_live_vehicle_telemetry(
        route_id=gsrtc_route.id,
        lat=mid_lat,
        lng=mid_lng,
        speed_kmh=54.0,
        vehicle_number="GJ-18-Z-9901",
    )
    assert rec is not None
    assert rec.next_stop_id == s1.id

    live_list = arrival.compute_live_route_positions(gsrtc_route, now_utc=rec.recorded_at)
    assert live_list
    gps_v = next(v for v in live_list if v.tracking_mode == "live_gps")
    assert gps_v.vehicle_number == "GJ-18-Z-9901"
    assert gps_v.current_stop_id == s0.id and gps_v.next_stop_id == s1.id
    assert 5 <= gps_v.progress_percent <= 20
    assert gps_v.eta_minutes >= 1

    # 3. Stale crowd GPS ping (> live_gps_stale_seconds) is automatically excluded rather than serving frozen coordinates
    future_now = rec.recorded_at + timedelta(seconds=600)
    post_expiry = arrival.compute_live_route_positions(gsrtc_route, now_utc=future_now)
    assert all(v.vehicle_number != "GJ-18-Z-9901" for v in post_expiry)


def _drive_mock_coro(coro):
    """Run coroutines whose awaits resolve synchronously without creating an OS socketpair loop."""
    try:
        while True:
            coro.send(None)
    except StopIteration as stop:
        return stop.value


def test_suburban_city_bus_hubs_and_osm_chunked_corridor(monkeypatch) -> None:
    import uuid
    from app.services import india_osm_service
    from app.services.location_service import LocationService

    now_live = datetime(2026, 11, 28, 6, 30, 0, tzinfo=timezone.utc)
    store = build_mumbai_seed_store(now_utc=now_live)
    inject_mumbai_rail_and_metro_network(store, now_utc=now_live)
    store.rebuild_indexes()
    repo = TransitRepository(store=store)
    loc = LocationService(repo)

    # 1. Major suburban & metro neighborhood city bus hubs must resolve in Bus mode
    for q in ("Kothrud", "Koramangala", "Vikhroli", "Rohini"):
        res = loc.search_locations(query=q, mode="bus", limit=5)
        assert res.results, f"Expected seeded bus hub for {q}"
        assert any(r.place_id.startswith("stop:") and r.source == "transit_stop" for r in res.results)

    # 2. Overpass > 8 unrouted bus stops (including public_transport=platform) must ALL get routed chunks
    fake_elements = [
        {
            "type": "node",
            "id": 990000 + i,
            "lat": 18.500 + i * 0.004,
            "lon": 73.800 + i * 0.003,
            "tags": (
                {"name": f"Platform Stop {i}", "public_transport": "platform"}
                if i % 2 == 0
                else {"name": f"Bus Bay {i}", "highway": "bus_stop"}
            ),
        }
        for i in range(11)
    ]

    class _FakeResp:
        def raise_for_status(self) -> None:
            return None

        def json(self) -> dict:
            return {"elements": fake_elements}

    class _FakeClient:
        def __init__(self, *args, **kwargs) -> None:
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, exc_type, exc, tb) -> None:
            return None

        async def post(self, *args, **kwargs):
            return _FakeResp()

    india_osm_service._FETCHED_AREA_KEYS.clear()
    monkeypatch.setattr(india_osm_service.settings, "enable_india_osm_overpass", True)
    monkeypatch.setattr(india_osm_service.httpx, "AsyncClient", _FakeClient)

    added = _drive_mock_coro(
        india_osm_service.ensure_india_osm_transit(repo, lat=18.51, lng=73.81, radius_m=1500)
    )
    assert added == 11
    for i in range(11):
        matches = loc.search_locations(query=f"{'Platform Stop' if i % 2 == 0 else 'Bus Bay'} {i}", mode="bus", limit=3)
        assert matches.results and matches.results[0].place_id.startswith("stop:")
        stop_id = matches.results[0].place_id.removeprefix("stop:")
        assert repo.list_routes_for_stop(stop_id), f"Stop {i} must belong to a chunked corridor"


def test_bus_geocoding_fallback_hydrates_osm_stops(monkeypatch) -> None:
    from app.schemas.transit import LocationSearchResult
    from app.services import india_osm_service
    from app.services.location_service import LocationService

    now_live = datetime(2026, 11, 28, 6, 30, 0, tzinfo=timezone.utc)
    store = build_mumbai_seed_store(now_utc=now_live)
    store.rebuild_indexes()
    repo = TransitRepository(store=store)
    loc = LocationService(repo)

    async def fake_nominatim(query: str, limit: int = 5, mode: str = "all"):
        if "bus stand" in query.lower():
            return []
        return [
            LocationSearchResult(
                place_id="osm:baner",
                name="Baner Pashan",
                subtitle="Baner, Pune · Maharashtra",
                lat=18.5590,
                lng=73.7868,
                source="landmark",
            )
        ]

    fake_overpass_stop = {
        "elements": [
            {
                "type": "node",
                "id": 880001,
                "lat": 18.5592,
                "lon": 73.7870,
                "tags": {"name": "Baner Phata PMPML Bus Stop", "highway": "bus_stop"},
            },
            {
                "type": "node",
                "id": 880002,
                "lat": 18.5620,
                "lon": 73.7900,
                "tags": {"name": "Balewadi High Street Bus Stop", "public_transport": "platform"},
            },
        ]
    }

    class _FakeResp:
        def raise_for_status(self) -> None:
            return None

        def json(self) -> dict:
            return fake_overpass_stop

    class _FakeClient:
        def __init__(self, *args, **kwargs) -> None:
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, exc_type, exc, tb) -> None:
            return None

        async def post(self, *args, **kwargs):
            return _FakeResp()

    india_osm_service._FETCHED_AREA_KEYS.clear()
    monkeypatch.setattr(india_osm_service.settings, "enable_india_osm_overpass", True)
    monkeypatch.setattr(india_osm_service.settings, "enable_nominatim_geocoding", True)
    monkeypatch.setattr(loc, "_geocode_mumbai_nominatim", fake_nominatim)
    monkeypatch.setattr(india_osm_service.httpx, "AsyncClient", _FakeClient)

    res = _drive_mock_coro(loc.search_locations_with_geocoding(query="Baner", mode="bus", limit=8))
    names = [r.name for r in res.results]
    assert "Baner Phata PMPML Bus Stop" in names
    assert any(r.place_id.startswith("stop:") and r.source == "transit_stop" for r in res.results)


def test_overpass_mirror_failover_unnamed_way_and_all_india_expansion(monkeypatch) -> None:
    from app.services import india_osm_service
    from app.services.location_service import LocationService

    now_live = datetime(2026, 11, 28, 7, 0, 0, tzinfo=timezone.utc)
    store = build_mumbai_seed_store(now_utc=now_live)
    inject_mumbai_rail_and_metro_network(store, now_utc=now_live)
    store.rebuild_indexes()
    repo = TransitRepository(store=store)
    loc = LocationService(repo)
    planner = RouteEngine(repo, ArrivalEngine(repo))

    # 1. Verify Konkan Railway + Pune Metro + Indore iBus + Nashik Citilinc exist and route cleanly
    goa = planner.plan_journeys(
        JourneyPlanRequest(
            origin=Coordinate(lat=18.9398, lng=72.8355),
            destination=NamedCoordinate(lat=15.2720, lng=73.9581, name="Madgaon Goa"),
            travel_mode="express_train",
        ),
        now_utc=now_live,
    )
    assert any("20101" in (opt.route_title or "") for opt in goa.one_way_options)

    indore = planner.plan_journeys(
        JourneyPlanRequest(
            origin=Coordinate(lat=22.7720, lng=75.9026),
            destination=NamedCoordinate(lat=22.6902, lng=75.8655, name="Bhawarkuan Indore"),
            travel_mode="city_bus",
        ),
        now_utc=now_live,
    )
    assert indore.one_way_options and indore.one_way_options[0].total_estimated_fare_inr > 0

    # 2. Overpass mirror failover + way center + unnamed bus_stop preservation
    calls: list[str] = []

    class _FakeResp:
        def __init__(self, payload: dict) -> None:
            self._payload = payload

        def raise_for_status(self) -> None:
            return None

        def json(self) -> dict:
            return self._payload

    class _MirrorClient:
        def __init__(self, *args, **kwargs) -> None:
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, exc_type, exc, tb) -> None:
            return None

        async def post(self, url: str, *args, **kwargs):
            calls.append(url)
            if "overpass-api.de" in url:
                raise RuntimeError("429 Too Many Requests")
            return _FakeResp(
                {
                    "elements": [
                        {
                            "type": "way",
                            "id": 771001,
                            "center": {"lat": 19.8762, "lon": 75.3433},
                            "tags": {"name": "Aurangabad Central Bus Stand", "amenity": "bus_station"},
                        },
                        {
                            "type": "node",
                            "id": 771002,
                            "lat": 19.8820,
                            "lon": 75.3490,
                            "tags": {"highway": "bus_stop", "ref": "MH-20"},
                        },
                    ]
                }
            )

    india_osm_service._FETCHED_AREA_KEYS.clear()
    india_osm_service._FAILED_AREA_RETRY_AT.clear()
    monkeypatch.setattr(india_osm_service.settings, "enable_india_osm_overpass", True)
    monkeypatch.setattr(india_osm_service.httpx, "AsyncClient", _MirrorClient)

    added = _drive_mock_coro(
        india_osm_service.ensure_india_osm_transit(repo, lat=19.8762, lng=75.3433, radius_m=1200)
    )
    assert added == 2
    assert len(calls) >= 2 and "overpass-api.de" in calls[0]

    # 3. Nearby radius auto-expands up to 5.5 km / 15 km when stops sit further away
    nearby = loc.get_nearby_stops(lat=19.9050, lng=75.3433, radius_m=900, limit=5, mode="bus")
    assert nearby.stops and any("Bus Stand" in s.name or "MH-20" in s.name for s in nearby.stops)

    # 4. If all Overpass mirrors fail, bounded Nominatim bus fallback populates stops cleanly
    class _FailingOverpass:
        def __init__(self, *args, **kwargs) -> None:
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, exc_type, exc, tb) -> None:
            return None

        async def post(self, *args, **kwargs):
            raise RuntimeError("Overpass overloaded")

        async def get(self, *args, **kwargs):
            return _FakeResp(
                [
                    {
                        "osm_id": 551001,
                        "lat": "20.7002",
                        "lon": "77.0082",
                        "name": "Akola City Bus Stop",
                        "display_name": "Akola City Bus Stop, Akola, Maharashtra",
                        "type": "bus_stop",
                    },
                    {
                        "osm_id": 551002,
                        "lat": "20.7035",
                        "lon": "77.0110",
                        "name": "Akola Central Bus Stand",
                        "display_name": "Akola Central Bus Stand, Akola, Maharashtra",
                        "type": "bus_station",
                    },
                ]
            )

    india_osm_service._FETCHED_AREA_KEYS.clear()
    india_osm_service._FAILED_AREA_RETRY_AT.clear()
    monkeypatch.setattr(india_osm_service.settings, "enable_nominatim_geocoding", True)
    monkeypatch.setattr(india_osm_service.httpx, "AsyncClient", _FailingOverpass)

    akola_added = _drive_mock_coro(
        india_osm_service.ensure_india_osm_transit(repo, lat=20.7002, lng=77.0082, radius_m=1500)
    )
    assert akola_added == 2
    akola_nearby = loc.get_nearby_stops(lat=20.7002, lng=77.0082, radius_m=2000, limit=5, mode="bus")
    assert any("Akola" in s.name for s in akola_nearby.stops)

    # 5. OSM relation["route"="bus"] links stops across origin -> destination cleanly
    class _RelationClient:
        def __init__(self, *args, **kwargs) -> None:
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, exc_type, exc, tb) -> None:
            return None

        async def post(self, url: str, *args, **kwargs):
            return _FakeResp(
                {
                    "elements": [
                        {
                            "type": "node",
                            "id": 661001,
                            "lat": 21.1450,
                            "lon": 79.0820,
                            "tags": {"name": "Nearest Local Lane Stop", "highway": "bus_stop"},
                        },
                        {
                            "type": "node",
                            "id": 661002,
                            "lat": 21.1580,
                            "lon": 79.0950,
                            "tags": {"name": "Market Crossing Stop", "highway": "bus_stop"},
                        },
                        {
                            "type": "node",
                            "id": 661003,
                            "lat": 21.1750,
                            "lon": 79.1120,
                            "tags": {"name": "IT Park Destination Gate", "highway": "bus_stop"},
                        },
                        {
                            "type": "relation",
                            "id": 662001,
                            "tags": {"route": "bus", "ref": "42A", "name": "City Bus 42A"},
                            "members": [
                                {"type": "node", "ref": 661001},
                                {"type": "node", "ref": 661002},
                                {"type": "node", "ref": 661003},
                            ],
                        },
                    ]
                }
            )

    india_osm_service._FETCHED_AREA_KEYS.clear()
    india_osm_service._FAILED_AREA_RETRY_AT.clear()
    monkeypatch.setattr(india_osm_service.httpx, "AsyncClient", _RelationClient)
    rel_added = _drive_mock_coro(
        india_osm_service.ensure_india_osm_transit(repo, lat=21.1450, lng=79.0820, radius_m=1500)
    )
    assert rel_added == 3

    rel_plan = planner.plan_journeys(
        JourneyPlanRequest(
            origin=Coordinate(lat=21.1452, lng=79.0821),
            destination=NamedCoordinate(lat=21.1749, lng=79.1119, name="IT Park"),
            travel_mode="city_bus",
        ),
        now_utc=now_live,
    )
    assert rel_plan.one_way_options
    assert any(
        leg.route_number == "42A"
        for opt in rel_plan.one_way_options
        for leg in opt.legs
        if leg.type == "bus"
    )

    # 6. Dynamic locality + Nominatim rail/bus auto-detection when OSM Overpass returns empty
    from app.schemas.transit import LocationSearchResult

    class _EmptyOverpass:
        def __init__(self, *args, **kwargs) -> None:
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, exc_type, exc, tb) -> None:
            return None

        async def post(self, *args, **kwargs):
            return _FakeResp({"elements": []})

        async def get(self, url: str, params: dict | None = None, **kwargs):
            q = (params or {}).get("q", "")
            if q == "railway station":
                return _FakeResp(
                    [
                        {
                            "osm_id": 551009,
                            "lat": "19.1660",
                            "lon": "73.0380",
                            "name": "Local Suburban Railway Station",
                            "display_name": "Local Suburban Railway Station, Maharashtra",
                            "type": "station",
                        }
                    ]
                )
            return _FakeResp([])

    async def _fake_reverse_locality(lat: float, lng: float):
        return LocationSearchResult(
            place_id="gps:local",
            name="Sample Locality, Thane",
            subtitle="Thane",
            lat=lat,
            lng=lng,
            source="landmark",
        )

    india_osm_service._FETCHED_AREA_KEYS.clear()
    india_osm_service._FAILED_AREA_RETRY_AT.clear()
    monkeypatch.setattr(india_osm_service.settings, "enable_india_osm_overpass", True)
    monkeypatch.setattr(india_osm_service.settings, "enable_nominatim_geocoding", True)
    monkeypatch.setattr(india_osm_service.httpx, "AsyncClient", _EmptyOverpass)
    monkeypatch.setattr(loc, "reverse_geocode", _fake_reverse_locality)

    auto_nearby = _drive_mock_coro(
        loc.get_nearby_stops_async(lat=19.1642, lng=73.0355, radius_m=1500, limit=10, mode="all")
    )
    assert any("Sample Locality Bus Stop" in s.name for s in auto_nearby.stops)
    assert any("Local Suburban Railway Station" in s.name for s in auto_nearby.stops)


def test_compact_mumbai_gtfs_and_all_small_rail_halts() -> None:
    from pathlib import Path
    from app.services.gtfs_store_loader import load_compact_gtfs_into_store
    from app.services.location_service import LocationService

    compact_path = Path(__file__).resolve().parents[1] / "data" / "mumbai_gtfs_compact.json.gz"
    assert compact_path.exists()

    fixed_now = datetime(2026, 11, 28, 4, 30, 0, tzinfo=timezone.utc)
    store = load_compact_gtfs_into_store(compact_path, now_utc=fixed_now)
    inject_mumbai_rail_and_metro_network(store, now_utc=fixed_now)
    store.rebuild_indexes()

    assert len(store.stops) >= 10300
    assert len(store.routes) >= 2350
    for route in store.routes.values():
        assert len(route.segment_minutes) == len(route.stop_ids) - 1, route.route_id

    from collections import Counter

    route_ops = Counter(r.operator_code for r in store.routes.values())
    assert route_ops["BEST"] >= 750
    assert route_ops["NMMT"] >= 715
    assert route_ops["TMT"] >= 400
    assert route_ops["KDMT"] >= 100
    assert route_ops["VVMT"] >= 50
    assert route_ops["MBMT"] >= 8

    repo = TransitRepository(store=store)
    arrival = ArrivalEngine(repo)
    planner = RouteEngine(repo, arrival)
    loc = LocationService(repo)

    khardi_nearby = loc.get_nearby_stops(
        lat=19.1669,
        lng=73.0467,
        radius_m=500,
        limit=10,
        mode="bus",
    )
    assert any("Khardi Gaon" in s.name for s in khardi_nearby.stops)

    # Outer Virar North GTFS stops (previously excluded by tight MMR bbox) now resolve
    virar_outer = loc.get_nearby_stops(
        lat=19.4745,
        lng=72.8937,
        radius_m=600,
        limit=10,
        mode="bus",
    )
    assert any("Shirsad Phata" in s.name for s in virar_outer.stops)

    # Mira-Bhayandar (MBMT) & Badlapur-Kalyan (KDMT 71) bus coverage + late-night schedule board
    mbmt_nearby = loc.get_nearby_stops(
        lat=19.2995,
        lng=72.8632,
        radius_m=600,
        limit=10,
        mode="city_bus",
    )
    assert any(s.operator_code == "MBMT" for s in mbmt_nearby.stops)
    mbmt_stop = next(s for s in mbmt_nearby.stops if s.operator_code == "MBMT")
    night_utc = datetime(2026, 12, 5, 19, 51, 0, tzinfo=timezone.utc)  # 01:21 AM IST
    assert len(arrival.get_stop_arrivals(mbmt_stop.stop_id, now_utc=night_utc).arrivals) >= 1

    badlapur_kalyan_bus = planner.plan_journeys(
        JourneyPlanRequest(
            origin=Coordinate(lat=19.1668, lng=73.2355),  # Badlapur
            destination=NamedCoordinate(lat=19.2356, lng=73.1304, name="Kalyan"),
            mode="bus",
        ),
        now_utc=fixed_now,
    )
    assert len(badlapur_kalyan_bus.one_way_options) >= 1

    for station in (
        "Prabhadevi",
        "Ram Mandir",
        "Nahur",
        "Digha Gaon",
        "Bhiwandi Road",
        "Kharkopar",
        "Uran",
        "Neral",
        "Chinchpokli",
        "Currey Road",
    ):
        matches = loc.search_locations(query=station, limit=10, mode="train").results
        assert any(station.lower() in m.name.lower() for m in matches), station

    # Small suburban halts plan direct rail journeys cleanly
    ram_mandir_plan = planner.plan_journeys(
        JourneyPlanRequest(
            origin=Coordinate(lat=19.1197, lng=72.8464),  # Andheri
            destination=NamedCoordinate(lat=19.1520, lng=72.8495, name="Ram Mandir"),
            mode="train",
        ),
        now_utc=fixed_now,
    )
    assert len(ram_mandir_plan.one_way_options) >= 1

    digha_plan = planner.plan_journeys(
        JourneyPlanRequest(
            origin=Coordinate(lat=19.1862, lng=72.9759),  # Thane
            destination=NamedCoordinate(lat=19.1744, lng=72.9922, name="Digha Gaon"),
            mode="train",
        ),
        now_utc=fixed_now,
    )
    assert len(digha_plan.one_way_options) >= 1

    uran_plan = planner.plan_journeys(
        JourneyPlanRequest(
            origin=Coordinate(lat=19.0338, lng=73.0181),  # Nerul
            destination=NamedCoordinate(lat=18.8780, lng=72.9390, name="Uran"),
            mode="train",
        ),
        now_utc=fixed_now,
    )
    assert len(uran_plan.one_way_options) >= 1


def test_telemetry_loop_forward_tiebreak_and_coslat_projection() -> None:
    from app.repositories.transit_repository import RouteRecord, StopRecord, deterministic_uuid

    fixed_now = datetime(2026, 11, 28, 4, 30, 0, tzinfo=timezone.utc)
    store = build_mumbai_seed_store(now_utc=fixed_now)
    # Build a loop/overlap route A -> B -> C -> D where D is 40m from A->B
    s_ids = [deterministic_uuid(f"loop:{i}") for i in range(4)]
    coords = [
        ("Loop Start A", 19.1200, 72.8500),
        ("Loop Mid B", 19.1260, 72.8560),
        ("Loop Turn C", 19.1260, 72.8505),
        ("Loop End D", 19.1203, 72.8503),
    ]
    for sid, (nm, lat, lng) in zip(s_ids, coords):
        store.stops[sid] = StopRecord(
            id=sid,
            operator_code="BEST",
            external_id=sid[:8],
            name=nm,
            lat=lat,
            lng=lng,
        )
    rid = deterministic_uuid("route:loop-test")
    store.routes[rid] = RouteRecord(
        id=rid,
        operator_code="BEST",
        external_id="LOOP-1",
        route_number="LOOP-1",
        route_name="Circular Test",
        direction_name="Loop",
        stop_ids=tuple(s_ids),
        segment_minutes=(4, 4, 4),
        headway_minutes=15,
    )
    store.rebuild_indexes()
    repo = TransitRepository(store=store)
    arrival = ArrivalEngine(repo)

    # Ping mid-way along C -> D first so vehicle progresses to final segment (next_stop = D)
    rec1 = repo.upsert_live_vehicle_telemetry(
        route_id=rid, lat=19.1235, lng=72.8504, speed_kmh=24.0, vehicle_number="LOOP-VEH"
    )
    assert rec1 is not None
    assert rec1.next_stop_id == s_ids[3]

    # Now ping near A/D (within 35m of segment A->B too): forward tie-break must keep it on final segment!
    rec2 = repo.upsert_live_vehicle_telemetry(
        route_id=rid, lat=19.1202, lng=72.8502, speed_kmh=22.0, vehicle_number="LOOP-VEH"
    )
    assert rec2 is not None
    assert rec2.next_stop_id == s_ids[3]
    positions = arrival.compute_live_route_positions(store.routes[rid], now_utc=rec2.recorded_at)
    crowd_pos = next(v for v in positions if v.tracking_mode == "live_gps")
    assert crowd_pos.current_stop_id == s_ids[2]
    assert crowd_pos.next_stop_id == s_ids[3]
    assert crowd_pos.progress_percent is not None and crowd_pos.progress_percent >= 90


def test_destination_aware_stop_arrivals_highlighting() -> None:
    fixed_now = datetime(2026, 11, 28, 4, 30, 0, tzinfo=timezone.utc)  # 10:00 AM IST
    store = build_mumbai_seed_store(now_utc=fixed_now)
    inject_mumbai_rail_and_metro_network(store, now_utc=fixed_now)
    store.rebuild_indexes()
    repo = TransitRepository(store=store)
    arrival = ArrivalEngine(repo)

    # Pick Andheri Station East (multiple BEST buses, only SEEPZ routes reach SEEPZ)
    nearby = repo.find_nearby_stops(lat=19.1197, lng=72.8482, radius_m=500, limit=5)
    board_stop = next(s for s, _ in nearby if s.operator_code == "BEST")

    board = arrival.get_stop_arrivals(
        stop_id=board_stop.id,
        now_utc=fixed_now,
        dest_lat=19.1268,
        dest_lng=72.8772,
        dest_name="SEEPZ",
    )
    assert len(board.arrivals) >= 1
    assert board.arrivals[0].serves_destination is True
    assert board.arrivals[0].destination_stop_name is not None
    assert board.arrivals[0].ride_duration_min is not None and board.arrivals[0].ride_duration_min >= 2
    assert board.arrivals[0].destination_arrival_ist != ""


def test_diva_to_mankhurd_multi_via_24h_and_catch_detect() -> None:
    from pathlib import Path
    from app.services.gtfs_store_loader import load_compact_gtfs_into_store

    compact_path = Path(__file__).resolve().parents[1] / "data" / "mumbai_gtfs_compact.json.gz"
    fixed_now = datetime(2026, 11, 28, 4, 30, 0, tzinfo=timezone.utc)  # 10:00 AM IST
    store = load_compact_gtfs_into_store(compact_path, now_utc=fixed_now)
    inject_mumbai_rail_and_metro_network(store, now_utc=fixed_now)
    store.rebuild_indexes()
    repo = TransitRepository(store=store)
    arrival = ArrivalEngine(repo)
    planner = RouteEngine(repo, arrival)

    # 1. Diva -> Mankhurd must offer BOTH Via Kurla AND Via Thane (+ Vashi/Sanpada)
    dm = planner.plan_journeys(
        JourneyPlanRequest(
            origin=Coordinate(lat=19.1887, lng=73.0424),  # Diva Station
            destination=NamedCoordinate(lat=19.0485, lng=72.9327, name="Mankhurd"),
            travel_mode="train",
            max_transfers=2,
        ),
        now_utc=fixed_now,
    )
    titles = " ".join((o.route_title or o.summary_line).lower() for o in dm.master_options)
    assert "kurla" in titles
    assert "thane" in titles

    # 2. All direct routes + continuous 24h upcoming queue from Khardi Gaon -> Thane
    kh_th = planner.plan_journeys(
        JourneyPlanRequest(
            origin=Coordinate(lat=19.1669, lng=73.0467),
            destination=NamedCoordinate(lat=19.1860, lng=72.9756, name="Thane"),
            max_walk_m=1400,
            travel_mode="bus",
        ),
        now_utc=fixed_now,
    )
    assert len(kh_th.one_way_options) >= 6
    assert len(kh_th.upcoming_options) >= 20

    # 3. 24h continuous arrival board at station
    diva_stop = next(s for s in store.stops.values() if "diva station" in s.name.lower())
    board_24h = arrival.get_stop_arrivals(diva_stop.id, window_min=1440, now_utc=fixed_now)
    assert len(board_24h.arrivals) >= 12

    # 4. Catch-detect by bus number + GPS + destination mid-route transfer discovery
    caught = planner.detect_caught_vehicle_and_transfers(
        query="74",
        lat=19.1669,
        lng=73.0467,
        dest_lat=19.1197,
        dest_lng=72.8482,
        dest_name="Andheri",
        now_utc=fixed_now,
    )
    assert len(caught.matches) >= 1
    assert any("Khardi Gaon" in m.caught_stop_name for m in caught.matches)
    assert any(len(m.mid_route_transfers) >= 1 for m in caught.matches)




