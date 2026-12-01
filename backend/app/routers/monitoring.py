"""System Monitoring endpoints (/api/monitoring/*)."""

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.dependencies import require_permission
from app.database import get_db
from app.models.user import User
from app.services.monitoring_service import (
    get_monitoring_health,
    get_monitoring_overview,
    get_monitoring_performance,
)

router = APIRouter(prefix="/api/monitoring", tags=["Monitoring"])


@router.get("/health", summary="Backend, database, and ML model health")
def monitoring_health(
    current_user: User = Depends(require_permission("monitoring.read")),
    db: Session = Depends(get_db),
):
    return get_monitoring_health(db)


@router.get("/overview", summary="Live database entity counts and security events")
def monitoring_overview(
    current_user: User = Depends(require_permission("monitoring.read")),
    db: Session = Depends(get_db),
):
    return get_monitoring_overview(db)


@router.get("/performance", summary="CPU, memory, and process uptime metrics")
def monitoring_performance(
    current_user: User = Depends(require_permission("monitoring.read")),
):
    return get_monitoring_performance()
