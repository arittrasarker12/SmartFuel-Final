from sqlalchemy.orm import Session

from backend.app.core.config import settings
from backend.app.models.system import AppSetting

DEFAULT_SETTINGS = {
    "low_stock_threshold_pct": (
        str(settings.DEFAULT_LOW_STOCK_PCT),
        "Percentage of tank capacity below which inventory triggers low-stock status and alerts.",
    ),
    "stale_inventory_hours": (
        str(settings.DEFAULT_STALE_HOURS),
        "Hours after which un-updated inventory data is flagged as stale.",
    ),
    "max_order_quantity_litres": (
        str(settings.DEFAULT_MAX_ORDER_LITRES),
        "Maximum allowed fuel quantity (litres) per customer delivery order.",
    ),
    "delivery_fee_bdt": (
        str(settings.DEFAULT_DELIVERY_FEE_BDT),
        "Flat delivery fee in BDT added to COD fuel delivery orders.",
    ),
    "auto_assign_delivery": (
        "true",
        "Whether accepted/ready orders can automatically select an eligible delivery partner.",
    ),
    "stockout_alert_hours": (
        str(settings.DEFAULT_STOCKOUT_ALERT_HOURS),
        "Hours-to-stockout threshold for generating stock-out prediction alerts.",
    ),
}


def ensure_default_settings(db: Session) -> None:
    """Seed missing default AppSetting keys without overwriting existing values."""
    existing_keys = {row[0] for row in db.query(AppSetting.setting_key).all()}
    added = False
    for key, (val, desc) in DEFAULT_SETTINGS.items():
        if key not in existing_keys:
            db.add(AppSetting(setting_key=key, setting_value=val, description=desc))
            added = True
    if added:
        db.commit()


def get_setting_float(db: Session, key: str, default: float) -> float:
    row = db.query(AppSetting).filter(AppSetting.setting_key == key).first()
    if not row:
        return default
    try:
        return float(row.setting_value)
    except (ValueError, TypeError):
        return default


def get_setting_bool(db: Session, key: str, default: bool) -> bool:
    row = db.query(AppSetting).filter(AppSetting.setting_key == key).first()
    if not row:
        return default
    return row.setting_value.strip().lower() in ("1", "true", "yes", "on")
