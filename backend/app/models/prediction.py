"""Prediction ORM model storing ML inference results and contact priority."""

from sqlalchemy import Column, DateTime, Float, ForeignKey, Integer, String
from sqlalchemy.orm import relationship

from app.database import Base
from app.models.base import utc_now


class Prediction(Base):
    """Persisted ML prediction for a customer, linked to the model version and analyst."""

    __tablename__ = "predictions"

    id = Column(Integer, primary_key=True, autoincrement=True)
    customer_id = Column(
        Integer, ForeignKey("customers.id", ondelete="CASCADE"), nullable=False, index=True
    )
    model_version_id = Column(
        Integer, ForeignKey("model_versions.id", ondelete="SET NULL"), nullable=True, index=True
    )
    predicted_by = Column(
        Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True
    )
    batch_id = Column(String(64), nullable=True, index=True)
    predicted_class = Column(Integer, nullable=False)
    predicted_label = Column(String(64), nullable=False)
    subscription_probability = Column(Float, nullable=False)
    subscription_percentage = Column(Float, nullable=False)
    priority_category = Column(String(32), nullable=False, index=True)
    threshold_used = Column(Float, nullable=False, default=0.5)
    created_at = Column(DateTime, default=utc_now, nullable=False, index=True)

    customer = relationship("Customer", back_populates="predictions")
    model_version = relationship("ModelVersion", back_populates="predictions")
    predictor = relationship("User", back_populates="predictions_run")
