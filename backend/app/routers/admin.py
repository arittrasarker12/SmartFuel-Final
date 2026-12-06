from typing import Optional

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from backend.app.core.dependencies import require_role
from backend.app.database import get_db
from backend.app.models.user import User
from backend.app.schemas.admin import (
    AppSettingUpdateRequest,
    UpdatePriceRequest,
    UserAccountUpdateRequest,
)
from backend.app.schemas.delivery import PartnerStatusRequest, PartnerVerifyRequest
from backend.app.schemas.station import StationActivationRequest, VerifyStationRequest
from backend.app.services import admin_service, station_service
from backend.app.utils.responses import success_response

router = APIRouter(prefix="/api/admin", tags=["Admin"])


@router.get("/overview")
@router.get("/stats")
def api_admin_overview(
    current_user: User = Depends(require_role(["admin"])),
    db: Session = Depends(get_db),
):
    return success_response(data=admin_service.get_admin_system_overview(db))


@router.get("/users")
def api_admin_list_users(
    role: Optional[str] = None,
    status_filter: Optional[str] = None,
    current_user: User = Depends(require_role(["admin"])),
    db: Session = Depends(get_db),
):
    return success_response(data=admin_service.list_users(db, role=role, status_filter=status_filter))


@router.patch("/users/{user_id}")
def api_admin_update_user(
    user_id: int,
    req: UserAccountUpdateRequest,
    current_user: User = Depends(require_role(["admin"])),
    db: Session = Depends(get_db),
):
    data = admin_service.update_user_account(db, current_user, user_id, req)
    return success_response(data=data, message="User account updated.")


@router.get("/stations")
def api_admin_list_stations(
    verification_status: Optional[str] = None,
    current_user: User = Depends(require_role(["admin"])),
    db: Session = Depends(get_db),
):
    return success_response(
        data=admin_service.list_all_stations_admin(db, verification_status=verification_status)
    )


@router.post("/stations/verify")
def api_admin_verify_station_legacy(
    req: VerifyStationRequest,
    current_user: User = Depends(require_role(["admin"])),
    db: Session = Depends(get_db),
):
    data = station_service.set_station_verification(db, current_user, req.station_id, req.status)
    return success_response(data=data, message=f"Station status updated to {req.status}.")


@router.patch("/stations/{station_id}/verify")
def api_admin_verify_station(
    station_id: int,
    status: str,
    current_user: User = Depends(require_role(["admin"])),
    db: Session = Depends(get_db),
):
    data = station_service.set_station_verification(db, current_user, station_id, status)
    return success_response(data=data, message=f"Station status updated to {status}.")


@router.patch("/stations/{station_id}/activation")
def api_admin_station_activation(
    station_id: int,
    req: StationActivationRequest,
    current_user: User = Depends(require_role(["admin"])),
    db: Session = Depends(get_db),
):
    data = station_service.set_station_activation(db, current_user, station_id, req.is_active)
    state = "activated" if req.is_active else "deactivated"
    return success_response(data=data, message=f"Station {state}.")


@router.get("/delivery-partners")
def api_admin_list_partners(
    verification_status: Optional[str] = None,
    current_user: User = Depends(require_role(["admin"])),
    db: Session = Depends(get_db),
):
    return success_response(
        data=admin_service.list_delivery_partners_admin(db, verification_status=verification_status)
    )


@router.post("/delivery-partners/{partner_id}/verify")
def api_admin_verify_partner(
    partner_id: int,
    req: PartnerVerifyRequest,
    current_user: User = Depends(require_role(["admin"])),
    db: Session = Depends(get_db),
):
    data = admin_service.verify_delivery_partner(db, current_user, partner_id, req.status)
    return success_response(data=data, message=f"Delivery partner status updated to {req.status}.")


@router.patch("/delivery-partners/{partner_id}/status")
def api_admin_partner_status(
    partner_id: int,
    req: PartnerStatusRequest,
    current_user: User = Depends(require_role(["admin"])),
    db: Session = Depends(get_db),
):
    data = admin_service.update_delivery_partner_status(
        db, partner_id, is_active=req.is_active, is_available=req.is_available
    )
    return success_response(data=data, message="Delivery partner status updated.")


@router.get("/prices")
def api_admin_get_prices(
    current_user: User = Depends(require_role(["admin"])),
    db: Session = Depends(get_db),
):
    return success_response(data=admin_service.get_official_fuel_prices(db))


@router.post("/prices/update")
@router.put("/prices")
def api_admin_update_price(
    req: UpdatePriceRequest,
    current_user: User = Depends(require_role(["admin"])),
    db: Session = Depends(get_db),
):
    data = admin_service.update_official_fuel_price(db, current_user, req.grade_id, req.new_price)
    return success_response(
        data=data,
        message=f"Official price updated to BDT {req.new_price:.2f}/L.",
    )


@router.get("/settings")
def api_admin_list_settings(
    current_user: User = Depends(require_role(["admin"])),
    db: Session = Depends(get_db),
):
    return success_response(data=admin_service.list_app_settings(db))


@router.put("/settings/{setting_key}")
def api_admin_update_setting(
    setting_key: str,
    req: AppSettingUpdateRequest,
    current_user: User = Depends(require_role(["admin"])),
    db: Session = Depends(get_db),
):
    data = admin_service.update_app_setting(db, current_user, setting_key, req)
    return success_response(data=data, message=f"Setting '{setting_key}' updated.")
