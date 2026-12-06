from fastapi import HTTPException
from sqlalchemy.orm import Session

from backend.app.models.order import FuelOrder
from backend.app.models.station import FuelGrade, Station
from backend.app.models.user import Notification, Rating, User
from backend.app.models.vehicle import FillupLog, Vehicle
from backend.app.schemas.user import (
    FillupCreateRequest,
    RatingCreateRequest,
    UserProfileUpdateRequest,
    VehicleCreateRequest,
)
from backend.app.utils.datetime_utils import to_iso, utc_now


def get_user_profile(user: User) -> dict:
    return {
        "user_id": user.user_id,
        "name": user.name,
        "email": user.email,
        "phone": user.phone,
        "role": user.role,
        "status": user.status,
        "created_at": to_iso(user.created_at),
    }


def update_user_profile(db: Session, user: User, req: UserProfileUpdateRequest) -> dict:
    if req.name is not None:
        user.name = req.name.strip()
    if req.phone is not None:
        user.phone = req.phone.strip() or None
    user.updated_at = utc_now()
    db.commit()
    db.refresh(user)
    return get_user_profile(user)


def create_vehicle(db: Session, user: User, req: VehicleCreateRequest) -> dict:
    grade = db.query(FuelGrade).filter(FuelGrade.grade_id == req.fuel_grade_id).first()
    if not grade:
        raise HTTPException(status_code=404, detail="Fuel grade not found.")

    v = Vehicle(
        user_id=user.user_id,
        make=req.make.strip(),
        model=req.model.strip(),
        year=req.year,
        plate_number=req.plate_number.strip() if req.plate_number else None,
        fuel_grade_id=req.fuel_grade_id,
        tank_capacity_litres=req.tank_capacity_litres,
        avg_km_per_litre=req.avg_km_per_litre,
        current_odometer_km=req.current_odometer_km,
    )
    db.add(v)
    db.commit()
    db.refresh(v)
    return {
        "vehicle_id": v.vehicle_id,
        "user_id": v.user_id,
        "make": v.make,
        "model": v.model,
        "year": v.year,
        "plate_number": v.plate_number,
        "fuel_grade_id": v.fuel_grade_id,
        "fuel_grade_name": grade.name,
        "tank_capacity_litres": v.tank_capacity_litres,
        "avg_km_per_litre": v.avg_km_per_litre,
        "current_odometer_km": v.current_odometer_km,
        "created_at": to_iso(v.created_at),
    }


def list_vehicles(db: Session, user: User) -> list[dict]:
    rows = (
        db.query(Vehicle, FuelGrade.name)
        .join(FuelGrade, Vehicle.fuel_grade_id == FuelGrade.grade_id)
        .filter(Vehicle.user_id == user.user_id)
        .order_by(Vehicle.vehicle_id.desc())
        .all()
    )
    return [
        {
            "vehicle_id": v.vehicle_id,
            "user_id": v.user_id,
            "make": v.make,
            "model": v.model,
            "year": v.year,
            "plate_number": v.plate_number,
            "fuel_grade_id": v.fuel_grade_id,
            "fuel_grade_name": gname,
            "tank_capacity_litres": v.tank_capacity_litres,
            "avg_km_per_litre": v.avg_km_per_litre,
            "current_odometer_km": v.current_odometer_km,
            "created_at": to_iso(v.created_at),
        }
        for v, gname in rows
    ]


def delete_vehicle(db: Session, user: User, vehicle_id: int) -> None:
    v = db.query(Vehicle).filter(Vehicle.vehicle_id == vehicle_id, Vehicle.user_id == user.user_id).first()
    if not v:
        raise HTTPException(status_code=404, detail="Vehicle not found.")
    db.delete(v)
    db.commit()


def create_fillup_log(db: Session, user: User, req: FillupCreateRequest) -> dict:
    v = db.query(Vehicle).filter(Vehicle.vehicle_id == req.vehicle_id, Vehicle.user_id == user.user_id).first()
    if not v:
        raise HTTPException(status_code=404, detail="Vehicle not found.")
    grade = db.query(FuelGrade).filter(FuelGrade.grade_id == req.grade_id).first()
    if not grade:
        raise HTTPException(status_code=404, detail="Fuel grade not found.")
    if req.station_id is not None:
        st = db.query(Station).filter(Station.station_id == req.station_id).first()
        if not st:
            raise HTTPException(status_code=404, detail="Station not found.")

    log = FillupLog(
        vehicle_id=v.vehicle_id,
        user_id=user.user_id,
        station_id=req.station_id,
        grade_id=req.grade_id,
        litres=req.litres,
        odometer_km=req.odometer_km,
        total_cost=req.total_cost,
        filled_at=utc_now(),
    )
    db.add(log)
    if req.odometer_km is not None and (v.current_odometer_km is None or req.odometer_km > v.current_odometer_km):
        v.current_odometer_km = req.odometer_km
    db.commit()
    db.refresh(log)
    return {
        "fillup_id": log.fillup_id,
        "vehicle_id": log.vehicle_id,
        "station_id": log.station_id,
        "grade_id": log.grade_id,
        "grade_name": grade.name,
        "litres": log.litres,
        "odometer_km": log.odometer_km,
        "total_cost": log.total_cost,
        "filled_at": to_iso(log.filled_at),
    }


