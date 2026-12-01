"""Call Agent Contact & Call Outcome endpoints (/api/agent/calls/*)."""

from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.core.dependencies import require_permission
from app.database import get_db
from app.models.user import User
from app.schemas.outreach import CallNoteOut, CallNoteUpdate, CallRecordCreate
from app.services.outreach_service import (
    list_agent_calls_db,
    record_call_outcome_db,
    update_call_note_db,
)

router = APIRouter(prefix="/api/agent/calls", tags=["Call Agent"])


@router.post("", response_model=CallNoteOut, status_code=status.HTTP_201_CREATED, summary="Record a call outcome & note")
def record_call(
    payload: CallRecordCreate,
    current_user: User = Depends(require_permission("calls.create_note")),
    db: Session = Depends(get_db),
):
    try:
        note = record_call_outcome_db(db, agent_id=current_user.id, payload=payload)
        return CallNoteOut(**note)
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except PermissionError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.put("/{note_id}", response_model=CallNoteOut, summary="Update own call note")
def update_call_note(
    note_id: int,
    payload: CallNoteUpdate,
    current_user: User = Depends(require_permission("calls.update_status")),
    db: Session = Depends(get_db),
):
    try:
        note = update_call_note_db(db, agent_id=current_user.id, note_id=note_id, payload=payload)
        return CallNoteOut(**note)
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except PermissionError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.get("", summary="List call history recorded by the logged-in agent")
def list_calls(
    customer_id: Optional[int] = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    current_user: User = Depends(require_permission("calls.read_followups")),
    db: Session = Depends(get_db),
):
    return {
        "status": "success",
        **list_agent_calls_db(db, agent_id=current_user.id, customer_id=customer_id, limit=limit, offset=offset),
    }
