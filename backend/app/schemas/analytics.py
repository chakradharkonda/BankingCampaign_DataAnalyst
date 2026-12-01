"""Pydantic v2 schemas for Phase 7 Campaign Analytics and Reporting."""

from datetime import datetime
from typing import Any, Dict, List, Optional
from pydantic import BaseModel


# --------------------------------------------------
# A. Campaign Analytics Overview
# --------------------------------------------------
class HistoricalOutcomesSummary(BaseModel):
    """Historical dataset ground-truth outcomes (strictly separated from ML predictions)."""

    customers_with_historical_label: int
    historical_subscribers: int
    historical_non_subscribers: int
    historical_subscription_rate_percent: Optional[float] = None


class CampaignPerformanceSummary(BaseModel):
    """Live Call Agent outreach & assignment performance summary."""

    assigned_customers: int
    completed_assignments: int
    total_calls_logged: int
    outreach_subscribed_count: int
    contact_status_breakdown: Dict[str, int]


class AnalyticsOverviewResponse(BaseModel):
    status: str = "success"
    total_customers: int
    total_scored_customers: int
    total_predictions: int
    predicted_subscribers: int
    predicted_non_subscribers: int
    predicted_subscription_percentage: float
    high_priority_customers: int
    medium_priority_customers: int
    low_priority_customers: int
    average_subscription_probability: Optional[float] = None
    historical_outcomes: HistoricalOutcomesSummary
    campaign_performance: CampaignPerformanceSummary
    priority_thresholds: Dict[str, float]
    filters_applied: Dict[str, Any]


# --------------------------------------------------
# B. Customer Segmentation Analytics
# --------------------------------------------------
class SegmentAnalyticsItem(BaseModel):
    segment: str
    total_customers: int
    percentage_of_customers: float
    scored_customers: int
    predicted_subscribers: int
    predicted_subscription_rate_percent: float
    average_probability: Optional[float] = None
    high_priority_count: int
    historical_labeled_count: int
    historical_subscribers: int
    historical_subscription_rate_percent: Optional[float] = None


class CrossSegmentItem(BaseModel):
    primary_segment: str
    secondary_segment: str
    total_customers: int
    scored_customers: int
    predicted_subscribers: int
    predicted_subscription_rate_percent: float
    average_probability: Optional[float] = None


class AnalyticsSegmentsResponse(BaseModel):
    status: str = "success"
    total_customers: int
    by_job: List[SegmentAnalyticsItem]
    by_education: List[SegmentAnalyticsItem]
    by_marital: List[SegmentAnalyticsItem]
    by_contact: List[SegmentAnalyticsItem]
    by_month: List[SegmentAnalyticsItem]
    by_poutcome: List[SegmentAnalyticsItem]
    by_contact_status: List[SegmentAnalyticsItem]
    by_age_group: List[SegmentAnalyticsItem] = []
    cross_comparison: Optional[List[CrossSegmentItem]] = None
    filters_applied: Dict[str, Any]


# --------------------------------------------------
# C. ML Prediction Analytics
# --------------------------------------------------
class ProbabilityBucket(BaseModel):
    bucket: str
    min_prob: float
    max_prob: float
    count: int
    percentage: float


class PredictionTrendPoint(BaseModel):
    date: str
    total_predictions: int
    predicted_subscribers: int
    average_probability: Optional[float] = None


class ModelVersionComparison(BaseModel):
    model_version_id: Optional[int] = None
    model_name: str
    version_tag: str
    prediction_count: int
    predicted_subscribers: int
    predicted_rate_percent: float
    average_probability: Optional[float] = None
    high_priority_count: int
    medium_priority_count: int
    low_priority_count: int


class DatasetPredictionCount(BaseModel):
    dataset_id: Optional[int] = None
    dataset_name: str
    dataset_version_id: Optional[int] = None
    version_number: Optional[int] = None
    prediction_count: int
    predicted_subscribers: int


class CampaignPredictionCount(BaseModel):
    campaign_month: str
    prediction_count: int
    predicted_subscribers: int
    average_probability: Optional[float] = None


class AnalyticsPredictionsResponse(BaseModel):
    status: str = "success"
    total_predictions: int
    prediction_distribution: Dict[str, int]
    priority_distribution: Dict[str, int]
    probability_distribution: List[ProbabilityBucket]
    trends_over_time: List[PredictionTrendPoint]
    model_version_comparisons: List[ModelVersionComparison]
    by_dataset: List[DatasetPredictionCount]
    by_campaign_month: List[CampaignPredictionCount]
    filters_applied: Dict[str, Any]


# --------------------------------------------------
# D. Model Performance (from model_versions)
# --------------------------------------------------
class ModelPerformanceVersionOut(BaseModel):
    id: int
    ml_model_id: int
    model_name: str
    algorithm: str
    version_tag: str
    feature_count: int
    accuracy: Optional[float] = None
    precision_score: Optional[float] = None
    recall_score: Optional[float] = None
    f1_score: Optional[float] = None
    roc_auc: Optional[float] = None
    status: str
    notes: Optional[str] = None
    prediction_count: int = 0
    created_at: datetime


class ModelPerformanceGroupOut(BaseModel):
    id: int
    name: str
    algorithm: str
    description: Optional[str] = None
    active_version_id: Optional[int] = None
    is_active: bool
    versions: List[ModelPerformanceVersionOut]


class ModelPerformanceResponse(BaseModel):
    status: str = "success"
    metrics_source: str = "model_versions"
    active_model: Optional[ModelPerformanceVersionOut] = None
    models: List[ModelPerformanceGroupOut]


# --------------------------------------------------
# E. Reports Module
# --------------------------------------------------
class ReportDefinition(BaseModel):
    report_type: str
    title: str
    description: str
    scope: str


class ReportCatalogResponse(BaseModel):
    status: str = "success"
    role: str
    generated_at: datetime
    active_model_version: Dict[str, Any]
    supported_formats: List[str]
    available_reports: List[ReportDefinition]


class ReportDataResponse(BaseModel):
    status: str = "success"
    report_type: str
    title: str
    scope: str
    generated_at: datetime
    generated_by: Dict[str, Any]
    model_version: Dict[str, Any]
    filters: Dict[str, Any]
    summary: Dict[str, Any]
    columns: List[str]
    rows: List[Dict[str, Any]]
    total_rows: int