def list_fillup_logs(db: Session, user: User, vehicle_id: int | None = None) -> list[dict]:
    query = (
        db.query(FillupLog, FuelGrade.name)
        .join(FuelGrade, FillupLog.grade_id == FuelGrade.grade_id)
        .filter(FillupLog.user_id == user.user_id)
    )
    if vehicle_id is not None:
        query = query.filter(FillupLog.vehicle_id == vehicle_id)
    rows = query.order_by(FillupLog.fillup_id.desc()).all()
    return [
        {
            "fillup_id": f.fillup_id,
            "vehicle_id": f.vehicle_id,
            "station_id": f.station_id,
            "grade_id": f.grade_id,
            "grade_name": gname,
            "litres": f.litres,
            "odometer_km": f.odometer_km,
            "total_cost": f.total_cost,
            "filled_at": to_iso(f.filled_at),
        }
        for f, gname in rows
    ]


def create_rating(db: Session, user: User, req: RatingCreateRequest) -> dict:
    st = db.query(Station).filter(Station.station_id == req.station_id).first()
    if not st:
        raise HTTPException(status_code=404, detail="Station not found.")
    if req.order_id is not None:
        order = (
            db.query(FuelOrder)
            .filter(FuelOrder.order_id == req.order_id, FuelOrder.customer_id == user.user_id)
            .first()
        )
        if not order:
            raise HTTPException(status_code=404, detail="Order not found for this customer.")

    rating = Rating(
        user_id=user.user_id,
        station_id=req.station_id,
        order_id=req.order_id,
        score=req.score,
        comment=req.comment.strip() if req.comment else None,
    )
    db.add(rating)
    db.commit()
    db.refresh(rating)
    return {
        "rating_id": rating.rating_id,
        "station_id": rating.station_id,
        "order_id": rating.order_id,
        "score": rating.score,
        "comment": rating.comment,
        "created_at": to_iso(rating.created_at),
    }


def list_station_ratings(db: Session, station_id: int) -> list[dict]:
    rows = (
        db.query(Rating, User.name)
        .join(User, Rating.user_id == User.user_id)
        .filter(Rating.station_id == station_id)
        .order_by(Rating.rating_id.desc())
        .all()
    )
    return [
        {
            "rating_id": r.rating_id,
            "station_id": r.station_id,
            "order_id": r.order_id,
            "user_name": uname,
            "score": r.score,
            "comment": r.comment,
            "created_at": to_iso(r.created_at),
        }
        for r, uname in rows
    ]


def list_notifications(db: Session, user: User, unread_only: bool = False) -> list[dict]:
    query = db.query(Notification).filter(Notification.user_id == user.user_id)
    if unread_only:
        query = query.filter(Notification.is_read == False)
    rows = query.order_by(Notification.notification_id.desc()).limit(100).all()
    return [
        {
            "notification_id": n.notification_id,
            "title": n.title,
            "message": n.message,
            "notification_type": n.notification_type,
            "is_read": n.is_read,
            "related_entity_type": n.related_entity_type,
            "related_entity_id": n.related_entity_id,
            "created_at": to_iso(n.created_at),
        }
        for n in rows
    ]


def mark_notification_read(db: Session, user: User, notification_id: int) -> dict:
    n = (
        db.query(Notification)
        .filter(Notification.notification_id == notification_id, Notification.user_id == user.user_id)
        .first()
    )
    if not n:
        raise HTTPException(status_code=404, detail="Notification not found.")
    n.is_read = True
    db.commit()
    return {"notification_id": n.notification_id, "is_read": True}


def mark_all_notifications_read(db: Session, user: User) -> int:
    count = (
        db.query(Notification)
        .filter(Notification.user_id == user.user_id, Notification.is_read == False)
        .update({"is_read": True})
    )
    db.commit()
    return count
