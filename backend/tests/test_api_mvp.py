def test_health_endpoint(client) -> None:
    res = client.get("/health")
    assert res.status_code == 200
    body = res.json()
    assert body["status"] == "ok"
    assert body["operators_loaded"] == 3


def test_operators_and_nearby_stops(client) -> None:
    ops_res = client.get("/api/v1/operators")
    assert ops_res.status_code == 200
    codes = {op["code"] for op in ops_res.json()["operators"]}
    assert {"BEST", "TMT", "NMMT"}.issubset(codes)

    stops_res = client.get("/api/v1/stops/nearby", params={"lat": 19.1197, "lng": 72.8482, "radius_m": 600})
    assert stops_res.status_code == 200
    stops = stops_res.json()["stops"]
    assert len(stops) >= 1
    assert stops[0]["operator_code"] == "BEST"

    arr_res = client.get(f"/api/v1/stops/{stops[0]['stop_id']}/arrivals")
    assert arr_res.status_code == 200
    assert len(arr_res.json()["arrivals"]) >= 1


def test_plan_and_ai_assistant_explain(client) -> None:
    search_res = client.get("/api/v1/locations/search", params={"q": "SEEPZ"})
    assert search_res.status_code == 200
    results = search_res.json()["results"]
    assert len(results) >= 1

    plan_res = client.post(
        "/api/v1/journeys/plan",
        json={
            "origin": {"lat": 19.1197, "lng": 72.8482},
            "destination": {
                "lat": results[0]["lat"],
                "lng": results[0]["lng"],
                "name": results[0]["name"],
            },
        },
    )
    assert plan_res.status_code == 200
    options = plan_res.json()["options"]
    assert len(options) >= 1

    explain_res = client.post(
        "/api/v1/assistant/explain",
        json={"query": "Which bus should I catch?", "journey_option": options[0], "language": "en"},
    )
    assert explain_res.status_code == 200
    explain = explain_res.json()
    assert "A-180" in explain["summary"]
    assert len(explain["steps"]) >= 2


def test_saved_places_crud(client) -> None:
    create_res = client.post(
        "/api/v1/users/me/saved-places",
        json={"label": "Gym", "place_name": "Powai Plaza", "lat": 19.124, "lng": 72.905},
    )
    assert create_res.status_code == 201
    place_id = create_res.json()["id"]

    list_res = client.get("/api/v1/users/me/saved-places")
    assert list_res.status_code == 200
    assert any(p["id"] == place_id for p in list_res.json())

    del_res = client.delete(f"/api/v1/users/me/saved-places/{place_id}")
    assert del_res.status_code == 204


def test_reverse_geocode_location(client) -> None:
    res = client.get(
        "/api/v1/locations/reverse",
        params={"lat": 19.1197, "lng": 72.8482},
    )
    assert res.status_code == 200
    body = res.json()
    assert body["lat"] == 19.1197
    assert body["lng"] == 72.8482
    assert len(body["name"]) > 0
    assert len(body["subtitle"]) > 0
