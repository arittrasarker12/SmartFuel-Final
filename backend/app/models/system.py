from sqlalchemy import Column, DateTime, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import relationship

from backend.app.database import Base
from backend.app.utils.datetime_utils import utc_now


class Prediction(Base):
    __tablename__ = "predictions"

    prediction_id = Column(Integer, primary_key=True, autoincrement=True)
    prediction_type = Column(String(64), nullable=False, index=True)
    station_id = Column(Integer, ForeignKey("stations.station_id", ondelete="SET NULL"), nullable=True)
    grade_id = Column(Integer, ForeignKey("fuel_grades.grade_id", ondelete="SET NULL"), nullable=True)
    vehicle_id = Column(Integer, ForeignKey("vehicles.vehicle_id", ondelete="SET NULL"), nullable=True)
    user_id = Column(Integer, ForeignKey("users.user_id", ondelete="SET NULL"), nullable=True)
    predicted_value = Column(Float, nullable=True)
    min_value = Column(Float, nullable=True)
    max_value = Column(Float, nullable=True)
    confidence = Column(Float, nullable=True)
    source_label = Column(String(32), nullable=False, default="Basic estimate")
    model_version = Column(String(64), nullable=True)
    payload_json = Column(Text, nullable=True)
    created_at = Column(DateTime, default=utc_now, nullable=False)
    valid_until = Column(DateTime, nullable=True)

    station = relationship("Station", back_populates="predictions")
    grade = relationship("FuelGrade")
    vehicle = relationship("Vehicle")
    user = relationship("User")


class AppSetting(Base):
    __tablename__ = "app_settings"

    setting_key = Column(String(100), primary_key=True)
    setting_value = Column(String(255), nullable=False)
    description = Column(String(255), nullable=True)
    updated_by = Column(Integer, ForeignKey("users.user_id"), nullable=True)
    updated_at = Column(DateTime, default=utc_now, onupdate=utc_now, nullable=False)

    updater = relationship("User", foreign_keys=[updated_by])


class RevokedToken(Base):
    __tablename__ = "revoked_tokens"

    jti = Column(String(64), primary_key=True)
    user_id = Column(Integer, nullable=True)
    revoked_at = Column(DateTime, default=utc_now, nullable=False)
    expires_at = Column(DateTime, nullable=True)
