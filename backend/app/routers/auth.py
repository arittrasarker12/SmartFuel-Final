from fastapi import APIRouter, Depends, Request, status
from sqlalchemy.orm import Session

from backend.app.core.dependencies import get_current_user
from backend.app.database import get_db
from backend.app.models.user import User
from backend.app.schemas.auth import (
    ChangePasswordRequest,
    LoginRequest,
    RegisterRequest,
)
from backend.app.services import auth_service
from backend.app.utils.responses import success_response

router = APIRouter(prefix="/api/auth", tags=["Authentication"])


@router.post("/register", status_code=status.HTTP_201_CREATED)
def api_register(req: RegisterRequest, db: Session = Depends(get_db)):
    data = auth_service.register_user(db, req)
    return success_response(data=data, message="Registration successful!")


@router.post("/login")
def api_login(req: LoginRequest, db: Session = Depends(get_db)):
    data = auth_service.authenticate_user(db, req)
    return success_response(data=data, message="Login successful")


@router.post("/logout")
def api_logout(
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    auth_header = request.headers.get("Authorization", "")
    token = auth_header.split(" ", 1)[1].strip() if auth_header.startswith("Bearer ") else ""
    auth_service.logout_user(db, token)
    return success_response(message="Logged out successfully. Token revoked.")


@router.get("/me")
def api_me(current_user: User = Depends(get_current_user)):
    return success_response(
        data={
            "user_id": current_user.user_id,
            "name": current_user.name,
            "email": current_user.email,
            "phone": current_user.phone,
            "role": current_user.role,
            "status": current_user.status,
        }
    )


@router.post("/change-password")
def api_change_password(
    req: ChangePasswordRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    auth_service.change_password(db, current_user, req)
    return success_response(message="Password updated successfully.")
