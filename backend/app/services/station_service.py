from typing import Optional

from fastapi import HTTPException, status
from sqlalchemy import func
from sqlalchemy.orm import Session

from backend.app.core.config import settings
from backend.app.models.inventory import Inventory, InventoryLog
from backend.app.models.station import FuelGrade, Station
from backend.app.models.user import Notification, Rating, User
from backend.app.schemas.station import StationCreateRequest, StationUpdateRequest
from backend.app.services.inventory_service import (
    compute_fuel_status,
    get_current_official_prices_map,
    serialize_inventory_item,
)
from backend.app.utils.datetime_utils import to_iso, utc_now


def _station_rating_stats(db: Session, station_id: int) -> tuple[Optional[float], int]:
    row = (
        db.query(func.avg(Rating.score), func.count(Rating.rating_id))
        .filter(Rating.station_id == station_id)
        .first()
    )
    avg_score, count = row if row else (None, 0)
    return (round(float(avg_score), 2) if avg_score is not None else None), int(count or 0)


def get_public_stations(
    db: Session,
    grade_filter: Optional[str] = None,
    search: Optional[str] = None,
) -> list[dict]:
    """Return all verified and active stations with fuel-grade availability."""
    query = (
        db.query(Station, User)
        .join(User, Station.manager_id == User.user_id)
        .filter(Station.verification_status == "verified", Station.is_active == True)
    )
    if search and search.strip():
        pattern = f"%{search.strip()}%"
        query = query.filter(Station.name.ilike(pattern) | Station.address.ilike(pattern))

    rows = query.order_by(Station.name.asc()).all()
    all_grades = db.query(FuelGrade).filter(FuelGrade.is_active == True).order_by(FuelGrade.grade_id.asc()).all()
    prices = get_current_official_prices_map(db)

    stations_list = []
    for st, mgr in rows:
        inv_map = {
            inv.grade_id: inv
            for inv in db.query(Inventory).filter(Inventory.station_id == st.station_id).all()
        }
        grades_data = []
        matches_grade_filter = False

        for g in all_grades:
            inv = inv_map.get(g.grade_id)
            if inv:
                item = serialize_inventory_item(db, inv, g, prices.get(g.grade_id, 0.0))
            else:
                status_info = compute_fuel_status(db, 0.0, settings.DEFAULT_TANK_CAPACITY_LITRES, None)
                item = {
                    "inventory_id": None,
                    "station_id": st.station_id,
                    "grade_id": g.grade_id,
                    "grade_name": g.name,
                    "opening_litres": 0.0,
                    "current_litres": 0.0,
                    "reserved_litres": 0.0,
                    "available_now": 0.0,
                    "available_litres": 0.0,
                    "capacity_litres": settings.DEFAULT_TANK_CAPACITY_LITRES,
                    "official_price": round(prices.get(g.grade_id, 0.0), 2),
                    "updated_at": None,
                    "status": status_info["status"],
                    "status_label": status_info["status_label"],
                    "badge_color": status_info["badge_color"],
                    "percentage": 0.0,
                    "is_stale": True,
                    "hours_ago": None,
                    "time_label": "Never updated",
                    "is_low_stock": True,
                }

            if grade_filter and g.name.lower() == grade_filter.strip().lower():
                if item["status"] == "available" and item["available_now"] > 0:
                    matches_grade_filter = True

            grades_data.append(item)

        if grade_filter and not matches_grade_filter:
            continue

        avg_rating, rating_count = _station_rating_stats(db, st.station_id)
        stations_list.append(
            {
                "station_id": st.station_id,
                "name": st.name,
                "address": st.address,
                "latitude": st.latitude,
                "longitude": st.longitude,
                "license_no": st.license_no,
                "verification_status": st.verification_status,
                "is_active": st.is_active,
                "manager_name": mgr.name,
                "manager_phone": mgr.phone,
                "average_rating": avg_rating,
                "rating_count": rating_count,
                "grades": grades_data,
            }
        )

    return stations_list


