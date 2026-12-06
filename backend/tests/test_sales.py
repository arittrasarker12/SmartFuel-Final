from backend.tests.conftest import auth_headers


def test_sales_recording_validation_and_summaries(client):
    mgr1_headers = auth_headers(client, "manager1@test.com", "Manager@123")

    # Record valid sale of 100L Petrol (official price 125.0 -> 12,500 BDT)
    sale_res = client.post(
        "/api/sales/record",
        headers=mgr1_headers,
        json={"station_id": 1, "grade_id": 1, "litres_sold": 100.0},
    )
    assert sale_res.status_code == 201
    data = sale_res.json()["data"]
    assert data["unit_price"] == 125.0
    assert data["total_price"] == 12500.0
    assert data["remaining_stock"] == 4900.0

    # Reject sale exceeding available stock
    too_much = client.post(
        "/api/sales/record",
        headers=mgr1_headers,
        json={"station_id": 1, "grade_id": 1, "litres_sold": 9999.0},
    )
    assert too_much.status_code == 400

    # Reject sale for another manager's station
    other = client.post(
        "/api/sales/record",
        headers=mgr1_headers,
        json={"station_id": 2, "grade_id": 1, "litres_sold": 10.0},
    )
    assert other.status_code == 403

    # Daily sales and summary endpoints
    daily = client.get("/api/sales/station/1/daily", headers=mgr1_headers)
    assert daily.status_code == 200
    assert daily.json()["data"]["total_litres_sold"] == 100.0

    summary = client.get("/api/sales/summary", headers=mgr1_headers)
    assert summary.status_code == 200
    assert summary.json()["data"]["total_revenue"] == 12500.0
    assert len(summary.json()["data"]["daily_series"]) == 1
