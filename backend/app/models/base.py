"""Shared timestamp and base utilities for SQLAlchemy ORM models."""

from datetime import datetime, timezone
from sqlalchemy import Column, DateTime


def utc_now() -> datetime:
    """Return naive UTC datetime compatible with both MySQL DATETIME and SQLite."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


class TimestampMixin:
    """Adds standard created_at and updated_at audit timestamps."""

    created_at = Column(DateTime, default=utc_now, nullable=False)
    updated_at = Column(DateTime, default=utc_now, onupdate=utc_now, nullable=False)
