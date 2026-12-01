"""Pydantic schemas for Authentication, Registration, and RBAC responses."""

from datetime import datetime
from typing import List, Literal, Optional
from pydantic import BaseModel, EmailStr, Field


class LoginRequest(BaseModel):
    """JSON login payload."""

    email: EmailStr
    password: str = Field(..., min_length=1)


class RegisterRequest(BaseModel):
    """Public registration payload (restricted to non-admin roles)."""

    full_name: str = Field(..., min_length=2, max_length=120)
    email: EmailStr
    password: str = Field(..., min_length=8, max_length=128)
    role_name: str = Field(
        default="Data Analyst",
        description="Allowed self-registration roles: 'Data Analyst' or 'Call Agent'.",
    )


class UserProfile(BaseModel):
    """Authenticated user profile returned to frontend (never exposes password hash)."""

    id: int
    full_name: str
    email: EmailStr
    role: str
    permissions: List[str]
    is_active: bool
    last_login: Optional[datetime] = None


class TokenResponse(BaseModel):
    """JWT access token response."""

    status: str = "success"
    access_token: str
    token_type: str = "bearer"
    expires_in_minutes: int
    user: UserProfile


class LogoutResponse(BaseModel):
    """Logout confirmation response."""

    status: str = "success"
    message: str


class DemoSessionRequest(BaseModel):
    """Request a role-scoped demo JWT session when DEMO_MODE=true."""

    role_name: Literal["Data Analyst", "System Administrator", "Call Agent"] = "Data Analyst"


class AuthModeResponse(BaseModel):
    """Public auth configuration telling the UI whether controlled demo mode is active."""

    demo_mode: bool
    default_role: str = "Data Analyst"
    available_demo_roles: List[str] = ["Data Analyst", "System Administrator", "Call Agent"]
