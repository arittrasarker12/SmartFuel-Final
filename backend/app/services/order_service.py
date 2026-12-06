import uuid
from typing import Optional

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from backend.app.core.config import settings
from backend.app.models.inventory import Inventory, InventoryLog
from backend.app.models.order import DeliveryPartner, FuelOrder
from backend.app.models.station import FuelGrade, FuelPrice, Station
from backend.app.models.user import Notification, User
from backend.app.schemas.order import OrderCreateRequest
from backend.app.services.settings_helper import get_setting_float
from backend.app.utils.datetime_utils import to_iso, utc_now


def serialize_order(db: Session, order: FuelOrder) -> dict:
    customer = db.query(User).filter(User.user_id == order.customer_id).first()
    station = db.query(Station).filter(Station.station_id == order.station_id).first()
    grade = db.query(FuelGrade).filter(FuelGrade.grade_id == order.grade_id).first()

    partner_info = None
    if order.delivery_partner_id:
        partner = (
            db.query(DeliveryPartner, User)
            .join(User, DeliveryPartner.user_id == User.user_id)
            .filter(DeliveryPartner.partner_id == order.delivery_partner_id)
            .first()
        )
        if partner:
            dp, dp_user = partner
            partner_info = {
                "partner_id": dp.partner_id,
                "user_id": dp_user.user_id,
                "name": dp_user.name,
                "phone": dp_user.phone,
                "vehicle_type": dp.vehicle_type,
                "vehicle_plate": dp.vehicle_plate,
            }

    return {
        "order_id": order.order_id,
        "order_code": order.order_code,
        "customer_id": order.customer_id,
        "customer_name": customer.name if customer else None,
        "customer_phone": customer.phone if customer else None,
        "station_id": order.station_id,
        "station_name": station.name if station else None,
        "station_address": station.address if station else None,
        "grade_id": order.grade_id,
        "grade_name": grade.name if grade else None,
        "delivery_partner_id": order.delivery_partner_id,
        "delivery_partner": partner_info,
        "quantity_litres": round(order.quantity_litres, 2),
        "unit_price": round(order.unit_price, 2),
        "delivery_fee": round(order.delivery_fee, 2),
        "total_amount": round(order.total_amount, 2),
        "payment_method": order.payment_method,
        "delivery_address": order.delivery_address,
        "delivery_notes": order.delivery_notes,
        "status": order.status,
        "rejection_reason": order.rejection_reason,
        "cancellation_reason": order.cancellation_reason,
        "failure_reason": order.failure_reason,
        "stock_reserved": order.stock_reserved,
        "stock_deducted": order.stock_deducted,
        "placed_at": to_iso(order.placed_at),
        "accepted_at": to_iso(order.accepted_at),
        "ready_at": to_iso(order.ready_at),
        "out_for_delivery_at": to_iso(order.out_for_delivery_at),
        "delivered_at": to_iso(order.delivered_at),
        "cancelled_at": to_iso(order.cancelled_at),
        "updated_at": to_iso(order.updated_at),
    }


