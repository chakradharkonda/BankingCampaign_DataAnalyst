"""Main FastAPI application entry point for BankReach AI."""

from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from app.config import (
    API_DESCRIPTION,
    API_TITLE,
    API_VERSION,
    CORS_ORIGINS,
    HIGH_PRIORITY_THRESHOLD,
    MEDIUM_PRIORITY_THRESHOLD,
    PREDICTION_THRESHOLD,
    PROJECT_ROOT,
)
from app.database import SessionLocal, get_masked_database_url
from app.routers.activity_logs import router as activity_logs_router
from app.routers.agent_calls import router as agent_calls_router
from app.routers.agent_customers import router as agent_customers_router
from app.routers.agent_dashboard import router as agent_dashboard_router
from app.routers.agent_followups import router as agent_followups_router
from app.routers.analytics import router as db_analytics_router
from app.routers.assignments import router as assignments_router
from app.routers.auth import router as auth_router
from app.routers.backups import router as backups_router
from app.routers.customers import router as db_customers_router
from app.routers.datasets import router as datasets_router
from app.routers.models import router as models_router
from app.routers.monitoring import router as monitoring_router
from app.routers.predictions import router as db_predictions_router
from app.routers.prioritization import router as prioritization_router
from app.routers.reports import router as reports_router
from app.routers.roles import router as roles_router
from app.routers.users import router as users_router
from app.routes.analytics import router as analytics_router
from app.routes.customers import router as customers_router
from app.routes.prediction import router as prediction_router
from app.seed import seed_roles_and_permissions
from app.services.customer_service import customer_service
from app.services.prediction_service import prediction_service
from app.utils.errors import register_exception_handlers

OPENAPI_TAGS = [
    {"name": "General", "description": "Welcome and system health endpoints."},
    {"name": "Authentication", "description": "JWT registration, login, token validation, logout, and RBAC checks."},
    {"name": "Datasets", "description": "CSV dataset upload, validation, inspection, preview, and versioning."},
    {"name": "Customers", "description": "Database-backed customer exploration, filtering, and CRUD."},
    {"name": "Predictions", "description": "Tuned Random Forest single/batch predictions and history."},
    {"name": "Prioritization", "description": "Probability-ranked contact prioritization and CSV export."},
    {"name": "Assignments", "description": "Assign and reassign prioritized customers to Call Agents."},
    {"name": "Call Agent", "description": "Call Agent dashboard, assigned customers, call outcomes, and follow-ups."},
    {"name": "Users", "description": "System Administrator user management."},
    {"name": "Roles", "description": "Role and permission management (RBAC)."},
    {"name": "Models", "description": "ML model registry and version management."},
    {"name": "Monitoring", "description": "Backend health, database, and psutil resource monitoring."},
    {"name": "Activity Logs", "description": "Immutable system audit log queries."},
    {"name": "Backups", "description": "Database backup, integrity verification, restore, and system settings."},
    {"name": "Prediction", "description": "Legacy stateless prediction endpoints."},
    {"name": "Analytics", "description": "Campaign analytics and contact prioritization."},
    {"name": "Reports", "description": "Role-based campaign reports and CSV/PDF exports."},
]


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Load ML model, campaign dataset, and idempotently seed RBAC roles/permissions."""
    prediction_service.load_model()
    customer_service.load_data()

    db = SessionLocal()
    try:
        seed_roles_and_permissions(db)
    except Exception as exc:
        # Allows app startup diagnostics even before migrations are run on a fresh DB
        print(f"Warning: RBAC seed skipped at startup ({exc})")
    finally:
        db.close()

    print(f"Model loaded: {prediction_service.model_name} ({len(prediction_service.feature_columns)} features)")
    yield


app = FastAPI(
    title=API_TITLE,
    description=API_DESCRIPTION,
    version=API_VERSION,
    openapi_tags=OPENAPI_TAGS,
    lifespan=lifespan,
)

# Configure CORS securely
app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS,
    allow_credentials=False,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type"],
)

# Global error handlers
register_exception_handlers(app)

# Register routers
app.include_router(auth_router)
app.include_router(users_router)
app.include_router(roles_router)
app.include_router(datasets_router)
app.include_router(models_router)
app.include_router(db_customers_router)
app.include_router(db_predictions_router)
app.include_router(prioritization_router)
app.include_router(assignments_router)
app.include_router(agent_dashboard_router)
app.include_router(agent_customers_router)
app.include_router(agent_calls_router)
app.include_router(agent_followups_router)
app.include_router(monitoring_router)
app.include_router(activity_logs_router)
app.include_router(backups_router)
app.include_router(db_analytics_router)
app.include_router(reports_router)
app.include_router(prediction_router)
app.include_router(customers_router)
app.include_router(analytics_router)

FRONTEND_DIR = PROJECT_ROOT / "frontend"
if FRONTEND_DIR.exists():
    app.mount("/ui", StaticFiles(directory=str(FRONTEND_DIR), html=True), name="frontend")


@app.get("/", tags=["General"], summary="Backend welcome message")
def home():
    """Root endpoint returning API metadata and active configuration."""
    return {
        "message": "Welcome to BankReach AI — Banking Campaign Response Prediction & Contact Prioritization API",
        "status": "running",
        "model": prediction_service.model_name,
        "docs_url": "/docs",
        "thresholds": {
            "prediction": PREDICTION_THRESHOLD,
            "high_priority_min": HIGH_PRIORITY_THRESHOLD,
            "medium_priority_min": MEDIUM_PRIORITY_THRESHOLD,
        },
    }


@app.get("/health", tags=["General"], summary="Backend health status")
def health():
    """Health check reporting model, dataset, and database configuration readiness."""
    return {
        "status": "healthy" if prediction_service.is_loaded else "degraded",
        "model_loaded": prediction_service.is_loaded,
        "model_name": prediction_service.model_name,
        "feature_count": len(prediction_service.feature_columns),
        "dataset_loaded": customer_service._loaded,
        "database_url": get_masked_database_url(),
    }
