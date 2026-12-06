from typing import Optional

from fastapi import HTTPException
from sqlalchemy import func
from sqlalchemy.orm import Session

from backend.app.models.inventory import Inventory, SalesRecord
from backend.app.models.order import DeliveryPartner, FuelOrder, ORDER_STATUSES
from backend.app.models.station import FuelGrade, FuelPrice, Station
from backend.app.models.system import AppSetting
from backend.app.models.user import Notification, User
from backend.app.schemas.admin import AppSettingUpdateRequest, UserAccountUpdateRequest
from backend.app.services.delivery_service import serialize_partner
from backend.app.services.inventory_service import compute_fuel_status
from backend.app.services.settings_helper import ensure_default_settings
from backend.app.utils.datetime_utils import to_iso, utc_now


def list_users(
    db: Session,
    role: Optional[str] = None,
    status_filter: Optional[str] = None,
) -> dict:
    query = db.query(User)
    if role:
        query = query.filter(User.role == role)
    if status_filter:
        query = query.filter(User.status == status_filter)
    users = query.order_by(User.user_id.desc()).all()

    role_counts = {
        r: c
        for r, c in db.query(User.role, func.count(User.user_id)).group_by(User.role).all()
    }

    return {
        "users": [
            {
                "user_id": u.user_id,
                "name": u.name,
                "email": u.email,
                "phone": u.phone,
                "role": u.role,
                "status": u.status,
                "created_at": to_iso(u.created_at),
            }
            for u in users
        ],
        "role_summary": role_counts,
    }


def update_user_account(
    db: Session,
    admin_user: User,
    target_user_id: int,
    req: UserAccountUpdateRequest,
) -> dict:
    user = db.query(User).filter(User.user_id == target_user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="User not found.")

    if req.status is not None:
        if req.status not in ("active", "inactive", "suspended"):
            raise HTTPException(status_code=400, detail="Invalid status. Must be active, inactive, or suspended.")
        if user.user_id == admin_user.user_id and req.status != "active":
            raise HTTPException(status_code=400, detail="Admin cannot deactivate or suspend their own account.")
        user.status = req.status

    if req.role is not None:
        if req.role not in ("customer", "manager", "delivery_partner", "admin"):
            raise HTTPException(status_code=400, detail="Invalid role specified.")
        if user.user_id == admin_user.user_id and req.role != "admin":
            raise HTTPException(status_code=400, detail="Admin cannot downgrade their own role.")
        user.role = req.role

    user.updated_at = utc_now()
    db.commit()
    db.refresh(user)
    return {
        "user_id": user.user_id,
        "name": user.name,
        "email": user.email,
        "phone": user.phone,
        "role": user.role,
        "status": user.status,
    }


def list_all_stations_admin(
    db: Session, verification_status: Optional[str] = None
) -> list[dict]:
    query = db.query(Station, User).join(User, Station.manager_id == User.user_id)
    if verification_status:
        query = query.filter(Station.verification_status == verification_status)
    rows = query.order_by(Station.station_id.desc()).all()

    return [
        {
            "station_id": st.station_id,
            "name": st.name,
            "address": st.address,
            "latitude": st.latitude,
            "longitude": st.longitude,
            "license_no": st.license_no,
            "verification_status": st.verification_status,
            "is_active": st.is_active,
            "verified_at": to_iso(st.verified_at),
            "created_at": to_iso(st.created_at),
            "manager_id": mgr.user_id,
            "manager_name": mgr.name,
            "manager_email": mgr.email,
            "manager_phone": mgr.phone,
        }
        for st, mgr in rows
    ]


def list_delivery_partners_admin(
    db: Session, verification_status: Optional[str] = None
) -> list[dict]:
    query = db.query(DeliveryPartner, User).join(User, DeliveryPartner.user_id == User.user_id)
    if verification_status:
        query = query.filter(DeliveryPartner.verification_status == verification_status)
    rows = query.order_by(DeliveryPartner.partner_id.desc()).all()
    return [serialize_partner(dp, user) for dp, user in rows]


def verify_delivery_partner(
    db: Session, admin_user: User, partner_id: int, new_status: str
) -> dict:
    if new_status not in ("verified", "pending", "rejected"):
        raise HTTPException(status_code=400, detail="Invalid status. Must be verified, pending, or rejected.")

    row = (
        db.query(DeliveryPartner, User)
        .join(User, DeliveryPartner.user_id == User.user_id)
        .filter(DeliveryPartner.partner_id == partner_id)
        .first()
    )
    if not row:
        raise HTTPException(status_code=404, detail="Delivery partner not found.")
    dp, user = row

    now = utc_now()
    dp.verification_status = new_status
    dp.verified_by = admin_user.user_id
    dp.verified_at = now
    dp.updated_at = now

    db.add(
        Notification(
            user_id=dp.user_id,
            title="Delivery Partner Verification Updated",
            message=f"Your delivery partner verification status is now '{new_status}'.",
            notification_type="verification",
            related_entity_type="delivery_partner",
            related_entity_id=dp.partner_id,
        )
    )
    db.commit()
    db.refresh(dp)
    return serialize_partner(dp, user)


