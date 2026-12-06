from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Column,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
)
from sqlalchemy.orm import relationship

from backend.app.database import Base
from backend.app.utils.datetime_utils import utc_now


class Station(Base):
    __tablename__ = "stations"
    __table_args__ = (
        CheckConstraint(
            "verification_status IN ('pending', 'verified', 'rejected')",
            name="ck_stations_verification_status",
        ),
    )

    station_id = Column(Integer, primary_key=True, autoincrement=True)
    manager_id = Column(Integer, ForeignKey("users.user_id"), nullable=False, index=True)
    name = Column(String(200), nullable=False)
    address = Column(String(350), nullable=False)
    latitude = Column(Float, nullable=True)
    longitude = Column(Float, nullable=True)
    license_no = Column(String(120), nullable=False, unique=True)
    verification_status = Column(String(32), nullable=False, default="pending")
    is_active = Column(Boolean, nullable=False, default=True)
    verified_by = Column(Integer, ForeignKey("users.user_id"), nullable=True)
    verified_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=utc_now, nullable=False)
    updated_at = Column(DateTime, default=utc_now, onupdate=utc_now, nullable=False)

    manager = relationship("User", back_populates="managed_stations", foreign_keys=[manager_id])
    verifier = relationship("User", foreign_keys=[verified_by])
    inventories = relationship("Inventory", back_populates="station", cascade="all, delete-orphan")
    inventory_logs = relationship("InventoryLog", back_populates="station", cascade="all, delete-orphan")
    sales_records = relationship("SalesRecord", back_populates="station", cascade="all, delete-orphan")
    orders = relationship("FuelOrder", back_populates="station")
    alerts = relationship("Alert", back_populates="station", cascade="all, delete-orphan")
    ratings = relationship("Rating", back_populates="station", cascade="all, delete-orphan")
    predictions = relationship("Prediction", back_populates="station")


class FuelGrade(Base):
    __tablename__ = "fuel_grades"

    grade_id = Column(Integer, primary_key=True, autoincrement=True)
    name = Column(String(64), unique=True, nullable=False)
    description = Column(String(255), nullable=True)
    is_active = Column(Boolean, nullable=False, default=True)

    prices = relationship("FuelPrice", back_populates="grade", cascade="all, delete-orphan")
    inventories = relationship("Inventory", back_populates="grade")
    sales_records = relationship("SalesRecord", back_populates="grade")
    orders = relationship("FuelOrder", back_populates="grade")


class FuelPrice(Base):
    __tablename__ = "fuel_prices"
    __table_args__ = (
        CheckConstraint("price_per_litre >= 0", name="ck_fuel_prices_non_negative"),
    )

    price_id = Column(Integer, primary_key=True, autoincrement=True)
    grade_id = Column(Integer, ForeignKey("fuel_grades.grade_id"), nullable=False, index=True)
    price_per_litre = Column(Float, nullable=False)
    effective_from = Column(DateTime, default=utc_now, nullable=False)
    is_current = Column(Boolean, nullable=False, default=True)
    set_by = Column(Integer, ForeignKey("users.user_id"), nullable=True)
    updated_at = Column(DateTime, default=utc_now, onupdate=utc_now, nullable=False)

    grade = relationship("FuelGrade", back_populates="prices")
    admin_user = relationship("User", foreign_keys=[set_by])
