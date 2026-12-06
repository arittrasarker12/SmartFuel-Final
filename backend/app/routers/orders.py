from typing import Optional

from fastapi import APIRouter, Body, Depends, status
from sqlalchemy.orm import Session

from backend.app.core.dependencies import get_current_user, require_role
from backend.app.database import get_db
from backend.app.models.user import User
from backend.app.schemas.order import (
    OrderCancelRequest,
    OrderCreateRequest,
    OrderRejectRequest,
)
from backend.app.services import order_service
from backend.app.utils.responses import success_response

router = APIRouter(prefix="/api/orders", tags=["Orders"])


@router.post("/", status_code=status.HTTP_201_CREATED)
def api_place_order(
    req: OrderCreateRequest,
    current_user: User = Depends(require_role(["customer", "admin"])),
    db: Session = Depends(get_db),
):
    data = order_service.place_order(db, current_user, req)
    return success_response(data=data, message="Fuel delivery order placed (Cash on Delivery).")


@router.get("/")
def api_list_orders(
    status_filter: Optional[str] = None,
    station_id: Optional[int] = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    data = order_service.list_orders(db, current_user, status_filter=status_filter, station_id=station_id)
    return success_response(data=data)


@router.get("/{order_id}")
def api_get_order(
    order_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return success_response(data=order_service.get_order_detail(db, current_user, order_id))


@router.post("/{order_id}/accept")
def api_accept_order(
    order_id: int,
    current_user: User = Depends(require_role(["manager", "admin"])),
    db: Session = Depends(get_db),
):
    data = order_service.accept_order(db, current_user, order_id)
    return success_response(data=data, message="Order accepted and required stock reserved.")


@router.post("/{order_id}/reject")
def api_reject_order(
    order_id: int,
    req: Optional[OrderRejectRequest] = Body(default=None),
    current_user: User = Depends(require_role(["manager", "admin"])),
    db: Session = Depends(get_db),
):
    data = order_service.reject_order(db, current_user, order_id, reason=req.reason if req else None)
    return success_response(data=data, message="Order rejected.")


@router.post("/{order_id}/ready")
def api_mark_ready(
    order_id: int,
    current_user: User = Depends(require_role(["manager", "admin"])),
    db: Session = Depends(get_db),
):
    data = order_service.mark_ready_for_pickup(db, current_user, order_id)
    return success_response(data=data, message="Order marked Ready for pickup.")


@router.post("/{order_id}/cancel")
def api_cancel_order(
    order_id: int,
    req: Optional[OrderCancelRequest] = Body(default=None),
    current_user: User = Depends(require_role(["customer", "manager", "admin"])),
    db: Session = Depends(get_db),
):
    data = order_service.cancel_order(db, current_user, order_id, reason=req.reason if req else None)
    return success_response(data=data, message="Order cancelled.")
