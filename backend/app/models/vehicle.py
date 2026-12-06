from sqlalchemy import CheckConstraint, Column, DateTime, Float, ForeignKey, Integer, String
from sqlalchemy.orm import relationship

from backend.app.database import Base
from backend.app.utils.datetime_utils import utc_now


class Vehicle(Base):
    __tablename__ = "vehicles"
    __table_args__ = (
        CheckConstraint("tank_capacity_litres > 0", name="ck_vehicles_tank_pos"),
    )

    vehicle_id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(Integer, ForeignKey("users.user_id", ondelete="CASCADE"), nullable=False, index=True)
    make = Column(String(80), nullable=False)
    model = Column(String(80), nullable=False)
    year = Column(Integer, nullable=True)
    plate_number = Column(String(40), nullable=True)
    fuel_grade_id = Column(Integer, ForeignKey("fuel_grades.grade_id"), nullable=False)
    tank_capacity_litres = Column(Float, nullable=False, default=45.0)
    avg_km_per_litre = Column(Float, nullable=True)
    current_odometer_km = Column(Float, nullable=True)
    created_at = Column(DateTime, default=utc_now, nullable=False)

    owner = relationship("User", back_populates="vehicles")
    fuel_grade = relationship("FuelGrade")
    fillup_logs = relationship("FillupLog", back_populates="vehicle", cascade="all, delete-orphan")


class FillupLog(Base):
    __tablename__ = "fillup_logs"
    __table_args__ = (
        CheckConstraint("litres > 0", name="ck_fillup_litres_pos"),
    )

    fillup_id = Column(Integer, primary_key=True, autoincrement=True)
    vehicle_id = Column(Integer, ForeignKey("vehicles.vehicle_id", ondelete="CASCADE"), nullable=False, index=True)
    user_id = Column(Integer, ForeignKey("users.user_id", ondelete="CASCADE"), nullable=False)
    station_id = Column(Integer, ForeignKey("stations.station_id", ondelete="SET NULL"), nullable=True)
    grade_id = Column(Integer, ForeignKey("fuel_grades.grade_id"), nullable=False)
    litres = Column(Float, nullable=False)
    odometer_km = Column(Float, nullable=True)
    total_cost = Column(Float, nullable=True)
    filled_at = Column(DateTime, default=utc_now, nullable=False)

    vehicle = relationship("Vehicle", back_populates="fillup_logs")
    user = relationship("User", back_populates="fillup_logs")
    station = relationship("Station")
    grade = relationship("FuelGrade")
