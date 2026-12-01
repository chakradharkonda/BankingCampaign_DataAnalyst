"""Centralized configuration for the BankReach AI FastAPI backend."""

import os
from pathlib import Path
from dotenv import load_dotenv

# Base directories
APP_DIR = Path(__file__).resolve().parent
BACKEND_DIR = APP_DIR.parent
PROJECT_ROOT = BACKEND_DIR.parent
SAVED_MODELS_DIR = BACKEND_DIR / "saved_models"
DATA_DIR = BACKEND_DIR / "data"

load_dotenv(PROJECT_ROOT / ".env", override=False)


def _resolve_artifact(filename: str) -> Path:
    """Prefer backend/saved_models/<filename>, falling back to project root."""
    candidate = SAVED_MODELS_DIR / filename
    if candidate.exists():
        return candidate
    return PROJECT_ROOT / filename


# ML artifact paths (reuses existing trained model without duplication)
MODEL_PATH = _resolve_artifact("bankreach_random_forest_model.joblib")
FEATURE_COLUMNS_PATH = _resolve_artifact("feature_columns.json")

# Dataset and customer store paths
DATASET_PATH = PROJECT_ROOT / "bank-additional-full.csv"
CUSTOMERS_STORE_PATH = DATA_DIR / "custom_customers.json"

# API metadata
API_TITLE = "BankReach AI — Banking Campaign Prediction & Prioritization API"
API_DESCRIPTION = (
    "FastAPI backend for predicting bank term deposit subscriptions and "
    "prioritizing customer outreach using a Tuned Random Forest model."
)
API_VERSION = "1.0.0"

# Configurable classification & contact prioritization thresholds
PREDICTION_THRESHOLD = float(os.getenv("PREDICTION_THRESHOLD", "0.50"))
HIGH_PRIORITY_THRESHOLD = float(os.getenv("HIGH_PRIORITY_THRESHOLD", "0.70"))
MEDIUM_PRIORITY_THRESHOLD = float(os.getenv("MEDIUM_PRIORITY_THRESHOLD", "0.40"))

# Default analytics sample size for batch scoring (keeps startup/analytics fast)
ANALYTICS_SAMPLE_SIZE = int(os.getenv("ANALYTICS_SAMPLE_SIZE", "2000"))


def is_demo_mode_enabled() -> bool:
    """Return True only when controlled academic demo-session mode is explicitly enabled."""
    return os.getenv("DEMO_MODE", "false").strip().lower() in {"1", "true", "yes"}

# CORS configuration
CORS_ORIGINS = [
    origin.strip()
    for origin in os.getenv(
        "CORS_ORIGINS",
        "http://localhost:3000,http://localhost:5173,http://127.0.0.1:5500,http://127.0.0.1:8000,*"
    ).split(",")
    if origin.strip()
]
