"""Dataset Management endpoints (/api/datasets/*) — Primary Data Analyst module."""

from typing import Optional
from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile, status
from sqlalchemy.orm import Session

from app.core.dependencies import require_permission
from app.database import get_db
from app.models.user import User
from app.schemas.dataset import DatasetDetailOut, DatasetListResponse, DatasetPreviewResponse
from app.services.dataset_service_db import (
    activate_dataset_version,
    delete_dataset,
    get_dataset_detail,
    import_dataset_customers,
    list_datasets,
    preview_dataset,
    upload_dataset,
)

router = APIRouter(prefix="/api/datasets", tags=["Datasets"])


@router.post(
    "/upload",
    response_model=DatasetDetailOut,
    status_code=status.HTTP_201_CREATED,
    summary="Upload and validate a CSV campaign dataset",
)
async def upload_csv_dataset(
    name: str = Form(..., description="Logical dataset name (creates new version if name exists)."),
    description: Optional[str] = Form(default=None),
    activate: bool = Form(default=True),
    file: UploadFile = File(...),
    current_user: User = Depends(require_permission("datasets.upload")),
    db: Session = Depends(get_db),
):
    """Validate CSV structure, compute quality stats, store file securely, and record metadata."""
    content = await file.read()
    try:
        detail = upload_dataset(
            db=db,
            name=name,
            description=description,
            filename=file.filename or "dataset.csv",
            content=content,
            user_id=current_user.id,
            activate=activate,
        )
        return DatasetDetailOut(**detail)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.get("", response_model=DatasetListResponse, summary="List and search datasets")
def get_datasets(
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    search: Optional[str] = Query(default=None),
    current_user: User = Depends(require_permission("datasets.read")),
    db: Session = Depends(get_db),
):
    """Retrieve paginated datasets with active version metadata."""
    data = list_datasets(db=db, limit=limit, offset=offset, search=search)
    return DatasetListResponse(**data)


@router.get("/{dataset_id}", response_model=DatasetDetailOut, summary="Inspect dataset metadata and versions")
def get_dataset(
    dataset_id: int,
    current_user: User = Depends(require_permission("datasets.read")),
    db: Session = Depends(get_db),
):
    """Return dataset dimensions, column dtypes, missing values, duplicates, and version history."""
    detail = get_dataset_detail(db, dataset_id)
    if not detail:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Dataset not found.")
    return DatasetDetailOut(**detail)


@router.get("/{dataset_id}/preview", response_model=DatasetPreviewResponse, summary="Preview dataset rows")
def preview_dataset_rows(
    dataset_id: int,
    version_id: Optional[int] = Query(default=None),
    limit: int = Query(default=25, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    current_user: User = Depends(require_permission("datasets.read")),
    db: Session = Depends(get_db),
):
    """Preview paginated rows from a dataset version."""
    preview = preview_dataset(db=db, dataset_id=dataset_id, version_id=version_id, limit=limit, offset=offset)
    if not preview:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Dataset or version not found.")
    return DatasetPreviewResponse(**preview)


@router.post("/{dataset_id}/activate/{version_id}", response_model=DatasetDetailOut, summary="Activate a dataset version")
def activate_version(
    dataset_id: int,
    version_id: int,
    current_user: User = Depends(require_permission("datasets.activate")),
    db: Session = Depends(get_db),
):
    """Switch the active version for a dataset."""
    detail = activate_dataset_version(db=db, dataset_id=dataset_id, version_id=version_id, user_id=current_user.id)
    if not detail:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Dataset or version not found.")
    return DatasetDetailOut(**detail)


@router.post("/{dataset_id}/import-customers", summary="Import dataset rows into MySQL customers table")
def import_customers_from_dataset(
    dataset_id: int,
    version_id: Optional[int] = Query(default=None),
    limit: Optional[int] = Query(default=None, ge=1, le=50000),
    current_user: User = Depends(require_permission("datasets.activate")),
    db: Session = Depends(get_db),
):
    """Import CSV records into the customers table (excluding duration)."""
    try:
        res = import_dataset_customers(
            db=db,
            dataset_id=dataset_id,
            user_id=current_user.id,
            version_id=version_id,
            limit=limit,
        )
        return {"status": "success", **res}
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.delete("/{dataset_id}", summary="Delete a dataset (Admin only)")
def remove_dataset(
    dataset_id: int,
    force: bool = Query(default=False, description="Confirm deletion even if dependent customers exist."),
    current_user: User = Depends(require_permission("datasets.delete")),
    db: Session = Depends(get_db),
):
    """Delete a non-protected dataset after checking dependent records."""
    try:
        deleted = delete_dataset(db=db, dataset_id=dataset_id, user_id=current_user.id, force=force)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    if not deleted:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Dataset not found.")
    return {"status": "success", "message": f"Dataset {dataset_id} deleted."}
