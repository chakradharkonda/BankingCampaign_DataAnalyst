"""Customer Exploration & CRUD endpoints (/api/customers/*)."""

from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import Response
from sqlalchemy.orm import Session

from app.core.dependencies import require_permission
from app.database import get_db
from app.models.user import User
from app.schemas.customer import (
    CustomerCreate,
    CustomerListResponse,
    CustomerOut,
    CustomerSegmentsResponse,
    CustomerUpdate,
)
from app.services.customer_service_db import (
    create_customer_db,
    delete_customer_db,
    export_customers_csv_db,
    get_customer_db,
    get_customer_segments_db,
    list_customers_db,
    update_customer_db,
)

router = APIRouter(prefix="/api/customers", tags=["Customers"])


@router.get("", response_model=CustomerListResponse, summary="List, search, and filter customers")
def get_customers(
    limit: int = Query(default=50, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    search: Optional[str] = Query(default=None),
    job: Optional[str] = Query(default=None),
    education: Optional[str] = Query(default=None),
    marital: Optional[str] = Query(default=None),
    contact: Optional[str] = Query(default=None),
    contact_status: Optional[str] = Query(default=None),
    dataset_id: Optional[int] = Query(default=None),
    dataset_version_id: Optional[int] = Query(default=None),
    prediction_status: Optional[str] = Query(default=None, description="Optional filter: 'scored' or 'unscored'."),
    current_user: User = Depends(require_permission("customers.read")),
    db: Session = Depends(get_db),
):
    """Paginated customer exploration with search and demographic/dataset/prediction filters."""
    data = list_customers_db(
        db=db,
        limit=limit,
        offset=offset,
        search=search,
        job=job,
        education=education,
        marital=marital,
        contact=contact,
        contact_status=contact_status,
        dataset_id=dataset_id,
        dataset_version_id=dataset_version_id,
        prediction_status=prediction_status,
    )
    return CustomerListResponse(**data)


@router.get("/export", summary="Export filtered customer records as CSV")
def export_customers(
    search: Optional[str] = Query(default=None),
    job: Optional[str] = Query(default=None),
    education: Optional[str] = Query(default=None),
    marital: Optional[str] = Query(default=None),
    contact: Optional[str] = Query(default=None),
    contact_status: Optional[str] = Query(default=None),
    dataset_id: Optional[int] = Query(default=None),
    dataset_version_id: Optional[int] = Query(default=None),
    prediction_status: Optional[str] = Query(default=None),
    current_user: User = Depends(require_permission("reports.export")),
    db: Session = Depends(get_db),
):
    """Export filtered customer profiles and latest predictions as CSV."""
    csv_text = export_customers_csv_db(
        db=db,
        search=search,
        job=job,
        education=education,
        marital=marital,
        contact=contact,
        contact_status=contact_status,
        dataset_id=dataset_id,
        dataset_version_id=dataset_version_id,
        prediction_status=prediction_status,
    )
    return Response(
        content=csv_text,
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": "attachment; filename=customers_export.csv"},
    )


@router.get("/segments", response_model=CustomerSegmentsResponse, summary="Customer segment distributions")
def get_segments(
    current_user: User = Depends(require_permission("customers.read")),
    db: Session = Depends(get_db),
):
    """Return customer distribution counts by job, education, marital status, and contact type."""
    return CustomerSegmentsResponse(**get_customer_segments_db(db))


@router.get("/{customer_id}", response_model=CustomerOut, summary="Get individual customer details")
def get_customer(
    customer_id: int,
    current_user: User = Depends(require_permission("customers.read")),
    db: Session = Depends(get_db),
):
    """Retrieve full details for a customer by ID."""
    customer = get_customer_db(db, customer_id)
    if not customer:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Customer not found.")
    return customer


@router.post("", response_model=CustomerOut, status_code=status.HTTP_201_CREATED, summary="Create a customer record")
def create_customer(
    payload: CustomerCreate,
    current_user: User = Depends(require_permission("customers.create")),
    db: Session = Depends(get_db),
):
    """Create a new customer record in MySQL."""
    try:
        return create_customer_db(db=db, payload=payload, user_id=current_user.id)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc


@router.put("/{customer_id}", response_model=CustomerOut, summary="Update customer details")
def update_customer(
    customer_id: int,
    payload: CustomerUpdate,
    current_user: User = Depends(require_permission("customers.update")),
    db: Session = Depends(get_db),
):
    """Update an existing customer record."""
    customer = update_customer_db(db=db, customer_id=customer_id, payload=payload, user_id=current_user.id)
    if not customer:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Customer not found.")
    return customer


@router.delete("/{customer_id}", summary="Delete a customer record (Admin only)")
def delete_customer(
    customer_id: int,
    current_user: User = Depends(require_permission("customers.delete")),
    db: Session = Depends(get_db),
):
    """Delete a customer record from MySQL."""
    if not delete_customer_db(db=db, customer_id=customer_id, user_id=current_user.id):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Customer not found.")
    return {"status": "success", "message": f"Customer {customer_id} deleted."}
