"""Pydantic schemas for ML Predictions and Contact Prioritization."""

from datetime import datetime
from typing import Dict, List, Optional
from pydantic import BaseModel, Field

from app.schemas.customer import CustomerCreate


class SinglePredictionRequest(BaseModel):
    """Predict either for an existing DB customer_id or new customer attributes."""

    customer_id: Optional[int] = Field(default=None, description="Existing database customer ID.")
    customer_data: Optional[CustomerCreate] = Field(
        default=None,
        description="Customer attributes (used if customer_id is not provided).",
    )


class BatchPredictionRequest(BaseModel):
    """Batch prediction using DB customer_ids, dataset/version selection, or raw customer payloads."""

    customer_ids: Optional[List[int]] = Field(default=None, max_length=5000)
    customers: Optional[List[CustomerCreate]] = Field(default=None, max_length=1000)
    dataset_id: Optional[int] = Field(default=None, description="Run batch prediction for customers imported from this dataset.")
    dataset_version_id: Optional[int] = Field(default=None, description="Run batch prediction for customers from this dataset version.")
    only_unscored: bool = Field(default=True, description="When scoring by dataset, skip customers that already have predictions.")
    limit: int = Field(default=500, ge=1, le=5000, description="Maximum customers to score in a dataset batch.")


class PredictionOut(BaseModel):
    id: int
    customer_id: int
    customer_code: Optional[str] = None
    model_version_id: Optional[int] = None
    model_version: str
    predicted_by: Optional[int] = None
    batch_id: Optional[str] = None
    predicted_class: int
    predicted_label: str
    subscription_probability: float
    subscription_percentage: float
    priority_category: str
    threshold_used: float
    created_at: datetime


class BatchPredictionResponse(BaseModel):
    status: str = "success"
    batch_id: str
    total_predicted: int
    likely_subscribers: int
    high_priority_count: int
    medium_priority_count: int
    low_priority_count: int
    predictions: List[PredictionOut]


class PredictionHistoryResponse(BaseModel):
    status: str = "success"
    total: int
    limit: int
    offset: int
    predictions: List[PredictionOut]


class PrioritizedCustomerOut(BaseModel):
    priority_rank: int
    customer_id: int
    customer_code: str
    age: int
    job: str
    education: str
    contact: str
    contact_status: str
    subscription_probability: float
    subscription_percentage: float
    priority_category: str
    predicted_at: datetime


class PrioritizationResponse(BaseModel):
    status: str = "success"
    total: int
    limit: int
    offset: int
    thresholds: Dict[str, float]
    customers: List[PrioritizedCustomerOut]
