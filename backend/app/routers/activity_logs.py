"""Read-only Activity Logs endpoints (/api/activity-logs)."""

from datetime import datetime
from typing import Optional
from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.dependencies import require_permission
from app.database import get_db
from app.models.user import User
from app.schemas.admin import ActivityLogListResponse
from app.services.log_query_service import query_activity_logs

router = APIRouter(prefix="/api/activity-logs", tags=["Activity Logs"])


@router.get("", response_model=ActivityLogListResponse, summary="Search and filter immutable audit logs")
def get_activity_logs(
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    search: Optional[str] = Query(default=None),
    user_id: Optional[int] = Query(default=None),
    module: Optional[str] = Query(default=None),
    action: Optional[str] = Query(default=None),
    date_from: Optional[datetime] = Query(default=None),
    date_to: Optional[datetime] = Query(default=None),
    current_user: User = Depends(require_permission("logs.read")),
    db: Session = Depends(get_db),
):
    data = query_activity_logs(
        db=db,
        limit=limit,
        offset=offset,
        search=search,
        user_id=user_id,
        module=module,
        action=action,
        date_from=date_from,
        date_to=date_to,
    )
    return ActivityLogListResponse(**data)
