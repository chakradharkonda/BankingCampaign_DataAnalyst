"""Pydantic schemas for Customer Exploration & CRUD endpoints."""

from datetime import datetime
from typing import List, Optional
from pydantic import AliasChoices, BaseModel, ConfigDict, Field, field_validator

PLACEHOLDER_VALUES = {"string", "none", "null", "undefined", ""}


class CustomerCreate(BaseModel):
    """Schema for creating a customer record in MySQL."""

    model_config = ConfigDict(populate_by_name=True)

    customer_code: Optional[str] = Field(default=None, max_length=40)
    age: int = Field(..., ge=17, le=100)
    job: str
    marital: str
    education: str
    credit_default: str = Field(default="no", validation_alias=AliasChoices("credit_default", "default"))
    housing: str = "no"
    loan: str = "no"
    contact: str
    month: str
    day_of_week: str
    campaign: int = Field(default=1, ge=1)
    pdays: int = Field(default=999, ge=0)
    previous: int = Field(default=0, ge=0)
    poutcome: str = "nonexistent"
    emp_var_rate: float = Field(..., validation_alias=AliasChoices("emp_var_rate", "emp.var.rate"))
    cons_price_idx: float = Field(..., validation_alias=AliasChoices("cons_price_idx", "cons.price.idx"))
    cons_conf_idx: float = Field(..., validation_alias=AliasChoices("cons_conf_idx", "cons.conf.idx"))
    euribor3m: float
    nr_employed: float = Field(..., validation_alias=AliasChoices("nr_employed", "nr.employed"))
    contact_status: str = "Not Contacted"

    @field_validator("job", "marital", "education", "credit_default", "housing", "loan", "contact", "month", "day_of_week", "poutcome")
    @classmethod
    def reject_placeholders(cls, value: str) -> str:
        cleaned = value.strip()
        if cleaned.lower() in PLACEHOLDER_VALUES:
            raise ValueError("Valid categorical value is required (placeholders not accepted).")
        return cleaned


class CustomerUpdate(BaseModel):
    """Schema for partial updates to an existing customer record."""

    age: Optional[int] = Field(default=None, ge=17, le=100)
    job: Optional[str] = None
    marital: Optional[str] = None
    education: Optional[str] = None
    credit_default: Optional[str] = None
    housing: Optional[str] = None
    loan: Optional[str] = None
    contact: Optional[str] = None
    month: Optional[str] = None
    day_of_week: Optional[str] = None
    campaign: Optional[int] = Field(default=None, ge=1)
    pdays: Optional[int] = Field(default=None, ge=0)
    previous: Optional[int] = Field(default=None, ge=0)
    poutcome: Optional[str] = None
    contact_status: Optional[str] = None


class CustomerOut(BaseModel):
    """Customer database record returned by API."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    customer_code: str
    dataset_version_id: Optional[int] = None
    age: int
    job: str
    marital: str
    education: str
    credit_default: str
    housing: str
    loan: str
    contact: str
    month: str
    day_of_week: str
    campaign: int
    pdays: int
    previous: int
    poutcome: str
    emp_var_rate: float
    cons_price_idx: float
    cons_conf_idx: float
    euribor3m: float
    nr_employed: float
    historical_y: Optional[str] = None
    contact_status: str
    created_at: datetime
    updated_at: datetime
    latest_prediction_label: Optional[str] = None
    latest_subscription_probability: Optional[float] = None
    latest_subscription_percentage: Optional[float] = None
    latest_priority_category: Optional[str] = None
    latest_predicted_at: Optional[datetime] = None


class CustomerListResponse(BaseModel):
    status: str = "success"
    total: int
    limit: int
    offset: int
    customers: List[CustomerOut]


class SegmentCount(BaseModel):
    segment: str
    count: int
    percentage: float


class CustomerSegmentsResponse(BaseModel):
    status: str = "success"
    total_customers: int
    by_job: List[SegmentCount]
    by_education: List[SegmentCount]
    by_marital: List[SegmentCount]
    by_contact: List[SegmentCount]
