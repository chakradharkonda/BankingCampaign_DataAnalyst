"""ML Model & Version Management endpoints (/api/models/*)."""

from typing import List, Optional
from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile, status
from sqlalchemy.orm import Session

from app.core.dependencies import require_permission
from app.database import get_db
from app.models.user import User
from app.schemas.admin import MLModelOut, ModelVersionOut, ModelVersionStatusUpdate
from app.services.model_service import (
    activate_model_version,
    list_models_db,
    register_model_version,
    update_model_version_status,
)

router = APIRouter(prefix="/api/models", tags=["Models"])


@router.get("", response_model=List[MLModelOut], summary="List registered ML models and versions")
def get_models(
    current_user: User = Depends(require_permission("models.read")),
    db: Session = Depends(get_db),
):
    return [MLModelOut(**m) for m in list_models_db(db)]


@router.post(
    "/{model_id}/versions",
    response_model=ModelVersionOut,
    status_code=status.HTTP_201_CREATED,
    summary="Validate and register a new ML model version",
)
async def upload_model_version(
    model_id: int,
    version_tag: str = Form(...),
    notes: Optional[str] = Form(default=None),
    accuracy: Optional[float] = Form(default=None),
    precision_score: Optional[float] = Form(default=None),
    recall_score: Optional[float] = Form(default=None),
    f1_score: Optional[float] = Form(default=None),
    roc_auc: Optional[float] = Form(default=None),
    activate: bool = Form(default=False),
    file: UploadFile = File(...),
    current_user: User = Depends(require_permission("models.manage")),
    db: Session = Depends(get_db),
):
    content = await file.read()
    try:
        mv = register_model_version(
            db=db,
            model_id=model_id,
            version_tag=version_tag,
            filename=file.filename or "model.joblib",
            content=content,
            notes=notes,
            accuracy=accuracy,
            precision_score=precision_score,
            recall_score=recall_score,
            f1_score=f1_score,
            roc_auc=roc_auc,
            activate=activate,
            admin_id=current_user.id,
        )
        return ModelVersionOut(**mv)
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.post(
    "/{model_id}/activate/{version_id}",
    response_model=ModelVersionOut,
    summary="Activate a validated model version",
)
def activate_version(
    model_id: int,
    version_id: int,
    current_user: User = Depends(require_permission("models.manage")),
    db: Session = Depends(get_db),
):
    mv = activate_model_version(db, model_id, version_id, admin_id=current_user.id)
    if not mv:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Model or version not found.")
    return ModelVersionOut(**mv)


@router.patch(
    "/{model_id}/versions/{version_id}/status",
    response_model=ModelVersionOut,
    summary="Update a model version status (active, inactive, archived)",
)
def set_model_version_status(
    model_id: int,
    version_id: int,
    payload: ModelVersionStatusUpdate,
    current_user: User = Depends(require_permission("models.manage")),
    db: Session = Depends(get_db),
):
    try:
        mv = update_model_version_status(
            db, model_id, version_id, new_status=payload.status, admin_id=current_user.id
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    if not mv:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Model or version not found.")
    return ModelVersionOut(**mv)