def get_system_stock_summary(db: Session) -> list[dict]:
    """Return city-wide non-stale available litres per fuel grade across verified active stations."""
    grades = db.query(FuelGrade).filter(FuelGrade.is_active == True).order_by(FuelGrade.grade_id.asc()).all()
    prices = get_current_official_prices_map(db)

    summary = {
        g.grade_id: {
            "grade_id": g.grade_id,
            "grade_name": g.name,
            "total_available_litres": 0.0,
            "active_stations": 0,
            "official_price": round(prices.get(g.grade_id, 0.0), 2),
        }
        for g in grades
    }

    rows = (
        db.query(Inventory, Station)
        .join(Station, Inventory.station_id == Station.station_id)
        .filter(Station.verification_status == "verified", Station.is_active == True)
        .all()
    )

    for inv, _st in rows:
        if inv.grade_id not in summary:
            continue
        status_info = compute_fuel_status(
            db, inv.current_litres, inv.capacity_litres, inv.updated_at, inv.low_stock_threshold_pct
        )
        available = max(0.0, inv.current_litres - inv.reserved_litres)
        if not status_info["is_stale"] and available > 0:
            summary[inv.grade_id]["total_available_litres"] += available
            summary[inv.grade_id]["active_stations"] += 1

    for entry in summary.values():
        entry["total_available_litres"] = round(entry["total_available_litres"], 1)

    return list(summary.values())


def get_station_detail(db: Session, station_id: int, current_user: Optional[User] = None) -> dict:
    row = (
        db.query(Station, User)
        .join(User, Station.manager_id == User.user_id)
        .filter(Station.station_id == station_id)
        .first()
    )
    if not row:
        raise HTTPException(status_code=404, detail="Station not found.")
    st, mgr = row

    is_privileged = current_user is not None and (
        current_user.role == "admin"
        or (current_user.role == "manager" and st.manager_id == current_user.user_id)
    )
    if not is_privileged and (st.verification_status != "verified" or not st.is_active):
        raise HTTPException(status_code=404, detail="Verified active station not found.")

    inv_rows = (
        db.query(Inventory, FuelGrade)
        .join(FuelGrade, Inventory.grade_id == FuelGrade.grade_id)
        .filter(Inventory.station_id == st.station_id)
        .order_by(FuelGrade.grade_id.asc())
        .all()
    )
    prices = get_current_official_prices_map(db)
    grades_data = [serialize_inventory_item(db, inv, g, prices.get(g.grade_id, 0.0)) for inv, g in inv_rows]
    avg_rating, rating_count = _station_rating_stats(db, st.station_id)

    return {
        "station_id": st.station_id,
        "manager_id": st.manager_id,
        "manager_name": mgr.name,
        "manager_phone": mgr.phone,
        "name": st.name,
        "address": st.address,
        "latitude": st.latitude,
        "longitude": st.longitude,
        "license_no": st.license_no,
        "verification_status": st.verification_status,
        "is_active": st.is_active,
        "verified_at": to_iso(st.verified_at),
        "created_at": to_iso(st.created_at),
        "average_rating": avg_rating,
        "rating_count": rating_count,
        "grades": grades_data,
    }


def get_manager_station(db: Session, manager_user_id: int) -> Optional[dict]:
    st = db.query(Station).filter(Station.manager_id == manager_user_id).first()
    if not st:
        return None
    return {
        "station_id": st.station_id,
        "manager_id": st.manager_id,
        "name": st.name,
        "address": st.address,
        "latitude": st.latitude,
        "longitude": st.longitude,
        "license_no": st.license_no,
        "verification_status": st.verification_status,
        "is_active": st.is_active,
        "verified_at": to_iso(st.verified_at),
        "created_at": to_iso(st.created_at),
    }


