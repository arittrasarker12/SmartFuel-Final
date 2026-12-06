from typing import Optional
from pydantic import BaseModel, Field


class RegisterRequest(BaseModel):
    name: str = Field(..., min_length=2, max_length=150)
    email: str = Field(..., min_length=5, max_length=255)
    password: str = Field(..., min_length=6, max_length=128)
    phone: Optional[str] = Field(None, max_length=50)
    role: str = Field("customer", description="customer, manager, delivery_partner, or admin")

    # Station Manager fields
    station_name: Optional[str] = Field(None, max_length=200)
    station_address: Optional[str] = Field(None, max_length=350)
    license_no: Optional[str] = Field(None, max_length=120)
    latitude: Optional[float] = 23.7500
    longitude: Optional[float] = 90.3800

    # Delivery Partner fields
    vehicle_type: Optional[str] = Field("motorcycle", max_length=64)
    vehicle_plate: Optional[str] = Field(None, max_length=40)
    service_area: Optional[str] = Field(None, max_length=150)


class LoginRequest(BaseModel):
    email: str = Field(..., min_length=3)
    password: str = Field(..., min_length=1)


class ChangePasswordRequest(BaseModel):
    current_password: str = Field(..., min_length=1)
    new_password: str = Field(..., min_length=6, max_length=128)
