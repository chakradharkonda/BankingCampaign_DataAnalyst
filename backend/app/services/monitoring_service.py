"""System Monitoring service using real DB queries and psutil metrics."""

import platform
import time
from typing import Any, Dict
import psutil
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.database import get_masked_database_url
from app.models.customer import Customer
from app.models.dataset import Dataset
from app.models.governance import ActivityLog
from app.models.ml_model import MLModel
from app.models.prediction import Prediction
from app.models.user import User
from app.services.prediction_service import prediction_service

APP_START_TIME = time.time()


def get_monitoring_health(db: Session) -> Dict[str, Any]:
    """Check backend, database connectivity, and ML model readiness."""
    db_ok = False
    try:
        db.execute(text("SELECT 1"))
        db_ok = True
    except Exception:
        db_ok = False

    return {
        "status": "healthy" if (db_ok and prediction_service.is_loaded) else "degraded",
        "backend_status": "running",
        "database_connected": db_ok,
        "database_url": get_masked_database_url(),
        "model_loaded": prediction_service.is_loaded,
        "model_name": prediction_service.model_name,
        "uptime_seconds": round(time.time() - APP_START_TIME, 2),
    }


def get_monitoring_overview(db: Session) -> Dict[str, Any]:
    """Return real database counts for users, customers, predictions, datasets, and models."""
    active_ds = db.query(Dataset).filter(Dataset.is_active == True).first()  # noqa: E712
    active_model = db.query(MLModel).filter(MLModel.is_active == True).first()  # noqa: E712
    recent_errors = (
        db.query(ActivityLog)
        .filter(ActivityLog.action.in_(["LOGIN_FAILED", "LOGIN_BLOCKED"]))
        .order_by(ActivityLog.id.desc())
        .limit(5)
        .all()
    )

    return {
        "status": "success",
        "total_users": db.query(User).count(),
        "active_users": db.query(User).filter(User.is_active == True).count(),  # noqa: E712
        "total_customers": db.query(Customer).count(),
        "total_predictions": db.query(Prediction).count(),
        "total_datasets": db.query(Dataset).count(),
        "active_dataset": active_ds.name if active_ds else None,
        "active_model": active_model.name if active_model else prediction_service.model_name,
        "recent_security_events": [
            {
                "id": e.id,
                "action": e.action,
                "description": e.description,
                "created_at": e.created_at,
            }
            for e in recent_errors
        ],
    }


def get_monitoring_performance() -> Dict[str, Any]:
    """Return real process and host resource metrics via psutil."""
    proc = psutil.Process()
    mem_info = proc.memory_info()
    vm = psutil.virtual_memory()
    return {
        "status": "success",
        "python_version": platform.python_version(),
        "cpu_percent": psutil.cpu_percent(interval=0.05),
        "process_memory_mb": round(mem_info.rss / (1024 * 1024), 2),
        "system_memory_percent": vm.percent,
        "uptime_seconds": round(time.time() - APP_START_TIME, 2),
    }
