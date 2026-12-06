import re
from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from backend.app.core.config import settings
from backend.app.core.security import (
    create_access_token,
    hash_password,
    revoke_token,
    verify_password,
)
from backend.app.models.inventory import Inventory, InventoryLog
from backend.app.models.order import DeliveryPartner
from backend.app.models.station import FuelGrade, Station
from backend.app.models.user import User
from backend.app.schemas.auth import (
    ChangePasswordRequest,
    LoginRequest,
    RegisterRequest,
)

EMAIL_REGEX = re.compile(r"^[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+$")
VALID_ROLES = ("customer", "manager", "delivery_partner", "admin")


def _validate_password_strength(password: str) -> None:
    if len(password) < 6:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Password must be at least 6 characters long.",
        )
    if not any(c.isalpha() for c in password) or not any(c.isdigit() for c in password):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Password must contain both letters and numbers.",
        )


def register_user(db: Session, req: RegisterRequest) -> dict:
    name = req.name.strip()
    email = req.email.strip().lower()
    role = req.role.strip().lower()
    phone = (req.phone or "").strip() or None

    if len(name) < 2:
        raise HTTPException(status_code=400, detail="Full Name must be at least 2 characters long.")
    if not EMAIL_REGEX.match(email):
        raise HTTPException(status_code=400, detail="Please provide a valid email address.")
    _validate_password_strength(req.password)

    if role not in VALID_ROLES:
        raise HTTPException(
            status_code=400,
            detail=f"Invalid role '{role}'. Must be one of: {', '.join(VALID_ROLES)}.",
        )

    existing = db.query(User).filter(User.email == email).first()
    if existing:
        raise HTTPException(status_code=400, detail="An account with this email address already exists.")

    if role == "manager":
        st_name = (req.station_name or "").strip()
        st_addr = (req.station_address or "").strip()
        lic_no = (req.license_no or "").strip()
        if not st_name:
            raise HTTPException(status_code=400, detail="Station Name is required for Station Manager registration.")
        if not st_addr:
            raise HTTPException(status_code=400, detail="Station Address is required.")
        if not lic_no:
            raise HTTPException(status_code=400, detail="Trade/Operating License Number is required.")
        if db.query(Station).filter(Station.license_no == lic_no).first():
            raise HTTPException(status_code=400, detail="A station with this license number is already registered.")

    if role == "delivery_partner":
        plate = (req.vehicle_plate or "").strip()
        lic_no = (req.license_no or "").strip()
        if not plate:
            raise HTTPException(status_code=400, detail="Vehicle plate number is required for Delivery Partner registration.")
        if not lic_no:
            raise HTTPException(status_code=400, detail="Driving license number is required for Delivery Partner registration.")

    pwd_hash, salt = hash_password(req.password)
    user = User(
        name=name,
        email=email,
        phone=phone,
        password_hash=pwd_hash,
        salt=salt,
        role=role,
        status="active",
    )
    db.add(user)
    db.flush()

    station_info = None
    partner_info = None

    if role == "manager":
        station = Station(
            manager_id=user.user_id,
            name=req.station_name.strip(),
            address=req.station_address.strip(),
            latitude=req.latitude if req.latitude is not None else 23.7500,
            longitude=req.longitude if req.longitude is not None else 90.3800,
            license_no=req.license_no.strip(),
            verification_status="pending",
            is_active=True,
        )
        db.add(station)
        db.flush()

        grades = db.query(FuelGrade).filter(FuelGrade.is_active == True).all()
        for g in grades:
            db.add(
                Inventory(
                    station_id=station.station_id,
                    grade_id=g.grade_id,
                    opening_litres=0.0,
                    current_litres=0.0,
                    reserved_litres=0.0,
                    capacity_litres=settings.DEFAULT_TANK_CAPACITY_LITRES,
                    updated_by=user.user_id,
                )
            )
            db.add(
                InventoryLog(
                    station_id=station.station_id,
                    grade_id=g.grade_id,
                    litres=0.0,
                    previous_litres=0.0,
                    change_litres=0.0,
                    action="INITIAL_SETUP",
                    notes="Initial tank setup on manager registration",
                    recorded_by=user.user_id,
                )
            )

        station_info = {
            "station_id": station.station_id,
            "name": station.name,
            "status": station.verification_status,
        }

    elif role == "delivery_partner":
        partner = DeliveryPartner(
            user_id=user.user_id,
            vehicle_type=(req.vehicle_type or "motorcycle").strip(),
            vehicle_plate=req.vehicle_plate.strip(),
            license_no=req.license_no.strip(),
            service_area=(req.service_area or "").strip() or None,
            verification_status="pending",
            is_available=True,
            is_active=True,
        )
        db.add(partner)
        db.flush()
        partner_info = {
            "partner_id": partner.partner_id,
            "vehicle_type": partner.vehicle_type,
            "vehicle_plate": partner.vehicle_plate,
            "verification_status": partner.verification_status,
        }

    db.commit()

    result = {
        "user_id": user.user_id,
        "name": user.name,
        "email": user.email,
        "phone": user.phone,
        "role": user.role,
        "status": user.status,
    }
    if station_info is not None:
        result["station"] = station_info
    if partner_info is not None:
        result["delivery_partner"] = partner_info
    return result


def authenticate_user(db: Session, req: LoginRequest) -> dict:
    email = req.email.strip().lower()
    user = db.query(User).filter(User.email == email).first()

    if not user or not verify_password(user.password_hash, user.salt, req.password):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password.",
        )

    if user.status != "active":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Account is disabled or suspended. Please contact system administrator.",
        )

    token = create_access_token(user.user_id, user.email, user.role, user.name)
    return {
        "user_id": user.user_id,
        "name": user.name,
        "email": user.email,
        "phone": user.phone,
        "role": user.role,
        "status": user.status,
        "token": token,
        "access_token": token,
        "token_type": "bearer",
    }


def logout_user(db: Session, token: str) -> None:
    if not token or not revoke_token(token, db):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid or missing token for logout.",
        )


def change_password(db: Session, user: User, req: ChangePasswordRequest) -> None:
    if not verify_password(user.password_hash, user.salt, req.current_password):
        raise HTTPException(status_code=400, detail="Current password is incorrect.")
    _validate_password_strength(req.new_password)
    pwd_hash, salt = hash_password(req.new_password)
    user.password_hash = pwd_hash
    user.salt = salt
    db.commit()
