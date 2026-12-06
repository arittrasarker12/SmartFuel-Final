from typing import Optional
from pydantic import BaseModel, Field


class UpdatePriceRequest(BaseModel):
    grade_id: int = Field(..., gt=0)
    new_price: float = Field(..., ge=0, description="Official price per litre")


class UserAccountUpdateRequest(BaseModel):
    status: Optional[str] = Field(None, description="active, inactive, or suspended")
    role: Optional[str] = Field(None, description="customer, manager, delivery_partner, or admin")


class AppSettingUpdateRequest(BaseModel):
    setting_value: str = Field(..., min_length=1, max_length=255)
    description: Optional[str] = Field(None, max_length=255)
