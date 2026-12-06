from typing import Optional
from pydantic import BaseModel, Field


class UserProfileUpdateRequest(BaseModel):
    name: Optional[str] = Field(None, min_length=2, max_length=150)
    phone: Optional[str] = Field(None, max_length=50)


class VehicleCreateRequest(BaseModel):
    make: str = Field(..., min_length=1, max_length=80)
    model: str = Field(..., min_length=1, max_length=80)
    year: Optional[int] = Field(None, ge=1950, le=2100)
    plate_number: Optional[str] = Field(None, max_length=40)
    fuel_grade_id: int = Field(..., gt=0)
    tank_capacity_litres: float = Field(45.0, gt=0, le=1000)
    avg_km_per_litre: Optional[float] = Field(None, gt=0, le=200)
    current_odometer_km: Optional[float] = Field(None, ge=0)


class FillupCreateRequest(BaseModel):
    vehicle_id: int = Field(..., gt=0)
    station_id: Optional[int] = Field(None, gt=0)
    grade_id: int = Field(..., gt=0)
    litres: float = Field(..., gt=0, le=1000)
    odometer_km: Optional[float] = Field(None, ge=0)
    total_cost: Optional[float] = Field(None, ge=0)


class RatingCreateRequest(BaseModel):
    station_id: int = Field(..., gt=0)
    order_id: Optional[int] = Field(None, gt=0)
    score: int = Field(..., ge=1, le=5)
    comment: Optional[str] = Field(None, max_length=1000)
