from typing import Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from backend.app.ai_integration import service as ai_service
from backend.app.core.dependencies import get_current_user, get_optional_user, require_role
from backend.app.database import get_db
from backend.app.models.user import User
from backend.app.utils.responses import success_response

router = APIRouter(prefix="/api/ai", tags=["AI Integration & Fallback"])


@router.get("/status")
def api_ai_status(
    limit: int = Query(20, ge=1, le=100),
    current_user: Optional[User] = Depends(get_optional_user),
    db: Session = Depends(get_db),
):
    return success_response(data=ai_service.get_ai_status_and_recent_predictions(db, limit=limit))


@router.get("/demand-forecast")
def api_demand_forecast(
    station_id: int = Query(..., gt=0),
    grade_id: int = Query(..., gt=0),
    hours_ahead: int = Query(24, ge=1, le=168),
    current_user: User = Depends(require_role(["manager", "admin"])),
    db: Session = Depends(get_db),
):
    data = ai_service.forecast_hourly_demand(
        db, station_id=station_id, grade_id=grade_id, hours_ahead=hours_ahead, user=current_user
    )
    return success_response(data=data, message=f"Hourly demand forecast ({data['label']}).")


@router.get("/stockout-prediction")
def api_stockout_prediction(
    station_id: int = Query(..., gt=0),
    grade_id: int = Query(..., gt=0),
    current_user: User = Depends(require_role(["manager", "admin"])),
    db: Session = Depends(get_db),
):
    data = ai_service.predict_station_stockout(
        db, station_id=station_id, grade_id=grade_id, user=current_user
    )
    return success_response(data=data, message=f"Stock-out prediction ({data['label']}).")


@router.get("/station-recommendations")
def api_station_recommendations(
    latitude: float = Query(23.7500, ge=-90, le=90),
    longitude: float = Query(90.3800, ge=-180, le=180),
    grade_id: Optional[int] = Query(None, gt=0),
    requested_litres: Optional[float] = Query(None, gt=0),
    limit: int = Query(10, ge=1, le=50),
    current_user: Optional[User] = Depends(get_optional_user),
    db: Session = Depends(get_db),
):
    data = ai_service.recommend_stations_for_user(
        db,
        latitude=latitude,
        longitude=longitude,
        grade_id=grade_id,
        requested_litres=requested_litres,
        limit=limit,
        user=current_user,
    )
    return success_response(data=data, message=f"Station recommendations ({data['label']}).")


@router.get("/refueling-prediction")
def api_refueling_prediction(
    vehicle_id: int = Query(..., gt=0),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    data = ai_service.predict_vehicle_refueling(db, user=current_user, vehicle_id=vehicle_id)
    return success_response(data=data, message=f"Refueling prediction ({data['label']}).")
