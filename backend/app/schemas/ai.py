from typing import Any, List, Optional
from pydantic import BaseModel


class PredictionMeta(BaseModel):
    label: str  # "Prediction" or "Basic estimate"
    is_fallback: bool
    model_version: Optional[str] = None
    last_updated: str
    prediction_range: Optional[dict[str, float]] = None
    notice: Optional[str] = None
    data: Any
    meta_rules: List[str] = [
        "AI never modifies official fuel prices",
        "AI never hides stations from listings",
        "AI never blocks users",
        "AI never places orders automatically",
    ]
