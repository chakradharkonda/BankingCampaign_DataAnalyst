"""Call Agent Assigned Customers endpoints (/api/agent/customers/*)."""

from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.core.dependencies import require_permission
from app.database import get_db
from app.models.user import User
from app.schemas.outreach import AssignedCustomerDetailResponse, AssignedCustomerListResponse
from app.services.outreach_service import get_agent_customer_detail_db, list_agent_customers_db

router = APIRouter(prefix="/api/agent/customers", tags=["Call Agent"])


@router.get("", response_model=AssignedCustomerListResponse, summary="List customers assigned to logged-in agent")
def list_assigned_customers(
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    search: Optional[str] = Query(default=None),
    priority: Optional[str] = Query(default=None),
    contact_status: Optional[str] = Query(default=None),
    current_user: User = Depends(require_permission("customers.read_assigned")),
    db: Session = Depends(get_db),
):
    data = list_agent_customers_db(
        db=db,
        agent_id=current_user.id,
        limit=limit,
        offset=offset,
        search=search,
        priority=priority,
        contact_status=contact_status,
    )
    return AssignedCustomerListResponse(**data)


@router.get("/{customer_id}", response_model=AssignedCustomerDetailResponse, summary="Get assigned customer details")
def get_assigned_customer_detail(
    customer_id: int,
    current_user: User = Depends(require_permission("customers.read_assigned")),
    db: Session = Depends(get_db),
):
    try:
        detail = get_agent_customer_detail_db(db, agent_id=current_user.id, customer_id=customer_id)
        return AssignedCustomerDetailResponse(**detail)
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except PermissionError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
