"""Read-only Activity Log query service for System Administrators."""

from datetime import datetime
from typing import Any, Dict, Optional
from sqlalchemy.orm import Session, joinedload

from app.models.governance import ActivityLog


def query_activity_logs(
    db: Session,
    limit: int = 50,
    offset: int = 0,
    search: Optional[str] = None,
    user_id: Optional[int] = None,
    module: Optional[str] = None,
    action: Optional[str] = None,
    date_from: Optional[datetime] = None,
    date_to: Optional[datetime] = None,
) -> Dict[str, Any]:
    """Search, filter, and paginate immutable activity logs."""
    query = db.query(ActivityLog).options(joinedload(ActivityLog.user))

    if search:
        query = query.filter(ActivityLog.description.ilike(f"%{search.strip()}%"))
    if user_id is not None:
        query = query.filter(ActivityLog.user_id == user_id)
    if module:
        query = query.filter(ActivityLog.module == module.strip())
    if action:
        query = query.filter(ActivityLog.action == action.strip())
    if date_from:
        query = query.filter(ActivityLog.created_at >= date_from)
    if date_to:
        query = query.filter(ActivityLog.created_at <= date_to)

    total = query.count()
    items = query.order_by(ActivityLog.id.desc()).offset(offset).limit(limit).all()

    return {
        "total": total,
        "limit": limit,
        "offset": offset,
        "logs": [
            {
                "id": log.id,
                "user_id": log.user_id,
                "user_email": log.user.email if log.user else None,
                "action": log.action,
                "module": log.module,
                "description": log.description,
                "ip_address": log.ip_address,
                "created_at": log.created_at,
            }
            for log in items
        ],
    }
