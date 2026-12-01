"""Campaign analytics and contact prioritization endpoints (/analytics/*)."""

from typing import Optional
from fastapi import APIRouter, HTTPException, Query, status

from app.config import ANALYTICS_SAMPLE_SIZE
from app.models.schemas import (
    AnalyticsOverviewResponse,
    AnalyticsPredictionsResponse,
    AnalyticsSegmentsResponse,
    ContactPriorityResponse,
)
from app.services.analytics_service import analytics_service
from app.services.prediction_service import prediction_service

router = APIRouter(prefix="/analytics", tags=["Analytics"])


@router.get(
    "/overview",
    response_model=AnalyticsOverviewResponse,
    summary="Overall campaign statistics",
)
def get_analytics_overview() -> AnalyticsOverviewResponse:
    """Return actual campaign metrics computed from bank-additional-full.csv."""
    return AnalyticsOverviewResponse(**analytics_service.get_overview())


@router.get(
    "/predictions",
    response_model=AnalyticsPredictionsResponse,
    summary="Model prediction statistics",
)
def get_prediction_analytics(
    sample_size: int = Query(
        default=ANALYTICS_SAMPLE_SIZE,
        ge=50,
        le=10000,
        description="Number of campaign records to score for prediction statistics.",
    )
) -> AnalyticsPredictionsResponse:
    """Return model-generated prediction and priority distribution statistics."""
    if not prediction_service.is_loaded:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="ML model is not loaded.",
        )
    return AnalyticsPredictionsResponse(**analytics_service.get_prediction_stats(sample_size=sample_size))


@router.get(
    "/segments",
    response_model=AnalyticsSegmentsResponse,
    summary="Customer segmentation statistics",
)
def get_segment_analytics() -> AnalyticsSegmentsResponse:
    """Return actual subscription rates segmented by job, education, contact, and poutcome."""
    return AnalyticsSegmentsResponse(**analytics_service.get_segments())


@router.get(
    "/contact-priority",
    response_model=ContactPriorityResponse,
    summary="Customers ranked by predicted response probability",
)
def get_contact_priority(
    limit: int = Query(default=50, ge=1, le=500, description="Max prioritized customers to return."),
    priority: Optional[str] = Query(
        default=None,
        description="Optional filter: 'High Priority', 'Medium Priority', or 'Low Priority'.",
    ),
    sample_size: int = Query(
        default=ANALYTICS_SAMPLE_SIZE,
        ge=50,
        le=10000,
        description="Number of campaign records to evaluate and rank.",
    ),
) -> ContactPriorityResponse:
    """Return customers ranked by predicted subscription probability and priority tier."""
    if not prediction_service.is_loaded:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="ML model is not loaded.",
        )
    return ContactPriorityResponse(
        **analytics_service.get_contact_priority(
            limit=limit,
            priority=priority,
            sample_size=sample_size,
        )
    )
