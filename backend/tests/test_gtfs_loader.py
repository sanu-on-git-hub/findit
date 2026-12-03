from datetime import datetime, timezone
from pathlib import Path
import zipfile

from app.repositories.transit_repository import TransitRepository
from app.schemas.common import Coordinate, NamedCoordinate
from app.schemas.transit import JourneyPlanRequest
from app.services.arrival_engine import ArrivalEngine
from app.services.gtfs_store_loader import load_gtfs_zip_into_store
from app.services.route_engine import RouteEngine


def test_gtfs_zip_loader_parses_bus_routes_and_skips_rail(tmp_path: Path) -> None:
    zip_path = tmp_path / "sample_mumbai_gtfs.zip"
    with zipfile.ZipFile(zip_path, "w") as zf:
        zf.writestr(
            "agency.txt",
            "agency_id,agency_name\nBEST,Brihanmumbai Electric Supply and Transport\nRAIL,Suburban Rail\n",
        )
        zf.writestr(
            "stops.txt",
            "stop_id,stop_name,stop_lat,stop_lon\n"
            "S1,Dadar TT,19.0185,72.8479\n"
            "S2,Sion Circle,19.0434,72.8634\n"
            "S3,Kurla West,19.0658,72.8792\n",
        )
        zf.writestr(
            "routes.txt",
            "route_id,agency_id,route_short_name,route_long_name,route_type\n"
            "R1,BEST,310,Dadar - Kurla,3\n"
            "R_RAIL,RAIL,CR,Central Rail,2\n",
        )
        zf.writestr(
            "trips.txt",
            "route_id,service_id,trip_id,direction_id,trip_headsign\n"
            "R1,DAILY,T1,0,Towards Kurla West\n"
            "R1,DAILY,T2,0,Towards Kurla West\n"
            "R_RAIL,DAILY,TR1,0,CST\n",
        )
        zf.writestr(
            "stop_times.txt",
            "trip_id,arrival_time,departure_time,stop_id,stop_sequence\n"
            "T1,10:05:00,10:05:00,S1,1\n"
            "T1,10:13:00,10:13:00,S2,2\n"
            "T1,10:21:00,10:21:00,S3,3\n"
            "T2,10:25:00,10:25:00,S1,1\n"
            "T2,10:33:00,10:33:00,S2,2\n"
            "T2,10:41:00,10:41:00,S3,3\n"
            "TR1,10:00:00,10:00:00,S1,1\n"
            "TR1,10:10:00,10:10:00,S3,2\n",
        )

    fixed_now = datetime(2026, 11, 28, 4, 30, 0, tzinfo=timezone.utc)  # 10:00 AM IST
    store = load_gtfs_zip_into_store(zip_path, now_utc=fixed_now)

    assert len(store.routes) == 1
    route = next(iter(store.routes.values()))
    assert route.operator_code == "BEST"
    assert route.route_number == "310"
    assert route.segment_minutes == (8, 8)
    assert route.departure_minutes_ist == (605, 625)

    repo = TransitRepository(store=store)
    arrival = ArrivalEngine(repo)
    planner = RouteEngine(repo, arrival)

    plan = planner.plan_journeys(
        JourneyPlanRequest(
            origin=Coordinate(lat=19.0185, lng=72.8479),
            destination=NamedCoordinate(lat=19.0658, lng=72.8792, name="Kurla West"),
        ),
        now_utc=fixed_now,
    )
    assert len(plan.one_way_options) == 1
    assert plan.one_way_options[0].next_bus_eta_min == 7  # 5 min schedule + 2 min 10:00 AM peak traffic
    assert plan.one_way_options[0].traffic_level == "heavy"
