"""Call Agent Dashboard endpoints (/api/agent/dashboard)."""

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.dependencies import require_permission
from app.database import get_db
from app.models.user import User
from app.services.outreach_service import get_agent_dashboard_db

router = APIRouter(prefix="/api/agent/dashboard", tags=["Call Agent"])


@router.get("", summary="Get Call Agent dashboard KPIs and recent call activities")
def get_dashboard(
    current_user: User = Depends(require_permission("customers.read_assigned")),
    db: Session = Depends(get_db),
):
    return get_agent_dashboard_db(db, agent_id=current_user.id)
