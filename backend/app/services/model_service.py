"""System Administrator ML Model & Version Management service."""

import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional
import joblib
from sqlalchemy.orm import Session, joinedload

from app.config import BACKEND_DIR
from app.models.ml_model import MLModel, ModelVersion
from app.services.activity_service import log_activity

MODEL_STORAGE_DIR = BACKEND_DIR / "storage" / "models"


def _serialize_version(v: ModelVersion) -> Dict[str, Any]:
    return {
        "id": v.id,
        "ml_model_id": v.ml_model_id,
        "version_tag": v.version_tag,
        "feature_count": v.feature_count,
        "accuracy": v.accuracy,
        "precision_score": v.precision_score,
        "recall_score": v.recall_score,
        "f1_score": v.f1_score,
        "roc_auc": v.roc_auc,
        "status": v.status,
        "notes": v.notes,
        "uploaded_by": v.uploaded_by,
        "created_at": v.created_at,
    }


def list_models_db(db: Session) -> List[Dict[str, Any]]:
    """Return all registered ML models and their versions."""
    models = db.query(MLModel).options(joinedload(MLModel.versions)).order_by(MLModel.id.asc()).all()
    return [
        {
            "id": m.id,
            "name": m.name,
            "algorithm": m.algorithm,
            "description": m.description,
            "active_version_id": m.active_version_id,
            "is_active": m.is_active,
            "created_at": m.created_at,
            "versions": [
                _serialize_version(v)
                for v in sorted(m.versions, key=lambda x: x.id, reverse=True)
            ],
        }
        for m in models
    ]


def register_model_version(
    db: Session,
    model_id: int,
    version_tag: str,
    filename: str,
    content: bytes,
    notes: Optional[str],
    accuracy: Optional[float],
    precision_score: Optional[float],
    recall_score: Optional[float],
    f1_score: Optional[float],
    roc_auc: Optional[float],
    activate: bool,
    admin_id: int,
) -> Dict[str, Any]:
    """Validate an uploaded .joblib model bundle before registering and optionally activating."""
    ml_model = db.query(MLModel).filter(MLModel.id == model_id).first()
    if not ml_model:
        raise LookupError("ML model not found.")

    if Path(filename).suffix.lower() != ".joblib":
        raise ValueError("Only .joblib model bundles are accepted.")
    if not content:
        raise ValueError("Uploaded model file is empty.")

    dup = (
        db.query(ModelVersion)
        .filter(ModelVersion.ml_model_id == model_id, ModelVersion.version_tag == version_tag.strip())
        .first()
    )
    if dup:
        raise ValueError(f"Version tag '{version_tag}' already exists for this model.")

    MODEL_STORAGE_DIR.mkdir(parents=True, exist_ok=True)
    stored_path = MODEL_STORAGE_DIR / f"{uuid.uuid4().hex[:12]}_{Path(filename).name}"
    stored_path.write_bytes(content)

    # Validate bundle structure before registering
    try:
        bundle = joblib.load(stored_path)
        if not isinstance(bundle, dict) or "model" not in bundle or "feature_columns" not in bundle:
            raise ValueError("Invalid bundle: must contain 'model' and 'feature_columns'.")
        estimator = bundle["model"]
        if not hasattr(estimator, "predict_proba"):
            raise ValueError("Model estimator must implement predict_proba().")
        feature_count = len(bundle["feature_columns"])
    except Exception:
        stored_path.unlink(missing_ok=True)
        raise

    if activate:
        db.query(ModelVersion).filter(
            ModelVersion.ml_model_id == model_id,
            ModelVersion.status == "active",
        ).update({"status": "archived"})

    try:
        rel_path = str(stored_path.relative_to(BACKEND_DIR))
    except ValueError:
        rel_path = str(stored_path)

    mv = ModelVersion(
        ml_model_id=model_id,
        version_tag=version_tag.strip(),
        file_path=rel_path,
        feature_count=feature_count,
        accuracy=accuracy,
        precision_score=precision_score,
        recall_score=recall_score,
        f1_score=f1_score,
        roc_auc=roc_auc,
        status="active" if activate else "inactive",
        notes=notes,
        uploaded_by=admin_id,
    )
    db.add(mv)
    db.flush()
    if activate:
        ml_model.active_version_id = mv.id
    db.commit()
    db.refresh(mv)

    log_activity(
        db,
        user_id=admin_id,
        action="MODEL_VERSION_UPLOAD",
        module="models",
        description=f"Registered model '{ml_model.name}' version '{mv.version_tag}' (activate={activate}).",
    )
    return _serialize_version(mv)


def activate_model_version(
    db: Session,
    model_id: int,
    version_id: int,
    admin_id: int,
) -> Optional[Dict[str, Any]]:
    """Activate a validated model version."""
    ml_model = db.query(MLModel).filter(MLModel.id == model_id).first()
    if not ml_model:
        return None
    mv = (
        db.query(ModelVersion)
        .filter(ModelVersion.id == version_id, ModelVersion.ml_model_id == model_id)
        .first()
    )
    if not mv:
        return None

    db.query(ModelVersion).filter(ModelVersion.ml_model_id == model_id).update({"status": "archived"})
    mv.status = "active"
    ml_model.active_version_id = mv.id
    db.commit()
    db.refresh(mv)

    log_activity(
        db,
        user_id=admin_id,
        action="MODEL_VERSION_ACTIVATE",
        module="models",
        description=f"Activated model '{ml_model.name}' version '{mv.version_tag}'.",
    )
    return _serialize_version(mv)


def update_model_version_status(
    db: Session,
    model_id: int,
    version_id: int,
    new_status: str,
    admin_id: int,
) -> Optional[Dict[str, Any]]:
    """Update a model version's status ('active', 'inactive', or 'archived')."""
    if new_status == "active":
        return activate_model_version(db, model_id, version_id, admin_id=admin_id)

    ml_model = db.query(MLModel).filter(MLModel.id == model_id).first()
    if not ml_model:
        return None
    mv = (
        db.query(ModelVersion)
        .filter(ModelVersion.id == version_id, ModelVersion.ml_model_id == model_id)
        .first()
    )
    if not mv:
        return None

    if ml_model.active_version_id == mv.id:
        other_active = (
            db.query(ModelVersion)
            .filter(
                ModelVersion.ml_model_id == model_id,
                ModelVersion.id != mv.id,
                ModelVersion.status == "active",
            )
            .first()
        )
        if not other_active:
            raise ValueError("Cannot deactivate the only active version of an active ML model.")
        ml_model.active_version_id = other_active.id

    mv.status = new_status
    db.commit()
    db.refresh(mv)
    log_activity(
        db,
        user_id=admin_id,
        action="MODEL_VERSION_STATUS",
        module="models",
        description=f"Set model '{ml_model.name}' version '{mv.version_tag}' status to '{new_status}'.",
    )
    return _serialize_version(mv)
