from backend.tests.conftest import auth_headers


def test_full_cod_order_and_delivery_workflow(client):
    cust_headers = auth_headers(client, "customer1@test.com", "Customer@123")
    mgr1_headers = auth_headers(client, "manager1@test.com", "Manager@123")
    rider1_headers = auth_headers(client, "rider1@test.com", "Rider@123")

    # Non-COD payment method rejected
    bad_pay = client.post(
        "/api/orders/",
        headers=cust_headers,
        json={
            "station_id": 1,
            "grade_id": 2,
            "quantity_litres": 10.0,
            "delivery_address": "House 12, Road 4, Dhanmondi",
            "payment_method": "CARD",
        },
    )
    assert bad_pay.status_code == 400

    # Quantity exceeding max_order_quantity_litres (default 50L) rejected
    over_max = client.post(
        "/api/orders/",
        headers=cust_headers,
        json={
            "station_id": 1,
            "grade_id": 2,
            "quantity_litres": 100.0,
            "delivery_address": "House 12, Road 4, Dhanmondi",
        },
    )
    assert over_max.status_code == 400

    # Place valid COD order (10 L Octane @ 130 + 50 fee = 1350)
    place = client.post(
        "/api/orders/",
        headers=cust_headers,
        json={
            "station_id": 1,
            "grade_id": 2,
            "quantity_litres": 10.0,
            "delivery_address": "House 12, Road 4, Dhanmondi",
        },
    )
    assert place.status_code == 201
    order = place.json()["data"]
    order_id = order["order_id"]
    assert order["status"] == "Placed"
    assert order["payment_method"] == "COD"
    assert order["total_amount"] == 1350.0
    assert order["stock_reserved"] is False

    # Cannot mark Ready before Accepted
    bad_ready = client.post(f"/api/orders/{order_id}/ready", headers=mgr1_headers)
    assert bad_ready.status_code == 400

    # Manager accepts order -> stock reserved (10 L)
    acc = client.post(f"/api/orders/{order_id}/accept", headers=mgr1_headers)
    assert acc.status_code == 200
    assert acc.json()["data"]["status"] == "Accepted"
    assert acc.json()["data"]["stock_reserved"] is True

    inv_after_accept = client.get("/api/inventory/station/1", headers=mgr1_headers).json()["data"]
    octane = [x for x in inv_after_accept if x["grade_id"] == 2][0]
    assert octane["current_litres"] == 4000.0
    assert octane["reserved_litres"] == 10.0
    assert octane["available_now"] == 3990.0

    # Unverified partner (partner_id=2) cannot be assigned
    unverified_assign = client.post(
        f"/api/delivery/assign/{order_id}",
        headers=mgr1_headers,
        json={"partner_id": 2},
    )
    assert unverified_assign.status_code == 400

    # Auto-assign selects verified available partner (partner_id=1)
    assign = client.post(f"/api/delivery/assign/{order_id}", headers=mgr1_headers)
    assert assign.status_code == 200
    assert assign.json()["data"]["delivery_partner_id"] == 1

    # Partner cannot be double-booked with a second order
    place2 = client.post(
        "/api/orders/",
        headers=cust_headers,
        json={
            "station_id": 1,
            "grade_id": 2,
            "quantity_litres": 5.0,
            "delivery_address": "House 99, Dhanmondi",
        },
    )
    order2_id = place2.json()["data"]["order_id"]
    client.post(f"/api/orders/{order2_id}/accept", headers=mgr1_headers)
    double_book = client.post(f"/api/delivery/assign/{order2_id}", headers=mgr1_headers)
    assert double_book.status_code == 409

    # Manager marks order 1 Ready for pickup
    ready = client.post(f"/api/orders/{order_id}/ready", headers=mgr1_headers)
    assert ready.status_code == 200
    assert ready.json()["data"]["status"] == "Ready for pickup"

    # Delivery partner cannot deliver before Out for delivery
    bad_del = client.patch(
        f"/api/delivery/orders/{order_id}/status",
        headers=rider1_headers,
        json={"status": "Delivered"},
    )
    assert bad_del.status_code == 400

    # Delivery partner marks Out for delivery -> Delivered
    ofd = client.patch(
        f"/api/delivery/orders/{order_id}/status",
        headers=rider1_headers,
        json={"status": "Out for delivery"},
    )
    assert ofd.status_code == 200
    assert ofd.json()["data"]["status"] == "Out for delivery"

    # Customer cannot cancel once Out for delivery
    late_cancel = client.post(f"/api/orders/{order_id}/cancel", headers=cust_headers)
    assert late_cancel.status_code == 400

    deliv = client.patch(
        f"/api/delivery/orders/{order_id}/status",
        headers=rider1_headers,
        json={"status": "Delivered"},
    )
    assert deliv.status_code == 200
    assert deliv.json()["data"]["status"] == "Delivered"
    assert deliv.json()["data"]["stock_deducted"] is True

    # Duplicate delivery transition prevented
    dup_deliv = client.patch(
        f"/api/delivery/orders/{order_id}/status",
        headers=rider1_headers,
        json={"status": "Delivered"},
    )
    assert dup_deliv.status_code == 400

    # Stock deducted properly & partner now free for order 2!
    inv_after_deliv = client.get("/api/inventory/station/1", headers=mgr1_headers).json()["data"]
    octane2 = [x for x in inv_after_deliv if x["grade_id"] == 2][0]
    assert octane2["current_litres"] == 3990.0
    assert octane2["reserved_litres"] == 5.0  # only order 2's 5L remains reserved

    # Customer cancels order 2 -> reserved 5L released!
    cancel2 = client.post(
        f"/api/orders/{order2_id}/cancel",
        headers=cust_headers,
        json={"reason": "Changed mind"},
    )
    assert cancel2.status_code == 200
    assert cancel2.json()["data"]["status"] == "Cancelled"
    assert cancel2.json()["data"]["stock_reserved"] is False

    inv_final = client.get("/api/inventory/station/1", headers=mgr1_headers).json()["data"]
    octane3 = [x for x in inv_final if x["grade_id"] == 2][0]
    assert octane3["reserved_litres"] == 0.0
    assert octane3["available_now"] == 3990.0
