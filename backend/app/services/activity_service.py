"""Activity logging service writing audit events to the activity_logs table."""

from typing import Optional
from sqlalchemy.orm import Session

from app.models.governance import ActivityLog


def log_activity(
    db: Session,
    action: str,
    module: str,
    description: str,
    user_id: Optional[int] = None,
    ip_address: Optional[str] = None,
) -> ActivityLog:
    """Persist an audit log entry in MySQL/SQLAlchemy."""
    entry = ActivityLog(
        user_id=user_id,
        action=action,
        module=module,
        description=description,
        ip_address=ip_address,
    )
    db.add(entry)
    db.commit()
    db.refresh(entry)
    return entry