def place_order(db: Session, customer: User, req: OrderCreateRequest) -> dict:
    if customer.role not in ("customer", "admin"):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only customers can place fuel delivery orders.",
        )

    if req.payment_method.strip().upper() != "COD":
        raise HTTPException(
            status_code=400,
            detail="Only Cash on Delivery (COD) payment method is supported.",
        )

    max_qty = get_setting_float(
        db, "max_order_quantity_litres", settings.DEFAULT_MAX_ORDER_LITRES
    )
    if req.quantity_litres <= 0 or req.quantity_litres > max_qty:
        raise HTTPException(
            status_code=400,
            detail=f"Order quantity must be between 0.1 and {max_qty} litres.",
        )

    station = db.query(Station).filter(Station.station_id == req.station_id).first()
    if not station:
        raise HTTPException(status_code=404, detail="Station not found.")
    if station.verification_status != "verified" or not station.is_active:
        raise HTTPException(
            status_code=400,
            detail="Selected station is not verified or currently inactive.",
        )

    grade = (
        db.query(FuelGrade)
        .filter(FuelGrade.grade_id == req.grade_id, FuelGrade.is_active == True)
        .first()
    )
    if not grade:
        raise HTTPException(status_code=404, detail="Fuel grade not found or inactive.")

    inv = (
        db.query(Inventory)
        .filter(Inventory.station_id == req.station_id, Inventory.grade_id == req.grade_id)
        .first()
    )
    if not inv:
        raise HTTPException(status_code=400, detail="Station does not carry this fuel grade.")

    available_now = max(0.0, inv.current_litres - inv.reserved_litres)
    if available_now < req.quantity_litres:
        raise HTTPException(
            status_code=400,
            detail=f"Insufficient available stock. Only {available_now:.2f} L available.",
        )

    price_row = (
        db.query(FuelPrice)
        .filter(FuelPrice.grade_id == req.grade_id, FuelPrice.is_current == True)
        .order_by(FuelPrice.price_id.desc())
        .first()
    )
    if not price_row:
        raise HTTPException(status_code=400, detail="Official fuel price is not set for this grade.")

    unit_price = float(price_row.price_per_litre)
    delivery_fee = get_setting_float(db, "delivery_fee_bdt", settings.DEFAULT_DELIVERY_FEE_BDT)
    total_amount = round((req.quantity_litres * unit_price) + delivery_fee, 2)

    now = utc_now()
    order_code = f"SF-{now.strftime('%Y%m%d')}-{uuid.uuid4().hex[:6].upper()}"
    order = FuelOrder(
        order_code=order_code,
        customer_id=customer.user_id,
        station_id=station.station_id,
        grade_id=grade.grade_id,
        quantity_litres=req.quantity_litres,
        unit_price=unit_price,
        delivery_fee=delivery_fee,
        total_amount=total_amount,
        payment_method="COD",
        delivery_address=req.delivery_address.strip(),
        delivery_notes=(req.delivery_notes or "").strip() or None,
        status="Placed",
        stock_reserved=False,
        stock_deducted=False,
        placed_at=now,
        updated_at=now,
    )
    db.add(order)
    db.flush()

    db.add(
        Notification(
            user_id=station.manager_id,
            title="New Fuel Order Placed",
            message=f"Order {order.order_code}: {req.quantity_litres} L of {grade.name} (COD BDT {total_amount:.2f}).",
            notification_type="order_update",
            related_entity_type="fuel_order",
            related_entity_id=order.order_id,
        )
    )
    db.commit()
    db.refresh(order)
    return serialize_order(db, order)


def _get_order_for_station_actor(db: Session, actor: User, order_id: int) -> tuple[FuelOrder, Station]:
    order = db.query(FuelOrder).filter(FuelOrder.order_id == order_id).first()
    if not order:
        raise HTTPException(status_code=404, detail="Order not found.")
    station = db.query(Station).filter(Station.station_id == order.station_id).first()
    if actor.role == "manager":
        if not station or station.manager_id != actor.user_id:
            raise HTTPException(status_code=403, detail="You can only manage orders for your own station.")
    elif actor.role != "admin":
        raise HTTPException(status_code=403, detail="Only Station Managers or Admins can perform this action.")
    return order, station


def accept_order(db: Session, actor: User, order_id: int) -> dict:
    order, station = _get_order_for_station_actor(db, actor, order_id)
    if order.status != "Placed":
        raise HTTPException(
            status_code=400,
            detail=f"Cannot accept order in status '{order.status}'. Order must be 'Placed'.",
        )

    inv = (
        db.query(Inventory)
        .filter(Inventory.station_id == order.station_id, Inventory.grade_id == order.grade_id)
        .first()
    )
    if not inv:
        raise HTTPException(status_code=400, detail="Inventory record missing for ordered fuel grade.")

    available_now = max(0.0, inv.current_litres - inv.reserved_litres)
    if available_now < order.quantity_litres:
        raise HTTPException(
            status_code=400,
            detail=f"Cannot accept order: available unreserved stock is {available_now:.2f} L, need {order.quantity_litres} L.",
        )

    now = utc_now()
    if not order.stock_reserved:
        inv.reserved_litres = round(inv.reserved_litres + order.quantity_litres, 2)
        order.stock_reserved = True
        db.add(
            InventoryLog(
                station_id=order.station_id,
                grade_id=order.grade_id,
                litres=inv.current_litres,
                previous_litres=inv.current_litres,
                change_litres=0.0,
                action="ORDER_RESERVE",
                notes=f"Reserved {order.quantity_litres} L for order {order.order_code}",
                recorded_at=now,
                recorded_by=actor.user_id,
            )
        )

    order.status = "Accepted"
    order.accepted_at = now
    order.updated_at = now

    db.add(
        Notification(
            user_id=order.customer_id,
            title="Order Accepted",
            message=f"Your order {order.order_code} has been accepted by {station.name}.",
            notification_type="order_update",
            related_entity_type="fuel_order",
            related_entity_id=order.order_id,
        )
    )
    db.commit()
    db.refresh(order)
    return serialize_order(db, order)


