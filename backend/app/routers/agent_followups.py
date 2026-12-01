"""Call Agent Follow-up Management endpoints (/api/agent/followups/*)."""

from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.core.dependencies import require_permission
from app.database import get_db
from app.models.user import User
from app.schemas.outreach import CallNoteOut, FollowUpUpdate
from app.services.analytics_service_db import normalize_dt_bound
from app.services.outreach_service import list_agent_followups_db, update_followup_db

router = APIRouter(prefix="/api/agent/followups", tags=["Call Agent"])


@router.get("", summary="View upcoming, overdue, or completed follow-ups")
def list_followups(
    status_filter: str = Query(default="all", pattern="^(all|upcoming|overdue|completed)$"),
    date_from: Optional[str] = Query(default=None, description="ISO date (YYYY-MM-DD) or datetime."),
    date_to: Optional[str] = Query(default=None, description="ISO date (YYYY-MM-DD) or datetime."),
    current_user: User = Depends(require_permission("calls.read_followups")),
    db: Session = Depends(get_db),
):
    try:
        dt_from = normalize_dt_bound(date_from, end_of_day=False)
        dt_to = normalize_dt_bound(date_to, end_of_day=True)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    items = list_agent_followups_db(
        db=db,
        agent_id=current_user.id,
        status_filter=status_filter,
        date_from=dt_from,
        date_to=dt_to,
    )
    return {"status": "success", "total": len(items), "followups": items}


@router.patch("/{note_id}", response_model=CallNoteOut, summary="Update or complete a follow-up")
def update_followup(
    note_id: int,
    payload: FollowUpUpdate,
    current_user: User = Depends(require_permission("calls.update_status")),
    db: Session = Depends(get_db),
):
    try:
        updated = update_followup_db(db, agent_id=current_user.id, note_id=note_id, payload=payload)
        return CallNoteOut(**updated)
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except PermissionError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
