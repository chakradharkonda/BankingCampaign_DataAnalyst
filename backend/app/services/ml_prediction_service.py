"""Database-integrated ML Prediction service using the preserved Tuned Random Forest."""

import uuid
from typing import Any, Dict, List, Optional, Tuple
from sqlalchemy import exists
from sqlalchemy.orm import Session, joinedload

from app.config import (
    HIGH_PRIORITY_THRESHOLD,
    MEDIUM_PRIORITY_THRESHOLD,
    PREDICTION_THRESHOLD,
)
from app.models.customer import Customer
from app.models.governance import SystemSetting
from app.models.ml_model import MLModel, ModelVersion
from app.models.prediction import Prediction
from app.schemas.prediction import BatchPredictionRequest, SinglePredictionRequest
from app.services.activity_service import log_activity
from app.services.customer_service_db import create_customer_db
from app.services.prediction_service import prediction_service
from app.utils.preprocessing import prepare_features_dataframe


def get_configurable_thresholds(db: Session) -> Dict[str, float]:
    """Load configurable classification and priority thresholds from system_settings."""
    settings = {
        s.setting_key: s.setting_value
        for s in db.query(SystemSetting).filter(
            SystemSetting.setting_key.in_(
                ["prediction_threshold", "high_priority_threshold", "medium_priority_threshold"]
            )
        ).all()
    }
    return {
        "prediction_threshold": float(settings.get("prediction_threshold", PREDICTION_THRESHOLD)),
        "high_priority_min": float(settings.get("high_priority_threshold", HIGH_PRIORITY_THRESHOLD)),
        "medium_priority_min": float(settings.get("medium_priority_threshold", MEDIUM_PRIORITY_THRESHOLD)),
    }


def classify_priority(probability: float, high_min: float, medium_min: float) -> str:
    """Categorize subscription probability into High, Medium, or Low Priority."""
    if probability >= high_min:
        return "High Priority"
    if probability >= medium_min:
        return "Medium Priority"
    return "Low Priority"


def _customer_to_ml_dict(customer: Customer) -> Dict[str, Any]:
    """Convert Customer ORM row to raw feature dict (excluding historical_y & duration)."""
    return {
        "age": customer.age,
        "job": customer.job,
        "marital": customer.marital,
        "education": customer.education,
        "default": customer.credit_default,
        "housing": customer.housing,
        "loan": customer.loan,
        "contact": customer.contact,
        "month": customer.month,
        "day_of_week": customer.day_of_week,
        "campaign": customer.campaign,
        "pdays": customer.pdays,
        "previous": customer.previous,
        "poutcome": customer.poutcome,
        "emp.var.rate": customer.emp_var_rate,
        "cons.price.idx": customer.cons_price_idx,
        "cons.conf.idx": customer.cons_conf_idx,
        "euribor3m": customer.euribor3m,
        "nr.employed": customer.nr_employed,
    }


def _get_active_model_version(db: Session) -> Tuple[Optional[ModelVersion], str]:
    """Retrieve the active ModelVersion from MySQL (or fallback label)."""
    active_model = db.query(MLModel).filter(MLModel.is_active == True).first()  # noqa: E712
    if active_model and active_model.active_version_id:
        mv = db.query(ModelVersion).filter(ModelVersion.id == active_model.active_version_id).first()
        if mv:
            return mv, f"{active_model.name} ({mv.version_tag})"
    return None, prediction_service.model_name


def _serialize_prediction(pred: Prediction, model_version_label: str) -> Dict[str, Any]:
    return {
        "id": pred.id,
        "customer_id": pred.customer_id,
        "customer_code": pred.customer.customer_code if pred.customer else None,
        "model_version_id": pred.model_version_id,
        "model_version": model_version_label,
        "predicted_by": pred.predicted_by,
        "batch_id": pred.batch_id,
        "predicted_class": pred.predicted_class,
        "predicted_label": pred.predicted_label,
        "subscription_probability": pred.subscription_probability,
        "subscription_percentage": pred.subscription_percentage,
        "priority_category": pred.priority_category,
        "threshold_used": pred.threshold_used,
        "created_at": pred.created_at,
    }


