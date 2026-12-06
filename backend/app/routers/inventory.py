from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from backend.app.core.dependencies import require_role
from backend.app.database import get_db
from backend.app.models.station import Station
from backend.app.models.user import User
from backend.app.schemas.inventory import AddInventoryRequest, UpdateInventoryRequest
from backend.app.services import inventory_service
from backend.app.utils.responses import success_response

router = APIRouter(prefix="/api/inventory", tags=["Inventory"])


def _assert_can_view_station_inventory(db: Session, user: User, station_id: int) -> None:
    station = db.query(Station).filter(Station.station_id == station_id).first()
    if not station:
        raise HTTPException(status_code=404, detail="Station not found.")
    if user.role == "manager" and station.manager_id != user.user_id:
        raise HTTPException(status_code=403, detail="You can only view inventory for your own station.")


@router.get("/station/{station_id}")
def api_get_station_inventory(
    station_id: int,
    current_user: User = Depends(require_role(["manager", "admin"])),
    db: Session = Depends(get_db),
):
    _assert_can_view_station_inventory(db, current_user, station_id)
    return success_response(data=inventory_service.get_station_inventory(db, station_id))


@router.post("/", status_code=status.HTTP_201_CREATED)
def api_add_inventory_tank(
    req: AddInventoryRequest,
    current_user: User = Depends(require_role(["manager", "admin"])),
    db: Session = Depends(get_db),
):
    data = inventory_service.add_inventory_tank(db, current_user, req)
    return success_response(data=data, message="Fuel grade inventory added.")


@router.put("/update")
@router.post("/update")
def api_update_inventory(
    req: UpdateInventoryRequest,
    current_user: User = Depends(require_role(["manager", "admin"])),
    db: Session = Depends(get_db),
):
    data = inventory_service.update_fuel_inventory(db, current_user, req)
    return success_response(
        data=data,
        message=f"Inventory for {data['grade_name']} successfully updated to {data['current_litres']} L.",
    )


@router.get("/station/{station_id}/logs")
def api_get_inventory_logs(
    station_id: int,
    limit: int = 50,
    current_user: User = Depends(require_role(["manager", "admin"])),
    db: Session = Depends(get_db),
):
    _assert_can_view_station_inventory(db, current_user, station_id)
    return success_response(data=inventory_service.get_inventory_logs(db, station_id, limit=limit))


@router.get("/station/{station_id}/alerts")
def api_get_station_alerts(
    station_id: int,
    unresolved_only: bool = True,
    current_user: User = Depends(require_role(["manager", "admin"])),
    db: Session = Depends(get_db),
):
    _assert_can_view_station_inventory(db, current_user, station_id)
    return success_response(
        data=inventory_service.get_station_alerts(db, station_id, unresolved_only=unresolved_only)
    )


@router.post("/alerts/{alert_id}/resolve")
def api_resolve_alert(
    alert_id: int,
    current_user: User = Depends(require_role(["manager", "admin"])),
    db: Session = Depends(get_db),
):
    data = inventory_service.resolve_alert(db, current_user, alert_id)
    return success_response(data=data, message="Alert resolved.")
