from typing import Optional

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from backend.app.core.config import settings
from backend.app.models.inventory import Alert, Inventory, InventoryLog
from backend.app.models.station import FuelGrade, FuelPrice
from backend.app.models.user import Notification, User
from backend.app.schemas.inventory import AddInventoryRequest, UpdateInventoryRequest
from backend.app.services.settings_helper import get_setting_float
from backend.app.utils.datetime_utils import format_relative_time, to_iso, utc_now


def compute_fuel_status(
    db: Session,
    current_litres: float,
    capacity_litres: float,
    updated_at,
    threshold_pct_override: Optional[float] = None,
) -> dict:
    """Compute stock status, percentage, and stale (>6h default) indicator."""
    stale_hours = get_setting_float(db, "stale_inventory_hours", settings.DEFAULT_STALE_HOURS)
    low_pct = (
        threshold_pct_override
        if threshold_pct_override is not None
        else get_setting_float(db, "low_stock_threshold_pct", settings.DEFAULT_LOW_STOCK_PCT)
    )

    pct = round((current_litres / capacity_litres) * 100.0, 1) if capacity_litres > 0 else 0.0
    freshness = format_relative_time(updated_at, stale_hours=stale_hours)
    is_stale = freshness["is_stale"]

    if is_stale:
        st = "stale"
        label = f"Unreliable (Stale > {int(stale_hours)}h)"
        color = "amber"
    elif current_litres <= 0:
        st = "out"
        label = "Out of Stock"
        color = "red"
    elif pct <= low_pct:
        st = "low"
        label = "Low Stock"
        color = "yellow"
    else:
        st = "available"
        label = "Available"
        color = "green"

    return {
        "status": st,
        "status_label": label,
        "badge_color": color,
        "percentage": pct,
        "is_stale": is_stale,
        "hours_ago": freshness["hours_ago"],
        "time_label": freshness["time_label"],
    }


def get_current_official_prices_map(db: Session) -> dict[int, float]:
    rows = db.query(FuelPrice).filter(FuelPrice.is_current == True).all()
    price_map: dict[int, float] = {}
    for r in rows:
        price_map[r.grade_id] = float(r.price_per_litre)
    return price_map


def evaluate_stock_alerts(db: Session, inv: Inventory, station_manager_id: int, grade_name: str) -> None:
    """Create or resolve low-stock / out-of-stock alerts based on inventory level."""
    low_pct = (
        inv.low_stock_threshold_pct
        if inv.low_stock_threshold_pct is not None
        else get_setting_float(db, "low_stock_threshold_pct", settings.DEFAULT_LOW_STOCK_PCT)
    )
    pct = (inv.current_litres / inv.capacity_litres) * 100.0 if inv.capacity_litres > 0 else 0.0

    # Resolve previous active stock alerts for this tank before creating new if needed
    open_alerts = (
        db.query(Alert)
        .filter(
            Alert.station_id == inv.station_id,
            Alert.grade_id == inv.grade_id,
            Alert.alert_type.in_(("low_stock", "out_of_stock")),
            Alert.is_resolved == False,
        )
        .all()
    )

    if inv.current_litres <= 0:
        # Resolve low_stock if any, keep/create out_of_stock
        has_out = False
        for a in open_alerts:
            if a.alert_type == "out_of_stock":
                has_out = True
            else:
                a.is_resolved = True
                a.resolved_at = utc_now()
        if not has_out:
            msg = f"{grade_name} is OUT OF STOCK (0 L remaining)."
            db.add(
                Alert(
                    station_id=inv.station_id,
                    grade_id=inv.grade_id,
                    alert_type="out_of_stock",
                    severity="critical",
                    message=msg,
                )
            )
            db.add(
                Notification(
                    user_id=station_manager_id,
                    title=f"Out of Stock Alert: {grade_name}",
                    message=msg,
                    notification_type="low_stock",
                    related_entity_type="station",
                    related_entity_id=inv.station_id,
                )
            )
    elif pct <= low_pct:
        has_low = False
        for a in open_alerts:
            if a.alert_type == "low_stock":
                has_low = True
            else:
                a.is_resolved = True
                a.resolved_at = utc_now()
        if not has_low:
            msg = f"{grade_name} stock is low: {inv.current_litres:.1f} L ({pct:.1f}% of capacity)."
            db.add(
                Alert(
                    station_id=inv.station_id,
                    grade_id=inv.grade_id,
                    alert_type="low_stock",
                    severity="warning",
                    message=msg,
                )
            )
            db.add(
                Notification(
                    user_id=station_manager_id,
                    title=f"Low Stock Alert: {grade_name}",
                    message=msg,
                    notification_type="low_stock",
                    related_entity_type="station",
                    related_entity_id=inv.station_id,
                )
            )
    else:
        for a in open_alerts:
            a.is_resolved = True
            a.resolved_at = utc_now()


