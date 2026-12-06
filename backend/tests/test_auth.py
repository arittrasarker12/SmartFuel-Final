from backend.tests.conftest import auth_headers


def test_register_customer_manager_and_delivery_partner(client):
    # Customer registration
    res = client.post(
        "/api/auth/register",
        json={
            "name": "New Customer",
            "email": "newcust@example.com",
            "password": "Password1",
            "phone": "01712345678",
            "role": "customer",
        },
    )
    assert res.status_code == 201
    assert res.json()["data"]["role"] == "customer"

    # Duplicate email rejected
    dup = client.post(
        "/api/auth/register",
        json={
            "name": "Dup",
            "email": "newcust@example.com",
            "password": "Password1",
            "role": "customer",
        },
    )
    assert dup.status_code == 400

    # Manager registration creates pending station
    mgr_res = client.post(
        "/api/auth/register",
        json={
            "name": "New Manager",
            "email": "newmgr@example.com",
            "password": "Password1",
            "role": "manager",
            "station_name": "Uttara Fuel Station",
            "station_address": "Sector 7, Uttara, Dhaka",
            "license_no": "LIC-UTT-999",
        },
    )
    assert mgr_res.status_code == 201
    assert mgr_res.json()["data"]["station"]["status"] == "pending"

    # Delivery Partner registration creates pending partner
    dp_res = client.post(
        "/api/auth/register",
        json={
            "name": "New Rider",
            "email": "newrider@example.com",
            "password": "Password1",
            "role": "delivery_partner",
            "vehicle_type": "motorcycle",
            "vehicle_plate": "DHK-99-1111",
            "license_no": "DL-999",
        },
    )
    assert dp_res.status_code == 201
    assert dp_res.json()["data"]["delivery_partner"]["verification_status"] == "pending"


def test_jwt_login_logout_and_role_access(client):
    # Protected endpoint without token fails with 401
    unauth = client.get("/api/auth/me")
    assert unauth.status_code == 401

    headers = auth_headers(client, "customer1@test.com", "Customer@123")
    me = client.get("/api/auth/me", headers=headers)
    assert me.status_code == 200
    assert me.json()["data"]["email"] == "customer1@test.com"

    # Customer cannot access admin or manager endpoints
    assert client.get("/api/admin/overview", headers=headers).status_code == 403
    assert client.get("/api/stations/my-station", headers=headers).status_code == 403

    # Logout revokes token
    logout = client.post("/api/auth/logout", headers=headers)
    assert logout.status_code == 200
    assert client.get("/api/auth/me", headers=headers).status_code == 401


def test_invalid_login_rejected(client):
    res = client.post("/api/auth/login", json={"email": "customer1@test.com", "password": "WrongPassword1"})
    assert res.status_code == 401
