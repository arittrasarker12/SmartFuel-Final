from datetime import date, datetime, timedelta
from typing import Optional

from fastapi import HTTPException, status
from sqlalchemy import func
from sqlalchemy.orm import Session

from backend.app.models.inventory import Inventory, InventoryLog, SalesRecord
from backend.app.models.station import FuelGrade, FuelPrice, Station
from backend.app.models.user import User
from backend.app.schemas.sales import RecordSaleRequest
from backend.app.services.inventory_service import evaluate_stock_alerts
from backend.app.utils.datetime_utils import parse_datetime, to_iso, utc_now


def record_fuel_sales(db: Session, user: User, req: RecordSaleRequest) -> dict:
    station = db.query(Station).filter(Station.station_id == req.station_id).first()
    if not station:
        raise HTTPException(status_code=404, detail="Station not found.")

    if user.role == "manager" and station.manager_id != user.user_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You can only record sales for your own assigned station.",
        )
    if user.role not in ("manager", "admin"):
        raise HTTPException(status_code=403, detail="Only Station Managers or Admins can record sales.")

    grade = db.query(FuelGrade).filter(FuelGrade.grade_id == req.grade_id).first()
    if not grade:
        raise HTTPException(status_code=404, detail="Fuel grade not found.")

    if req.litres_sold <= 0:
        raise HTTPException(status_code=400, detail="Litres sold must be greater than zero.")

    inv = (
        db.query(Inventory)
        .filter(Inventory.station_id == req.station_id, Inventory.grade_id == req.grade_id)
        .first()
    )
    if not inv:
        raise HTTPException(status_code=400, detail="No inventory record found for this fuel grade at this station.")

    available_stock = max(0.0, inv.current_litres - inv.reserved_litres)
    if req.litres_sold > available_stock:
        raise HTTPException(
            status_code=400,
            detail=(
                f"Cannot record sale of {req.litres_sold} L. "
                f"Available unreserved stock is {available_stock:.2f} L "
                f"(current: {inv.current_litres:.2f} L, reserved: {inv.reserved_litres:.2f} L)."
            ),
        )

    # Always use official admin-set fuel price (stations cannot modify prices)
    price_row = (
        db.query(FuelPrice)
        .filter(FuelPrice.grade_id == req.grade_id, FuelPrice.is_current == True)
        .order_by(FuelPrice.price_id.desc())
        .first()
    )
    if not price_row:
        raise HTTPException(status_code=400, detail="Official fuel price is not configured for this grade.")

    unit_price = float(price_row.price_per_litre)
    total_price = round(req.litres_sold * unit_price, 2)

    now = utc_now()
    p_start = parse_datetime(req.period_start)
    p_end = parse_datetime(req.period_end)
    period_start = p_start.replace(tzinfo=None) if p_start else now
    period_end = p_end.replace(tzinfo=None) if p_end else now

    sale = SalesRecord(
        station_id=req.station_id,
        grade_id=req.grade_id,
        litres_sold=req.litres_sold,
        unit_price=unit_price,
        total_price=total_price,
        sale_type="station_pump",
        period_start=period_start,
        period_end=period_end,
        recorded_by=user.user_id,
        created_at=now,
    )
    db.add(sale)
    db.flush()

    prev_stock = inv.current_litres
    new_stock = round(prev_stock - req.litres_sold, 2)
    inv.current_litres = new_stock
    inv.updated_at = now
    inv.updated_by = user.user_id

    db.add(
        InventoryLog(
            station_id=req.station_id,
            grade_id=req.grade_id,
            litres=new_stock,
            previous_litres=prev_stock,
            change_litres=round(-req.litres_sold, 2),
            action="SALE_DEDUCTION",
            notes=f"Pump sale #{sale.sale_id}",
            recorded_at=now,
            recorded_by=user.user_id,
        )
    )
    evaluate_stock_alerts(db, inv, station.manager_id, grade.name)
    db.commit()
    db.refresh(sale)

    return {
        "sale_id": sale.sale_id,
        "station_id": sale.station_id,
        "grade_id": sale.grade_id,
        "grade_name": grade.name,
        "litres_sold": round(sale.litres_sold, 2),
        "unit_price": round(sale.unit_price, 2),
        "total_price": round(sale.total_price, 2),
        "sale_type": sale.sale_type,
        "remaining_stock": new_stock,
        "available_now": round(max(0.0, new_stock - inv.reserved_litres), 2),
        "timestamp": to_iso(sale.created_at),
    }


