"""MLModel and ModelVersion ORM models."""

from sqlalchemy import Boolean, Column, DateTime, Float, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import relationship

from app.database import Base
from app.models.base import TimestampMixin, utc_now


class MLModel(Base, TimestampMixin):
    """Logical ML model registry entry (e.g., BankReach Tuned Random Forest)."""

    __tablename__ = "ml_models"

    id = Column(Integer, primary_key=True, autoincrement=True)
    name = Column(String(150), unique=True, nullable=False, index=True)
    algorithm = Column(String(100), nullable=False)
    description = Column(Text, nullable=True)
    active_version_id = Column(
        Integer,
        ForeignKey("model_versions.id", ondelete="SET NULL", use_alter=True, name="fk_ml_model_active_version"),
        nullable=True,
    )
    created_by = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    is_active = Column(Boolean, default=True, nullable=False)

    creator = relationship("User", back_populates="ml_models_created")
    versions = relationship(
        "ModelVersion",
        foreign_keys="ModelVersion.ml_model_id",
        back_populates="ml_model",
        cascade="all, delete-orphan",
    )


class ModelVersion(Base):
    """Versioned trained ML artifact with evaluation metrics."""

    __tablename__ = "model_versions"
    __table_args__ = (
        UniqueConstraint("ml_model_id", "version_tag", name="uq_ml_model_version"),
    )

    id = Column(Integer, primary_key=True, autoincrement=True)
    ml_model_id = Column(Integer, ForeignKey("ml_models.id", ondelete="CASCADE"), nullable=False, index=True)
    version_tag = Column(String(64), nullable=False)
    file_path = Column(String(500), nullable=False)
    feature_count = Column(Integer, nullable=False, default=62)
    accuracy = Column(Float, nullable=True)
    precision_score = Column(Float, nullable=True)
    recall_score = Column(Float, nullable=True)
    f1_score = Column(Float, nullable=True)
    roc_auc = Column(Float, nullable=True)
    status = Column(String(32), nullable=False, default="active", index=True)
    notes = Column(Text, nullable=True)
    uploaded_by = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    created_at = Column(DateTime, default=utc_now, nullable=False)

    ml_model = relationship("MLModel", foreign_keys=[ml_model_id], back_populates="versions")
    uploader = relationship("User", back_populates="model_versions_uploaded")
    predictions = relationship("Prediction", back_populates="model_version")
