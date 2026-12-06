from datetime import timedelta
from typing import Any, Optional

from backend.app.utils.datetime_utils import parse_datetime, utc_now
from backend.app.utils.geo import haversine_km


def estimate_hourly_demand(
    sales_history: list[dict],
    hours_ahead: int = 24,
) -> dict[str, Any]:
    """
    Rule-based recent-average estimator for hourly fuel demand.
    Used whenever a trained ML model is unavailable or historical data is insufficient.
    """
    now = utc_now()
    if sales_history:
        total_litres = sum(float(s["litres_sold"]) for s in sales_history)
        timestamps = [parse_datetime(s["created_at"]) for s in sales_history if s.get("created_at")]
        timestamps = [t for t in timestamps if t is not None]
        if len(timestamps) >= 2:
            span_hours = max(1.0, (max(timestamps) - min(timestamps)).total_seconds() / 3600.0)
        else:
            span_hours = 24.0
        base_hourly = total_litres / span_hours
    else:
        # Conservative baseline when no historical sales exist yet
        base_hourly = 15.0

    base_hourly = max(1.0, round(base_hourly, 2))
    forecast = []
    total_predicted = 0.0
    total_min = 0.0
    total_max = 0.0

    for h in range(1, hours_ahead + 1):
        target_dt = now + timedelta(hours=h)
        hour_of_day = target_dt.hour
        # Simple daytime rush vs late-night rule multiplier
        factor = 1.15 if 8 <= hour_of_day <= 20 else 0.70
        est = round(base_hourly * factor, 2)
        low = round(est * 0.80, 2)
        high = round(est * 1.20, 2)
        total_predicted += est
        total_min += low
        total_max += high
        forecast.append(
            {
                "hour_offset": h,
                "timestamp": target_dt.isoformat() + "Z",
                "estimated_litres": est,
                "min_litres": low,
                "max_litres": high,
            }
        )

    return {
        "hourly_forecast": forecast,
        "average_hourly_litres": base_hourly,
        "total_predicted_litres": round(total_predicted, 2),
        "prediction_range": {
            "min": round(total_min, 2),
            "max": round(total_max, 2),
        },
        "data_points_used": len(sales_history),
    }


def estimate_stockout(
    available_litres: float,
    capacity_litres: float,
    sales_history: list[dict],
) -> dict[str, Any]:
    """Rule-based stock-out time estimator using recent average consumption rate."""
    now = utc_now()
    demand_est = estimate_hourly_demand(sales_history, hours_ahead=24)
    hourly_rate = demand_est["average_hourly_litres"]

    if available_litres <= 0:
        return {
            "available_litres": 0.0,
            "capacity_litres": round(capacity_litres, 2),
            "estimated_hourly_consumption": hourly_rate,
            "hours_until_stockout": 0.0,
            "predicted_stockout_at": now.isoformat() + "Z",
            "risk_level": "critical",
            "prediction_range": {"min": 0.0, "max": 0.0},
        }

    hours_remaining = round(available_litres / max(hourly_rate, 0.5), 2)
    min_hours = round(available_litres / max(hourly_rate * 1.25, 0.5), 2)
    max_hours = round(available_litres / max(hourly_rate * 0.75, 0.5), 2)
    stockout_dt = now + timedelta(hours=hours_remaining)

    if hours_remaining <= 6:
        risk = "critical"
    elif hours_remaining <= 12:
        risk = "high"
    elif hours_remaining <= 24:
        risk = "medium"
    else:
        risk = "low"

    return {
        "available_litres": round(available_litres, 2),
        "capacity_litres": round(capacity_litres, 2),
        "estimated_hourly_consumption": hourly_rate,
        "hours_until_stockout": hours_remaining,
        "predicted_stockout_at": stockout_dt.isoformat() + "Z",
        "risk_level": risk,
        "prediction_range": {"min": min_hours, "max": max_hours},
    }