def serialize_inventory_item(db: Session, inv: Inventory, grade: FuelGrade, official_price: float) -> dict:
    status_info = compute_fuel_status(
        db,
        inv.current_litres,
        inv.capacity_litres,
        inv.updated_at,
        inv.low_stock_threshold_pct,
    )
    available_now = round(max(0.0, inv.current_litres - inv.reserved_litres), 2)
    return {
        "inventory_id": inv.inventory_id,
        "station_id": inv.station_id,
        "grade_id": inv.grade_id,
        "grade_name": grade.name,
        "opening_litres": round(inv.opening_litres, 2),
        "current_litres": round(inv.current_litres, 2),
        "reserved_litres": round(inv.reserved_litres, 2),
        "available_now": available_now,
        "available_litres": available_now,
        "capacity_litres": round(inv.capacity_litres, 2),
        "official_price": round(official_price, 2),
        "updated_at": to_iso(inv.updated_at),
        "status": status_info["status"],
        "status_label": status_info["status_label"],
        "badge_color": status_info["badge_color"],
        "percentage": status_info["percentage"],
        "is_stale": status_info["is_stale"],
        "hours_ago": status_info["hours_ago"],
        "time_label": status_info["time_label"],
        "is_low_stock": status_info["status"] in ("low", "out"),
    }


def get_station_inventory(db: Session, station_id: int) -> list[dict]:
    from backend.app.models.station import Station

    station = db.query(Station).filter(Station.station_id == station_id).first()
    if not station:
        raise HTTPException(status_code=404, detail="Station not found.")

    rows = (
        db.query(Inventory, FuelGrade)
        .join(FuelGrade, Inventory.grade_id == FuelGrade.grade_id)
        .filter(Inventory.station_id == station_id)
        .order_by(FuelGrade.grade_id.asc())
        .all()
    )
    prices = get_current_official_prices_map(db)
    return [serialize_inventory_item(db, inv, grade, prices.get(grade.grade_id, 0.0)) for inv, grade in rows]


def _verify_station_access(db: Session, user: User, station_id: int):
    from backend.app.models.station import Station

    station = db.query(Station).filter(Station.station_id == station_id).first()
    if not station:
        raise HTTPException(status_code=404, detail="Station not found.")
    if user.role == "manager" and station.manager_id != user.user_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You can only manage inventory for your own assigned station.",
        )
    if user.role not in ("manager", "admin"):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only Station Managers or Admins can modify inventory.",
        )
    return station


def add_inventory_tank(db: Session, user: User, req: AddInventoryRequest) -> dict:
    station = _verify_station_access(db, user, req.station_id)
    grade = db.query(FuelGrade).filter(FuelGrade.grade_id == req.grade_id).first()
    if not grade:
        raise HTTPException(status_code=404, detail="Fuel grade not found.")

    existing = (
        db.query(Inventory)
        .filter(Inventory.station_id == req.station_id, Inventory.grade_id == req.grade_id)
        .first()
    )
    if existing:
        raise HTTPException(status_code=400, detail="Inventory tank for this fuel grade already exists at this station.")

    if req.current_litres > req.capacity_litres:
        raise HTTPException(
            status_code=400,
            detail=f"Stock quantity ({req.current_litres} L) cannot exceed tank capacity ({req.capacity_litres} L).",
        )

    now = utc_now()
    inv = Inventory(
        station_id=req.station_id,
        grade_id=req.grade_id,
        opening_litres=req.opening_litres,
        current_litres=req.current_litres,
        reserved_litres=0.0,
        capacity_litres=req.capacity_litres,
        low_stock_threshold_pct=req.low_stock_threshold_pct,
        updated_at=now,
        updated_by=user.user_id,
    )
    db.add(inv)
    db.add(
        InventoryLog(
            station_id=req.station_id,
            grade_id=req.grade_id,
            litres=req.current_litres,
            previous_litres=0.0,
            change_litres=req.current_litres,
            action="ADD_TANK",
            notes=req.notes or f"Added {grade.name} tank",
            recorded_at=now,
            recorded_by=user.user_id,
        )
    )
    evaluate_stock_alerts(db, inv, station.manager_id, grade.name)
    db.commit()
    db.refresh(inv)
    prices = get_current_official_prices_map(db)
    return serialize_inventory_item(db, inv, grade, prices.get(grade.grade_id, 0.0))


