from typing import Optional

from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from backend.app.core.dependencies import get_current_user, require_role
from backend.app.database import get_db
from backend.app.models.user import User
from backend.app.schemas.user import (
    FillupCreateRequest,
    RatingCreateRequest,
    UserProfileUpdateRequest,
    VehicleCreateRequest,
)
from backend.app.services import user_service
from backend.app.utils.responses import success_response

router = APIRouter(prefix="/api/users", tags=["Users"])


@router.get("/me")
def api_get_profile(current_user: User = Depends(get_current_user)):
    return success_response(data=user_service.get_user_profile(current_user))


@router.put("/me")
def api_update_profile(
    req: UserProfileUpdateRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    data = user_service.update_user_profile(db, current_user, req)
    return success_response(data=data, message="Profile updated.")


@router.get("/vehicles")
def api_list_vehicles(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return success_response(data=user_service.list_vehicles(db, current_user))


@router.post("/vehicles", status_code=status.HTTP_201_CREATED)
def api_create_vehicle(
    req: VehicleCreateRequest,
    current_user: User = Depends(require_role(["customer", "admin"])),
    db: Session = Depends(get_db),
):
    data = user_service.create_vehicle(db, current_user, req)
    return success_response(data=data, message="Vehicle added successfully.")


@router.delete("/vehicles/{vehicle_id}")
def api_delete_vehicle(
    vehicle_id: int,
    current_user: User = Depends(require_role(["customer", "admin"])),
    db: Session = Depends(get_db),
):
    user_service.delete_vehicle(db, current_user, vehicle_id)
    return success_response(message="Vehicle removed.")


@router.get("/fillups")
def api_list_fillups(
    vehicle_id: Optional[int] = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return success_response(data=user_service.list_fillup_logs(db, current_user, vehicle_id=vehicle_id))


@router.post("/fillups", status_code=status.HTTP_201_CREATED)
def api_create_fillup(
    req: FillupCreateRequest,
    current_user: User = Depends(require_role(["customer", "admin"])),
    db: Session = Depends(get_db),
):
    data = user_service.create_fillup_log(db, current_user, req)
    return success_response(data=data, message="Fillup log recorded.")


@router.post("/ratings", status_code=status.HTTP_201_CREATED)
def api_create_rating(
    req: RatingCreateRequest,
    current_user: User = Depends(require_role(["customer", "admin"])),
    db: Session = Depends(get_db),
):
    data = user_service.create_rating(db, current_user, req)
    return success_response(data=data, message="Station rating submitted.")


@router.get("/notifications")
def api_list_notifications(
    unread_only: bool = False,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return success_response(data=user_service.list_notifications(db, current_user, unread_only=unread_only))


@router.post("/notifications/{notification_id}/read")
def api_mark_notification_read(
    notification_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    data = user_service.mark_notification_read(db, current_user, notification_id)
    return success_response(data=data, message="Notification marked as read.")


@router.post("/notifications/read-all")
def api_mark_all_notifications_read(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    count = user_service.mark_all_notifications_read(db, current_user)
    return success_response(data={"updated_count": count}, message="All notifications marked as read.")
