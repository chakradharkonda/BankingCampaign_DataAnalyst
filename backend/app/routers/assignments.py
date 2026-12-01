"""Customer Assignment Management endpoints (/api/assignments/*) for Analysts & Admins."""

from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.core.dependencies import require_permission
from app.database import get_db
from app.models.user import User
from app.schemas.outreach import (
    AgentWorkloadOut,
    AssignmentCreate,
    AssignmentListResponse,
    AssignmentOut,
    AssignmentReassign,
)
from app.services.outreach_service import (
    assign_customer_to_agent,
    get_agent_workload_db,
    list_assignments_db,
    reassign_customer,
)

router = APIRouter(prefix="/api/assignments", tags=["Assignments"])


@router.post("", response_model=AssignmentOut, status_code=status.HTTP_201_CREATED, summary="Assign a customer to a Call Agent")
def assign_customer(
    payload: AssignmentCreate,
    current_user: User = Depends(require_permission("assignments.manage")),
    db: Session = Depends(get_db),
):
    try:
        res = assign_customer_to_agent(
            db=db,
            customer_id=payload.customer_id,
            agent_id=payload.agent_id,
            assigned_by=current_user.id,
        )
        return AssignmentOut(**res)
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except ValueError as exc:
        code = status.HTTP_409_CONFLICT if "already has an active assignment" in str(exc) else status.HTTP_400_BAD_REQUEST
        raise HTTPException(status_code=code, detail=str(exc)) from exc


@router.post("/{assignment_id}/reassign", response_model=AssignmentOut, summary="Reassign a customer to another Call Agent")
def reassign(
    assignment_id: int,
    payload: AssignmentReassign,
    current_user: User = Depends(require_permission("assignments.manage")),
    db: Session = Depends(get_db),
):
    try:
        res = reassign_customer(
            db=db,
            assignment_id=assignment_id,
            new_agent_id=payload.new_agent_id,
            assigned_by=current_user.id,
        )
        return AssignmentOut(**res)
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.get("", response_model=AssignmentListResponse, summary="View customer assignment history")
def list_assignments(
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    agent_id: Optional[int] = Query(default=None),
    customer_id: Optional[int] = Query(default=None),
    status_filter: Optional[str] = Query(default=None, alias="status"),
    current_user: User = Depends(require_permission("assignments.manage")),
    db: Session = Depends(get_db),
):
    data = list_assignments_db(
        db=db,
        limit=limit,
        offset=offset,
        agent_id=agent_id,
        customer_id=customer_id,
        status=status_filter,
    )
    return AssignmentListResponse(**data)


@router.get("/agent-workload", response_model=List[AgentWorkloadOut], summary="View each Call Agent's active assignment count")
def agent_workload(
    current_user: User = Depends(require_permission("assignments.manage")),
    db: Session = Depends(get_db),
):
    return [AgentWorkloadOut(**w) for w in get_agent_workload_db(db)]