def predict_single_db(
    db: Session,
    request: SinglePredictionRequest,
    user_id: int,
) -> Dict[str, Any]:
    """Score one customer using the startup-cached Random Forest and persist in MySQL."""
    if not prediction_service.is_loaded or prediction_service.model is None:
        raise RuntimeError("ML model is not loaded.")

    if request.customer_id is not None:
        customer = db.query(Customer).filter(Customer.id == request.customer_id).first()
        if not customer:
            raise LookupError(f"Customer with id={request.customer_id} not found.")
    elif request.customer_data is not None:
        customer = create_customer_db(db, request.customer_data, user_id=user_id)
    else:
        raise ValueError("Provide either 'customer_id' or 'customer_data'.")

    thresholds = get_configurable_thresholds(db)
    features_df = prepare_features_dataframe(
        [_customer_to_ml_dict(customer)],
        prediction_service.feature_columns,
    )
    prob = float(prediction_service.model.predict_proba(features_df)[0][1])
    pred_class = int(prob >= thresholds["prediction_threshold"])
    pred_label = "Likely to Subscribe" if pred_class == 1 else "Unlikely to Subscribe"
    priority = classify_priority(
        prob,
        high_min=thresholds["high_priority_min"],
        medium_min=thresholds["medium_priority_min"],
    )

    mv, mv_label = _get_active_model_version(db)
    pred = Prediction(
        customer_id=customer.id,
        model_version_id=mv.id if mv else None,
        predicted_by=user_id,
        predicted_class=pred_class,
        predicted_label=pred_label,
        subscription_probability=round(prob, 4),
        subscription_percentage=round(prob * 100, 2),
        priority_category=priority,
        threshold_used=thresholds["prediction_threshold"],
    )
    db.add(pred)
    db.commit()
    db.refresh(pred)

    log_activity(
        db,
        user_id=user_id,
        action="PREDICT_SINGLE",
        module="predictions",
        description=f"Predicted {pred_label} ({pred.subscription_percentage}%, {priority}) for {customer.customer_code}.",
    )
    return _serialize_prediction(pred, mv_label)


