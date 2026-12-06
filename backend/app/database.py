from sqlalchemy import create_engine, event, text
from sqlalchemy.orm import declarative_base, sessionmaker, Session
from typing import Generator

from backend.app.core.config import settings


def _build_engine(database_url: str):
    connect_args = {"check_same_thread": False} if database_url.startswith("sqlite") else {}
    eng = create_engine(database_url, connect_args=connect_args, future=True)

    if database_url.startswith("sqlite"):
        @event.listens_for(eng, "connect")
        def _set_sqlite_pragma(dbapi_connection, connection_record):
            cursor = dbapi_connection.cursor()
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.close()

    return eng


engine = _build_engine(settings.DATABASE_URL)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine, future=True)
Base = declarative_base()


def get_db() -> Generator[Session, None, None]:
    """FastAPI dependency providing a SQLAlchemy database session."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def _migrate_legacy_sqlite(target_engine) -> None:
    """Safely upgrades an existing pre-ORM smartfuel.db schema without data loss."""
    if not str(target_engine.url).startswith("sqlite"):
        return

    with target_engine.begin() as conn:
        # 1. Check if users table has legacy CHECK constraint lacking 'delivery_partner'
        row = conn.execute(
            text("SELECT sql FROM sqlite_master WHERE type='table' AND name='users'")
        ).fetchone()
        if row and row[0] and "delivery_partner" not in row[0]:
            conn.execute(text("PRAGMA foreign_keys=OFF"))
            conn.execute(text("DROP TABLE IF EXISTS users_new"))
            conn.execute(text("""
                CREATE TABLE users_new (
                    user_id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name VARCHAR(150) NOT NULL,
                    email VARCHAR(255) UNIQUE NOT NULL,
                    phone VARCHAR(50),
                    password_hash VARCHAR(255) NOT NULL,
                    salt VARCHAR(128) NOT NULL,
                    role VARCHAR(32) NOT NULL CHECK(role IN ('customer', 'manager', 'delivery_partner', 'admin')),
                    status VARCHAR(32) NOT NULL DEFAULT 'active',
                    created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                    updated_at DATETIME DEFAULT CURRENT_TIMESTAMP
                )
            """))
            conn.execute(text("""
                INSERT INTO users_new (user_id, name, email, phone, password_hash, salt, role, status, created_at)
                SELECT user_id, name, email, phone, password_hash, salt, role, COALESCE(status, 'active'), created_at
                FROM users
            """))
            conn.execute(text("DROP TABLE users"))
            conn.execute(text("ALTER TABLE users_new RENAME TO users"))
            conn.execute(text("CREATE UNIQUE INDEX IF NOT EXISTS ix_users_email ON users (email)"))
            conn.execute(text("PRAGMA foreign_keys=ON"))

        # 2. Add any missing columns on existing tables (SQLite forbids non-constant defaults in ALTER TABLE)
        alter_statements = [
            ("users", "updated_at", "ALTER TABLE users ADD COLUMN updated_at DATETIME"),
            ("stations", "is_active", "ALTER TABLE stations ADD COLUMN is_active BOOLEAN NOT NULL DEFAULT 1"),
            ("stations", "updated_at", "ALTER TABLE stations ADD COLUMN updated_at DATETIME"),
            ("fuel_grades", "description", "ALTER TABLE fuel_grades ADD COLUMN description VARCHAR(255)"),
            ("fuel_grades", "is_active", "ALTER TABLE fuel_grades ADD COLUMN is_active BOOLEAN NOT NULL DEFAULT 1"),
            ("fuel_prices", "is_current", "ALTER TABLE fuel_prices ADD COLUMN is_current BOOLEAN NOT NULL DEFAULT 1"),
            ("fuel_prices", "updated_at", "ALTER TABLE fuel_prices ADD COLUMN updated_at DATETIME"),
            ("inventory", "opening_litres", "ALTER TABLE inventory ADD COLUMN opening_litres FLOAT NOT NULL DEFAULT 0.0"),
            ("inventory", "low_stock_threshold_pct", "ALTER TABLE inventory ADD COLUMN low_stock_threshold_pct FLOAT"),
            ("inventory_logs", "previous_litres", "ALTER TABLE inventory_logs ADD COLUMN previous_litres FLOAT"),
            ("inventory_logs", "change_litres", "ALTER TABLE inventory_logs ADD COLUMN change_litres FLOAT"),
            ("inventory_logs", "notes", "ALTER TABLE inventory_logs ADD COLUMN notes VARCHAR(500)"),
            ("sales_records", "sale_type", "ALTER TABLE sales_records ADD COLUMN sale_type VARCHAR(32) NOT NULL DEFAULT 'station_pump'"),
            ("sales_records", "order_id", "ALTER TABLE sales_records ADD COLUMN order_id INTEGER"),
            ("app_settings", "description", "ALTER TABLE app_settings ADD COLUMN description VARCHAR(255)"),
            ("app_settings", "updated_by", "ALTER TABLE app_settings ADD COLUMN updated_by INTEGER"),
        ]

        for table_name, col_name, ddl in alter_statements:
            cols = conn.execute(text(f"PRAGMA table_info({table_name})")).fetchall()
            if cols:
                existing_cols = {c[1] for c in cols}
                if col_name not in existing_cols:
                    conn.execute(text(ddl))

        # Backfill timestamps and opening_litres on migrated rows
        conn.execute(text("UPDATE users SET updated_at = COALESCE(created_at, CURRENT_TIMESTAMP) WHERE updated_at IS NULL"))
        conn.execute(text("UPDATE stations SET updated_at = COALESCE(created_at, CURRENT_TIMESTAMP) WHERE updated_at IS NULL"))
        conn.execute(text("UPDATE fuel_prices SET updated_at = COALESCE(effective_from, CURRENT_TIMESTAMP) WHERE updated_at IS NULL"))
        conn.execute(text("""
            UPDATE inventory
            SET opening_litres = current_litres
            WHERE opening_litres = 0 AND current_litres > 0
        """))


def init_db(target_engine=None) -> None:
    """Create all SQLAlchemy ORM tables and apply legacy SQLite column upgrades."""
    # Import models so Base.metadata is fully populated
    import backend.app.models  # noqa: F401

    eng = target_engine or engine
    Base.metadata.create_all(bind=eng)
    _migrate_legacy_sqlite(eng)
