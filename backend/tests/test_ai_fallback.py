from backend.app.ai_integration.interfaces import (
    AIModelProvider,
    clear_ai_provider,
    register_ai_provider,
)
from backend.tests.conftest import auth_headers


class MockTrainedAIProvider(AIModelProvider):
    model_version = "mock-ml-2.1"

    def predict_hourly_demand(self, station_id, grade_id, hours_ahead, sales_history):
        return {
            "hourly_forecast": [{"hour_offset": 1, "estimated_litres": 42.5}],
            "total_predicted_litres": 920.0,
            "prediction_range": {"min": 850.0, "max": 990.0},
            "confidence": 0.91,
            "last_updated": "2026-12-06T12:00:00Z",
        }

    def predict_stockout(self, station_id, grade_id, available_litres, capacity_litres, sales_history):
        return {
            "hours_until_stockout": 18.5,
            "risk_level": "medium",
            "prediction_range": {"min": 15.0, "max": 22.0},
            "last_updated": "2026-12-06T12:00:00Z",
        }

    def recommend_stations(self, stations_context, latitude, longitude, grade_id, requested_litres):
        return {
            "recommendations": [
                {"station_id": s["station_id"], "station_name": s["name"], "score": 95.0}
                for s in stations_context
            ],
            "last_updated": "2026-12-06T12:00:00Z",
        }

    def predict_refueling(self, vehicle_context, fillup_history):
        return {
            "vehicle_id": vehicle_context["vehicle_id"],
            "estimated_days_until_refuel": 4.2,
            "recommended_litres": 32.0,
            "prediction_range": {"min": 3.5, "max": 5.0},
            "last_updated": "2026-12-06T12:00:00Z",
        }


def test_ai_fallback_mode_returns_basic_estimate(client):
    mgr_headers = auth_headers(client, "manager1@test.com", "Manager@123")
    cust_headers = auth_headers(client, "customer1@test.com", "Customer@123")

    # Create a vehicle for customer
    veh_res = client.post(
        "/api/users/vehicles",
        headers=cust_headers,
        json={"make": "Honda", "model": "Civic", "fuel_grade_id": 2, "tank_capacity_litres": 45.0},
    )
    assert veh_res.status_code == 201
    vehicle_id = veh_res.json()["data"]["vehicle_id"]

    # 1. Demand forecast fallback
    d = client.get("/api/ai/demand-forecast?station_id=1&grade_id=1&hours_ahead=12", headers=mgr_headers)
    assert d.status_code == 200
    assert d.json()["data"]["label"] == "Basic estimate"
    assert d.json()["data"]["is_fallback"] is True

    # 2. Stock-out prediction fallback
    s = client.get("/api/ai/stockout-prediction?station_id=1&grade_id=1", headers=mgr_headers)
    assert s.status_code == 200
    assert s.json()["data"]["label"] == "Basic estimate"
    assert s.json()["data"]["is_fallback"] is True

    # 3. Station recommendation fallback (never hides verified active stations)
    r = client.get("/api/ai/station-recommendations?latitude=23.75&longitude=90.38&grade_id=1")
    assert r.status_code == 200
    assert r.json()["data"]["label"] == "Basic estimate"
    assert r.json()["data"]["data"]["total_verified_stations"] == 1
    assert len(r.json()["data"]["data"]["recommendations"]) == 1

    # 4. Refueling prediction fallback
    rf = client.get(f"/api/ai/refueling-prediction?vehicle_id={vehicle_id}", headers=cust_headers)
    assert rf.status_code == 200
    assert rf.json()["data"]["label"] == "Basic estimate"
    assert rf.json()["data"]["is_fallback"] is True


def test_ai_trained_provider_returns_prediction_when_sufficient_data(client):
    mgr_headers = auth_headers(client, "manager1@test.com", "Manager@123")
    cust_headers = auth_headers(client, "customer1@test.com", "Customer@123")

    # Seed 5 sales records so MIN_SALES_HISTORY_FOR_ML is satisfied
    for _ in range(5):
        res = client.post(
            "/api/sales/record",
            headers=mgr_headers,
            json={"station_id": 1, "grade_id": 1, "litres_sold": 25.0},
        )
        assert res.status_code == 201

    # Create vehicle + 3 fillup logs
    veh_res = client.post(
        "/api/users/vehicles",
        headers=cust_headers,
        json={"make": "Toyota", "model": "Premio", "fuel_grade_id": 2, "tank_capacity_litres": 50.0},
    )
    vehicle_id = veh_res.json()["data"]["vehicle_id"]
    for _ in range(3):
        f_res = client.post(
            "/api/users/fillups",
            headers=cust_headers,
            json={"vehicle_id": vehicle_id, "grade_id": 2, "litres": 20.0},
        )
        assert f_res.status_code == 201

    register_ai_provider(MockTrainedAIProvider())
    try:
        d = client.get("/api/ai/demand-forecast?station_id=1&grade_id=1", headers=mgr_headers)
        assert d.status_code == 200
        assert d.json()["data"]["label"] == "Prediction"
        assert d.json()["data"]["is_fallback"] is False
        assert d.json()["data"]["prediction_range"] == {"min": 850.0, "max": 990.0}
        assert d.json()["data"]["last_updated"] == "2026-12-06T12:00:00Z"

        rf = client.get(f"/api/ai/refueling-prediction?vehicle_id={vehicle_id}", headers=cust_headers)
        assert rf.status_code == 200
        assert rf.json()["data"]["label"] == "Prediction"
        assert rf.json()["data"]["model_version"] == "mock-ml-2.1"
    finally:
        clear_ai_provider()
