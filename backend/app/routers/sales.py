from datetime import date
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from backend.app.core.dependencies import require_role
from backend.app.database import get_db
from backend.app.models.station import Station
from backend.app.models.user import User
from backend.app.schemas.sales import RecordSaleRequest
from backend.app.services import sales_service
from backend.app.utils.responses import success_response

router = APIRouter(prefix="/api/sales", tags=["Sales"])


def _resolve_station_id_for_actor(db: Session, user: User, station_id: int) -> int:
    station = db.query(Station).filter(Station.station_id == station_id).first()
    if not station:
        raise HTTPException(status_code=404, detail="Station not found.")
    if user.role == "manager" and station.manager_id != user.user_id:
        raise HTTPException(status_code=403, detail="You can only view sales for your own station.")
    return station.station_id


@router.post("/record", status_code=status.HTTP_201_CREATED)
def api_record_sale(
    req: RecordSaleRequest,
    current_user: User = Depends(require_role(["manager", "admin"])),
    db: Session = Depends(get_db),
):
    data = sales_service.record_fuel_sales(db, current_user, req)
    return success_response(
        data=data,
        message=(
            f"Sale recorded: {data['litres_sold']} L of {data['grade_name']} "
            f"for BDT {data['total_price']:,.2f}. Remaining stock: {data['remaining_stock']} L."
        ),
    )


@router.get("/station/{station_id}")
def api_station_sales_history(
    station_id: int,
    grade_id: Optional[int] = None,
    date_from: Optional[date] = None,
    date_to: Optional[date] = None,
    limit: int = 100,
    current_user: User = Depends(require_role(["manager", "admin"])),
    db: Session = Depends(get_db),
):
    _resolve_station_id_for_actor(db, current_user, station_id)
    data = sales_service.get_station_sales_history(
        db, station_id, grade_id=grade_id, date_from=date_from, date_to=date_to, limit=limit
    )
    return success_response(data=data)


@router.get("/station/{station_id}/daily")
def api_daily_sales(
    station_id: int,
    target_date: Optional[date] = None,
    current_user: User = Depends(require_role(["manager", "admin"])),
    db: Session = Depends(get_db),
):
    _resolve_station_id_for_actor(db, current_user, station_id)
    return success_response(data=sales_service.get_daily_sales(db, station_id, target_date=target_date))


@router.get("/summary")
def api_sales_summary(
    station_id: Optional[int] = None,
    days: int = 30,
    current_user: User = Depends(require_role(["manager", "admin"])),
    db: Session = Depends(get_db),
):
    if current_user.role == "manager":
        st = db.query(Station).filter(Station.manager_id == current_user.user_id).first()
        if not st:
            raise HTTPException(status_code=404, detail="No station associated with this manager.")
        target_station_id = st.station_id
    else:
        target_station_id = station_id
    return success_response(data=sales_service.get_sales_summary(db, station_id=target_station_id, days=days))
