from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Column,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import relationship

from backend.app.database import Base
from backend.app.utils.datetime_utils import utc_now


class Inventory(Base):
    __tablename__ = "inventory"
    __table_args__ = (
        UniqueConstraint("station_id", "grade_id", name="uq_inventory_station_grade"),
        CheckConstraint("opening_litres >= 0", name="ck_inventory_opening_non_neg"),
        CheckConstraint("current_litres >= 0", name="ck_inventory_current_non_neg"),
        CheckConstraint("reserved_litres >= 0", name="ck_inventory_reserved_non_neg"),
        CheckConstraint("capacity_litres > 0", name="ck_inventory_capacity_pos"),
    )

    inventory_id = Column(Integer, primary_key=True, autoincrement=True)
    station_id = Column(Integer, ForeignKey("stations.station_id", ondelete="CASCADE"), nullable=False, index=True)
    grade_id = Column(Integer, ForeignKey("fuel_grades.grade_id"), nullable=False, index=True)
    opening_litres = Column(Float, nullable=False, default=0.0)
    current_litres = Column(Float, nullable=False, default=0.0)
    reserved_litres = Column(Float, nullable=False, default=0.0)
    capacity_litres = Column(Float, nullable=False, default=10000.0)
    low_stock_threshold_pct = Column(Float, nullable=True)
    updated_at = Column(DateTime, default=utc_now, nullable=False)
    updated_by = Column(Integer, ForeignKey("users.user_id"), nullable=True)

    station = relationship("Station", back_populates="inventories")
    grade = relationship("FuelGrade", back_populates="inventories")
    updater = relationship("User", foreign_keys=[updated_by])

    @property
    def available_litres(self) -> float:
        return round(max(0.0, float(self.current_litres) - float(self.reserved_litres)), 2)


class InventoryLog(Base):
    __tablename__ = "inventory_logs"

    log_id = Column(Integer, primary_key=True, autoincrement=True)
    station_id = Column(Integer, ForeignKey("stations.station_id", ondelete="CASCADE"), nullable=False, index=True)
    grade_id = Column(Integer, ForeignKey("fuel_grades.grade_id"), nullable=False)
    litres = Column(Float, nullable=False)
    previous_litres = Column(Float, nullable=True)
    change_litres = Column(Float, nullable=True)
    action = Column(String(64), nullable=False, default="UPDATE")
    notes = Column(String(500), nullable=True)
    recorded_at = Column(DateTime, default=utc_now, nullable=False)
    recorded_by = Column(Integer, ForeignKey("users.user_id"), nullable=True)

    station = relationship("Station", back_populates="inventory_logs")
    grade = relationship("FuelGrade")
    recorder = relationship("User", foreign_keys=[recorded_by])


class SalesRecord(Base):
    __tablename__ = "sales_records"
    __table_args__ = (
        CheckConstraint("litres_sold > 0", name="ck_sales_litres_pos"),
        CheckConstraint("unit_price >= 0", name="ck_sales_unit_price_non_neg"),
        CheckConstraint("total_price >= 0", name="ck_sales_total_price_non_neg"),
    )

    sale_id = Column(Integer, primary_key=True, autoincrement=True)
    station_id = Column(Integer, ForeignKey("stations.station_id", ondelete="CASCADE"), nullable=False, index=True)
    grade_id = Column(Integer, ForeignKey("fuel_grades.grade_id"), nullable=False, index=True)
    litres_sold = Column(Float, nullable=False)
    unit_price = Column(Float, nullable=False)
    total_price = Column(Float, nullable=False)
    sale_type = Column(String(32), nullable=False, default="station_pump")
    order_id = Column(Integer, ForeignKey("fuel_orders.order_id", ondelete="SET NULL"), nullable=True)
    period_start = Column(DateTime, nullable=True)
    period_end = Column(DateTime, nullable=True)
    recorded_by = Column(Integer, ForeignKey("users.user_id"), nullable=True)
    created_at = Column(DateTime, default=utc_now, nullable=False, index=True)

    station = relationship("Station", back_populates="sales_records")
    grade = relationship("FuelGrade", back_populates="sales_records")
    recorder = relationship("User", foreign_keys=[recorded_by])
    order = relationship("FuelOrder", foreign_keys=[order_id])


class Alert(Base):
    __tablename__ = "alerts"

    alert_id = Column(Integer, primary_key=True, autoincrement=True)
    station_id = Column(Integer, ForeignKey("stations.station_id", ondelete="CASCADE"), nullable=False, index=True)
    grade_id = Column(Integer, ForeignKey("fuel_grades.grade_id"), nullable=True)
    alert_type = Column(String(50), nullable=False)
    severity = Column(String(20), nullable=False, default="warning")
    message = Column(Text, nullable=False)
    is_resolved = Column(Boolean, nullable=False, default=False)
    created_at = Column(DateTime, default=utc_now, nullable=False)
    resolved_at = Column(DateTime, nullable=True)

    station = relationship("Station", back_populates="alerts")
    grade = relationship("FuelGrade")
