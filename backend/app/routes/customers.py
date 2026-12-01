"""Customer management endpoints (/customers)."""

from typing import Optional
from fastapi import APIRouter, HTTPException, Query, status

from app.models.schemas import (
    CustomerDeleteResponse,
    CustomerInput,
    CustomerListResponse,
    CustomerRecord,
)
from app.services.customer_service import customer_service

router = APIRouter(prefix="/customers", tags=["Customers"])


@router.get(
    "",
    response_model=CustomerListResponse,
    summary="Retrieve customer records",
)
def get_customers(
    limit: int = Query(default=50, ge=1, le=500, description="Max records to return."),
    offset: int = Query(default=0, ge=0, description="Pagination offset."),
    job: Optional[str] = Query(default=None, description="Filter by job category."),
    search: Optional[str] = Query(default=None, description="Search by ID, job, or education."),
) -> CustomerListResponse:
    """List customer records with optional pagination, job filter, and text search."""
    data = customer_service.list_customers(limit=limit, offset=offset, job=job, search=search)
    return CustomerListResponse(status="success", **data)


@router.get(
    "/{customer_id}",
    summary="Retrieve a specific customer by ID",
)
def get_customer_by_id(customer_id: str):
    """Fetch a single customer record by its customer_id (e.g., CUST-00001)."""
    record = customer_service.get_customer(customer_id)
    if record is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Customer '{customer_id}' not found.",
        )
    return {"status": "success", "customer": record}


@router.post(
    "",
    response_model=CustomerRecord,
    status_code=status.HTTP_201_CREATED,
    summary="Add a new customer record",
)
def create_customer(customer: CustomerInput) -> CustomerRecord:
    """Create and persist a new customer record in the backend store."""
    try:
        created = customer_service.add_customer(customer.model_dump())
        return CustomerRecord(**created)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc


@router.delete(
    "/{customer_id}",
    response_model=CustomerDeleteResponse,
    summary="Delete a customer record",
)
def delete_customer_by_id(customer_id: str) -> CustomerDeleteResponse:
    """Delete a customer record by its customer_id."""
    deleted = customer_service.delete_customer(customer_id)
    if not deleted:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Customer '{customer_id}' not found.",
        )
    return CustomerDeleteResponse(
        status="success",
        customer_id=customer_id,
        message=f"Customer '{customer_id}' deleted successfully.",
    )
