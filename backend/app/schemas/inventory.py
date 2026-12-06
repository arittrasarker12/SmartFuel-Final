from typing import Optional
from pydantic import BaseModel, Field


class AddInventoryRequest(BaseModel):
    station_id: int = Field(..., gt=0)
    grade_id: int = Field(..., gt=0)
    opening_litres: float = Field(0.0, ge=0)
    current_litres: float = Field(..., ge=0)
    capacity_litres: float = Field(10000.0, gt=0)
    low_stock_threshold_pct: Optional[float] = Field(None, gt=0, lt=100)
    notes: Optional[str] = Field(None, max_length=500)


class UpdateInventoryRequest(BaseModel):
    station_id: int = Field(..., gt=0)
    grade_id: int = Field(..., gt=0)
    current_litres: float = Field(..., ge=0, description="Available litres in tank")
    opening_litres: Optional[float] = Field(None, ge=0)
    capacity_litres: Optional[float] = Field(None, gt=0)
    notes: Optional[str] = Field(None, max_length=500)
