from datetime import timedelta

from backend.app.models.inventory import Inventory
from backend.app.utils.datetime_utils import utc_now
from backend.tests.conftest import auth_headers


def test_station_visibility_verification_and_activation(client):
    # Public sees only verified active stations (station 1)
    res = client.get("/api/stations/")
    assert res.status_code == 200
    assert len(res.json()["data"]) == 1
    assert res.json()["data"][0]["station_id"] == 1

    # Manager 1 updates own station details, blocked from station 2
    mgr1_headers = auth_headers(client, "manager1@test.com", "Manager@123")
    upd = client.put(
        "/api/stations/1",
        headers=mgr1_headers,
        json={"name": "Dhanmondi Fuel Hub Updated"},
    )
    assert upd.status_code == 200
    assert upd.json()["data"]["name"] == "Dhanmondi Fuel Hub Updated"

    forbidden = client.put("/api/stations/2", headers=mgr1_headers, json={"name": "Hacked"})
    assert forbidden.status_code == 403

    # Admin verifies station 2 -> now 2 stations visible publicly
    admin_headers = auth_headers(client, "admin@test.com", "Admin@123")
    ver = client.patch("/api/admin/stations/2/verify?status=verified", headers=admin_headers)
    assert ver.status_code == 200
    assert len(client.get("/api/stations/").json()["data"]) == 2

    # Admin deactivates station 2 -> hidden from public
    deact = client.patch(
        "/api/admin/stations/2/activation",
        headers=admin_headers,
        json={"is_active": False},
    )
    assert deact.status_code == 200
    assert len(client.get("/api/stations/").json()["data"]) == 1


def test_inventory_rules_low_stock_and_stale_detection(client, test_db):
    mgr1_headers = auth_headers(client, "manager1@test.com", "Manager@123")

    # Negative stock rejected (422 from Pydantic ge=0)
    neg = client.put(
        "/api/inventory/update",
        headers=mgr1_headers,
        json={"station_id": 1, "grade_id": 1, "current_litres": -10},
    )
    assert neg.status_code == 422

    # Over tank capacity rejected
    over = client.put(
        "/api/inventory/update",
        headers=mgr1_headers,
        json={"station_id": 1, "grade_id": 1, "current_litres": 20000},
    )
    assert over.status_code == 400

    # Update below 20% triggers low stock status and alert
    low = client.put(
        "/api/inventory/update",
        headers=mgr1_headers,
        json={"station_id": 1, "grade_id": 1, "current_litres": 1500},
    )
    assert low.status_code == 200
    assert low.json()["data"]["status"] == "low"
    assert low.json()["data"]["is_low_stock"] is True

    alerts = client.get("/api/inventory/station/1/alerts", headers=mgr1_headers)
    assert alerts.status_code == 200
    assert len(alerts.json()["data"]) >= 1
    assert alerts.json()["data"][0]["alert_type"] == "low_stock"

    # Restock resolves low stock alert automatically
    restock = client.put(
        "/api/inventory/update",
        headers=mgr1_headers,
        json={"station_id": 1, "grade_id": 1, "current_litres": 7000},
    )
    assert restock.status_code == 200
    assert restock.json()["data"]["status"] == "available"
    alerts_after = client.get("/api/inventory/station/1/alerts", headers=mgr1_headers)
    assert len(alerts_after.json()["data"]) == 0

    # Inventory logs recorded
    logs = client.get("/api/inventory/station/1/logs", headers=mgr1_headers)
    assert logs.status_code == 200
    assert len(logs.json()["data"]) >= 2

    # Stale > 6 hours check
    db = test_db()
    try:
        inv = db.query(Inventory).filter(Inventory.station_id == 1, Inventory.grade_id == 1).first()
        inv.updated_at = utc_now() - timedelta(hours=7)
        db.commit()
    finally:
        db.close()

    inv_res = client.get("/api/inventory/station/1", headers=mgr1_headers)
    petrol = [x for x in inv_res.json()["data"] if x["grade_id"] == 1][0]
    assert petrol["is_stale"] is True
    assert petrol["status"] == "stale"