def reject_order(db: Session, actor: User, order_id: int, reason: Optional[str] = None) -> dict:
    order, station = _get_order_for_station_actor(db, actor, order_id)
    if order.status != "Placed":
        raise HTTPException(
            status_code=400,
            detail=f"Cannot reject order in status '{order.status}'. Only 'Placed' orders can be rejected.",
        )

    now = utc_now()
    order.status = "Rejected"
    order.rejection_reason = (reason or "Rejected by station manager").strip()
    order.updated_at = now

    db.add(
        Notification(
            user_id=order.customer_id,
            title="Order Rejected",
            message=f"Your order {order.order_code} was rejected by {station.name}. Reason: {order.rejection_reason}",
            notification_type="order_update",
            related_entity_type="fuel_order",
            related_entity_id=order.order_id,
        )
    )
    db.commit()
    db.refresh(order)
    return serialize_order(db, order)


def mark_ready_for_pickup(db: Session, actor: User, order_id: int) -> dict:
    order, station = _get_order_for_station_actor(db, actor, order_id)
    if order.status != "Accepted":
        raise HTTPException(
            status_code=400,
            detail=f"Invalid status transition from '{order.status}' to 'Ready for pickup'. Order must be 'Accepted'.",
        )

    now = utc_now()
    order.status = "Ready for pickup"
    order.ready_at = now
    order.updated_at = now

    db.add(
        Notification(
            user_id=order.customer_id,
            title="Order Ready for Pickup",
            message=f"Your order {order.order_code} is ready for delivery pickup at {station.name}.",
            notification_type="order_update",
            related_entity_type="fuel_order",
            related_entity_id=order.order_id,
        )
    )
    if order.delivery_partner_id:
        dp = db.query(DeliveryPartner).filter(DeliveryPartner.partner_id == order.delivery_partner_id).first()
        if dp:
            db.add(
                Notification(
                    user_id=dp.user_id,
                    title="Assigned Order Ready for Pickup",
                    message=f"Order {order.order_code} at {station.name} is ready for pickup.",
                    notification_type="delivery_assigned",
                    related_entity_type="fuel_order",
                    related_entity_id=order.order_id,
                )
            )
    db.commit()
    db.refresh(order)
    return serialize_order(db, order)


def release_order_reservation_and_partner(
    db: Session, order: FuelOrder, actor_user_id: int, reason_note: str
) -> None:
    """Release reserved inventory (if reserved & not deducted) and free assigned partner."""
    now = utc_now()
    if order.stock_reserved and not order.stock_deducted:
        inv = (
            db.query(Inventory)
            .filter(Inventory.station_id == order.station_id, Inventory.grade_id == order.grade_id)
            .first()
        )
        if inv:
            inv.reserved_litres = round(max(0.0, inv.reserved_litres - order.quantity_litres), 2)
            db.add(
                InventoryLog(
                    station_id=order.station_id,
                    grade_id=order.grade_id,
                    litres=inv.current_litres,
                    previous_litres=inv.current_litres,
                    change_litres=0.0,
                    action="ORDER_RELEASE",
                    notes=f"Released {order.quantity_litres} L from order {order.order_code}: {reason_note}",
                    recorded_at=now,
                    recorded_by=actor_user_id,
                )
            )
        order.stock_reserved = False

    if order.delivery_partner_id:
        dp = db.query(DeliveryPartner).filter(DeliveryPartner.partner_id == order.delivery_partner_id).first()
        if dp:
            dp.is_available = True


