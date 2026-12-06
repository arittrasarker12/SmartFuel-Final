import json
from datetime import timedelta
from typing import Any, Optional

from fastapi import HTTPException
from sqlalchemy.orm import Session

from backend.app.ai_integration.fallback import (
    estimate_hourly_demand,
    estimate_refueling,
    estimate_station_recommendations,
    estimate_stockout,
)
from backend.app.ai_integration.interfaces import get_ai_provider
from backend.app.models.inventory import Inventory, SalesRecord
from backend.app.models.station import FuelGrade, Station
from backend.app.models.system import Prediction
from backend.app.models.user import User
from backend.app.models.vehicle import FillupLog, Vehicle
from backend.app.services.station_service import get_public_stations
from backend.app.utils.datetime_utils import to_iso, utc_now

MIN_SALES_HISTORY_FOR_ML = 5
MIN_FILLUPS_FOR_ML = 3

SAFETY_RULES = [
    "AI never automatically modifies official fuel prices",
    "AI never hides verified stations from customer listings",
    "AI never blocks or suspends user accounts",
    "AI never places orders automatically on behalf of users",
]


def _save_prediction(
    db: Session,
    prediction_type: str,
    label: str,
    payload: dict,
    station_id: Optional[int] = None,
    grade_id: Optional[int] = None,
    vehicle_id: Optional[int] = None,
    user_id: Optional[int] = None,
    predicted_value: Optional[float] = None,
    prediction_range: Optional[dict] = None,
    confidence: Optional[float] = None,
    model_version: Optional[str] = None,
) -> None:
    now = utc_now()
    rec = Prediction(
        prediction_type=prediction_type,
        station_id=station_id,
        grade_id=grade_id,
        vehicle_id=vehicle_id,
        user_id=user_id,
        predicted_value=predicted_value,
        min_value=prediction_range.get("min") if prediction_range else None,
        max_value=prediction_range.get("max") if prediction_range else None,
        confidence=confidence,
        source_label=label,
        model_version=model_version,
        payload_json=json.dumps(payload, default=str),
        created_at=now,
        valid_until=now + timedelta(hours=6),
    )
    db.add(rec)
    db.commit()


def _format_response(
    is_ml: bool,
    data: Any,
    prediction_range: Optional[dict] = None,
    model_version: Optional[str] = None,
    notice: Optional[str] = None,
    last_updated: Optional[str] = None,
) -> dict:
    return {
        "label": "Prediction" if is_ml else "Basic estimate",
        "is_fallback": not is_ml,
        "model_version": model_version if is_ml else "rule-based-fallback-v1",
        "last_updated": last_updated or (utc_now().isoformat() + "Z"),
        "prediction_range": prediction_range,
        "notice": notice,
        "data": data,
        "safety_rules": SAFETY_RULES,
    }


def _fetch_sales_history(db: Session, station_id: int, grade_id: int, days: int = 30) -> list[dict]:
    since = utc_now() - timedelta(days=days)
    rows = (
        db.query(SalesRecord)
        .filter(
            SalesRecord.station_id == station_id,
            SalesRecord.grade_id == grade_id,
            SalesRecord.created_at >= since,
        )
        .order_by(SalesRecord.created_at.asc())
        .all()
    )
    return [
        {
            "sale_id": r.sale_id,
            "litres_sold": r.litres_sold,
            "unit_price": r.unit_price,
            "total_price": r.total_price,
            "created_at": to_iso(r.created_at),
        }
        for r in rows
    ]


def forecast_hourly_demand(
    db: Session,
    station_id: int,
    grade_id: int,
    hours_ahead: int = 24,
    user: Optional[User] = None,
) -> dict:
    station = db.query(Station).filter(Station.station_id == station_id).first()
    if not station:
        raise HTTPException(status_code=404, detail="Station not found.")
    grade = db.query(FuelGrade).filter(FuelGrade.grade_id == grade_id).first()
    if not grade:
        raise HTTPException(status_code=404, detail="Fuel grade not found.")

    sales_history = _fetch_sales_history(db, station_id, grade_id)
    provider = get_ai_provider()

    ml_result = None
    if provider and provider.is_ready("hourly_demand") and len(sales_history) >= MIN_SALES_HISTORY_FOR_ML:
        ml_result = provider.predict_hourly_demand(station_id, grade_id, hours_ahead, sales_history)

    if ml_result is not None:
        pred_range = ml_result.get("prediction_range")
        last_upd = ml_result.get("last_updated") or (utc_now().isoformat() + "Z")
        _save_prediction(
            db,
            prediction_type="hourly_demand",
            label="Prediction",
            payload=ml_result,
            station_id=station_id,
            grade_id=grade_id,
            user_id=user.user_id if user else None,
            predicted_value=ml_result.get("total_predicted_litres"),
            prediction_range=pred_range,
            confidence=ml_result.get("confidence"),
            model_version=provider.model_version,
        )
        return _format_response(
            is_ml=True,
            data={
                "station_id": station_id,
                "station_name": station.name,
                "grade_id": grade_id,
                "grade_name": grade.name,
                **ml_result,
            },
            prediction_range=pred_range,
            model_version=provider.model_version,
            last_updated=last_upd,
        )

    fallback = estimate_hourly_demand(sales_history, hours_ahead=hours_ahead)
    reason = (
        "Trained AI demand model is unavailable; showing rule-based recent-average estimate."
        if not provider or not provider.is_ready("hourly_demand")
        else f"Insufficient historical sales records ({len(sales_history)} < {MIN_SALES_HISTORY_FOR_ML}); showing rule-based recent-average estimate."
    )
    _save_prediction(
        db,
        prediction_type="hourly_demand",
        label="Basic estimate",
        payload=fallback,
        station_id=station_id,
        grade_id=grade_id,
        user_id=user.user_id if user else None,
        predicted_value=fallback.get("total_predicted_litres"),
        prediction_range=fallback.get("prediction_range"),
        model_version="rule-based-fallback-v1",
    )
    return _format_response(
        is_ml=False,
        data={
            "station_id": station_id,
            "station_name": station.name,
            "grade_id": grade_id,
            "grade_name": grade.name,
            **fallback,
        },
        prediction_range=fallback.get("prediction_range"),
        notice=reason,
    )