def update_delivery_partner_status(
    db: Session,
    partner_id: int,
    is_active: Optional[bool] = None,
    is_available: Optional[bool] = None,
) -> dict:
    row = (
        db.query(DeliveryPartner, User)
        .join(User, DeliveryPartner.user_id == User.user_id)
        .filter(DeliveryPartner.partner_id == partner_id)
        .first()
    )
    if not row:
        raise HTTPException(status_code=404, detail="Delivery partner not found.")
    dp, user = row

    if is_active is not None:
        dp.is_active = is_active
        if not is_active:
            dp.is_available = False
    if is_available is not None:
        dp.is_available = is_available
    dp.updated_at = utc_now()

    db.commit()
    db.refresh(dp)
    return serialize_partner(dp, user)


def get_official_fuel_prices(db: Session) -> list[dict]:
    rows = (
        db.query(FuelPrice, FuelGrade)
        .join(FuelGrade, FuelPrice.grade_id == FuelGrade.grade_id)
        .filter(FuelPrice.is_current == True)
        .order_by(FuelGrade.grade_id.asc())
        .all()
    )
    return [
        {
            "price_id": fp.price_id,
            "grade_id": fp.grade_id,
            "grade_name": fg.name,
            "price_per_litre": round(fp.price_per_litre, 2),
            "effective_from": to_iso(fp.effective_from),
            "updated_at": to_iso(fp.updated_at),
        }
        for fp, fg in rows
    ]


def update_official_fuel_price(
    db: Session, admin_user: User, grade_id: int, new_price: float
) -> dict:
    if new_price < 0:
        raise HTTPException(status_code=400, detail="Fuel price must be non-negative.")

    grade = db.query(FuelGrade).filter(FuelGrade.grade_id == grade_id).first()
    if not grade:
        raise HTTPException(status_code=404, detail="Fuel grade not found.")

    now = utc_now()
    current_row = (
        db.query(FuelPrice)
        .filter(FuelPrice.grade_id == grade_id, FuelPrice.is_current == True)
        .first()
    )
    if current_row:
        current_row.price_per_litre = float(new_price)
        current_row.effective_from = now
        current_row.set_by = admin_user.user_id
        current_row.updated_at = now
        target = current_row
    else:
        target = FuelPrice(
            grade_id=grade_id,
            price_per_litre=float(new_price),
            effective_from=now,
            is_current=True,
            set_by=admin_user.user_id,
            updated_at=now,
        )
        db.add(target)

    db.commit()
    db.refresh(target)
    return {
        "price_id": target.price_id,
        "grade_id": target.grade_id,
        "grade_name": grade.name,
        "price_per_litre": round(target.price_per_litre, 2),
        "effective_from": to_iso(target.effective_from),
    }


def list_app_settings(db: Session) -> list[dict]:
    ensure_default_settings(db)
    rows = db.query(AppSetting).order_by(AppSetting.setting_key.asc()).all()
    return [
        {
            "setting_key": r.setting_key,
            "setting_value": r.setting_value,
            "description": r.description,
            "updated_at": to_iso(r.updated_at),
        }
        for r in rows
    ]


def update_app_setting(
    db: Session, admin_user: User, key: str, req: AppSettingUpdateRequest
) -> dict:
    ensure_default_settings(db)
    # Basic validation for known numeric settings
    numeric_positive_keys = (
        "low_stock_threshold_pct",
        "stale_inventory_hours",
        "max_order_quantity_litres",
        "stockout_alert_hours",
    )
    if key in numeric_positive_keys:
        try:
            val = float(req.setting_value)
            if val <= 0:
                raise ValueError()
        except ValueError:
            raise HTTPException(status_code=400, detail=f"Setting '{key}' must be a positive number.")
    elif key == "delivery_fee_bdt":
        try:
            val = float(req.setting_value)
            if val < 0:
                raise ValueError()
        except ValueError:
            raise HTTPException(status_code=400, detail="Setting 'delivery_fee_bdt' must be non-negative.")

    now = utc_now()
    row = db.query(AppSetting).filter(AppSetting.setting_key == key).first()
    if row:
        row.setting_value = req.setting_value.strip()
        if req.description is not None:
            row.description = req.description.strip()
        row.updated_by = admin_user.user_id
        row.updated_at = now
    else:
        row = AppSetting(
            setting_key=key,
            setting_value=req.setting_value.strip(),
            description=req.description,
            updated_by=admin_user.user_id,
            updated_at=now,
        )
        db.add(row)

    db.commit()
    db.refresh(row)
    return {
        "setting_key": row.setting_key,
        "setting_value": row.setting_value,
        "description": row.description,
        "updated_at": to_iso(row.updated_at),
    }


