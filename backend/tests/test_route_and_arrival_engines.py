from datetime import datetime, timezone

from app.repositories.transit_repository import TransitRepository, build_mumbai_seed_store
from app.schemas.common import Coordinate, NamedCoordinate
from app.schemas.transit import JourneyPlanRequest
from app.services.arrival_engine import ArrivalEngine
from app.services.route_engine import RouteEngine
from data_pipeline.validation.validator import validate_transit_store


def test_seed_store_passes_validation() -> None:
    store = build_mumbai_seed_store()
    report = validate_transit_store(store)
    assert report.valid is True
    assert report.operators_count == 3
    assert report.stops_count >= 20
    assert report.routes_count >= 8


def test_direct_journey_andheri_to_seepz_uses_live_gps() -> None:
    fixed_now = datetime(2026, 11, 28, 4, 30, 0, tzinfo=timezone.utc)
    repo = TransitRepository(store=build_mumbai_seed_store(now_utc=fixed_now))
    arrival = ArrivalEngine(repo)
    planner = RouteEngine(repo, arrival)

    result = planner.plan_journeys(
        JourneyPlanRequest(
            origin=Coordinate(lat=19.1197, lng=72.8482),
            destination=NamedCoordinate(lat=19.1268, lng=72.8772, name="SEEPZ Gate"),
        ),
        now_utc=fixed_now,
    )

    assert len(result.options) >= 1
    top = result.options[0]
    assert top.badge == "recommended"
    assert top.transfers == 0
    assert top.tracking_summary == "live_gps"
    bus_legs = [leg for leg in top.legs if leg.type == "bus"]
    assert len(bus_legs) == 1
    assert bus_legs[0].operator_code == "BEST"
    assert bus_legs[0].route_number == "A-180"


def test_one_transfer_journey_andheri_to_csmt() -> None:
    fixed_now = datetime(2026, 11, 28, 4, 30, 0, tzinfo=timezone.utc)
    repo = TransitRepository(store=build_mumbai_seed_store(now_utc=fixed_now))
    planner = RouteEngine(repo, ArrivalEngine(repo))

    result = planner.plan_journeys(
        JourneyPlanRequest(
            origin=Coordinate(lat=19.1197, lng=72.8482),
            destination=NamedCoordinate(lat=18.9398, lng=72.8355, name="CSMT"),
            max_transfers=1,
        ),
        now_utc=fixed_now,
    )

    assert len(result.options) >= 1
    assert any(opt.transfers == 1 for opt in result.options)


def test_tmt_scheduled_fallback_when_no_live_gps() -> None:
    fixed_now = datetime(2026, 11, 28, 4, 30, 0, tzinfo=timezone.utc)
    store = build_mumbai_seed_store(now_utc=fixed_now)
    repo = TransitRepository(store=store)
    arrival_engine = ArrivalEngine(repo)

    tmt_stops = repo.find_nearby_stops(lat=19.1860, lng=72.9759, radius_m=500)
    assert tmt_stops
    board = arrival_engine.get_stop_arrivals(tmt_stops[0][0].id, now_utc=fixed_now)
    assert board.arrivals
    assert all(item.tracking_source == "scheduled" for item in board.arrivals)
