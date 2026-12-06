import os
import sys
from pathlib import Path

# Ensure project root is importable when running pytest from any cwd
PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

os.environ["SMARTFUEL_SKIP_LIFESPAN_INIT"] = "1"

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker

from backend.app.ai_integration.interfaces import clear_ai_provider
from backend.app.core.security import hash_password
from backend.app.database import Base, get_db
from backend.app.main import create_app
from backend.app.models.inventory import Inventory
from backend.app.models.order import DeliveryPartner
from backend.app.models.station import FuelGrade, FuelPrice, Station
from backend.app.models.user import User
from backend.app.services.settings_helper import ensure_default_settings
from backend.app.utils.datetime_utils import utc_now


@pytest.fixture()
def test_db(tmp_path):
    db_file = tmp_path / "test_smartfuel.db"
    db_url = f"sqlite:///{db_file.as_posix()}"
    engine = create_engine(db_url, connect_args={"check_same_thread": False}, future=True)

    @event.listens_for(engine, "connect")
    def _pragma(dbapi_connection, connection_record):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    import backend.app.models  # noqa: F401
    Base.metadata.create_all(bind=engine)
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine, future=True)

    db = TestingSessionLocal()
    try:
        ensure_default_settings(db)
        now = utc_now()
        # Seed Fuel Grades and Official Prices
        for gid, gname, price in [(1, "Petrol", 125.0), (2, "Octane", 130.0), (3, "Diesel", 109.0)]:
            db.add(FuelGrade(grade_id=gid, name=gname, is_active=True))
            db.add(FuelPrice(grade_id=gid, price_per_litre=price, effective_from=now, is_current=True))
        db.flush()

        # Seed standard actors
        actors = [
            ("Admin User", "admin@test.com", "01700000001", "Admin@123", "admin"),
            ("Manager One", "manager1@test.com", "01700000002", "Manager@123", "manager"),
            ("Manager Two", "manager2@test.com", "01700000003", "Manager@123", "manager"),
            ("Customer One", "customer1@test.com", "01700000004", "Customer@123", "customer"),
            ("Rider Verified", "rider1@test.com", "01700000005", "Rider@123", "delivery_partner"),
            ("Rider Pending", "rider2@test.com", "01700000006", "Rider@123", "delivery_partner"),
        ]
        users = {}
        for name, email, phone, pwd, role in actors:
            h, s = hash_password(pwd)
            u = User(name=name, email=email, phone=phone, password_hash=h, salt=s, role=role, status="active")
            db.add(u)
            db.flush()
            users[email] = u

        # Station 1 (Verified, Active) for Manager One
        st1 = Station(
            manager_id=users["manager1@test.com"].user_id,
            name="Dhanmondi Fuel Hub",
            address="Road 7, Dhanmondi, Dhaka",
            latitude=23.7465,
            longitude=90.3760,
            license_no="LIC-TEST-001",
            verification_status="verified",
            is_active=True,
            verified_by=users["admin@test.com"].user_id,
            verified_at=now,
        )
        # Station 2 (Pending) for Manager Two
        st2 = Station(
            manager_id=users["manager2@test.com"].user_id,
            name="Mirpur Fuel Center",
            address="Mirpur 10, Dhaka",
            latitude=23.8069,
            longitude=90.3687,
            license_no="LIC-TEST-002",
            verification_status="pending",
            is_active=True,
        )
        db.add_all([st1, st2])
        db.flush()

        for gid, qty in [(1, 5000.0), (2, 4000.0), (3, 3000.0)]:
            db.add(
                Inventory(
                    station_id=st1.station_id,
                    grade_id=gid,
                    opening_litres=qty,
                    current_litres=qty,
                    reserved_litres=0.0,
                    capacity_litres=10000.0,
                    updated_at=now,
                    updated_by=users["manager1@test.com"].user_id,
                )
            )
            db.add(
                Inventory(
                    station_id=st2.station_id,
                    grade_id=gid,
                    opening_litres=2000.0,
                    current_litres=2000.0,
                    reserved_litres=0.0,
                    capacity_litres=10000.0,
                    updated_at=now,
                    updated_by=users["manager2@test.com"].user_id,
                )
            )

        # Delivery partners
        dp1 = DeliveryPartner(
            user_id=users["rider1@test.com"].user_id,
            vehicle_type="motorcycle",
            vehicle_plate="DHK-11-2233",
            license_no="DL-001",
            service_area="Dhanmondi",
            verification_status="verified",
            is_available=True,
            is_active=True,
            verified_by=users["admin@test.com"].user_id,
            verified_at=now,
        )
        dp2 = DeliveryPartner(
            user_id=users["rider2@test.com"].user_id,
            vehicle_type="van",
            vehicle_plate="DHK-22-4455",
            license_no="DL-002",
            service_area="Mirpur",
            verification_status="pending",
            is_available=True,
            is_active=True,
        )
        db.add_all([dp1, dp2])
        db.commit()
    finally:
        db.close()

    yield TestingSessionLocal
    clear_ai_provider()
    engine.dispose()


@pytest.fixture()
def client(test_db):
    app = create_app()

    def override_get_db():
        db = test_db()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as c:
        yield c


def auth_headers(client: TestClient, email: str, password: str) -> dict[str, str]:
    res = client.post("/api/auth/login", json={"email": email, "password": password})
    assert res.status_code == 200, res.text
    token = res.json()["data"]["token"]
    return {"Authorization": f"Bearer {token}"}