def get_station_sales_history(
    db: Session,
    station_id: int,
    grade_id: Optional[int] = None,
    date_from: Optional[date] = None,
    date_to: Optional[date] = None,
    limit: int = 100,
) -> list[dict]:
    query = (
        db.query(SalesRecord, FuelGrade.name, User.name)
        .join(FuelGrade, SalesRecord.grade_id == FuelGrade.grade_id)
        .outerjoin(User, SalesRecord.recorded_by == User.user_id)
        .filter(SalesRecord.station_id == station_id)
    )
    if grade_id is not None:
        query = query.filter(SalesRecord.grade_id == grade_id)
    if date_from is not None:
        query = query.filter(SalesRecord.created_at >= datetime.combine(date_from, datetime.min.time()))
    if date_to is not None:
        query = query.filter(SalesRecord.created_at <= datetime.combine(date_to, datetime.max.time()))

    rows = query.order_by(SalesRecord.sale_id.desc()).limit(limit).all()
    return [
        {
            "sale_id": s.sale_id,
            "station_id": s.station_id,
            "grade_id": s.grade_id,
            "grade_name": grade_name,
            "litres_sold": round(s.litres_sold, 2),
            "unit_price": round(s.unit_price, 2),
            "total_price": round(s.total_price, 2),
            "sale_type": s.sale_type,
            "order_id": s.order_id,
            "period_start": to_iso(s.period_start),
            "period_end": to_iso(s.period_end),
            "created_at": to_iso(s.created_at),
            "recorded_by_name": rec_name or "System",
        }
        for s, grade_name, rec_name in rows
    ]


def get_daily_sales(db: Session, station_id: int, target_date: Optional[date] = None) -> dict:
    day = target_date or utc_now().date()
    start_dt = datetime.combine(day, datetime.min.time())
    end_dt = datetime.combine(day, datetime.max.time())

    records = get_station_sales_history(db, station_id, date_from=day, date_to=day, limit=500)
    total_litres = round(sum(r["litres_sold"] for r in records), 2)
    total_revenue = round(sum(r["total_price"] for r in records), 2)

    by_grade: dict[str, dict] = {}
    for r in records:
        gname = r["grade_name"]
        if gname not in by_grade:
            by_grade[gname] = {
                "grade_id": r["grade_id"],
                "grade_name": gname,
                "litres_sold": 0.0,
                "total_revenue": 0.0,
                "transactions": 0,
            }
        by_grade[gname]["litres_sold"] = round(by_grade[gname]["litres_sold"] + r["litres_sold"], 2)
        by_grade[gname]["total_revenue"] = round(by_grade[gname]["total_revenue"] + r["total_price"], 2)
        by_grade[gname]["transactions"] += 1

    return {
        "station_id": station_id,
        "date": day.isoformat(),
        "total_litres_sold": total_litres,
        "total_revenue": total_revenue,
        "transaction_count": len(records),
        "by_grade": list(by_grade.values()),
        "records": records,
    }


def get_sales_summary(
    db: Session,
    station_id: Optional[int] = None,
    days: int = 30,
) -> dict:
    """Return aggregated sales summary + daily series structured for reporting and AI forecasting."""
    since = utc_now() - timedelta(days=max(1, days))
    query = (
        db.query(SalesRecord, FuelGrade.name)
        .join(FuelGrade, SalesRecord.grade_id == FuelGrade.grade_id)
        .filter(SalesRecord.created_at >= since)
    )
    if station_id is not None:
        query = query.filter(SalesRecord.station_id == station_id)

    rows = query.order_by(SalesRecord.created_at.asc()).all()

    total_litres = 0.0
    total_revenue = 0.0
    by_grade: dict[int, dict] = {}
    daily_series: dict[str, dict] = {}

    for s, gname in rows:
        total_litres += s.litres_sold
        total_revenue += s.total_price

        if s.grade_id not in by_grade:
            by_grade[s.grade_id] = {
                "grade_id": s.grade_id,
                "grade_name": gname,
                "total_litres": 0.0,
                "total_revenue": 0.0,
                "transactions": 0,
            }
        by_grade[s.grade_id]["total_litres"] = round(by_grade[s.grade_id]["total_litres"] + s.litres_sold, 2)
        by_grade[s.grade_id]["total_revenue"] = round(by_grade[s.grade_id]["total_revenue"] + s.total_price, 2)
        by_grade[s.grade_id]["transactions"] += 1

        day_key = s.created_at.strftime("%Y-%m-%d")
        if day_key not in daily_series:
            daily_series[day_key] = {
                "date": day_key,
                "litres_sold": 0.0,
                "revenue": 0.0,
                "transactions": 0,
            }
        daily_series[day_key]["litres_sold"] = round(daily_series[day_key]["litres_sold"] + s.litres_sold, 2)
        daily_series[day_key]["revenue"] = round(daily_series[day_key]["revenue"] + s.total_price, 2)
        daily_series[day_key]["transactions"] += 1

    return {
        "station_id": station_id,
        "period_days": days,
        "total_litres_sold": round(total_litres, 2),
        "total_revenue": round(total_revenue, 2),
        "total_transactions": len(rows),
        "by_grade": list(by_grade.values()),
        "daily_series": list(daily_series.values()),
    }
