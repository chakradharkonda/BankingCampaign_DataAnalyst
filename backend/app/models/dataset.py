"""Dataset and DatasetVersion ORM models."""

from sqlalchemy import Boolean, Column, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import relationship

from app.database import Base
from app.models.base import TimestampMixin, utc_now


class Dataset(Base, TimestampMixin):
    """Logical dataset container (e.g., Bank Marketing Full Dataset)."""

    __tablename__ = "datasets"

    id = Column(Integer, primary_key=True, autoincrement=True)
    name = Column(String(150), unique=True, nullable=False, index=True)
    description = Column(Text, nullable=True)
    active_version_id = Column(
        Integer,
        ForeignKey("dataset_versions.id", ondelete="SET NULL", use_alter=True, name="fk_dataset_active_version"),
        nullable=True,
    )
    created_by = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    is_active = Column(Boolean, default=True, nullable=False)

    creator = relationship("User", back_populates="datasets_created")
    versions = relationship(
        "DatasetVersion",
        foreign_keys="DatasetVersion.dataset_id",
        back_populates="dataset",
        cascade="all, delete-orphan",
    )


class DatasetVersion(Base):
    """Immutable version snapshot of an uploaded CSV dataset."""

    __tablename__ = "dataset_versions"
    __table_args__ = (
        UniqueConstraint("dataset_id", "version_number", name="uq_dataset_version"),
    )

    id = Column(Integer, primary_key=True, autoincrement=True)
    dataset_id = Column(Integer, ForeignKey("datasets.id", ondelete="CASCADE"), nullable=False, index=True)
    version_number = Column(Integer, nullable=False)
    original_filename = Column(String(255), nullable=False)
    file_path = Column(String(500), nullable=False)
    file_size_bytes = Column(Integer, nullable=False, default=0)
    total_records = Column(Integer, nullable=False, default=0)
    total_columns = Column(Integer, nullable=False, default=0)
    missing_values_count = Column(Integer, nullable=False, default=0)
    duplicate_records_count = Column(Integer, nullable=False, default=0)
    columns_metadata_json = Column(Text, nullable=True)
    status = Column(String(32), nullable=False, default="active", index=True)
    uploaded_by = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    created_at = Column(DateTime, default=utc_now, nullable=False)

    dataset = relationship("Dataset", foreign_keys=[dataset_id], back_populates="versions")
    uploader = relationship("User", back_populates="dataset_versions_uploaded")
    customers = relationship("Customer", back_populates="dataset_version")
