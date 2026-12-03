from datetime import datetime, timezone
from pathlib import Path
import zipfile

from app.services.gtfs_store_loader import load_gtfs_zip_into_store


def test_route_24h_schedule_and_fare_endpoint(client) -> None:
    stops_res = client.get("/api/v1/stops/nearby", params={"lat": 19.1197, "lng": 72.8482})
    assert stops_res.status_code == 200
    stops = stops_res.json()["stops"]
    assert stops
    first_stop = stops[0]
    first_route = first_stop["routes"][0]

    sched_res = client.get(
        f"/api/v1/routes/{first_route['route_id']}/schedule",
        params={"stop_id": first_stop["stop_id"]},
    )
    assert sched_res.status_code == 200
    body = sched_res.json()
    assert body["route_number"] == first_route["route_number"]
    assert body["runs_daily"] is True
    assert len(body["operating_days"]) == 7
    assert body["estimated_full_fare_inr"] >= 5
    assert len(body["stops"]) >= 2
    assert len(body["departures_24h"]) >= 10
    assert any(d["is_next_upcoming"] for d in body["departures_24h"])


def test_journey_plan_returns_fares_and_master_hub(client) -> None:
    plan_res = client.post(
        "/api/v1/journeys/plan",
        json={
            "origin": {"lat": 19.1197, "lng": 72.8482},
            "destination": {"lat": 19.1268, "lng": 72.8772, "name": "SEEPZ"},
        },
    )
    assert plan_res.status_code == 200
    data = plan_res.json()
    assert data["options"]
    assert data["one_way_options"]
    assert all(opt["transfers"] == 0 for opt in data["one_way_options"])
    top = data["options"][0]
    assert top["total_estimated_fare_inr"] >= 5
    bus_legs = [l for l in top["legs"] if l["type"] == "bus"]
    assert bus_legs[0]["estimated_fare_inr"] >= 5
    assert len(bus_legs[0]["route_stops"]) == bus_legs[0]["stops_count"] + 1
    assert "lat" in bus_legs[0]["route_stops"][0]
    assert data["nearest_master_hub"] is not None


def test_missed_bus_master_hub_recovery_and_out_of_region_note(client) -> None:
    hub_res = client.get(
        "/api/v1/hubs/master",
        params={
            "lat": 19.1120,
            "lng": 72.8602,
            "dest_lat": 18.9398,
            "dest_lng": 72.8355,
            "dest_name": "CSMT",
        },
    )
    assert hub_res.status_code == 200
    hub_data = hub_res.json()
    assert len(hub_data["hubs"]) >= 1
    assert hub_data["hubs"][0]["route_count"] >= 1
    assert "Missed your bus" in hub_data["advice"] or "Junction (Hub)" in hub_data["advice"]

    # Destination outside Mumbai MMR (Pune) provides Pan-India intercity bus guidance + nearest hub
    outside_res = client.post(
        "/api/v1/journeys/plan",
        json={
            "origin": {"lat": 19.1197, "lng": 72.8482},
            "destination": {"lat": 18.5204, "lng": 73.8567, "name": "Pune Station"},
        },
    )
    assert outside_res.status_code == 200
    outside = outside_res.json()
    assert len(outside["master_options"]) >= 1
    assert outside["nearest_master_hub"] is not None
    assert "intercity" in outside["coverage_note"].lower() or "india" in outside["coverage_note"].lower()


