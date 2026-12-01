"""ActivityLog, Backup, and SystemSetting ORM models for system governance."""

from sqlalchemy import Column, DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import relationship

from app.database import Base
from app.models.base import TimestampMixin, utc_now


class ActivityLog(Base):
    """Immutable audit log of user logins, data/model changes, and admin actions."""

    __tablename__ = "activity_logs"

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(
        Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True
    )
    action = Column(String(64), nullable=False, index=True)
    module = Column(String(64), nullable=False, index=True)
    description = Column(Text, nullable=False)
    ip_address = Column(String(64), nullable=True)
    created_at = Column(DateTime, default=utc_now, nullable=False, index=True)

    user = relationship("User", back_populates="activity_logs")


class Backup(Base):
    """Metadata for database backup archives and restore operations."""

    __tablename__ = "backups"

    id = Column(Integer, primary_key=True, autoincrement=True)
    backup_name = Column(String(160), unique=True, nullable=False)
    file_path = Column(String(500), nullable=False)
    file_size_bytes = Column(Integer, nullable=False, default=0)
    backup_type = Column(String(32), nullable=False, default="full")
    status = Column(String(32), nullable=False, default="completed", index=True)
    checksum = Column(String(128), nullable=True)
    created_by = Column(
        Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True
    )
    created_at = Column(DateTime, default=utc_now, nullable=False)
    restored_at = Column(DateTime, nullable=True)

    creator = relationship("User")


class SystemSetting(Base, TimestampMixin):
    """Key-value configuration store (e.g., contact prioritization thresholds)."""

    __tablename__ = "system_settings"

    id = Column(Integer, primary_key=True, autoincrement=True)
    setting_key = Column(String(100), unique=True, nullable=False, index=True)
    setting_value = Column(String(255), nullable=False)
    value_type = Column(String(32), nullable=False, default="string")
    description = Column(String(255), nullable=True)
    updated_by = Column(
        Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )

    updater = relationship("User")