def update_fuel_inventory(db: Session, user: User, req: UpdateInventoryRequest) -> dict:
    station = _verify_station_access(db, user, req.station_id)
    grade = db.query(FuelGrade).filter(FuelGrade.grade_id == req.grade_id).first()
    if not grade:
        raise HTTPException(status_code=404, detail="Fuel grade not found.")

    if req.current_litres < 0:
        raise HTTPException(status_code=400, detail="Stock quantity cannot be negative.")

    inv = (
        db.query(Inventory)
        .filter(Inventory.station_id == req.station_id, Inventory.grade_id == req.grade_id)
        .first()
    )

    now = utc_now()
    if not inv:
        cap = req.capacity_litres or settings.DEFAULT_TANK_CAPACITY_LITRES
        if req.current_litres > cap:
            raise HTTPException(
                status_code=400,
                detail=f"Stock quantity ({req.current_litres} L) cannot exceed tank capacity ({cap} L).",
            )
        inv = Inventory(
            station_id=req.station_id,
            grade_id=req.grade_id,
            opening_litres=req.opening_litres if req.opening_litres is not None else req.current_litres,
            current_litres=req.current_litres,
            reserved_litres=0.0,
            capacity_litres=cap,
            updated_at=now,
            updated_by=user.user_id,
        )
        db.add(inv)
        prev = 0.0
        action = "INITIAL_STOCK"
    else:
        cap = req.capacity_litres if req.capacity_litres is not None else inv.capacity_litres
        if req.current_litres > cap:
            raise HTTPException(
                status_code=400,
                detail=f"Stock quantity ({req.current_litres} L) cannot exceed tank capacity ({cap} L).",
            )
        if req.current_litres < inv.reserved_litres:
            raise HTTPException(
                status_code=400,
                detail=f"Cannot set current stock ({req.current_litres} L) below reserved order stock ({inv.reserved_litres} L).",
            )
        prev = inv.current_litres
        inv.capacity_litres = cap
        if req.opening_litres is not None:
            inv.opening_litres = req.opening_litres
        inv.current_litres = req.current_litres
        inv.updated_at = now
        inv.updated_by = user.user_id
        action = "RESTOCK" if req.current_litres > prev else "UPDATE"

    db.add(
        InventoryLog(
            station_id=req.station_id,
            grade_id=req.grade_id,
            litres=req.current_litres,
            previous_litres=prev,
            change_litres=round(req.current_litres - prev, 2),
            action=action,
            notes=req.notes,
            recorded_at=now,
            recorded_by=user.user_id,
        )
    )
    evaluate_stock_alerts(db, inv, station.manager_id, grade.name)
    db.commit()
    db.refresh(inv)
    prices = get_current_official_prices_map(db)
    return serialize_inventory_item(db, inv, grade, prices.get(grade.grade_id, 0.0))


def get_inventory_logs(db: Session, station_id: int, limit: int = 50) -> list[dict]:
    rows = (
        db.query(InventoryLog, FuelGrade.name, User.name)
        .join(FuelGrade, InventoryLog.grade_id == FuelGrade.grade_id)
        .outerjoin(User, InventoryLog.recorded_by == User.user_id)
        .filter(InventoryLog.station_id == station_id)
        .order_by(InventoryLog.log_id.desc())
        .limit(limit)
        .all()
    )
    return [
        {
            "log_id": log.log_id,
            "station_id": log.station_id,
            "grade_id": log.grade_id,
            "grade_name": grade_name,
            "litres": round(log.litres, 2),
            "previous_litres": round(log.previous_litres, 2) if log.previous_litres is not None else None,
            "change_litres": round(log.change_litres, 2) if log.change_litres is not None else None,
            "action": log.action,
            "notes": log.notes,
            "recorded_at": to_iso(log.recorded_at),
            "recorded_by_name": rec_name or "System",
        }
        for log, grade_name, rec_name in rows
    ]


def get_station_alerts(db: Session, station_id: int, unresolved_only: bool = True) -> list[dict]:
    query = (
        db.query(Alert, FuelGrade.name)
        .outerjoin(FuelGrade, Alert.grade_id == FuelGrade.grade_id)
        .filter(Alert.station_id == station_id)
    )
    if unresolved_only:
        query = query.filter(Alert.is_resolved == False)
    rows = query.order_by(Alert.alert_id.desc()).all()
    return [
        {
            "alert_id": a.alert_id,
            "station_id": a.station_id,
            "grade_id": a.grade_id,
            "grade_name": gname,
            "alert_type": a.alert_type,
            "severity": a.severity,
            "message": a.message,
            "is_resolved": a.is_resolved,
            "created_at": to_iso(a.created_at),
            "resolved_at": to_iso(a.resolved_at),
        }
        for a, gname in rows
    ]


def resolve_alert(db: Session, user: User, alert_id: int) -> dict:
    alert = db.query(Alert).filter(Alert.alert_id == alert_id).first()
    if not alert:
        raise HTTPException(status_code=404, detail="Alert not found.")
    _verify_station_access(db, user, alert.station_id)
    alert.is_resolved = True
    alert.resolved_at = utc_now()
    db.commit()
    return {"alert_id": alert.alert_id, "is_resolved": True, "resolved_at": to_iso(alert.resolved_at)}
