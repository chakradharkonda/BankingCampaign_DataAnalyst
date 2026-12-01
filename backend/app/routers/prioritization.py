"""Contact Prioritization endpoints (/api/prioritization/*)."""

from typing import Optional
from fastapi import APIRouter, Depends, Query
from fastapi.responses import Response
from sqlalchemy.orm import Session

from app.core.dependencies import require_permission
from app.database import get_db
from app.models.user import User
from app.schemas.prediction import PrioritizationResponse
from app.services.prioritization_service import (
    export_prioritized_csv,
    get_prioritized_customers_db,
)

router = APIRouter(prefix="/api/prioritization", tags=["Prioritization"])


@router.get("", response_model=PrioritizationResponse, summary="Get ranked contact prioritization list")
def get_prioritized_list(
    limit: int = Query(default=50, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    priority: Optional[str] = Query(
        default=None,
        description="Filter by 'High Priority', 'Medium Priority', or 'Low Priority'.",
    ),
    current_user: User = Depends(require_permission("prioritization.read")),
    db: Session = Depends(get_db),
):
    """Rank customers by their latest predicted subscription probability."""
    data = get_prioritized_customers_db(db=db, limit=limit, offset=offset, priority=priority)
    return PrioritizationResponse(**data)


@router.get("/export", summary="Export prioritized customer list as CSV")
def export_prioritized_list_csv(
    priority: Optional[str] = Query(default=None),
    current_user: User = Depends(require_permission("reports.export")),
    db: Session = Depends(get_db),
):
    """Download the prioritized contact list as a CSV file."""
    csv_text = export_prioritized_csv(db=db, priority=priority)
    return Response(
        content=csv_text,
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=prioritized_customers.csv"},
    )
