from backend.tests.conftest import auth_headers


def test_admin_permissions_and_management(client):
    mgr_headers = auth_headers(client, "manager1@test.com", "Manager@123")
    admin_headers = auth_headers(client, "admin@test.com", "Admin@123")

    # Station manager cannot modify official prices or settings
    assert (
        client.put(
            "/api/admin/prices",
            headers=mgr_headers,
            json={"grade_id": 1, "new_price": 999.0},
        ).status_code
        == 403
    )
    assert (
        client.put(
            "/api/admin/settings/max_order_quantity_litres",
            headers=mgr_headers,
            json={"setting_value": "200"},
        ).status_code
        == 403
    )

    # Admin updates official price and settings
    upd_price = client.put(
        "/api/admin/prices",
        headers=admin_headers,
        json={"grade_id": 1, "new_price": 128.5},
    )
    assert upd_price.status_code == 200
    assert upd_price.json()["data"]["price_per_litre"] == 128.5

    upd_setting = client.put(
        "/api/admin/settings/max_order_quantity_litres",
        headers=admin_headers,
        json={"setting_value": "75"},
    )
    assert upd_setting.status_code == 200
    assert upd_setting.json()["data"]["setting_value"] == "75"

    # Admin verifies pending delivery partner #2
    ver_dp = client.post(
        "/api/admin/delivery-partners/2/verify",
        headers=admin_headers,
        json={"status": "verified"},
    )
    assert ver_dp.status_code == 200
    assert ver_dp.json()["data"]["verification_status"] == "verified"

    # Admin can view users and overview
    users = client.get("/api/admin/users", headers=admin_headers)
    assert users.status_code == 200
    assert len(users.json()["data"]["users"]) == 6

    overview = client.get("/api/admin/overview", headers=admin_headers)
    assert overview.status_code == 200
    ov = overview.json()["data"]
    assert ov["total_users"] == 6
    assert ov["total_stations"] == 2
    assert ov["total_delivery_partners"] == 2
