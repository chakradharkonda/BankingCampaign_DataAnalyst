"""Pydantic request and response schemas for BankReach AI."""

from typing import Any, Dict, List, Optional
from pydantic import AliasChoices, BaseModel, ConfigDict, Field, field_validator


PLACEHOLDER_VALUES = {"string", "none", "null", "undefined", ""}


class CustomerInput(BaseModel):
    """Input schema for a bank customer record (excluding duration & target y)."""

    model_config = ConfigDict(populate_by_name=True)

    customer_id: Optional[str] = Field(
        default=None,
        description="Optional customer identifier (e.g., CUST-00001)."
    )

    # Demographic & financial attributes
    age: int = Field(..., description="Customer age (17 to 100).")
    job: str = Field(..., description="Type of job (e.g., admin., technician, blue-collar).")
    marital: str = Field(..., description="Marital status (married, single, divorced, unknown).")
    education: str = Field(..., description="Education level (e.g., university.degree, high.school).")
    default: str = Field(..., description="Has credit in default? (no, yes, unknown).")
    housing: str = Field(..., description="Has housing loan? (yes, no, unknown).")
    loan: str = Field(..., description="Has personal loan? (yes, no, unknown).")

    # Campaign contact attributes
    contact: str = Field(..., description="Contact communication type (cellular, telephone).")
    month: str = Field(..., description="Last contact month of year (jan..dec).")
    day_of_week: str = Field(..., description="Last contact day of the week (mon..fri).")
    campaign: int = Field(..., ge=1, description="Number of contacts performed during this campaign.")
    pdays: int = Field(..., ge=0, description="Days since client was last contacted (999 = never).")
    previous: int = Field(..., ge=0, description="Number of contacts performed before this campaign.")
    poutcome: str = Field(..., description="Outcome of previous marketing campaign (failure, nonexistent, success).")

    # Macroeconomic indicators (supports both snake_case and dataset dot-notation)
    emp_var_rate: float = Field(
        ...,
        validation_alias=AliasChoices("emp_var_rate", "emp.var.rate"),
        description="Employment variation rate (quarterly indicator)."
    )
    cons_price_idx: float = Field(
        ...,
        validation_alias=AliasChoices("cons_price_idx", "cons.price.idx"),
        description="Consumer price index (monthly indicator)."
    )
    cons_conf_idx: float = Field(
        ...,
        validation_alias=AliasChoices("cons_conf_idx", "cons.conf.idx"),
        description="Consumer confidence index (monthly indicator)."
    )
    euribor3m: float = Field(
        ...,
        description="Euribor 3-month rate (daily indicator)."
    )
    nr_employed: float = Field(
        ...,
        validation_alias=AliasChoices("nr_employed", "nr.employed"),
        description="Number of employees (quarterly indicator)."
    )

    @field_validator("age")
    @classmethod
    def validate_age(cls, value: int) -> int:
        if value < 17 or value > 100:
            raise ValueError("Enter a valid customer age between 17 and 100.")
        return value

    @field_validator(
        "job", "marital", "education", "default", "housing", "loan",
        "contact", "month", "day_of_week", "poutcome"
    )
    @classmethod
    def validate_categorical_fields(cls, value: str) -> str:
        cleaned = value.strip()
        if cleaned.lower() in PLACEHOLDER_VALUES:
            raise ValueError(
                "Valid categorical information is required. Placeholder values are not accepted."
            )
        return cleaned


class BatchPredictionRequest(BaseModel):
    """Request schema for batch customer predictions."""

    customers: List[CustomerInput] = Field(
        ...,
        min_length=1,
        max_length=1000,
        description="List of customer records to score (1 to 1000 per request)."
    )


class PredictionResponse(BaseModel):
    """Response schema for a single customer prediction."""

    status: str
    customer_id: Optional[str] = None
    prediction: int
    result: str
    subscription_probability: float
    subscription_percentage: float
    priority_category: str
    threshold_used: float
    model_name: str


class BatchPredictionResponse(BaseModel):
    """Response schema for batch customer predictions."""

    status: str
    total_customers: int
    likely_subscribers: int
    high_priority_count: int
    medium_priority_count: int
    low_priority_count: int
    predictions: List[PredictionResponse]


class CustomerRecord(CustomerInput):
    """Stored customer record with assigned customer_id and source."""

    customer_id: str
    source: str = "dataset"


class CustomerListResponse(BaseModel):
    """Paginated customer list response."""

    status: str
    total: int
    limit: int
    offset: int
    customers: List[Dict[str, Any]]


class CustomerDeleteResponse(BaseModel):
    """Response after deleting a customer."""

    status: str
    customer_id: str
    message: str


class AnalyticsOverviewResponse(BaseModel):
    """Overall campaign statistics from the dataset."""

    status: str
    total_records: int
    unique_records: int
    actual_subscribers: int
    overall_subscription_rate_percent: float
    average_age: float
    average_campaign_contacts: float
    priority_thresholds: Dict[str, float]


class AnalyticsPredictionsResponse(BaseModel):
    """Model prediction distribution statistics on campaign records."""

    status: str
    sample_size: int
    model_name: str
    prediction_threshold: float
    predicted_subscribers: int
    predicted_subscription_rate_percent: float
    average_probability: float
    priority_distribution: Dict[str, int]


class SegmentStat(BaseModel):
    """Subscription statistics for a single segment value."""

    segment: str
    total_customers: int
    subscribers: int
    subscription_rate_percent: float


class AnalyticsSegmentsResponse(BaseModel):
    """Customer segmentation statistics."""

    status: str
    by_job: List[SegmentStat]
    by_education: List[SegmentStat]
    by_contact: List[SegmentStat]
    by_poutcome: List[SegmentStat]


class PrioritizedCustomer(BaseModel):
    """Ranked customer entry for campaign call prioritization."""

    priority_rank: int
    customer_id: str
    age: int
    job: str
    contact: str
    poutcome: str
    subscription_probability: float
    subscription_percentage: float
    priority_category: str


class ContactPriorityResponse(BaseModel):
    """Ranked contact prioritization list."""

    status: str
    total_evaluated: int
    returned_count: int
    priority_thresholds: Dict[str, float]
    prioritized_customers: List[PrioritizedCustomer]
