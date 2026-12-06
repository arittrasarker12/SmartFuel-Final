from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from backend.app.core.dependencies import get_optional_user, require_role
from backend.app.database import get_db
from backend.app.models.user import User
from backend.app.schemas.station import StationCreateRequest, StationUpdateRequest
from backend.app.services import admin_service, station_service, user_service
from backend.app.utils.responses import success_response

router = APIRouter(prefix="/api/stations", tags=["Stations"])


@router.get("/")
def api_list_stations(
    grade: Optional[str] = None,
    search: Optional[str] = None,
    db: Session = Depends(get_db),
):
    stations = station_service.get_public_stations(db, grade_filter=grade, search=search)
    return success_response(data=stations)


@router.get("/summary")
def api_stations_summary(db: Session = Depends(get_db)):
    return success_response(data=station_service.get_system_stock_summary(db))


@router.get("/prices")
def api_public_fuel_prices(db: Session = Depends(get_db)):
    return success_response(data=admin_service.get_official_fuel_prices(db))


@router.get("/my-station")
def api_my_station(
    current_user: User = Depends(require_role(["manager", "admin"])),
    db: Session = Depends(get_db),
):
    station = station_service.get_manager_station(db, current_user.user_id)
    if not station:
        raise HTTPException(status_code=404, detail="No station associated with this account.")
    return success_response(data=station)


@router.post("/", status_code=status.HTTP_201_CREATED)
def api_create_station(
    req: StationCreateRequest,
    current_user: User = Depends(require_role(["manager", "admin"])),
    db: Session = Depends(get_db),
):
    data = station_service.create_station(db, current_user, req)
    return success_response(data=data, message="Station registered and pending verification.")


@router.get("/{station_id}")
def api_get_station(
    station_id: int,
    current_user: Optional[User] = Depends(get_optional_user),
    db: Session = Depends(get_db),
):
    data = station_service.get_station_detail(db, station_id, current_user=current_user)
    return success_response(data=data)


@router.put("/{station_id}")
def api_update_station(
    station_id: int,
    req: StationUpdateRequest,
    current_user: User = Depends(require_role(["manager", "admin"])),
    db: Session = Depends(get_db),
):
    data = station_service.update_station(db, current_user, station_id, req)
    return success_response(data=data, message="Station details updated.")


@router.get("/{station_id}/ratings")
def api_station_ratings(station_id: int, db: Session = Depends(get_db)):
    return success_response(data=user_service.list_station_ratings(db, station_id))
