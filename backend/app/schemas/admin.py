"""Pydantic schemas for System Administrator modules (Users, Roles, Models, Monitoring, Logs, Backups)."""

from datetime import datetime
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, EmailStr, Field


# --- User Management ---
class AdminUserCreate(BaseModel):
    full_name: str = Field(..., min_length=2, max_length=120)
    email: EmailStr
    password: str = Field(..., min_length=8, max_length=128)
    role_id: int
    is_active: bool = True


class AdminUserUpdate(BaseModel):
    full_name: Optional[str] = Field(default=None, min_length=2, max_length=120)
    email: Optional[EmailStr] = None
    role_id: Optional[int] = None


class UserStatusUpdate(BaseModel):
    is_active: bool


class UserPasswordReset(BaseModel):
    new_password: str = Field(..., min_length=8, max_length=128)


class AdminUserOut(BaseModel):
    id: int
    full_name: str
    email: EmailStr
    role_id: int
    role_name: str
    is_active: bool
    last_login: Optional[datetime] = None
    created_at: datetime
    updated_at: datetime


class AdminUserListResponse(BaseModel):
    status: str = "success"
    total: int
    limit: int
    offset: int
    users: List[AdminUserOut]


# --- Role & Permission Management ---
class PermissionOut(BaseModel):
    id: int
    code: str
    module: str
    description: Optional[str] = None


class RoleOut(BaseModel):
    id: int
    name: str
    description: Optional[str] = None
    is_system_role: bool
    permissions: List[str]


class RolePermissionsUpdate(BaseModel):
    permission_codes: List[str]


# --- ML Model Management ---
class ModelVersionOut(BaseModel):
    id: int
    ml_model_id: int
    version_tag: str
    feature_count: int
    accuracy: Optional[float] = None
    precision_score: Optional[float] = None
    recall_score: Optional[float] = None
    f1_score: Optional[float] = None
    roc_auc: Optional[float] = None
    status: str
    notes: Optional[str] = None
    uploaded_by: Optional[int] = None
    created_at: datetime


class MLModelOut(BaseModel):
    id: int
    name: str
    algorithm: str
    description: Optional[str] = None
    active_version_id: Optional[int] = None
    is_active: bool
    created_at: datetime
    versions: List[ModelVersionOut] = []


class ModelVersionStatusUpdate(BaseModel):
    status: str = Field(..., pattern="^(active|inactive|archived)$")


# --- Activity Logs ---
class ActivityLogOut(BaseModel):
    id: int
    user_id: Optional[int] = None
    user_email: Optional[str] = None
    action: str
    module: str
    description: str
    ip_address: Optional[str] = None
    created_at: datetime


class ActivityLogListResponse(BaseModel):
    status: str = "success"
    total: int
    limit: int
    offset: int
    logs: List[ActivityLogOut]


# --- Backups & Settings ---
class BackupOut(BaseModel):
    id: int
    backup_name: str
    file_size_bytes: int
    backup_type: str
    status: str
    checksum: Optional[str] = None
    created_by: Optional[int] = None
    created_at: datetime
    restored_at: Optional[datetime] = None


class BackupRestoreRequest(BaseModel):
    confirm: bool = Field(..., description="Must be true to confirm database restoration.")


class SystemSettingUpdate(BaseModel):
    setting_value: str
