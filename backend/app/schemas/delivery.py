from typing import Optional
from pydantic import BaseModel, Field


class PartnerProfileUpdateRequest(BaseModel):
    vehicle_type: Optional[str] = Field(None, max_length=64)
    vehicle_plate: Optional[str] = Field(None, max_length=40)
    service_area: Optional[str] = Field(None, max_length=150)


class PartnerAvailabilityRequest(BaseModel):
    is_available: bool


class PartnerVerifyRequest(BaseModel):
    status: str = Field(..., description="verified, pending, or rejected")


class PartnerStatusRequest(BaseModel):
    is_active: Optional[bool] = None
    is_available: Optional[bool] = None


class DeliveryAssignRequest(BaseModel):
    partner_id: Optional[int] = Field(None, gt=0, description="If omitted, auto-assigns an eligible available partner")


class DeliveryStatusUpdateRequest(BaseModel):
    status: str = Field(..., description="Out for delivery, Delivered, or Failed")
    reason: Optional[str] = Field(None, max_length=500)
