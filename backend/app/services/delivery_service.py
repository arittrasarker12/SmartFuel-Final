from typing import Optional

from fastapi import HTTPException, status
from sqlalchemy import update
from sqlalchemy.orm import Session

from backend.app.models.inventory import Inventory, InventoryLog, SalesRecord
from backend.app.models.order import DeliveryPartner, FuelOrder
from backend.app.models.station import FuelGrade, Station
from backend.app.models.user import Notification, User
from backend.app.schemas.delivery import PartnerProfileUpdateRequest
from backend.app.services.inventory_service import evaluate_stock_alerts
from backend.app.services.order_service import (
    release_order_reservation_and_partner,
    serialize_order,
)
from backend.app.utils.datetime_utils import to_iso, utc_now

ACTIVE_DELIVERY_STATUSES = ("Accepted", "Ready for pickup", "Out for delivery")


def serialize_partner(dp: DeliveryPartner, user: User) -> dict:
    return {
        "partner_id": dp.partner_id,
        "user_id": dp.user_id,
        "name": user.name,
        "email": user.email,
        "phone": user.phone,
        "vehicle_type": dp.vehicle_type,
        "vehicle_plate": dp.vehicle_plate,
        "license_no": dp.license_no,
        "service_area": dp.service_area,
        "verification_status": dp.verification_status,
        "is_available": dp.is_available,
        "is_active": dp.is_active,
        "verified_at": to_iso(dp.verified_at),
        "created_at": to_iso(dp.created_at),
    }


def get_partner_profile(db: Session, user: User) -> dict:
    dp = db.query(DeliveryPartner).filter(DeliveryPartner.user_id == user.user_id).first()
    if not dp:
        raise HTTPException(status_code=404, detail="Delivery partner profile not found.")
    return serialize_partner(dp, user)


def update_partner_profile(db: Session, user: User, req: PartnerProfileUpdateRequest) -> dict:
    dp = db.query(DeliveryPartner).filter(DeliveryPartner.user_id == user.user_id).first()
    if not dp:
        raise HTTPException(status_code=404, detail="Delivery partner profile not found.")

    if req.vehicle_type is not None:
        dp.vehicle_type = req.vehicle_type.strip()
    if req.vehicle_plate is not None:
        dp.vehicle_plate = req.vehicle_plate.strip()
    if req.service_area is not None:
        dp.service_area = req.service_area.strip() or None
    dp.updated_at = utc_now()
    db.commit()
    db.refresh(dp)
    return serialize_partner(dp, user)


def set_partner_availability(db: Session, user: User, is_available: bool) -> dict:
    dp = db.query(DeliveryPartner).filter(DeliveryPartner.user_id == user.user_id).first()
    if not dp:
        raise HTTPException(status_code=404, detail="Delivery partner profile not found.")
    if dp.verification_status != "verified":
        raise HTTPException(
            status_code=403,
            detail="Delivery partner must be verified by an Admin before managing active availability.",
        )
    if not dp.is_active:
        raise HTTPException(status_code=403, detail="Delivery partner account is currently deactivated.")

    if is_available:
        active_order = (
            db.query(FuelOrder)
            .filter(
                FuelOrder.delivery_partner_id == dp.partner_id,
                FuelOrder.status.in_(ACTIVE_DELIVERY_STATUSES),
            )
            .first()
        )
        if active_order:
            raise HTTPException(
                status_code=400,
                detail=f"Cannot mark available while assigned to active order {active_order.order_code}.",
            )

    dp.is_available = is_available
    dp.updated_at = utc_now()
    db.commit()
    db.refresh(dp)
    return serialize_partner(dp, user)