def create_station(db: Session, actor: User, req: StationCreateRequest) -> dict:
    if actor.role not in ("manager", "admin"):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only Station Managers or Admins can register stations.",
        )

    manager_id = actor.user_id
    if actor.role == "admin" and req.manager_id is not None:
        mgr = db.query(User).filter(User.user_id == req.manager_id, User.role == "manager").first()
        if not mgr:
            raise HTTPException(status_code=404, detail="Target station manager user not found.")
        manager_id = mgr.user_id

    if db.query(Station).filter(Station.license_no == req.license_no.strip()).first():
        raise HTTPException(status_code=400, detail="A station with this license number already exists.")

    st = Station(
        manager_id=manager_id,
        name=req.name.strip(),
        address=req.address.strip(),
        latitude=req.latitude,
        longitude=req.longitude,
        license_no=req.license_no.strip(),
        verification_status="pending",
        is_active=True,
    )
    db.add(st)
    db.flush()

    grades = db.query(FuelGrade).filter(FuelGrade.is_active == True).all()
    for g in grades:
        db.add(
            Inventory(
                station_id=st.station_id,
                grade_id=g.grade_id,
                opening_litres=0.0,
                current_litres=0.0,
                reserved_litres=0.0,
                capacity_litres=settings.DEFAULT_TANK_CAPACITY_LITRES,
                updated_by=actor.user_id,
            )
        )
        db.add(
            InventoryLog(
                station_id=st.station_id,
                grade_id=g.grade_id,
                litres=0.0,
                previous_litres=0.0,
                change_litres=0.0,
                action="INITIAL_SETUP",
                notes="Initial tank setup on station registration",
                recorded_by=actor.user_id,
            )
        )

    db.commit()
    db.refresh(st)
    return get_station_detail(db, st.station_id, current_user=actor)


def update_station(db: Session, actor: User, station_id: int, req: StationUpdateRequest) -> dict:
    st = db.query(Station).filter(Station.station_id == station_id).first()
    if not st:
        raise HTTPException(status_code=404, detail="Station not found.")

    if actor.role == "manager" and st.manager_id != actor.user_id:
        raise HTTPException(status_code=403, detail="You can only update your own station.")
    if actor.role not in ("manager", "admin"):
        raise HTTPException(status_code=403, detail="Insufficient permissions to update station.")

    if req.name is not None:
        st.name = req.name.strip()
    if req.address is not None:
        st.address = req.address.strip()
    if req.latitude is not None:
        st.latitude = req.latitude
    if req.longitude is not None:
        st.longitude = req.longitude
    st.updated_at = utc_now()

    db.commit()
    return get_station_detail(db, st.station_id, current_user=actor)


def set_station_verification(db: Session, admin_user: User, station_id: int, new_status: str) -> dict:
    if new_status not in ("verified", "pending", "rejected"):
        raise HTTPException(status_code=400, detail="Invalid status. Must be verified, pending, or rejected.")
    st = db.query(Station).filter(Station.station_id == station_id).first()
    if not st:
        raise HTTPException(status_code=404, detail="Station not found.")

    now = utc_now()
    st.verification_status = new_status
    st.verified_by = admin_user.user_id
    st.verified_at = now
    st.updated_at = now

    db.add(
        Notification(
            user_id=st.manager_id,
            title="Station Verification Updated",
            message=f"Your station '{st.name}' verification status is now '{new_status}'.",
            notification_type="verification",
            related_entity_type="station",
            related_entity_id=st.station_id,
        )
    )
    db.commit()
    return {
        "station_id": st.station_id,
        "name": st.name,
        "verification_status": st.verification_status,
        "verified_at": to_iso(st.verified_at),
    }


def set_station_activation(db: Session, admin_user: User, station_id: int, is_active: bool) -> dict:
    st = db.query(Station).filter(Station.station_id == station_id).first()
    if not st:
        raise HTTPException(status_code=404, detail="Station not found.")

    st.is_active = is_active
    st.updated_at = utc_now()
    state_label = "activated" if is_active else "deactivated"
    db.add(
        Notification(
            user_id=st.manager_id,
            title=f"Station {state_label.capitalize()}",
            message=f"Your station '{st.name}' has been {state_label} by an administrator.",
            notification_type="system",
            related_entity_type="station",
            related_entity_id=st.station_id,
        )
    )
    db.commit()
    return {
        "station_id": st.station_id,
        "name": st.name,
        "is_active": st.is_active,
    }