def estimate_station_recommendations(
    stations_context: list[dict],
    latitude: float,
    longitude: float,
    grade_id: Optional[int] = None,
    requested_litres: Optional[float] = None,
) -> dict[str, Any]:
    """
    Rule-based station scorer.
    Safety invariant: NEVER hides verified active stations; ranks all of them transparently.
    """
    scored = []
    for st in stations_context:
        st_lat = st.get("latitude")
        st_lon = st.get("longitude")
        distance_km = (
            haversine_km(latitude, longitude, st_lat, st_lon)
            if st_lat is not None and st_lon is not None
            else 99.0
        )

        # Evaluate target fuel grade or best available grade
        grades = st.get("grades", [])
        target_grade = None
        if grade_id is not None:
            for g in grades:
                if g["grade_id"] == grade_id:
                    target_grade = g
                    break
        elif grades:
            target_grade = max(grades, key=lambda x: x.get("available_now", 0.0))

        avail = target_grade.get("available_now", 0.0) if target_grade else 0.0
        is_stale = target_grade.get("is_stale", True) if target_grade else True
        meets_qty = (
            (avail >= requested_litres) if requested_litres is not None else (avail > 0)
        )

        # Heuristic score out of 100
        distance_score = max(0.0, 50.0 - (distance_km * 4.0))
        stock_score = 30.0 if meets_qty else (10.0 if avail > 0 else 0.0)
        freshness_score = 10.0 if not is_stale else 0.0
        rating_val = st.get("average_rating") or 3.5
        rating_score = (float(rating_val) / 5.0) * 10.0
        total_score = round(distance_score + stock_score + freshness_score + rating_score, 2)

        scored.append(
            {
                "station_id": st["station_id"],
                "station_name": st["name"],
                "address": st["address"],
                "distance_km": distance_km,
                "available_now": avail,
                "is_stale": is_stale,
                "meets_requested_quantity": meets_qty,
                "average_rating": st.get("average_rating"),
                "score": total_score,
                "target_grade": target_grade["grade_name"] if target_grade else None,
                "official_price": target_grade["official_price"] if target_grade else None,
            }
        )

    scored.sort(key=lambda x: (-x["score"], x["distance_km"]))
    return {"recommendations": scored}


def estimate_refueling(
    vehicle: dict,
    fillup_history: list[dict],
) -> dict[str, Any]:
    """Rule-based refueling estimator from vehicle tank specs and fillup logs."""
    now = utc_now()
    tank_cap = float(vehicle.get("tank_capacity_litres") or 45.0)

    if len(fillup_history) >= 2:
        sorted_logs = sorted(fillup_history, key=lambda x: x["filled_at"])
        dates = [parse_datetime(l["filled_at"]) for l in sorted_logs]
        dates = [d for d in dates if d is not None]
        if len(dates) >= 2:
            total_days = max(1.0, (dates[-1] - dates[0]).total_seconds() / 86400.0)
            avg_interval_days = round(total_days / (len(dates) - 1), 1)
        else:
            avg_interval_days = 7.0

        avg_litres = round(
            sum(float(l["litres"]) for l in sorted_logs) / len(sorted_logs), 2
        )
        last_fill = dates[-1].replace(tzinfo=None) if dates else now
    elif len(fillup_history) == 1:
        avg_interval_days = 7.0
        avg_litres = round(float(fillup_history[0]["litres"]), 2)
        parsed = parse_datetime(fillup_history[0]["filled_at"])
        last_fill = parsed.replace(tzinfo=None) if parsed else now
    else:
        avg_interval_days = 7.0
        avg_litres = round(tank_cap * 0.75, 2)
        last_fill = now

    avg_interval_days = max(1.0, avg_interval_days)
    next_refuel_dt = last_fill + timedelta(days=avg_interval_days)
    days_remaining = round((next_refuel_dt - now).total_seconds() / 86400.0, 1)

    return {
        "vehicle_id": vehicle["vehicle_id"],
        "tank_capacity_litres": tank_cap,
        "average_interval_days": avg_interval_days,
        "recommended_litres": min(tank_cap, avg_litres),
        "estimated_days_until_refuel": max(0.0, days_remaining),
        "estimated_next_refuel_date": next_refuel_dt.isoformat() + "Z",
        "prediction_range": {
            "min": max(0.0, round(days_remaining - 2.0, 1)),
            "max": round(max(0.0, days_remaining) + 2.0, 1),
        },
        "fillup_records_used": len(fillup_history),
    }