def find_eligible_partners(db: Session, service_area: Optional[str] = None) -> list[dict]:
    """Return verified, active, available delivery partners with zero active assignments."""
    busy_partner_ids = {
        row[0]
        for row in db.query(FuelOrder.delivery_partner_id)
        .filter(
            FuelOrder.delivery_partner_id.isnot(None),
            FuelOrder.status.in_(ACTIVE_DELIVERY_STATUSES),
        )
        .all()
    }

    rows = (
        db.query(DeliveryPartner, User)
        .join(User, DeliveryPartner.user_id == User.user_id)
        .filter(
            DeliveryPartner.verification_status == "verified",
            DeliveryPartner.is_active == True,
            DeliveryPartner.is_available == True,
            User.status == "active",
        )
        .order_by(DeliveryPartner.partner_id.asc())
        .all()
    )

    eligible = []
    for dp, user in rows:
        if dp.partner_id in busy_partner_ids:
            continue
        item = serialize_partner(dp, user)
        if service_area and dp.service_area and service_area.lower() in dp.service_area.lower():
            eligible.insert(0, item)
        else:
            eligible.append(item)
    return eligible


def assign_order_to_partner(
    db: Session,
    actor: User,
    order_id: int,
    partner_id: Optional[int] = None,
) -> dict:
    """
    Transactionally assign an Accepted / Ready for pickup order to an eligible,
    verified, available delivery partner using atomic conditional updates.
    """
    order = db.query(FuelOrder).filter(FuelOrder.order_id == order_id).first()
    if not order:
        raise HTTPException(status_code=404, detail="Order not found.")

    station = db.query(Station).filter(Station.station_id == order.station_id).first()
    if actor.role == "manager":
        if not station or station.manager_id != actor.user_id:
            raise HTTPException(status_code=403, detail="You can only assign deliveries for your own station.")
    elif actor.role != "admin":
        raise HTTPException(status_code=403, detail="Only Station Managers or Admins can assign delivery partners.")

    if order.status not in ("Accepted", "Ready for pickup"):
        raise HTTPException(
            status_code=400,
            detail=f"Cannot assign delivery partner to order in status '{order.status}'. Order must be 'Accepted' or 'Ready for pickup'.",
        )
    if order.delivery_partner_id is not None:
        raise HTTPException(status_code=400, detail="Order is already assigned to a delivery partner.")

    if partner_id is not None:
        target_row = (
            db.query(DeliveryPartner, User)
            .join(User, DeliveryPartner.user_id == User.user_id)
            .filter(DeliveryPartner.partner_id == partner_id)
            .first()
        )
        if not target_row:
            raise HTTPException(status_code=404, detail="Delivery partner not found.")
        dp, dp_user = target_row
        if dp.verification_status != "verified":
            raise HTTPException(status_code=400, detail="Delivery partner is not verified by Admin.")
        if not dp.is_active or dp_user.status != "active":
            raise HTTPException(status_code=400, detail="Delivery partner account is inactive.")
        if not dp.is_available:
            raise HTTPException(status_code=409, detail="Delivery partner is currently unavailable.")

        active_conflict = (
            db.query(FuelOrder)
            .filter(
                FuelOrder.delivery_partner_id == dp.partner_id,
                FuelOrder.status.in_(ACTIVE_DELIVERY_STATUSES),
            )
            .first()
        )
        if active_conflict:
            raise HTTPException(
                status_code=409,
                detail=f"Delivery partner already has an active assignment ({active_conflict.order_code}).",
            )
        chosen_partner_id = dp.partner_id
        chosen_partner_user_id = dp_user.user_id
    else:
        eligible = find_eligible_partners(db, service_area=station.address if station else None)
        if not eligible:
            raise HTTPException(
                status_code=409,
                detail="No eligible and available verified delivery partners found at this time.",
            )
        chosen_partner_id = eligible[0]["partner_id"]
        chosen_partner_user_id = eligible[0]["user_id"]

    # Atomic conditional updates prevent race conditions & double-booking
    now = utc_now()
    partner_update = db.execute(
        update(DeliveryPartner)
        .where(
            DeliveryPartner.partner_id == chosen_partner_id,
            DeliveryPartner.is_available == True,
            DeliveryPartner.verification_status == "verified",
            DeliveryPartner.is_active == True,
        )
        .values(is_available=False, updated_at=now)
    )
    if partner_update.rowcount != 1:
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail="Delivery assignment failed because partner became unavailable concurrently.",
        )

    order_update = db.execute(
        update(FuelOrder)
        .where(
            FuelOrder.order_id == order_id,
            FuelOrder.delivery_partner_id.is_(None),
            FuelOrder.status.in_(("Accepted", "Ready for pickup")),
        )
        .values(delivery_partner_id=chosen_partner_id, updated_at=now)
    )
    if order_update.rowcount != 1:
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail="Delivery assignment failed because order was already assigned or changed status.",
        )

    db.add(
        Notification(
            user_id=chosen_partner_user_id,
            title="New Delivery Assignment",
            message=f"You have been assigned order {order.order_code} ({order.quantity_litres} L) from {station.name}.",
            notification_type="delivery_assigned",
            related_entity_type="fuel_order",
            related_entity_id=order.order_id,
        )
    )
    db.add(
        Notification(
            user_id=order.customer_id,
            title="Delivery Partner Assigned",
            message=f"A verified delivery partner has been assigned to your order {order.order_code}.",
            notification_type="order_update",
            related_entity_type="fuel_order",
            related_entity_id=order.order_id,
        )
    )
    db.commit()
    db.expire_all()
    refreshed = db.query(FuelOrder).filter(FuelOrder.order_id == order_id).first()
    return serialize_order(db, refreshed)


