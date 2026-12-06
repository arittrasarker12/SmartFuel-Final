from typing import Optional
from pydantic import BaseModel, Field


class OrderCreateRequest(BaseModel):
    station_id: int = Field(..., gt=0)
    grade_id: int = Field(..., gt=0)
    quantity_litres: float = Field(..., gt=0, description="Fuel quantity in litres")
    delivery_address: str = Field(..., min_length=4, max_length=350)
    delivery_notes: Optional[str] = Field(None, max_length=500)
    payment_method: str = Field("COD", description="Only COD is supported")


class OrderRejectRequest(BaseModel):
    reason: Optional[str] = Field(None, max_length=500)


class OrderCancelRequest(BaseModel):
    reason: Optional[str] = Field(None, max_length=500)


class OrderFailRequest(BaseModel):
    reason: Optional[str] = Field(None, max_length=500)