def cancel_order(db: Session, actor: User, order_id: int, reason: Optional[str] = None) -> dict:
    order = db.query(FuelOrder).filter(FuelOrder.order_id == order_id).first()
    if not order:
        raise HTTPException(status_code=404, detail="Order not found.")

    station = db.query(Station).filter(Station.station_id == order.station_id).first()

    if actor.role == "customer":
        if order.customer_id != actor.user_id:
            raise HTTPException(status_code=403, detail="You can only cancel your own orders.")
        allowed_statuses = ("Placed", "Accepted")
    elif actor.role == "manager":
        if not station or station.manager_id != actor.user_id:
            raise HTTPException(status_code=403, detail="You can only cancel orders for your own station.")
        allowed_statuses = ("Placed", "Accepted", "Ready for pickup")
    elif actor.role == "admin":
        allowed_statuses = ("Placed", "Accepted", "Ready for pickup")
    else:
        raise HTTPException(status_code=403, detail="Your role is not permitted to cancel orders.")

    if order.status not in allowed_statuses:
        raise HTTPException(
            status_code=400,
            detail=f"Order in status '{order.status}' cannot be cancelled.",
        )

    now = utc_now()
    cancel_reason = (reason or f"Cancelled by {actor.role}").strip()
    release_order_reservation_and_partner(db, order, actor.user_id, cancel_reason)

    order.status = "Cancelled"
    order.cancellation_reason = cancel_reason
    order.cancelled_at = now
    order.updated_at = now

    if actor.user_id != order.customer_id:
        db.add(
            Notification(
                user_id=order.customer_id,
                title="Order Cancelled",
                message=f"Order {order.order_code} has been cancelled. Reason: {cancel_reason}",
                notification_type="order_update",
                related_entity_type="fuel_order",
                related_entity_id=order.order_id,
            )
        )
    elif station:
        db.add(
            Notification(
                user_id=station.manager_id,
                title="Order Cancelled by Customer",
                message=f"Order {order.order_code} was cancelled by the customer.",
                notification_type="order_update",
                related_entity_type="fuel_order",
                related_entity_id=order.order_id,
            )
        )

    db.commit()
    db.refresh(order)
    return serialize_order(db, order)


def list_orders(
    db: Session,
    actor: User,
    status_filter: Optional[str] = None,
    station_id: Optional[int] = None,
) -> list[dict]:
    query = db.query(FuelOrder)

    if actor.role == "customer":
        query = query.filter(FuelOrder.customer_id == actor.user_id)
    elif actor.role == "manager":
        station = db.query(Station).filter(Station.manager_id == actor.user_id).first()
        if not station:
            return []
        query = query.filter(FuelOrder.station_id == station.station_id)
    elif actor.role == "delivery_partner":
        dp = db.query(DeliveryPartner).filter(DeliveryPartner.user_id == actor.user_id).first()
        if not dp:
            return []
        query = query.filter(FuelOrder.delivery_partner_id == dp.partner_id)
    elif actor.role == "admin":
        if station_id is not None:
            query = query.filter(FuelOrder.station_id == station_id)

    if status_filter:
        query = query.filter(FuelOrder.status == status_filter)

    orders = query.order_by(FuelOrder.order_id.desc()).all()
    return [serialize_order(db, o) for o in orders]


def get_order_detail(db: Session, actor: User, order_id: int) -> dict:
    order = db.query(FuelOrder).filter(FuelOrder.order_id == order_id).first()
    if not order:
        raise HTTPException(status_code=404, detail="Order not found.")

    if actor.role == "customer" and order.customer_id != actor.user_id:
        raise HTTPException(status_code=403, detail="Access denied.")
    elif actor.role == "manager":
        station = db.query(Station).filter(Station.station_id == order.station_id).first()
        if not station or station.manager_id != actor.user_id:
            raise HTTPException(status_code=403, detail="Access denied.")
    elif actor.role == "delivery_partner":
        dp = db.query(DeliveryPartner).filter(DeliveryPartner.user_id == actor.user_id).first()
        if not dp or order.delivery_partner_id != dp.partner_id:
            raise HTTPException(status_code=403, detail="Access denied.")

    return serialize_order(db, order)
