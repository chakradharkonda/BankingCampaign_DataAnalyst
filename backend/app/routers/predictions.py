"""ML Prediction endpoints (/api/predictions/*) using the preserved Tuned Random Forest."""

from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.core.dependencies import require_permission
from app.database import get_db
from app.models.user import User
from app.schemas.prediction import (
    BatchPredictionRequest,
    BatchPredictionResponse,
    PredictionHistoryResponse,
    PredictionOut,
    SinglePredictionRequest,
)
from app.services.ml_prediction_service import (
    get_configurable_thresholds,
    get_prediction_by_id_db,
    get_prediction_history_db,
    predict_batch_db,
    predict_single_db,
)
from app.services.prediction_service import prediction_service

router = APIRouter(prefix="/api/predictions", tags=["Predictions"])


@router.post("/single", response_model=PredictionOut, summary="Predict response for a single customer")
def predict_single(
    payload: SinglePredictionRequest,
    current_user: User = Depends(require_permission("predictions.create")),
    db: Session = Depends(get_db),
):
    """Run Tuned Random Forest inference for one customer and persist the prediction in MySQL."""
    try:
        res = predict_single_db(db=db, request=payload, user_id=current_user.id)
        return PredictionOut(**res)
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)) from exc


@router.post("/batch", response_model=BatchPredictionResponse, summary="Run batch predictions")
def predict_batch(
    payload: BatchPredictionRequest,
    current_user: User = Depends(require_permission("predictions.create")),
    db: Session = Depends(get_db),
):
    """Score multiple customers in one vectorized call and persist prediction history in MySQL."""
    try:
        res = predict_batch_db(db=db, request=payload, user_id=current_user.id)
        return BatchPredictionResponse(**res)
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)) from exc


@router.get("/history", response_model=PredictionHistoryResponse, summary="View prediction history")
def get_history(
    limit: int = Query(default=50, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    priority: Optional[str] = Query(default=None),
    batch_id: Optional[str] = Query(default=None),
    customer_id: Optional[int] = Query(default=None),
    current_user: User = Depends(require_permission("predictions.read")),
    db: Session = Depends(get_db),
):
    """Retrieve paginated prediction history from MySQL."""
    data = get_prediction_history_db(
        db=db,
        limit=limit,
        offset=offset,
        priority=priority,
        batch_id=batch_id,
        customer_id=customer_id,
    )
    return PredictionHistoryResponse(**data)


@router.get("/model-info", summary="Get active ML model metadata")
def get_model_info(
    current_user: User = Depends(require_permission("models.read")),
    db: Session = Depends(get_db),
):
    """Return active model details, 62 feature count, excluded leakage columns, and thresholds."""
    return {
        "status": "success",
        "model_name": prediction_service.model_name,
        "is_loaded": prediction_service.is_loaded,
        "feature_count": len(prediction_service.feature_columns),
        "excluded_features": ["duration", "y"],
        "thresholds": get_configurable_thresholds(db),
    }


@router.get("/{prediction_id}", response_model=PredictionOut, summary="Get prediction by ID")
def get_prediction(
    prediction_id: int,
    current_user: User = Depends(require_permission("predictions.read")),
    db: Session = Depends(get_db),
):
    """Retrieve a single persisted prediction record."""
    res = get_prediction_by_id_db(db, prediction_id)
    if not res:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Prediction not found.")
    return PredictionOut(**res)
