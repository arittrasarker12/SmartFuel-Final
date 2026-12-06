from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from backend.app.core.dependencies import require_role
from backend.app.database import get_db
from backend.app.models.user import User
from backend.app.schemas.inventory import UpdateInventoryRequest
from backend.app.schemas.sales import RecordSaleRequest
from backend.app.services import inventory_service, sales_service, station_service
from backend.app.utils.responses import success_response

router = APIRouter(tags=["Legacy Compatibility"])


@router.get("/api/customer/stations")
def legacy_customer_stations(
    grade: Optional[str] = None,
    search: Optional[str] = None,
    db: Session = Depends(get_db),
):
    return success_response(
        data=station_service.get_public_stations(db, grade_filter=grade, search=search)
    )


@router.get("/api/customer/summary")
def legacy_customer_summary(db: Session = Depends(get_db)):
    return success_response(data=station_service.get_system_stock_summary(db))


@router.get("/api/manager/station")
def legacy_manager_station(
    current_user: User = Depends(require_role(["manager", "admin"])),
    db: Session = Depends(get_db),
):
    station = station_service.get_manager_station(db, current_user.user_id)
    if not station:
        raise HTTPException(status_code=404, detail="No station associated with this manager account.")
    return success_response(data=station)


@router.get("/api/manager/inventory")
def legacy_manager_inventory(
    current_user: User = Depends(require_role(["manager", "admin"])),
    db: Session = Depends(get_db),
):
    station = station_service.get_manager_station(db, current_user.user_id)
    if not station:
        raise HTTPException(status_code=404, detail="No station associated with this manager account.")
    inv = inventory_service.get_station_inventory(db, station["station_id"])
    return success_response(data={"station": station, "inventory": inv})


@router.post("/api/manager/inventory/update")
def legacy_update_inventory(
    req: UpdateInventoryRequest,
    current_user: User = Depends(require_role(["manager", "admin"])),
    db: Session = Depends(get_db),
):
    data = inventory_service.update_fuel_inventory(db, current_user, req)
    return success_response(
        data=data,
        message=f"Inventory for {data['grade_name']} successfully updated to {data['current_litres']} L.",
    )


@router.post("/api/manager/sales/record")
def legacy_record_sale(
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


@router.get("/api/manager/sales/history")
def legacy_sales_history(
    current_user: User = Depends(require_role(["manager", "admin"])),
    db: Session = Depends(get_db),
):
    station = station_service.get_manager_station(db, current_user.user_id)
    if not station:
        raise HTTPException(status_code=404, detail="No station associated with this manager account.")
    return success_response(data=sales_service.get_station_sales_history(db, station["station_id"]))


@router.get("/api/manager/inventory/logs")
def legacy_inventory_logs(
    current_user: User = Depends(require_role(["manager", "admin"])),
    db: Session = Depends(get_db),
):
    station = station_service.get_manager_station(db, current_user.user_id)
    if not station:
        raise HTTPException(status_code=404, detail="No station associated with this manager account.")
    return success_response(data=inventory_service.get_inventory_logs(db, station["station_id"]))
