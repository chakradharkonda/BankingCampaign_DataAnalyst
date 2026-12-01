"""Campaign Analytics endpoints (/api/analytics/*) backed by SQLAlchemy aggregations."""

from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.core.dependencies import require_permission
from app.database import get_db
from app.models.user import User
from app.schemas.analytics import (
    AnalyticsOverviewResponse,
    AnalyticsPredictionsResponse,
    AnalyticsSegmentsResponse,
    ModelPerformanceResponse,
)
from app.services.analytics_service_db import (
    get_analytics_overview_db,
    get_analytics_predictions_db,
    get_analytics_segments_db,
    get_model_performance_db,
)

router = APIRouter(prefix="/api/analytics", tags=["Analytics"])


@router.get(
    "/overview",
    response_model=AnalyticsOverviewResponse,
    summary="Campaign analytics dashboard KPIs and historical vs. ML summary",
)
def get_analytics_overview(
    dataset_id: Optional[int] = Query(default=None),
    dataset_version_id: Optional[int] = Query(default=None),
    model_version_id: Optional[int] = Query(default=None),
    date_from: Optional[str] = Query(default=None, description="Filter start ISO date (YYYY-MM-DD) or datetime."),
    date_to: Optional[str] = Query(default=None, description="Filter end ISO date (YYYY-MM-DD) or datetime."),
    current_user: User = Depends(require_permission("analytics.read")),
    db: Session = Depends(get_db),
):
    """Return real campaign KPIs, priority counts, historical outcomes, and outreach performance."""
    try:
        data = get_analytics_overview_db(
            db=db,
            dataset_id=dataset_id,
            dataset_version_id=dataset_version_id,
            date_from=date_from,
            date_to=date_to,
            model_version_id=model_version_id,
        )
        return AnalyticsOverviewResponse(**data)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.get(
    "/segments",
    response_model=AnalyticsSegmentsResponse,
    summary="Customer segmentation analytics across 7 campaign dimensions",
)
def get_analytics_segments(
    dataset_id: Optional[int] = Query(default=None),
    dataset_version_id: Optional[int] = Query(default=None),
    date_from: Optional[str] = Query(default=None, description="Filter start ISO date (YYYY-MM-DD) or datetime."),
    date_to: Optional[str] = Query(default=None, description="Filter end ISO date (YYYY-MM-DD) or datetime."),
    job: Optional[str] = Query(default=None),
    education: Optional[str] = Query(default=None),
    marital: Optional[str] = Query(default=None),
    contact: Optional[str] = Query(default=None),
    month: Optional[str] = Query(default=None),
    poutcome: Optional[str] = Query(default=None),
    contact_status: Optional[str] = Query(default=None),
    compare_primary: Optional[str] = Query(
        default=None,
        description="Optional first segment dimension for cross-comparison (job, education, marital, contact, month, poutcome, contact_status).",
    ),
    compare_secondary: Optional[str] = Query(
        default=None,
        description="Optional second segment dimension for cross-comparison.",
    ),
    current_user: User = Depends(require_permission("analytics.read")),
    db: Session = Depends(get_db),
):
    """Return customer counts, predicted subscription rates, and historical rates by segment."""
    try:
        data = get_analytics_segments_db(
            db=db,
            dataset_id=dataset_id,
            dataset_version_id=dataset_version_id,
            date_from=date_from,
            date_to=date_to,
            job=job,
            education=education,
            marital=marital,
            contact=contact,
            month=month,
            poutcome=poutcome,
            contact_status=contact_status,
            compare_primary=compare_primary,
            compare_secondary=compare_secondary,
        )
        return AnalyticsSegmentsResponse(**data)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.get(
    "/predictions",
    response_model=AnalyticsPredictionsResponse,
    summary="ML prediction distributions, trends over time, and version comparisons",
)
def get_analytics_predictions(
    dataset_id: Optional[int] = Query(default=None),
    dataset_version_id: Optional[int] = Query(default=None),
    model_version_id: Optional[int] = Query(default=None),
    priority: Optional[str] = Query(default=None),
    date_from: Optional[str] = Query(default=None, description="Filter start ISO date (YYYY-MM-DD) or datetime."),
    date_to: Optional[str] = Query(default=None, description="Filter end ISO date (YYYY-MM-DD) or datetime."),
    current_user: User = Depends(require_permission("analytics.read")),
    db: Session = Depends(get_db),
):
    """Return prediction, probability, and priority distributions plus time trends and version comparisons."""
    try:
        data = get_analytics_predictions_db(
            db=db,
            dataset_id=dataset_id,
            dataset_version_id=dataset_version_id,
            model_version_id=model_version_id,
            priority=priority,
            date_from=date_from,
            date_to=date_to,
        )
        return AnalyticsPredictionsResponse(**data)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.get(
    "/model-performance",
    response_model=ModelPerformanceResponse,
    summary="Stored ML model evaluation metrics from model_versions",
)
def get_model_performance(
    model_id: Optional[int] = Query(default=None),
    current_user: User = Depends(require_permission("analytics.read")),
    db: Session = Depends(get_db),
):
    """Retrieve stored Accuracy, Precision, Recall, F1-score, and ROC-AUC from model_versions."""
    data = get_model_performance_db(db=db, model_id=model_id)
    return ModelPerformanceResponse(**data)