def get_admin_system_overview(db: Session) -> dict:
    total_users = db.query(func.count(User.user_id)).scalar() or 0
    users_by_role = {
        r: c for r, c in db.query(User.role, func.count(User.user_id)).group_by(User.role).all()
    }

    total_stations = db.query(func.count(Station.station_id)).scalar() or 0
    verified_stations = (
        db.query(func.count(Station.station_id))
        .filter(Station.verification_status == "verified")
        .scalar()
        or 0
    )
    pending_stations = (
        db.query(func.count(Station.station_id))
        .filter(Station.verification_status == "pending")
        .scalar()
        or 0
    )
    active_stations = (
        db.query(func.count(Station.station_id))
        .filter(Station.verification_status == "verified", Station.is_active == True)
        .scalar()
        or 0
    )

    total_partners = db.query(func.count(DeliveryPartner.partner_id)).scalar() or 0
    verified_partners = (
        db.query(func.count(DeliveryPartner.partner_id))
        .filter(DeliveryPartner.verification_status == "verified")
        .scalar()
        or 0
    )
    available_partners = (
        db.query(func.count(DeliveryPartner.partner_id))
        .filter(
            DeliveryPartner.verification_status == "verified",
            DeliveryPartner.is_active == True,
            DeliveryPartner.is_available == True,
        )
        .scalar()
        or 0
    )

    total_orders = db.query(func.count(FuelOrder.order_id)).scalar() or 0
    orders_by_status = {st: 0 for st in ORDER_STATUSES}
    for st, cnt in db.query(FuelOrder.status, func.count(FuelOrder.order_id)).group_by(FuelOrder.status).all():
        orders_by_status[st] = cnt

    sales_agg = db.query(
        func.coalesce(func.sum(SalesRecord.litres_sold), 0.0),
        func.coalesce(func.sum(SalesRecord.total_price), 0.0),
        func.count(SalesRecord.sale_id),
    ).first()
    total_sales_litres = round(float(sales_agg[0] or 0.0), 2)
    total_sales_revenue = round(float(sales_agg[1] or 0.0), 2)
    total_sales_transactions = int(sales_agg[2] or 0)

    inv_rows = (
        db.query(Inventory, FuelGrade, Station)
        .join(FuelGrade, Inventory.grade_id == FuelGrade.grade_id)
        .join(Station, Inventory.station_id == Station.station_id)
        .filter(Station.verification_status == "verified")
        .all()
    )
    total_inventory_litres = 0.0
    total_reserved_litres = 0.0
    low_stock_tanks = 0
    stale_tanks = 0
    inventory_by_grade: dict[str, dict] = {}

    for inv, grade, _st in inv_rows:
        total_inventory_litres += inv.current_litres
        total_reserved_litres += inv.reserved_litres
        st_info = compute_fuel_status(
            db, inv.current_litres, inv.capacity_litres, inv.updated_at, inv.low_stock_threshold_pct
        )
        if st_info["status"] in ("low", "out"):
            low_stock_tanks += 1
        if st_info["is_stale"]:
            stale_tanks += 1

        if grade.name not in inventory_by_grade:
            inventory_by_grade[grade.name] = {
                "grade_id": grade.grade_id,
                "grade_name": grade.name,
                "total_current_litres": 0.0,
                "total_reserved_litres": 0.0,
                "total_available_litres": 0.0,
            }
        entry = inventory_by_grade[grade.name]
        entry["total_current_litres"] = round(entry["total_current_litres"] + inv.current_litres, 2)
        entry["total_reserved_litres"] = round(entry["total_reserved_litres"] + inv.reserved_litres, 2)
        entry["total_available_litres"] = round(
            entry["total_available_litres"] + max(0.0, inv.current_litres - inv.reserved_litres), 2
        )

    return {
        "total_users": total_users,
        "users_by_role": users_by_role,
        "total_stations": total_stations,
        "verified_stations": verified_stations,
        "pending_stations": pending_stations,
        "active_stations": active_stations,
        "total_delivery_partners": total_partners,
        "verified_delivery_partners": verified_partners,
        "available_delivery_partners": available_partners,
        "total_orders": total_orders,
        "orders_by_status": orders_by_status,
        "total_sales_litres": total_sales_litres,
        "total_sales_revenue": total_sales_revenue,
        "total_sales_transactions": total_sales_transactions,
        "total_inventory_litres": round(total_inventory_litres, 2),
        "total_reserved_litres": round(total_reserved_litres, 2),
        "low_stock_tanks": low_stock_tanks,
        "stale_tanks": stale_tanks,
        "inventory_by_grade": list(inventory_by_grade.values()),
    }
