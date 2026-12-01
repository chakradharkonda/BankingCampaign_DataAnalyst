"""Pydantic schemas for Call Agent modules and Customer Assignment Management."""

from datetime import datetime
from typing import Dict, List, Literal, Optional
from pydantic import BaseModel, Field

VALID_CONTACT_STATUSES = Literal[
    "Not Contacted",
    "Contacted",
    "Interested",
    "Not Interested",
    "Follow-up Required",
    "Subscribed",
]

VALID_CALL_OUTCOMES = Literal[
    "Interested",
    "Not Interested",
    "Requested Callback",
    "No Response",
    "Successfully Subscribed",
]


# --- Assignments (Analyst / Admin) ---
class AssignmentCreate(BaseModel):
    customer_id: int
    agent_id: int


class AssignmentReassign(BaseModel):
    new_agent_id: int


class AssignmentOut(BaseModel):
    id: int
    customer_id: int
    customer_code: Optional[str] = None
    agent_id: int
    agent_name: Optional[str] = None
    assigned_by: Optional[int] = None
    status: str
    priority_at_assignment: Optional[str] = None
    assigned_at: datetime
    updated_at: datetime


class AssignmentListResponse(BaseModel):
    status: str = "success"
    total: int
    limit: int
    offset: int
    assignments: List[AssignmentOut]


class AgentWorkloadOut(BaseModel):
    agent_id: int
    full_name: str
    email: str
    active_assignments: int


# --- Call Agent Calls & Follow-ups ---
class CallRecordCreate(BaseModel):
    customer_id: int
    contact_status: VALID_CONTACT_STATUSES
    call_outcome: VALID_CALL_OUTCOMES
    notes: Optional[str] = Field(default=None, max_length=2000)
    follow_up_date: Optional[datetime] = None


class CallNoteUpdate(BaseModel):
    contact_status: Optional[VALID_CONTACT_STATUSES] = None
    call_outcome: Optional[VALID_CALL_OUTCOMES] = None
    notes: Optional[str] = Field(default=None, max_length=2000)
    follow_up_date: Optional[datetime] = None


class FollowUpUpdate(BaseModel):
    contact_status: Optional[VALID_CONTACT_STATUSES] = None
    follow_up_date: Optional[datetime] = None
    mark_completed: bool = False


class CallNoteOut(BaseModel):
    id: int
    customer_id: int
    customer_code: Optional[str] = None
    agent_id: int
    assignment_id: Optional[int] = None
    contact_status: str
    call_outcome: str
    notes: Optional[str] = None
    follow_up_date: Optional[datetime] = None
    created_at: datetime
    updated_at: datetime


class AssignedCustomerSummary(BaseModel):
    assignment_id: int
    assignment_status: str
    customer_id: int
    customer_code: str
    age: int
    job: str
    education: str
    contact: str
    contact_status: str
    subscription_probability: Optional[float] = None
    subscription_percentage: Optional[float] = None
    priority_category: Optional[str] = None
    assigned_at: datetime


class AssignedCustomerListResponse(BaseModel):
    status: str = "success"
    total: int
    limit: int
    offset: int
    customers: List[AssignedCustomerSummary]


class AssignedCustomerDetailResponse(BaseModel):
    status: str = "success"
    customer: Dict
    latest_prediction: Optional[Dict] = None
    call_history: List[CallNoteOut]
