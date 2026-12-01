"""Pydantic schemas for Dataset Management endpoints."""

from datetime import datetime
from typing import Any, Dict, List, Optional
from pydantic import BaseModel


class ColumnMetadata(BaseModel):
    name: str
    dtype: str
    missing_count: int


class DatasetVersionOut(BaseModel):
    id: int
    dataset_id: int
    version_number: int
    original_filename: str
    file_size_bytes: int
    total_records: int
    total_columns: int
    missing_values_count: int
    duplicate_records_count: int
    status: str
    uploaded_by: Optional[int] = None
    created_at: datetime


class DatasetOut(BaseModel):
    id: int
    name: str
    description: Optional[str] = None
    active_version_id: Optional[int] = None
    is_active: bool
    created_at: datetime
    updated_at: datetime
    active_version: Optional[DatasetVersionOut] = None
    imported_customers_count: int = 0
    dependent_predictions_count: int = 0


class DatasetDetailOut(DatasetOut):
    columns_metadata: List[ColumnMetadata] = []
    versions: List[DatasetVersionOut] = []


class DatasetListResponse(BaseModel):
    status: str = "success"
    total: int
    limit: int
    offset: int
    datasets: List[DatasetOut]


class DatasetPreviewResponse(BaseModel):
    status: str = "success"
    dataset_id: int
    version_id: int
    total_records: int
    limit: int
    offset: int
    columns: List[str]
    rows: List[Dict[str, Any]]
