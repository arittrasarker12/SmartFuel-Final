from abc import ABC, abstractmethod
from typing import Any, Optional


class AIModelProvider(ABC):
    """
    Integration contract for Member 2's trained AI/ML module.

    Member 2 can implement this interface (or any subset of methods returning None
    when a specific model isn't trained yet) and register an instance via
    `register_ai_provider(provider)` at application startup.
    """

    model_version: str = "1.0.0"

    def is_ready(self, task_name: str) -> bool:
        """Return True if the trained model for `task_name` is loaded and ready."""
        return True

    @abstractmethod
    def predict_hourly_demand(
        self,
        station_id: int,
        grade_id: int,
        hours_ahead: int,
        sales_history: list[dict],
    ) -> Optional[dict[str, Any]]:
        """
        Return dict with keys:
        - `hourly_forecast`: list[{hour_offset, timestamp, predicted_litres, min_litres, max_litres}]
        - `total_predicted_litres`: float
        - `prediction_range`: {"min": float, "max": float} (optional)
        - `confidence`: float (0..1, optional)
        - `last_updated`: ISO string (optional)
        Or return None to trigger rule-based fallback.
        """
        return None

    @abstractmethod
    def predict_stockout(
        self,
        station_id: int,
        grade_id: int,
        available_litres: float,
        capacity_litres: float,
        sales_history: list[dict],
    ) -> Optional[dict[str, Any]]:
        """Return stock-out prediction dict or None to trigger fallback."""
        return None

    @abstractmethod
    def recommend_stations(
        self,
        stations_context: list[dict],
        latitude: float,
        longitude: float,
        grade_id: Optional[int],
        requested_litres: Optional[float],
    ) -> Optional[dict[str, Any]]:
        """
        Return {"recommendations": [...], "prediction_range": ...} or None.
        Note: Safety rules forbid hiding stations; rank/score stations instead.
        """
        return None

    @abstractmethod
    def predict_refueling(
        self,
        vehicle_context: dict,
        fillup_history: list[dict],
    ) -> Optional[dict[str, Any]]:
        """Return refueling prediction dict or None to trigger fallback."""
        return None


_registered_provider: Optional[AIModelProvider] = None


def register_ai_provider(provider: AIModelProvider) -> None:
    """Register Member 2's trained AIModelProvider implementation."""
    global _registered_provider
    _registered_provider = provider


def get_ai_provider() -> Optional[AIModelProvider]:
    """Return the currently registered AIModelProvider, if any."""
    return _registered_provider


def clear_ai_provider() -> None:
    """Unregister the active AIModelProvider (reverts all tasks to rule-based fallback)."""
    global _registered_provider
    _registered_provider = None
