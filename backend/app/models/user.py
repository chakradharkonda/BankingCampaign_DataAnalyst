"""User ORM model."""

from sqlalchemy import Boolean, Column, DateTime, ForeignKey, Integer, String
from sqlalchemy.orm import relationship

from app.database import Base
from app.models.base import TimestampMixin


class User(Base, TimestampMixin):
    """Authenticated system user (Data Analyst, System Administrator, or Call Agent)."""

    __tablename__ = "users"

    id = Column(Integer, primary_key=True, autoincrement=True)
    full_name = Column(String(120), nullable=False)
    email = Column(String(160), unique=True, nullable=False, index=True)
    hashed_password = Column(String(255), nullable=False)
    role_id = Column(Integer, ForeignKey("roles.id", ondelete="RESTRICT"), nullable=False, index=True)
    is_active = Column(Boolean, default=True, nullable=False)
    last_login = Column(DateTime, nullable=True)

    role = relationship("Role", back_populates="users")
    datasets_created = relationship("Dataset", back_populates="creator")
    dataset_versions_uploaded = relationship("DatasetVersion", back_populates="uploader")
    ml_models_created = relationship("MLModel", back_populates="creator")
    model_versions_uploaded = relationship("ModelVersion", back_populates="uploader")
    predictions_run = relationship("Prediction", back_populates="predictor")
    assigned_customers = relationship(
        "CustomerAssignment",
        foreign_keys="CustomerAssignment.agent_id",
        back_populates="agent",
    )
    call_notes = relationship("CallNote", back_populates="agent")
    activity_logs = relationship("ActivityLog", back_populates="user")
