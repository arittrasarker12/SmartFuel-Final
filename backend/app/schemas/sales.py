from typing import Optional
from pydantic import BaseModel, Field


class RecordSaleRequest(BaseModel):
    station_id: int = Field(..., gt=0)
    grade_id: int = Field(..., gt=0)
    litres_sold: float = Field(..., gt=0, description="Litres sold (must be > 0)")
    period_start: Optional[str] = None
    period_end: Optional[str] = None