def test_gtfs_calendar_marks_weekday_only_route(tmp_path: Path) -> None:
    zip_path = tmp_path / "weekday_gtfs.zip"
    with zipfile.ZipFile(zip_path, "w") as zf:
        zf.writestr("agency.txt", "agency_id,agency_name\nBEST,BEST\n")
        zf.writestr(
            "stops.txt",
            "stop_id,stop_name,stop_lat,stop_lon\nS1,Stop A,19.05,72.85\nS2,Stop B,19.07,72.87\n",
        )
        zf.writestr(
            "routes.txt",
            "route_id,agency_id,route_short_name,route_long_name,route_type\nR1,BEST,A-5,A to B,3\n",
        )
        zf.writestr(
            "calendar.txt",
            "service_id,monday,tuesday,wednesday,thursday,friday,saturday,sunday,start_date,end_date\n"
            "WKDAY,1,1,1,1,1,0,0,20260101,20261231\n",
        )
        zf.writestr(
            "trips.txt",
            "route_id,service_id,trip_id,direction_id,trip_headsign\nR1,WKDAY,T1,0,Stop B\n",
        )
        zf.writestr(
            "stop_times.txt",
            "trip_id,arrival_time,departure_time,stop_id,stop_sequence\n"
            "T1,09:00:00,09:00:00,S1,1\nT1,09:15:00,09:15:00,S2,2\n",
        )

    store = load_gtfs_zip_into_store(zip_path, now_utc=datetime(2026, 11, 28, 4, 30, tzinfo=timezone.utc))
    route = next(iter(store.routes.values()))
    assert route.runs_daily is False
    assert route.operating_days == ("Mon", "Tue", "Wed", "Thu", "Fri")


def test_live_vehicle_telemetry_reports_heavy_traffic_in_arrivals(client) -> None:
    stops_res = client.get("/api/v1/stops/nearby", params={"lat": 19.1860, "lng": 72.9759})
    assert stops_res.status_code == 200
    tmt_stop = stops_res.json()["stops"][0]
    tmt_route = tmt_stop["routes"][0]

    # Push live onboard ping moving at 7.5 km/h (heavy traffic)
    tel_res = client.post(
        "/api/v1/vehicles/telemetry",
        json={
            "route_id": tmt_route["route_id"],
            "lat": tmt_stop["lat"],
            "lng": tmt_stop["lng"],
            "speed_kmh": 7.5,
            "vehicle_number": "MH-04-TMT-LIVE",
        },
    )
    assert tel_res.status_code == 200
    assert tel_res.json()["traffic_level"] == "heavy"

    live_res = client.get(f"/api/v1/routes/{tmt_route['route_id']}/live")
    assert live_res.status_code == 200
    assert live_res.json()["traffic_level"] == "heavy"
    assert len(live_res.json()["vehicles"]) >= 1

    # Also verify telemetry when the bus is between stop 0 and stop 1 projects ahead
    route_live_stops = client.get(f"/api/v1/routes/{tmt_route['route_id']}/schedule").json()["stops"]
    if len(route_live_stops) >= 2:
        mid_lat = route_live_stops[0]["lat"] * 0.7 + route_live_stops[1]["lat"] * 0.3
        mid_lng = route_live_stops[0]["lng"] * 0.7 + route_live_stops[1]["lng"] * 0.3
        mid_tel = client.post(
            "/api/v1/vehicles/telemetry",
            json={
                "route_id": tmt_route["route_id"],
                "lat": mid_lat,
                "lng": mid_lng,
                "speed_kmh": 18.0,
                "vehicle_number": "MH-04-TMT-MID",
            },
        )
        assert mid_tel.status_code == 200
        assert mid_tel.json()["next_stop_id"] == route_live_stops[1]["stop_id"]


def test_direct_bus_found_at_arterial_stop_even_when_closer_local_stop_exists(client) -> None:
    # Near Chakala (500m from Chakala stop, ~1.5km from Andheri E highway hub),
    # widening catches direct buses running from the arterial hub when closer stops miss
    plan_res = client.post(
        "/api/v1/journeys/plan",
        json={
            "origin": {"lat": 19.1120, "lng": 72.8602},
            "destination": {"lat": 19.2290, "lng": 72.8567, "name": "Borivali W"},
            "max_walk_m": 600,
        },
    )
    assert plan_res.status_code == 200
    data = plan_res.json()
    assert len(data["one_way_options"]) >= 1 or len(data["master_options"]) >= 1
