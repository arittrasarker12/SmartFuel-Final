from datetime import datetime, timedelta

from backend.app.core.security import hash_password
from backend.app.database import SessionLocal, init_db
from backend.app.models.inventory import Inventory, InventoryLog, SalesRecord
from backend.app.models.order import DeliveryPartner
from backend.app.models.station import FuelGrade, FuelPrice, Station
from backend.app.models.user import User
from backend.app.models.vehicle import FillupLog, Vehicle
from backend.app.services.settings_helper import ensure_default_settings
from backend.app.utils.datetime_utils import utc_now


def seed_database():
    print("Initializing database schema...")
    init_db()

    db = SessionLocal()
    try:
        ensure_default_settings(db)

        if db.query(User).count() > 0:
            # Ensure at least one delivery partner exists if upgrading an old seeded DB
            if db.query(DeliveryPartner).count() == 0:
                _seed_delivery_partners(db)
                db.commit()
            print("Database already contains user records. Skipping full seed.")
            return

        print("Seeding fuel grades and official prices...")
        grades_data = [
            (1, "Petrol", "Octane 80/87 regular motor spirit", 125.0),
            (2, "Octane", "High-octane 95 RON motor spirit", 130.0),
            (3, "Diesel", "Auto diesel fuel", 109.0),
        ]
        now = utc_now()
        for gid, gname, desc, price in grades_data:
            db.add(FuelGrade(grade_id=gid, name=gname, description=desc, is_active=True))
            db.add(
                FuelPrice(
                    grade_id=gid,
                    price_per_litre=price,
                    effective_from=now,
                    is_current=True,
                )
            )
        db.flush()

        print("Seeding initial users (salted PBKDF2-HMAC-SHA256)...")
        users_spec = [
            ("Engr. Rahat Kabir (Admin)", "admin@smartfuel.com", "01711000001", "Admin@123", "admin"),
            ("Arittra Sarker (Manager)", "manager@dhakaoil.com", "01811000002", "Manager@123", "manager"),
            ("Rafiqul Islam (Manager)", "manager2@gulshan.com", "01911000003", "Manager@123", "manager"),
            ("Kabir Hossain (Manager)", "manager3@mirpur.com", "01611000004", "Manager@123", "manager"),
            ("Tanvir Ahmed (Customer)", "customer@gmail.com", "01511000005", "Customer@123", "customer"),
        ]
        user_map: dict[str, User] = {}
        for name, email, phone, raw_pwd, role in users_spec:
            pwd_hash, salt = hash_password(raw_pwd)
            u = User(
                name=name,
                email=email,
                phone=phone,
                password_hash=pwd_hash,
                salt=salt,
                role=role,
                status="active",
            )
            db.add(u)
            db.flush()
            user_map[email] = u

        admin_user = user_map["admin@smartfuel.com"]
        mgr1 = user_map["manager@dhakaoil.com"]
        mgr2 = user_map["manager2@gulshan.com"]
        mgr3 = user_map["manager3@mirpur.com"]
        cust = user_map["customer@gmail.com"]

        print("Seeding Dhaka fuel stations...")
        st1 = Station(
            manager_id=mgr1.user_id,
            name="Padma Oil Model Station - Dhanmondi",
            address="House 32, Road 7/A, Dhanmondi, Dhaka 1209",
            latitude=23.7465,
            longitude=90.3760,
            license_no="DHK-EXP-2024-0012",
            verification_status="verified",
            is_active=True,
            verified_by=admin_user.user_id,
            verified_at=now,
        )
        st2 = Station(
            manager_id=mgr2.user_id,
            name="Meghna Petroleum Filling Station - Gulshan 2",
            address="Plot 14, Madani Avenue, Gulshan 2, Dhaka 1212",
            latitude=23.7925,
            longitude=90.4167,
            license_no="DHK-EXP-2023-0889",
            verification_status="verified",
            is_active=True,
            verified_by=admin_user.user_id,
            verified_at=now,
        )
        st3 = Station(
            manager_id=mgr3.user_id,
            name="Jamuna Oil Center - Mirpur 10 Roundabout",
            address="Section 10, Mirpur Circle, Dhaka 1216",
            latitude=23.8069,
            longitude=90.3687,
            license_no="DHK-EXP-2026-9901",
            verification_status="pending",
            is_active=True,
        )
        db.add_all([st1, st2, st3])
        db.flush()

        print("Seeding inventory and logs...")
        for gid, stock, cap in [(1, 6800.0, 10000.0), (2, 8200.0, 12000.0), (3, 5400.0, 10000.0)]:
            db.add(
                Inventory(
                    station_id=st1.station_id,
                    grade_id=gid,
                    opening_litres=stock,
                    current_litres=stock,
                    reserved_litres=0.0,
                    capacity_litres=cap,
                    updated_at=now,
                    updated_by=mgr1.user_id,
                )
            )
            db.add(
                InventoryLog(
                    station_id=st1.station_id,
                    grade_id=gid,
                    litres=stock,
                    previous_litres=0.0,
                    change_litres=stock,
                    action="INITIAL_STOCK",
                    recorded_at=now,
                    recorded_by=mgr1.user_id,
                )
            )

        for gid, stock, cap in [(1, 4500.0, 10000.0), (2, 0.0, 10000.0), (3, 1200.0, 10000.0)]:
            db.add(
                Inventory(
                    station_id=st2.station_id,
                    grade_id=gid,
                    opening_litres=stock,
                    current_litres=stock,
                    reserved_litres=0.0,
                    capacity_litres=cap,
                    updated_at=now,
                    updated_by=mgr2.user_id,
                )
            )
            db.add(
                InventoryLog(
                    station_id=st2.station_id,
                    grade_id=gid,
                    litres=stock,
                    previous_litres=0.0,
                    change_litres=stock,
                    action="INITIAL_STOCK",
                    recorded_at=now,
                    recorded_by=mgr2.user_id,
                )
            )

        for gid in (1, 2, 3):
            db.add(
                Inventory(
                    station_id=st3.station_id,
                    grade_id=gid,
                    opening_litres=3000.0,
                    current_litres=3000.0,
                    reserved_litres=0.0,
                    capacity_litres=10000.0,
                    updated_at=now,
                    updated_by=mgr3.user_id,
                )
            )

        print("Seeding sample sales records...")
        sample_sales = [
            (st1.station_id, 2, 45.0, 130.0, now - timedelta(hours=10)),
            (st1.station_id, 1, 30.0, 125.0, now - timedelta(hours=8)),
            (st1.station_id, 3, 120.0, 109.0, now - timedelta(hours=5)),
            (st1.station_id, 2, 60.0, 130.0, now - timedelta(hours=2)),
        ]
        for st_id, gid, l_sold, uprice, ts in sample_sales:
            db.add(
                SalesRecord(
                    station_id=st_id,
                    grade_id=gid,
                    litres_sold=l_sold,
                    unit_price=uprice,
                    total_price=round(l_sold * uprice, 2),
                    sale_type="station_pump",
                    period_start=ts - timedelta(minutes=30),
                    period_end=ts,
                    recorded_by=mgr1.user_id,
                    created_at=ts,
                )
            )

        print("Seeding sample customer vehicle & fillup log...")
        veh = Vehicle(
            user_id=cust.user_id,
            make="Toyota",
            model="Corolla Axio",
            year=2020,
            plate_number="DHAKA-METRO-GA-31-4521",
            fuel_grade_id=2,
            tank_capacity_litres=42.0,
            avg_km_per_litre=14.5,
            current_odometer_km=42500.0,
        )
        db.add(veh)
        db.flush()
        db.add(
            FillupLog(
                vehicle_id=veh.vehicle_id,
                user_id=cust.user_id,
                station_id=st1.station_id,
                grade_id=2,
                litres=30.0,
                odometer_km=42100.0,
                total_cost=3900.0,
                filled_at=now - timedelta(days=6),
            )
        )

        _seed_delivery_partners(db, admin_user_id=admin_user.user_id)
        db.commit()
        print("Database seeding completed successfully.")
    finally:
        db.close()


def _seed_delivery_partners(db, admin_user_id: int | None = None):
    if db.query(User).filter(User.email == "rider@smartfuel.com").first():
        return
    now = utc_now()
    pwd_hash, salt = hash_password("Rider@123")
    rider_user = User(
        name="Kamal Uddin (Delivery Partner)",
        email="rider@smartfuel.com",
        phone="01411000006",
        password_hash=pwd_hash,
        salt=salt,
        role="delivery_partner",
        status="active",
    )
    db.add(rider_user)
    db.flush()
    db.add(
        DeliveryPartner(
            user_id=rider_user.user_id,
            vehicle_type="motorcycle",
            vehicle_plate="DHAKA-METRO-HA-19-8821",
            license_no="DL-DHK-2024-7741",
            service_area="Dhanmondi, Gulshan, Mirpur",
            verification_status="verified",
            is_available=True,
            is_active=True,
            verified_by=admin_user_id,
            verified_at=now,
        )
    )


if __name__ == "__main__":
    seed_database()