def predict_station_stockout(
    db: Session,
    station_id: int,
    grade_id: int,
    user: Optional[User] = None,
) -> dict:
    station = db.query(Station).filter(Station.station_id == station_id).first()
    if not station:
        raise HTTPException(status_code=404, detail="Station not found.")
    grade = db.query(FuelGrade).filter(FuelGrade.grade_id == grade_id).first()
    if not grade:
        raise HTTPException(status_code=404, detail="Fuel grade not found.")
    inv = (
        db.query(Inventory)
        .filter(Inventory.station_id == station_id, Inventory.grade_id == grade_id)
        .first()
    )
    if not inv:
        raise HTTPException(status_code=404, detail="Inventory tank not found for this station and fuel grade.")

    available_litres = max(0.0, inv.current_litres - inv.reserved_litres)
    sales_history = _fetch_sales_history(db, station_id, grade_id)
    provider = get_ai_provider()

    ml_result = None
    if provider and provider.is_ready("stock_out") and len(sales_history) >= MIN_SALES_HISTORY_FOR_ML:
        ml_result = provider.predict_stockout(
            station_id, grade_id, available_litres, inv.capacity_litres, sales_history
        )

    if ml_result is not None:
        pred_range = ml_result.get("prediction_range")
        _save_prediction(
            db,
            prediction_type="stock_out",
            label="Prediction",
            payload=ml_result,
            station_id=station_id,
            grade_id=grade_id,
            user_id=user.user_id if user else None,
            predicted_value=ml_result.get("hours_until_stockout"),
            prediction_range=pred_range,
            confidence=ml_result.get("confidence"),
            model_version=provider.model_version,
        )
        return _format_response(
            is_ml=True,
            data={"station_id": station_id, "grade_id": grade_id, "grade_name": grade.name, **ml_result},
            prediction_range=pred_range,
            model_version=provider.model_version,
            last_updated=ml_result.get("last_updated"),
        )

    fallback = estimate_stockout(available_litres, inv.capacity_litres, sales_history)
    _save_prediction(
        db,
        prediction_type="stock_out",
        label="Basic estimate",
        payload=fallback,
        station_id=station_id,
        grade_id=grade_id,
        user_id=user.user_id if user else None,
        predicted_value=fallback.get("hours_until_stockout"),
        prediction_range=fallback.get("prediction_range"),
        model_version="rule-based-fallback-v1",
    )
    return _format_response(
        is_ml=False,
        data={"station_id": station_id, "grade_id": grade_id, "grade_name": grade.name, **fallback},
        prediction_range=fallback.get("prediction_range"),
        notice="Trained stock-out model unavailable or insufficient sales history; showing rule-based estimate.",
    )


