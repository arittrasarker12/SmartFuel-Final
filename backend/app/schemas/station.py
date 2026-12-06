from typing import Optional
from pydantic import BaseModel, Field


class StationCreateRequest(BaseModel):
    name: str = Field(..., min_length=2, max_length=200)
    address: str = Field(..., min_length=4, max_length=350)
    license_no: str = Field(..., min_length=3, max_length=120)
    latitude: Optional[float] = Field(23.7500, ge=-90, le=90)
    longitude: Optional[float] = Field(90.3800, ge=-180, le=180)
    manager_id: Optional[int] = Field(None, gt=0, description="Optional for Admin creating on behalf of a manager")


class StationUpdateRequest(BaseModel):
    name: Optional[str] = Field(None, min_length=2, max_length=200)
    address: Optional[str] = Field(None, min_length=4, max_length=350)
    latitude: Optional[float] = Field(None, ge=-90, le=90)
    longitude: Optional[float] = Field(None, ge=-180, le=180)


class VerifyStationRequest(BaseModel):
    station_id: int = Field(..., gt=0)
    status: str = Field(..., description="verified, pending, or rejected")


class StationActivationRequest(BaseModel):
    is_active: bool
