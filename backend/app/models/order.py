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
)
from sqlalchemy.orm import relationship

from backend.app.database import Base
from backend.app.utils.datetime_utils import utc_now

ORDER_STATUSES = (
    "Placed",
    "Accepted",
    "Ready for pickup",
    "Out for delivery",
    "Delivered",
    "Rejected",
    "Cancelled",
    "Failed",
)


class DeliveryPartner(Base):
    __tablename__ = "delivery_partners"
    __table_args__ = (
        CheckConstraint(
            "verification_status IN ('pending', 'verified', 'rejected')",
            name="ck_delivery_partners_verification",
        ),
    )

    partner_id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(Integer, ForeignKey("users.user_id", ondelete="CASCADE"), unique=True, nullable=False)
    vehicle_type = Column(String(64), nullable=False, default="motorcycle")
    vehicle_plate = Column(String(40), nullable=False)
    license_no = Column(String(120), nullable=False)
    service_area = Column(String(150), nullable=True)
    verification_status = Column(String(32), nullable=False, default="pending")
    is_available = Column(Boolean, nullable=False, default=True)
    is_active = Column(Boolean, nullable=False, default=True)
    verified_by = Column(Integer, ForeignKey("users.user_id"), nullable=True)
    verified_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=utc_now, nullable=False)
    updated_at = Column(DateTime, default=utc_now, onupdate=utc_now, nullable=False)

    user = relationship("User", back_populates="delivery_profile", foreign_keys=[user_id])
    verifier = relationship("User", foreign_keys=[verified_by])
    assigned_orders = relationship("FuelOrder", back_populates="delivery_partner")


class FuelOrder(Base):
    __tablename__ = "fuel_orders"
    __table_args__ = (
        CheckConstraint("quantity_litres > 0", name="ck_orders_quantity_pos"),
        CheckConstraint("total_amount >= 0", name="ck_orders_amount_non_neg"),
        CheckConstraint("payment_method = 'COD'", name="ck_orders_cod_only"),
        CheckConstraint(
            "status IN ('Placed', 'Accepted', 'Ready for pickup', 'Out for delivery', 'Delivered', 'Rejected', 'Cancelled', 'Failed')",
            name="ck_orders_status",
        ),
    )

    order_id = Column(Integer, primary_key=True, autoincrement=True)
    order_code = Column(String(40), unique=True, nullable=False, index=True)
    customer_id = Column(Integer, ForeignKey("users.user_id"), nullable=False, index=True)
    station_id = Column(Integer, ForeignKey("stations.station_id"), nullable=False, index=True)
    grade_id = Column(Integer, ForeignKey("fuel_grades.grade_id"), nullable=False)
    delivery_partner_id = Column(Integer, ForeignKey("delivery_partners.partner_id"), nullable=True, index=True)

    quantity_litres = Column(Float, nullable=False)
    unit_price = Column(Float, nullable=False)
    delivery_fee = Column(Float, nullable=False, default=0.0)
    total_amount = Column(Float, nullable=False)
    payment_method = Column(String(16), nullable=False, default="COD")
    delivery_address = Column(String(350), nullable=False)
    delivery_notes = Column(Text, nullable=True)

    status = Column(String(32), nullable=False, default="Placed", index=True)
    rejection_reason = Column(Text, nullable=True)
    cancellation_reason = Column(Text, nullable=True)
    failure_reason = Column(Text, nullable=True)

    stock_reserved = Column(Boolean, nullable=False, default=False)
    stock_deducted = Column(Boolean, nullable=False, default=False)

    placed_at = Column(DateTime, default=utc_now, nullable=False)
    accepted_at = Column(DateTime, nullable=True)
    ready_at = Column(DateTime, nullable=True)
    out_for_delivery_at = Column(DateTime, nullable=True)
    delivered_at = Column(DateTime, nullable=True)
    cancelled_at = Column(DateTime, nullable=True)
    updated_at = Column(DateTime, default=utc_now, onupdate=utc_now, nullable=False)

    customer = relationship("User", back_populates="orders", foreign_keys=[customer_id])
    station = relationship("Station", back_populates="orders")
    grade = relationship("FuelGrade", back_populates="orders")
    delivery_partner = relationship("DeliveryPartner", back_populates="assigned_orders")
    ratings = relationship("Rating", back_populates="order")
