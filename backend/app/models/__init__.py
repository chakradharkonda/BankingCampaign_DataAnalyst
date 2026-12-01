"""Exports all 15 SQLAlchemy ORM models for Alembic metadata discovery."""

from app.models.customer import Customer
from app.models.dataset import Dataset, DatasetVersion
from app.models.governance import ActivityLog, Backup, SystemSetting
from app.models.ml_model import MLModel, ModelVersion
from app.models.outreach import CallNote, CustomerAssignment
from app.models.prediction import Prediction
from app.models.role import Permission, Role, RolePermission
from app.models.user import User

__all__ = [
    "User",
    "Role",
    "Permission",
    "RolePermission",
    "Dataset",
    "DatasetVersion",
    "MLModel",
    "ModelVersion",
    "Customer",
    "Prediction",
    "CustomerAssignment",
    "CallNote",
    "ActivityLog",
    "Backup",
    "SystemSetting",
]
