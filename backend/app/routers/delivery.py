from typing import Optional

from fastapi import APIRouter, Body, Depends
from sqlalchemy.orm import Session

from backend.app.core.dependencies import require_role
from backend.app.database import get_db
from backend.app.models.user import User
from backend.app.schemas.delivery import (
    DeliveryAssignRequest,
    DeliveryStatusUpdateRequest,
    PartnerAvailabilityRequest,
    PartnerProfileUpdateRequest,
)
from backend.app.services import delivery_service
from backend.app.utils.responses import success_response

router = APIRouter(prefix="/api/delivery", tags=["Delivery"])


@router.get("/profile")
def api_get_partner_profile(
    current_user: User = Depends(require_role(["delivery_partner"])),
    db: Session = Depends(get_db),
):
    return success_response(data=delivery_service.get_partner_profile(db, current_user))


@router.put("/profile")
def api_update_partner_profile(
    req: PartnerProfileUpdateRequest,
    current_user: User = Depends(require_role(["delivery_partner"])),
    db: Session = Depends(get_db),
):
    data = delivery_service.update_partner_profile(db, current_user, req)
    return success_response(data=data, message="Delivery partner profile updated.")


@router.patch("/availability")
def api_set_availability(
    req: PartnerAvailabilityRequest,
    current_user: User = Depends(require_role(["delivery_partner"])),
    db: Session = Depends(get_db),
):
    data = delivery_service.set_partner_availability(db, current_user, req.is_available)
    return success_response(data=data, message="Availability status updated.")


@router.get("/eligible-partners")
def api_list_eligible_partners(
    service_area: Optional[str] = None,
    current_user: User = Depends(require_role(["manager", "admin"])),
    db: Session = Depends(get_db),
):
    return success_response(data=delivery_service.find_eligible_partners(db, service_area=service_area))


@router.post("/assign/{order_id}")
def api_assign_delivery(
    order_id: int,
    req: Optional[DeliveryAssignRequest] = Body(default=None),
    current_user: User = Depends(require_role(["manager", "admin"])),
    db: Session = Depends(get_db),
):
    partner_id = req.partner_id if req else None
    data = delivery_service.assign_order_to_partner(db, current_user, order_id, partner_id=partner_id)
    return success_response(data=data, message="Delivery partner assigned successfully.")


@router.get("/assignments")
def api_list_assignments(
    active_only: bool = False,
    current_user: User = Depends(require_role(["delivery_partner"])),
    db: Session = Depends(get_db),
):
    return success_response(
        data=delivery_service.list_partner_assignments(db, current_user, active_only=active_only)
    )


@router.patch("/orders/{order_id}/status")
@router.post("/orders/{order_id}/status")
def api_update_delivery_status(
    order_id: int,
    req: DeliveryStatusUpdateRequest,
    current_user: User = Depends(require_role(["delivery_partner", "admin"])),
    db: Session = Depends(get_db),
):
    data = delivery_service.update_delivery_status(
        db, current_user, order_id, req.status, reason=req.reason
    )
    return success_response(data=data, message=f"Order status updated to '{data['status']}'.")
