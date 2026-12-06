from backend.tests.conftest import auth_headers


def test_legacy_frontend_compatibility_endpoints(client):
    # Public customer endpoints
    st = client.get("/api/customer/stations")
    assert st.status_code == 200
    assert len(st.json()["data"]) == 1

    summ = client.get("/api/customer/summary")
    assert summ.status_code == 200
    assert len(summ.json()["data"]) == 3

    # Manager endpoints
    mgr_headers = auth_headers(client, "manager1@test.com", "Manager@123")
    inv = client.get("/api/manager/inventory", headers=mgr_headers)
    assert inv.status_code == 200
    assert inv.json()["data"]["station"]["station_id"] == 1

    upd = client.post(
        "/api/manager/inventory/update",
        headers=mgr_headers,
        json={"station_id": 1, "grade_id": 1, "current_litres": 6000.0},
    )
    assert upd.status_code == 200

    sale = client.post(
        "/api/manager/sales/record",
        headers=mgr_headers,
        json={"station_id": 1, "grade_id": 1, "litres_sold": 50.0},
    )
    assert sale.status_code == 200

    assert client.get("/api/manager/sales/history", headers=mgr_headers).status_code == 200
    assert client.get("/api/manager/inventory/logs", headers=mgr_headers).status_code == 200


def test_delivery_failure_releases_stock_and_partner_and_ratings_notifications(client):
    cust_headers = auth_headers(client, "customer1@test.com", "Customer@123")
    mgr1_headers = auth_headers(client, "manager1@test.com", "Manager@123")
    rider1_headers = auth_headers(client, "rider1@test.com", "Rider@123")

    # Place -> Accept -> Assign -> Ready -> Out for delivery -> Failed
    order_id = client.post(
        "/api/orders/",
        headers=cust_headers,
        json={
            "station_id": 1,
            "grade_id": 1,
            "quantity_litres": 20.0,
            "delivery_address": "House 5, Road 2, Dhanmondi",
        },
    ).json()["data"]["order_id"]

    assert client.post(f"/api/orders/{order_id}/accept", headers=mgr1_headers).status_code == 200
    assert client.post(f"/api/delivery/assign/{order_id}", headers=mgr1_headers).status_code == 200
    assert client.post(f"/api/orders/{order_id}/ready", headers=mgr1_headers).status_code == 200
    assert (
        client.patch(
            f"/api/delivery/orders/{order_id}/status",
            headers=rider1_headers,
            json={"status": "Out for delivery"},
        ).status_code
        == 200
    )

    fail_res = client.patch(
        f"/api/delivery/orders/{order_id}/status",
        headers=rider1_headers,
        json={"status": "Failed", "reason": "Customer unreachable"},
    )
    assert fail_res.status_code == 200
    assert fail_res.json()["data"]["status"] == "Failed"
    assert fail_res.json()["data"]["stock_reserved"] is False
    assert fail_res.json()["data"]["stock_deducted"] is False

    # Stock remains intact and unreserved
    inv = client.get("/api/inventory/station/1", headers=mgr1_headers).json()["data"]
    petrol = [x for x in inv if x["grade_id"] == 1][0]
    assert petrol["current_litres"] == 5000.0
    assert petrol["reserved_litres"] == 0.0

    # Partner is free again
    elig = client.get("/api/delivery/eligible-partners", headers=mgr1_headers).json()["data"]
    assert len(elig) == 1

    # Customer notifications received
    notifs = client.get("/api/users/notifications", headers=cust_headers).json()["data"]
    assert len(notifs) >= 3
    nid = notifs[0]["notification_id"]
    assert client.post(f"/api/users/notifications/{nid}/read", headers=cust_headers).status_code == 200

    # Customer submits station rating
    rating_res = client.post(
        "/api/users/ratings",
        headers=cust_headers,
        json={"station_id": 1, "order_id": order_id, "score": 5, "comment": "Fast service"},
    )
    assert rating_res.status_code == 201
    ratings_list = client.get("/api/stations/1/ratings").json()["data"]
    assert len(ratings_list) == 1
    assert ratings_list[0]["score"] == 5