def predict_batch_db(
    db: Session,
    request: BatchPredictionRequest,
    user_id: int,
) -> Dict[str, Any]:
    """Score a batch of customers in one vectorized predict_proba call and persist all rows."""
    if not prediction_service.is_loaded or prediction_service.model is None:
        raise RuntimeError("ML model is not loaded.")

    customers: List[Customer] = []
    if request.customer_ids:
        customers = db.query(Customer).filter(Customer.id.in_(request.customer_ids)).all()
        if not customers:
            raise LookupError("No matching customers found for provided customer_ids.")
    elif request.dataset_version_id is not None or request.dataset_id is not None:
        from app.models.dataset import DatasetVersion

        q = db.query(Customer)
        if request.dataset_version_id is not None:
            q = q.filter(Customer.dataset_version_id == request.dataset_version_id)
        elif request.dataset_id is not None:
            ver_ids = [
                r[0]
                for r in db.query(DatasetVersion.id)
                .filter(DatasetVersion.dataset_id == request.dataset_id)
                .all()
            ]
            if not ver_ids:
                raise LookupError(f"No dataset versions found for dataset_id={request.dataset_id}.")
            q = q.filter(Customer.dataset_version_id.in_(ver_ids))

        if request.only_unscored:
            has_pred = exists().where(Prediction.customer_id == Customer.id)
            q = q.filter(~has_pred)

        customers = q.order_by(Customer.id.asc()).limit(request.limit).all()
        if not customers:
            raise LookupError("No eligible customers found for the selected dataset filters.")
    elif request.customers:
        for payload in request.customers:
            customers.append(create_customer_db(db, payload, user_id=user_id))
    else:
        raise ValueError("Provide 'customer_ids', 'dataset_id'/'dataset_version_id', or 'customers'.")

    thresholds = get_configurable_thresholds(db)
    raw_dicts = [_customer_to_ml_dict(c) for c in customers]
    features_df = prepare_features_dataframe(raw_dicts, prediction_service.feature_columns)
    probabilities = prediction_service.model.predict_proba(features_df)[:, 1]

    mv, mv_label = _get_active_model_version(db)
    batch_id = f"BATCH-{uuid.uuid4().hex[:10].upper()}"
    created_preds: List[Prediction] = []

    for customer, prob in zip(customers, probabilities):
        prob_f = float(prob)
        pred_class = int(prob_f >= thresholds["prediction_threshold"])
        pred_label = "Likely to Subscribe" if pred_class == 1 else "Unlikely to Subscribe"
        priority = classify_priority(
            prob_f,
            high_min=thresholds["high_priority_min"],
            medium_min=thresholds["medium_priority_min"],
        )
        pred = Prediction(
            customer_id=customer.id,
            model_version_id=mv.id if mv else None,
            predicted_by=user_id,
            batch_id=batch_id,
            predicted_class=pred_class,
            predicted_label=pred_label,
            subscription_probability=round(prob_f, 4),
            subscription_percentage=round(prob_f * 100, 2),
            priority_category=priority,
            threshold_used=thresholds["prediction_threshold"],
        )
        db.add(pred)
        created_preds.append(pred)

    db.commit()
    for p in created_preds:
        db.refresh(p)

    serialized = [_serialize_prediction(p, mv_label) for p in created_preds]
    log_activity(
        db,
        user_id=user_id,
        action="PREDICT_BATCH",
        module="predictions",
        description=f"Executed batch {batch_id} for {len(serialized)} customers.",
    )

    return {
        "status": "success",
        "batch_id": batch_id,
        "total_predicted": len(serialized),
        "likely_subscribers": sum(1 for p in serialized if p["predicted_class"] == 1),
        "high_priority_count": sum(1 for p in serialized if p["priority_category"] == "High Priority"),
        "medium_priority_count": sum(1 for p in serialized if p["priority_category"] == "Medium Priority"),
        "low_priority_count": sum(1 for p in serialized if p["priority_category"] == "Low Priority"),
        "predictions": serialized,
    }


def get_prediction_history_db(
    db: Session,
    limit: int = 50,
    offset: int = 0,
    priority: Optional[str] = None,
    batch_id: Optional[str] = None,
    customer_id: Optional[int] = None,
) -> Dict[str, Any]:
    """Retrieve paginated prediction history from MySQL."""
    query = db.query(Prediction).options(
        joinedload(Prediction.customer),
        joinedload(Prediction.model_version).joinedload(ModelVersion.ml_model),
    )
    if priority:
        query = query.filter(Prediction.priority_category == priority.strip())
    if batch_id:
        query = query.filter(Prediction.batch_id == batch_id.strip())
    if customer_id is not None:
        query = query.filter(Prediction.customer_id == customer_id)

    total = query.count()
    items = query.order_by(Prediction.id.desc()).offset(offset).limit(limit).all()

    results = []
    for p in items:
        mv_label = prediction_service.model_name
        if p.model_version and p.model_version.ml_model:
            mv_label = f"{p.model_version.ml_model.name} ({p.model_version.version_tag})"
        results.append(_serialize_prediction(p, mv_label))

    return {"total": total, "limit": limit, "offset": offset, "predictions": results}


def get_prediction_by_id_db(db: Session, prediction_id: int) -> Optional[Dict[str, Any]]:
    """Retrieve a single prediction record by ID."""
    p = (
        db.query(Prediction)
        .options(
            joinedload(Prediction.customer),
            joinedload(Prediction.model_version).joinedload(ModelVersion.ml_model),
        )
        .filter(Prediction.id == prediction_id)
        .first()
    )
    if not p:
        return None
    mv_label = prediction_service.model_name
    if p.model_version and p.model_version.ml_model:
        mv_label = f"{p.model_version.ml_model.name} ({p.model_version.version_tag})"
    return _serialize_prediction(p, mv_label)