def list_partner_assignments(db: Session, user: User, active_only: bool = False) -> list[dict]:
    dp = db.query(DeliveryPartner).filter(DeliveryPartner.user_id == user.user_id).first()
    if not dp:
        raise HTTPException(status_code=404, detail="Delivery partner profile not found.")
    query = db.query(FuelOrder).filter(FuelOrder.delivery_partner_id == dp.partner_id)
    if active_only:
        query = query.filter(FuelOrder.status.in_(ACTIVE_DELIVERY_STATUSES))
    orders = query.order_by(FuelOrder.order_id.desc()).all()
    return [serialize_order(db, o) for o in orders]


def update_delivery_status(
    db: Session,
    actor: User,
    order_id: int,
    new_status: str,
    reason: Optional[str] = None,
) -> dict:
    order = db.query(FuelOrder).filter(FuelOrder.order_id == order_id).first()
    if not order:
        raise HTTPException(status_code=404, detail="Order not found.")

    if actor.role == "delivery_partner":
        dp = db.query(DeliveryPartner).filter(DeliveryPartner.user_id == actor.user_id).first()
        if not dp or order.delivery_partner_id != dp.partner_id:
            raise HTTPException(status_code=403, detail="This order is not assigned to you.")
        if dp.verification_status != "verified" or not dp.is_active:
            raise HTTPException(status_code=403, detail="Delivery partner is not verified or active.")
    elif actor.role != "admin":
        raise HTTPException(status_code=403, detail="Only the assigned Delivery Partner or Admin can update delivery status.")

    now = utc_now()
    if new_status == "Out for delivery":
        if order.status != "Ready for pickup":
            raise HTTPException(
                status_code=400,
                detail=f"Cannot transition from '{order.status}' to 'Out for delivery'. Order must be 'Ready for pickup'.",
            )
        if not order.delivery_partner_id:
            raise HTTPException(status_code=400, detail="Order must have an assigned delivery partner first.")
        order.status = "Out for delivery"
        order.out_for_delivery_at = now
        order.updated_at = now
        db.add(
            Notification(
                user_id=order.customer_id,
                title="Order Out for Delivery",
                message=f"Your fuel order {order.order_code} is now out for delivery (COD: BDT {order.total_amount:.2f}).",
                notification_type="order_update",
                related_entity_type="fuel_order",
                related_entity_id=order.order_id,
            )
        )

    elif new_status == "Delivered":
        if order.status != "Out for delivery":
            raise HTTPException(
                status_code=400,
                detail=f"Cannot transition from '{order.status}' to 'Delivered'. Order must be 'Out for delivery'.",
            )

        # Prevent duplicate stock deduction
        if not order.stock_deducted:
            inv = (
                db.query(Inventory)
                .filter(Inventory.station_id == order.station_id, Inventory.grade_id == order.grade_id)
                .first()
            )
            station = db.query(Station).filter(Station.station_id == order.station_id).first()
            grade = db.query(FuelGrade).filter(FuelGrade.grade_id == order.grade_id).first()

            if inv:
                prev_stock = inv.current_litres
                new_stock = round(max(0.0, prev_stock - order.quantity_litres), 2)
                inv.current_litres = new_stock
                if order.stock_reserved:
                    inv.reserved_litres = round(max(0.0, inv.reserved_litres - order.quantity_litres), 2)
                inv.updated_at = now
                inv.updated_by = actor.user_id

                db.add(
                    InventoryLog(
                        station_id=order.station_id,
                        grade_id=order.grade_id,
                        litres=new_stock,
                        previous_litres=prev_stock,
                        change_litres=round(-order.quantity_litres, 2),
                        action="ORDER_DELIVERED",
                        notes=f"COD delivery completed for order {order.order_code}",
                        recorded_at=now,
                        recorded_by=actor.user_id,
                    )
                )
                if station and grade:
                    evaluate_stock_alerts(db, inv, station.manager_id, grade.name)

            fuel_subtotal = round(order.quantity_litres * order.unit_price, 2)
            db.add(
                SalesRecord(
                    station_id=order.station_id,
                    grade_id=order.grade_id,
                    litres_sold=order.quantity_litres,
                    unit_price=order.unit_price,
                    total_price=fuel_subtotal,
                    sale_type="delivery_order",
                    order_id=order.order_id,
                    period_start=order.placed_at,
                    period_end=now,
                    recorded_by=actor.user_id,
                    created_at=now,
                )
            )
            order.stock_deducted = True
            order.stock_reserved = False

        order.status = "Delivered"
        order.delivered_at = now
        order.updated_at = now

        if order.delivery_partner_id:
            dp = db.query(DeliveryPartner).filter(DeliveryPartner.partner_id == order.delivery_partner_id).first()
            if dp:
                dp.is_available = True
                dp.updated_at = now

        db.add(
            Notification(
                user_id=order.customer_id,
                title="Order Delivered",
                message=f"Your order {order.order_code} has been delivered. Thank you for using SmartFuel!",
                notification_type="order_update",
                related_entity_type="fuel_order",
                related_entity_id=order.order_id,
            )
        )

    elif new_status == "Failed":
        if order.status not in ("Ready for pickup", "Out for delivery"):
            raise HTTPException(
                status_code=400,
                detail=f"Cannot mark order as 'Failed' from status '{order.status}'.",
            )
        fail_reason = (reason or "Delivery failed").strip()
        release_order_reservation_and_partner(db, order, actor.user_id, fail_reason)
        order.status = "Failed"
        order.failure_reason = fail_reason
        order.updated_at = now
        db.add(
            Notification(
                user_id=order.customer_id,
                title="Delivery Failed",
                message=f"Delivery failed for order {order.order_code}. Reason: {fail_reason}",
                notification_type="order_update",
                related_entity_type="fuel_order",
                related_entity_id=order.order_id,
            )
        )
    else:
        raise HTTPException(
            status_code=400,
            detail="Invalid delivery status. Allowed values: 'Out for delivery', 'Delivered', 'Failed'.",
        )

    db.commit()
    db.refresh(order)
    return serialize_order(db, order)
