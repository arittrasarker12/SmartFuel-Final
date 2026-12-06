import os
from pathlib import Path

# Project paths
APP_DIR = Path(__file__).resolve().parent.parent
BACKEND_DIR = APP_DIR.parent
PROJECT_ROOT = BACKEND_DIR.parent

DEFAULT_DB_PATH = PROJECT_ROOT / "smartfuel.db"


class Settings:
    PROJECT_NAME: str = "AI-Based SmartFuel Platform"
    VERSION: str = "2.0.0"
    API_PREFIX: str = "/api"

    DATABASE_URL: str = os.environ.get(
        "SMARTFUEL_DATABASE_URL",
        f"sqlite:///{DEFAULT_DB_PATH.as_posix()}",
    )

    SECRET_KEY: str = os.environ.get(
        "SMARTFUEL_SECRET_KEY",
        "smartfuel-capstone-secret-key-se331-fall2026",
    )
    JWT_ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_SECONDS: int = int(
        os.environ.get("SMARTFUEL_TOKEN_EXPIRE_SECONDS", "1800")
    )

    # Default operational thresholds (overridden by APP_SETTING in DB)
    DEFAULT_STALE_HOURS: float = 6.0
    DEFAULT_LOW_STOCK_PCT: float = 20.0
    DEFAULT_MAX_ORDER_LITRES: float = 50.0
    DEFAULT_DELIVERY_FEE_BDT: float = 50.0
    DEFAULT_TANK_CAPACITY_LITRES: float = 10000.0
    DEFAULT_STOCKOUT_ALERT_HOURS: float = 12.0


settings = Settings()