def recommend_stations_for_user(
    db: Session,
    latitude: float,
    longitude: float,
    grade_id: Optional[int] = None,
    requested_litres: Optional[float] = None,
    limit: int = 10,
    user: Optional[User] = None,
) -> dict:
    # Always fetch all verified active stations (safety rule: AI never hides stations)
    stations = get_public_stations(db)
    provider = get_ai_provider()

    ml_result = None
    if provider and provider.is_ready("station_recommendation") and stations:
        ml_result = provider.recommend_stations(
            stations, latitude, longitude, grade_id, requested_litres
        )

    if ml_result is not None:
        recs = ml_result.get("recommendations", [])[:limit]
        _save_prediction(
            db,
            prediction_type="station_recommendation",
            label="Prediction",
            payload={"count": len(recs)},
            grade_id=grade_id,
            user_id=user.user_id if user else None,
            model_version=provider.model_version,
        )
        return _format_response(
            is_ml=True,
            data={"recommendations": recs, "total_verified_stations": len(stations)},
            prediction_range=ml_result.get("prediction_range"),
            model_version=provider.model_version,
            last_updated=ml_result.get("last_updated"),
        )

    fallback = estimate_station_recommendations(
        stations, latitude, longitude, grade_id=grade_id, requested_litres=requested_litres
    )
    recs = fallback["recommendations"][:limit]
    _save_prediction(
        db,
        prediction_type="station_recommendation",
        label="Basic estimate",
        payload={"count": len(recs)},
        grade_id=grade_id,
        user_id=user.user_id if user else None,
        model_version="rule-based-fallback-v1",
    )
    return _format_response(
        is_ml=False,
        data={"recommendations": recs, "total_verified_stations": len(stations)},
        notice="Trained station recommendation model unavailable; showing rule-based proximity and stock ranking.",
    )


def predict_vehicle_refueling(
    db: Session,
    user: User,
    vehicle_id: int,
) -> dict:
    vehicle = db.query(Vehicle).filter(Vehicle.vehicle_id == vehicle_id).first()
    if not vehicle:
        raise HTTPException(status_code=404, detail="Vehicle not found.")
    if user.role != "admin" and vehicle.user_id != user.user_id:
        raise HTTPException(status_code=403, detail="You can only request refueling predictions for your own vehicles.")

    fillups = (
        db.query(FillupLog)
        .filter(FillupLog.vehicle_id == vehicle.vehicle_id)
        .order_by(FillupLog.filled_at.asc())
        .all()
    )
    fillup_list = [
        {
            "fillup_id": f.fillup_id,
            "litres": f.litres,
            "odometer_km": f.odometer_km,
            "total_cost": f.total_cost,
            "filled_at": to_iso(f.filled_at),
        }
        for f in fillups
    ]
    vehicle_ctx = {
        "vehicle_id": vehicle.vehicle_id,
        "make": vehicle.make,
        "model": vehicle.model,
        "year": vehicle.year,
        "fuel_grade_id": vehicle.fuel_grade_id,
        "tank_capacity_litres": vehicle.tank_capacity_litres,
        "avg_km_per_litre": vehicle.avg_km_per_litre,
        "current_odometer_km": vehicle.current_odometer_km,
    }

    provider = get_ai_provider()
    ml_result = None
    if provider and provider.is_ready("refueling") and len(fillup_list) >= MIN_FILLUPS_FOR_ML:
        ml_result = provider.predict_refueling(vehicle_ctx, fillup_list)

    if ml_result is not None:
        pred_range = ml_result.get("prediction_range")
        _save_prediction(
            db,
            prediction_type="refueling",
            label="Prediction",
            payload=ml_result,
            vehicle_id=vehicle.vehicle_id,
            grade_id=vehicle.fuel_grade_id,
            user_id=user.user_id,
            predicted_value=ml_result.get("estimated_days_until_refuel"),
            prediction_range=pred_range,
            confidence=ml_result.get("confidence"),
            model_version=provider.model_version,
        )
        return _format_response(
            is_ml=True,
            data=ml_result,
            prediction_range=pred_range,
            model_version=provider.model_version,
            last_updated=ml_result.get("last_updated"),
        )

    fallback = estimate_refueling(vehicle_ctx, fillup_list)
    _save_prediction(
        db,
        prediction_type="refueling",
        label="Basic estimate",
        payload=fallback,
        vehicle_id=vehicle.vehicle_id,
        grade_id=vehicle.fuel_grade_id,
        user_id=user.user_id,
        predicted_value=fallback.get("estimated_days_until_refuel"),
        prediction_range=fallback.get("prediction_range"),
        model_version="rule-based-fallback-v1",
    )
    return _format_response(
        is_ml=False,
        data=fallback,
        prediction_range=fallback.get("prediction_range"),
        notice="Trained refueling model unavailable or insufficient fillup logs; showing rule-based estimate.",
    )


def get_ai_status_and_recent_predictions(db: Session, limit: int = 20) -> dict:
    provider = get_ai_provider()
    rows = db.query(Prediction).order_by(Prediction.prediction_id.desc()).limit(limit).all()
    return {
        "model_provider_registered": provider is not None,
        "model_version": provider.model_version if provider else None,
        "fallback_mode": provider is None,
        "safety_rules": SAFETY_RULES,
        "recent_predictions": [
            {
                "prediction_id": p.prediction_id,
                "prediction_type": p.prediction_type,
                "station_id": p.station_id,
                "grade_id": p.grade_id,
                "vehicle_id": p.vehicle_id,
                "predicted_value": p.predicted_value,
                "source_label": p.source_label,
                "model_version": p.model_version,
                "created_at": to_iso(p.created_at),
            }
            for p in rows
        ],
    }
