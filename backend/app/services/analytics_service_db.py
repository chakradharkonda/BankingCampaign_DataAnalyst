"""Database-backed Campaign Analytics service using SQLAlchemy aggregation queries."""

from datetime import date, datetime, time, timezone
from typing import Any, Dict, List, Optional, Tuple
from sqlalchemy import case, func
from sqlalchemy.orm import Session, joinedload

from app.models.customer import Customer
from app.models.dataset import Dataset, DatasetVersion
from app.models.ml_model import MLModel, ModelVersion
from app.models.outreach import CallNote, CustomerAssignment
from app.models.prediction import Prediction
from app.services.ml_prediction_service import get_configurable_thresholds

SEGMENT_COLUMNS = {
    "job": Customer.job,
    "education": Customer.education,
    "marital": Customer.marital,
    "contact": Customer.contact,
    "month": Customer.month,
    "poutcome": Customer.poutcome,
    "contact_status": Customer.contact_status,
}

PROBABILITY_BUCKETS: List[Tuple[str, float, float]] = [
    ("0.00-0.10", 0.0, 0.1),
    ("0.10-0.20", 0.1, 0.2),
    ("0.20-0.30", 0.2, 0.3),
    ("0.30-0.40", 0.3, 0.4),
    ("0.40-0.50", 0.4, 0.5),
    ("0.50-0.60", 0.5, 0.6),
    ("0.60-0.70", 0.6, 0.7),
    ("0.70-0.80", 0.7, 0.8),
    ("0.80-0.90", 0.8, 0.9),
    ("0.90-1.00", 0.9, 1.0),
]


def normalize_dt_bound(
    value: Optional[str | datetime | date],
    end_of_day: bool = False,
) -> Optional[datetime]:
    """Normalize ISO date/datetime string, date, or aware datetime to naive UTC."""
    if value is None or (isinstance(value, str) and not value.strip()):
        return None
    if isinstance(value, str):
        raw = value.strip()
        # Date-only string (YYYY-MM-DD): expand to start or end of day
        if len(raw) == 10:
            parsed_date = date.fromisoformat(raw)
            bound_time = time(23, 59, 59, 999999) if end_of_day else time(0, 0, 0)
            return datetime.combine(parsed_date, bound_time)
        parsed_dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        if parsed_dt.tzinfo is not None:
            return parsed_dt.astimezone(timezone.utc).replace(tzinfo=None)
        return parsed_dt
    if isinstance(value, datetime):
        if value.tzinfo is not None:
            return value.astimezone(timezone.utc).replace(tzinfo=None)
        return value
    # Plain date object
    bound_time = time(23, 59, 59, 999999) if end_of_day else time(0, 0, 0)
    return datetime.combine(value, bound_time)


def _resolve_dataset_version_ids(
    db: Session,
    dataset_id: Optional[int],
    dataset_version_id: Optional[int],
) -> Optional[List[int]]:
    """Resolve explicit dataset_version_id or all version IDs belonging to dataset_id."""
    if dataset_version_id is not None:
        return [dataset_version_id]
    if dataset_id is not None:
        rows = db.query(DatasetVersion.id).filter(DatasetVersion.dataset_id == dataset_id).all()
        return [r[0] for r in rows]
    return None


def _apply_customer_filters(
    query,
    version_ids: Optional[List[int]],
    job: Optional[str] = None,
    education: Optional[str] = None,
    marital: Optional[str] = None,
    contact: Optional[str] = None,
    month: Optional[str] = None,
    poutcome: Optional[str] = None,
    contact_status: Optional[str] = None,
):
    """Apply dataset version and customer attribute filters to a Customer query."""
    if version_ids is not None:
        if not version_ids:
            # Dataset exists with zero versions (or unknown dataset_id) -> empty match
            return query.filter(Customer.id == -1)
        query = query.filter(Customer.dataset_version_id.in_(version_ids))
    if job:
        query = query.filter(Customer.job == job.strip())
    if education:
        query = query.filter(Customer.education == education.strip())
    if marital:
        query = query.filter(Customer.marital == marital.strip())
    if contact:
        query = query.filter(Customer.contact == contact.strip())
    if month:
        query = query.filter(Customer.month == month.strip())
    if poutcome:
        query = query.filter(Customer.poutcome == poutcome.strip())
    if contact_status:
        query = query.filter(Customer.contact_status == contact_status.strip())
    return query


def _latest_prediction_subquery(
    db: Session,
    dt_from: Optional[datetime] = None,
    dt_to: Optional[datetime] = None,
    model_version_id: Optional[int] = None,
):
    """Subquery returning the latest prediction ID per customer within optional filters."""
    q = db.query(
        Prediction.customer_id.label("customer_id"),
        func.max(Prediction.id).label("latest_pred_id"),
    )
    if dt_from is not None:
        q = q.filter(Prediction.created_at >= dt_from)
    if dt_to is not None:
        q = q.filter(Prediction.created_at <= dt_to)
    if model_version_id is not None:
        q = q.filter(Prediction.model_version_id == model_version_id)
    return q.group_by(Prediction.customer_id).subquery()


# --------------------------------------------------
# A. Campaign Analytics Overview
# --------------------------------------------------
def get_analytics_overview_db(
    db: Session,
    dataset_id: Optional[int] = None,
    dataset_version_id: Optional[int] = None,
    date_from: Optional[datetime | date] = None,
    date_to: Optional[datetime | date] = None,
    model_version_id: Optional[int] = None,
) -> Dict[str, Any]:
    """Compute campaign overview KPIs using SQLAlchemy aggregation queries."""
    dt_from = normalize_dt_bound(date_from, end_of_day=False)
    dt_to = normalize_dt_bound(date_to, end_of_day=True)
    version_ids = _resolve_dataset_version_ids(db, dataset_id, dataset_version_id)

    # 1. Customer & historical ground-truth aggregation
    cust_agg_q = db.query(
        func.count(Customer.id).label("total_customers"),
        func.sum(case((Customer.historical_y.in_(["yes", "no"]), 1), else_=0)).label("labeled_count"),
        func.sum(case((Customer.historical_y == "yes", 1), else_=0)).label("hist_yes"),
        func.sum(case((Customer.historical_y == "no", 1), else_=0)).label("hist_no"),
        func.sum(case((Customer.contact_status == "Subscribed", 1), else_=0)).label("outreach_subscribed"),
    )
    cust_agg_q = _apply_customer_filters(cust_agg_q, version_ids)
    cust_row = cust_agg_q.one()

    total_customers = int(cust_row.total_customers or 0)
    labeled_count = int(cust_row.labeled_count or 0)
    hist_yes = int(cust_row.hist_yes or 0)
    hist_no = int(cust_row.hist_no or 0)
    hist_rate = round((hist_yes / labeled_count * 100), 2) if labeled_count > 0 else None
    outreach_subscribed = int(cust_row.outreach_subscribed or 0)

    # 2. Prediction aggregation (all predictions matching filters)
    pred_agg_q = db.query(
        func.count(Prediction.id).label("total_predictions"),
        func.count(func.distinct(Prediction.customer_id)).label("scored_customers"),
        func.sum(case((Prediction.predicted_class == 1, 1), else_=0)).label("pred_yes"),
        func.sum(case((Prediction.predicted_class == 0, 1), else_=0)).label("pred_no"),
        func.avg(Prediction.subscription_probability).label("avg_prob"),
    ).join(Customer, Prediction.customer_id == Customer.id)
    pred_agg_q = _apply_customer_filters(pred_agg_q, version_ids)
    if dt_from is not None:
        pred_agg_q = pred_agg_q.filter(Prediction.created_at >= dt_from)
    if dt_to is not None:
        pred_agg_q = pred_agg_q.filter(Prediction.created_at <= dt_to)
    if model_version_id is not None:
        pred_agg_q = pred_agg_q.filter(Prediction.model_version_id == model_version_id)
    pred_row = pred_agg_q.one()

    total_predictions = int(pred_row.total_predictions or 0)
    total_scored_customers = int(pred_row.scored_customers or 0)
    pred_yes = int(pred_row.pred_yes or 0)
    pred_no = int(pred_row.pred_no or 0)
    pred_pct = round((pred_yes / total_predictions * 100), 2) if total_predictions > 0 else 0.0
    avg_prob = round(float(pred_row.avg_prob), 4) if pred_row.avg_prob is not None else None

    # 3. Priority customer counts (from latest prediction per customer)
    latest_subq = _latest_prediction_subquery(db, dt_from=dt_from, dt_to=dt_to, model_version_id=model_version_id)
    prio_q = (
        db.query(
            func.sum(case((Prediction.priority_category == "High Priority", 1), else_=0)).label("high_cnt"),
            func.sum(case((Prediction.priority_category == "Medium Priority", 1), else_=0)).label("med_cnt"),
            func.sum(case((Prediction.priority_category == "Low Priority", 1), else_=0)).label("low_cnt"),
        )
        .join(latest_subq, Prediction.id == latest_subq.c.latest_pred_id)
        .join(Customer, Prediction.customer_id == Customer.id)
    )
    prio_q = _apply_customer_filters(prio_q, version_ids)
    prio_row = prio_q.one()

    # 4. Campaign outreach summary (contact statuses, assignments, calls)
    status_q = db.query(Customer.contact_status, func.count(Customer.id))
    status_q = _apply_customer_filters(status_q, version_ids)
    status_rows = status_q.group_by(Customer.contact_status).all()
    contact_status_breakdown = {str(status): int(cnt) for status, cnt in status_rows}

    assign_q = (
        db.query(
            func.count(func.distinct(CustomerAssignment.customer_id)).label("assigned_customers"),
            func.sum(case((CustomerAssignment.status == "Completed", 1), else_=0)).label("completed_assignments"),
        )
        .join(Customer, CustomerAssignment.customer_id == Customer.id)
        .filter(CustomerAssignment.status.in_(["Assigned", "In Progress", "Completed"]))
    )
    assign_q = _apply_customer_filters(assign_q, version_ids)
    assign_row = assign_q.one()

    calls_q = db.query(func.count(CallNote.id)).join(Customer, CallNote.customer_id == Customer.id)
    calls_q = _apply_customer_filters(calls_q, version_ids)
    if dt_from is not None:
        calls_q = calls_q.filter(CallNote.created_at >= dt_from)
    if dt_to is not None:
        calls_q = calls_q.filter(CallNote.created_at <= dt_to)
    total_calls = int(calls_q.scalar() or 0)

    return {
        "status": "success",
        "total_customers": total_customers,
        "total_scored_customers": total_scored_customers,
        "total_predictions": total_predictions,
        "predicted_subscribers": pred_yes,
        "predicted_non_subscribers": pred_no,
        "predicted_subscription_percentage": pred_pct,
        "high_priority_customers": int(prio_row.high_cnt or 0),
        "medium_priority_customers": int(prio_row.med_cnt or 0),
        "low_priority_customers": int(prio_row.low_cnt or 0),
        "average_subscription_probability": avg_prob,
        "historical_outcomes": {
            "customers_with_historical_label": labeled_count,
            "historical_subscribers": hist_yes,
            "historical_non_subscribers": hist_no,
            "historical_subscription_rate_percent": hist_rate,
        },
        "campaign_performance": {
            "assigned_customers": int(assign_row.assigned_customers or 0),
            "completed_assignments": int(assign_row.completed_assignments or 0),
            "total_calls_logged": total_calls,
            "outreach_subscribed_count": outreach_subscribed,
            "contact_status_breakdown": contact_status_breakdown,
        },
        "priority_thresholds": get_configurable_thresholds(db),
        "filters_applied": {
            "dataset_id": dataset_id,
            "dataset_version_id": dataset_version_id,
            "model_version_id": model_version_id,
            "date_from": dt_from.isoformat() if dt_from else None,
            "date_to": dt_to.isoformat() if dt_to else None,
        },
    }


# --------------------------------------------------
# B. Customer Segmentation Analytics
# --------------------------------------------------
def _segment_breakdown_sql(
    db: Session,
    column,
    total_customers: int,
    version_ids: Optional[List[int]],
    latest_subq,
    filters: Dict[str, Optional[str]],
) -> List[Dict[str, Any]]:
    """Compute segment counts, predicted rates, and historical rates in one SQL GROUP BY."""
    q = (
        db.query(
            column.label("segment"),
            func.count(Customer.id).label("total_customers"),
            func.count(Prediction.id).label("scored_customers"),
            func.sum(case((Prediction.predicted_class == 1, 1), else_=0)).label("predicted_subscribers"),
            func.avg(Prediction.subscription_probability).label("avg_prob"),
            func.sum(case((Prediction.priority_category == "High Priority", 1), else_=0)).label("high_prio"),
            func.sum(case((Customer.historical_y.in_(["yes", "no"]), 1), else_=0)).label("hist_labeled"),
            func.sum(case((Customer.historical_y == "yes", 1), else_=0)).label("hist_yes"),
        )
        .outerjoin(latest_subq, Customer.id == latest_subq.c.customer_id)
        .outerjoin(Prediction, Prediction.id == latest_subq.c.latest_pred_id)
    )
    q = _apply_customer_filters(q, version_ids, **filters)
    rows = q.group_by(column).order_by(func.count(Customer.id).desc()).all()

    results: List[Dict[str, Any]] = []
    for row in rows:
        seg_total = int(row.total_customers or 0)
        scored = int(row.scored_customers or 0)
        pred_yes = int(row.predicted_subscribers or 0)
        hist_labeled = int(row.hist_labeled or 0)
        hist_yes = int(row.hist_yes or 0)
        results.append(
            {
                "segment": str(row.segment),
                "total_customers": seg_total,
                "percentage_of_customers": round((seg_total / total_customers * 100), 2) if total_customers else 0.0,
                "scored_customers": scored,
                "predicted_subscribers": pred_yes,
                "predicted_subscription_rate_percent": round((pred_yes / scored * 100), 2) if scored else 0.0,
                "average_probability": round(float(row.avg_prob), 4) if row.avg_prob is not None else None,
                "high_priority_count": int(row.high_prio or 0),
                "historical_labeled_count": hist_labeled,
                "historical_subscribers": hist_yes,
                "historical_subscription_rate_percent": (
                    round((hist_yes / hist_labeled * 100), 2) if hist_labeled else None
                ),
            }
        )
    return results


def get_analytics_segments_db(
    db: Session,
    dataset_id: Optional[int] = None,
    dataset_version_id: Optional[int] = None,
    date_from: Optional[datetime | date] = None,
    date_to: Optional[datetime | date] = None,
    job: Optional[str] = None,
    education: Optional[str] = None,
    marital: Optional[str] = None,
    contact: Optional[str] = None,
    month: Optional[str] = None,
    poutcome: Optional[str] = None,
    contact_status: Optional[str] = None,
    compare_primary: Optional[str] = None,
    compare_secondary: Optional[str] = None,
) -> Dict[str, Any]:
    """Compute customer segmentation analytics across 7 dimensions using SQL aggregation."""
    if compare_primary and compare_primary not in SEGMENT_COLUMNS:
        raise ValueError(f"Invalid compare_primary '{compare_primary}'. Allowed: {sorted(SEGMENT_COLUMNS)}")
    if compare_secondary and compare_secondary not in SEGMENT_COLUMNS:
        raise ValueError(f"Invalid compare_secondary '{compare_secondary}'. Allowed: {sorted(SEGMENT_COLUMNS)}")

    dt_from = normalize_dt_bound(date_from, end_of_day=False)
    dt_to = normalize_dt_bound(date_to, end_of_day=True)
    version_ids = _resolve_dataset_version_ids(db, dataset_id, dataset_version_id)
    filters = {
        "job": job,
        "education": education,
        "marital": marital,
        "contact": contact,
        "month": month,
        "poutcome": poutcome,
        "contact_status": contact_status,
    }

    total_q = db.query(func.count(Customer.id))
    total_q = _apply_customer_filters(total_q, version_ids, **filters)
    total_customers = int(total_q.scalar() or 0)

    latest_subq = _latest_prediction_subquery(db, dt_from=dt_from, dt_to=dt_to)

    cross_comparison: Optional[List[Dict[str, Any]]] = None
    if compare_primary and compare_secondary:
        col1 = SEGMENT_COLUMNS[compare_primary]
        col2 = SEGMENT_COLUMNS[compare_secondary]
        cq = (
            db.query(
                col1.label("primary_seg"),
                col2.label("secondary_seg"),
                func.count(Customer.id).label("total_customers"),
                func.count(Prediction.id).label("scored_customers"),
                func.sum(case((Prediction.predicted_class == 1, 1), else_=0)).label("predicted_subscribers"),
                func.avg(Prediction.subscription_probability).label("avg_prob"),
            )
            .outerjoin(latest_subq, Customer.id == latest_subq.c.customer_id)
            .outerjoin(Prediction, Prediction.id == latest_subq.c.latest_pred_id)
        )
        cq = _apply_customer_filters(cq, version_ids, **filters)
        crows = cq.group_by(col1, col2).order_by(func.count(Customer.id).desc()).all()
        cross_comparison = []
        for r in crows:
            scored = int(r.scored_customers or 0)
            pred_yes = int(r.predicted_subscribers or 0)
            cross_comparison.append(
                {
                    "primary_segment": str(r.primary_seg),
                    "secondary_segment": str(r.secondary_seg),
                    "total_customers": int(r.total_customers or 0),
                    "scored_customers": scored,
                    "predicted_subscribers": pred_yes,
                    "predicted_subscription_rate_percent": round((pred_yes / scored * 100), 2) if scored else 0.0,
                    "average_probability": round(float(r.avg_prob), 4) if r.avg_prob is not None else None,
                }
            )

    return {
        "status": "success",
        "total_customers": total_customers,
        "by_job": _segment_breakdown_sql(db, Customer.job, total_customers, version_ids, latest_subq, filters),
        "by_education": _segment_breakdown_sql(db, Customer.education, total_customers, version_ids, latest_subq, filters),
        "by_marital": _segment_breakdown_sql(db, Customer.marital, total_customers, version_ids, latest_subq, filters),
        "by_contact": _segment_breakdown_sql(db, Customer.contact, total_customers, version_ids, latest_subq, filters),
        "by_month": _segment_breakdown_sql(db, Customer.month, total_customers, version_ids, latest_subq, filters),
        "by_poutcome": _segment_breakdown_sql(db, Customer.poutcome, total_customers, version_ids, latest_subq, filters),
        "by_contact_status": _segment_breakdown_sql(
            db, Customer.contact_status, total_customers, version_ids, latest_subq, filters
        ),
        "by_age_group": _segment_breakdown_sql(
            db,
            case(
                (Customer.age < 30, "18-29"),
                (Customer.age < 40, "30-39"),
                (Customer.age < 50, "40-49"),
                (Customer.age < 60, "50-59"),
                else_="60+",
            ).label("age_group"),
            total_customers,
            version_ids,
            latest_subq,
            filters,
        ),
        "cross_comparison": cross_comparison,
        "filters_applied": {
            "dataset_id": dataset_id,
            "dataset_version_id": dataset_version_id,
            "date_from": dt_from.isoformat() if dt_from else None,
            "date_to": dt_to.isoformat() if dt_to else None,
            **{k: v for k, v in filters.items() if v is not None},
            "compare_primary": compare_primary,
            "compare_secondary": compare_secondary,
        },
    }


# --------------------------------------------------
# C. ML Prediction Analytics
# --------------------------------------------------
def get_analytics_predictions_db(
    db: Session,
    dataset_id: Optional[int] = None,
    dataset_version_id: Optional[int] = None,
    model_version_id: Optional[int] = None,
    priority: Optional[str] = None,
    date_from: Optional[datetime | date] = None,
    date_to: Optional[datetime | date] = None,
) -> Dict[str, Any]:
    """Compute ML prediction distribution, probability histogram, trends, and comparisons via SQL."""
    dt_from = normalize_dt_bound(date_from, end_of_day=False)
    dt_to = normalize_dt_bound(date_to, end_of_day=True)
    version_ids = _resolve_dataset_version_ids(db, dataset_id, dataset_version_id)

    def _apply_pred_filters(q):
        q = _apply_customer_filters(q, version_ids)
        if dt_from is not None:
            q = q.filter(Prediction.created_at >= dt_from)
        if dt_to is not None:
            q = q.filter(Prediction.created_at <= dt_to)
        if model_version_id is not None:
            q = q.filter(Prediction.model_version_id == model_version_id)
        if priority:
            q = q.filter(Prediction.priority_category == priority.strip())
        return q

    # 1. Prediction & priority distribution
    dist_q = _apply_pred_filters(
        db.query(
            func.count(Prediction.id).label("total"),
            func.sum(case((Prediction.predicted_class == 1, 1), else_=0)).label("likely"),
            func.sum(case((Prediction.predicted_class == 0, 1), else_=0)).label("unlikely"),
            func.sum(case((Prediction.priority_category == "High Priority", 1), else_=0)).label("high"),
            func.sum(case((Prediction.priority_category == "Medium Priority", 1), else_=0)).label("med"),
            func.sum(case((Prediction.priority_category == "Low Priority", 1), else_=0)).label("low"),
        ).join(Customer, Prediction.customer_id == Customer.id)
    )
    drow = dist_q.one()
    total_predictions = int(drow.total or 0)

    # 2. Probability distribution across 10 buckets via SQL CASE
    bucket_case = case(
        (Prediction.subscription_probability < 0.1, "0.00-0.10"),
        (Prediction.subscription_probability < 0.2, "0.10-0.20"),
        (Prediction.subscription_probability < 0.3, "0.20-0.30"),
        (Prediction.subscription_probability < 0.4, "0.30-0.40"),
        (Prediction.subscription_probability < 0.5, "0.40-0.50"),
        (Prediction.subscription_probability < 0.6, "0.50-0.60"),
        (Prediction.subscription_probability < 0.7, "0.60-0.70"),
        (Prediction.subscription_probability < 0.8, "0.70-0.80"),
        (Prediction.subscription_probability < 0.9, "0.80-0.90"),
        else_="0.90-1.00",
    ).label("bucket")

    hist_rows = _apply_pred_filters(
        db.query(bucket_case, func.count(Prediction.id).label("cnt"))
        .join(Customer, Prediction.customer_id == Customer.id)
    ).group_by(bucket_case).all()
    bucket_counts = {str(b): int(c) for b, c in hist_rows}
    probability_distribution = [
        {
            "bucket": label,
            "min_prob": lo,
            "max_prob": hi,
            "count": bucket_counts.get(label, 0),
            "percentage": round((bucket_counts.get(label, 0) / total_predictions * 100), 2)
            if total_predictions
            else 0.0,
        }
        for label, lo, hi in PROBABILITY_BUCKETS
    ]

    # 3. Prediction trends over time (by calendar date)
    day_col = func.date(Prediction.created_at).label("pred_date")
    trend_rows = _apply_pred_filters(
        db.query(
            day_col,
            func.count(Prediction.id).label("total"),
            func.sum(case((Prediction.predicted_class == 1, 1), else_=0)).label("likely"),
            func.avg(Prediction.subscription_probability).label("avg_prob"),
        ).join(Customer, Prediction.customer_id == Customer.id)
    ).group_by(day_col).order_by(day_col.asc()).all()

    trends_over_time = [
        {
            "date": str(r.pred_date),
            "total_predictions": int(r.total or 0),
            "predicted_subscribers": int(r.likely or 0),
            "average_probability": round(float(r.avg_prob), 4) if r.avg_prob is not None else None,
        }
        for r in trend_rows
        if r.pred_date is not None
    ]

    # 4. Model version comparisons
    mv_rows = _apply_pred_filters(
        db.query(
            ModelVersion.id.label("mv_id"),
            MLModel.name.label("model_name"),
            ModelVersion.version_tag.label("version_tag"),
            func.count(Prediction.id).label("cnt"),
            func.sum(case((Prediction.predicted_class == 1, 1), else_=0)).label("likely"),
            func.avg(Prediction.subscription_probability).label("avg_prob"),
            func.sum(case((Prediction.priority_category == "High Priority", 1), else_=0)).label("high"),
            func.sum(case((Prediction.priority_category == "Medium Priority", 1), else_=0)).label("med"),
            func.sum(case((Prediction.priority_category == "Low Priority", 1), else_=0)).label("low"),
        )
        .join(Customer, Prediction.customer_id == Customer.id)
        .outerjoin(ModelVersion, Prediction.model_version_id == ModelVersion.id)
        .outerjoin(MLModel, ModelVersion.ml_model_id == MLModel.id)
    ).group_by(ModelVersion.id, MLModel.name, ModelVersion.version_tag).all()

    model_version_comparisons = []
    for r in mv_rows:
        cnt = int(r.cnt or 0)
        likely = int(r.likely or 0)
        model_version_comparisons.append(
            {
                "model_version_id": r.mv_id,
                "model_name": r.model_name or "Unlinked Model",
                "version_tag": r.version_tag or "N/A",
                "prediction_count": cnt,
                "predicted_subscribers": likely,
                "predicted_rate_percent": round((likely / cnt * 100), 2) if cnt else 0.0,
                "average_probability": round(float(r.avg_prob), 4) if r.avg_prob is not None else None,
                "high_priority_count": int(r.high or 0),
                "medium_priority_count": int(r.med or 0),
                "low_priority_count": int(r.low or 0),
            }
        )

    # 5. Prediction counts by dataset
    ds_rows = _apply_pred_filters(
        db.query(
            Dataset.id.label("dataset_id"),
            Dataset.name.label("dataset_name"),
            DatasetVersion.id.label("dv_id"),
            DatasetVersion.version_number.label("version_number"),
            func.count(Prediction.id).label("cnt"),
            func.sum(case((Prediction.predicted_class == 1, 1), else_=0)).label("likely"),
        )
        .join(Customer, Prediction.customer_id == Customer.id)
        .outerjoin(DatasetVersion, Customer.dataset_version_id == DatasetVersion.id)
        .outerjoin(Dataset, DatasetVersion.dataset_id == Dataset.id)
    ).group_by(Dataset.id, Dataset.name, DatasetVersion.id, DatasetVersion.version_number).all()

    by_dataset = [
        {
            "dataset_id": r.dataset_id,
            "dataset_name": r.dataset_name or "Manual / Unassigned",
            "dataset_version_id": r.dv_id,
            "version_number": r.version_number,
            "prediction_count": int(r.cnt or 0),
            "predicted_subscribers": int(r.likely or 0),
        }
        for r in ds_rows
    ]

    # 6. Prediction counts by campaign month
    camp_rows = _apply_pred_filters(
        db.query(
            Customer.month.label("month"),
            func.count(Prediction.id).label("cnt"),
            func.sum(case((Prediction.predicted_class == 1, 1), else_=0)).label("likely"),
            func.avg(Prediction.subscription_probability).label("avg_prob"),
        ).join(Customer, Prediction.customer_id == Customer.id)
    ).group_by(Customer.month).order_by(func.count(Prediction.id).desc()).all()

    by_campaign_month = [
        {
            "campaign_month": str(r.month),
            "prediction_count": int(r.cnt or 0),
            "predicted_subscribers": int(r.likely or 0),
            "average_probability": round(float(r.avg_prob), 4) if r.avg_prob is not None else None,
        }
        for r in camp_rows
    ]

    return {
        "status": "success",
        "total_predictions": total_predictions,
        "prediction_distribution": {
            "Likely to Subscribe": int(drow.likely or 0),
            "Unlikely to Subscribe": int(drow.unlikely or 0),
        },
        "priority_distribution": {
            "High Priority": int(drow.high or 0),
            "Medium Priority": int(drow.med or 0),
            "Low Priority": int(drow.low or 0),
        },
        "probability_distribution": probability_distribution,
        "trends_over_time": trends_over_time,
        "model_version_comparisons": model_version_comparisons,
        "by_dataset": by_dataset,
        "by_campaign_month": by_campaign_month,
        "filters_applied": {
            "dataset_id": dataset_id,
            "dataset_version_id": dataset_version_id,
            "model_version_id": model_version_id,
            "priority": priority,
            "date_from": dt_from.isoformat() if dt_from else None,
            "date_to": dt_to.isoformat() if dt_to else None,
        },
    }


# --------------------------------------------------
# D. Model Performance (from model_versions)
# --------------------------------------------------
def get_model_performance_db(
    db: Session,
    model_id: Optional[int] = None,
) -> Dict[str, Any]:
    """Retrieve stored evaluation metrics from model_versions (never inferred from unlabeled probabilities)."""
    q = db.query(MLModel).options(joinedload(MLModel.versions)).order_by(MLModel.id.asc())
    if model_id is not None:
        q = q.filter(MLModel.id == model_id)
    models = q.all()

    pred_counts = {
        mv_id: int(cnt)
        for mv_id, cnt in db.query(Prediction.model_version_id, func.count(Prediction.id))
        .filter(Prediction.model_version_id.isnot(None))
        .group_by(Prediction.model_version_id)
        .all()
    }

    active_model_out: Optional[Dict[str, Any]] = None
    grouped_models: List[Dict[str, Any]] = []

    for m in models:
        versions_out: List[Dict[str, Any]] = []
        for v in sorted(m.versions, key=lambda x: x.id, reverse=True):
            v_dict = {
                "id": v.id,
                "ml_model_id": v.ml_model_id,
                "model_name": m.name,
                "algorithm": m.algorithm,
                "version_tag": v.version_tag,
                "feature_count": v.feature_count,
                "accuracy": v.accuracy,
                "precision_score": v.precision_score,
                "recall_score": v.recall_score,
                "f1_score": v.f1_score,
                "roc_auc": v.roc_auc,
                "status": v.status,
                "notes": v.notes,
                "prediction_count": pred_counts.get(v.id, 0),
                "created_at": v.created_at,
            }
            versions_out.append(v_dict)
            if m.is_active and m.active_version_id == v.id:
                active_model_out = v_dict

        grouped_models.append(
            {
                "id": m.id,
                "name": m.name,
                "algorithm": m.algorithm,
                "description": m.description,
                "active_version_id": m.active_version_id,
                "is_active": m.is_active,
                "versions": versions_out,
            }
        )

    return {
        "status": "success",
        "metrics_source": "model_versions",
        "active_model": active_model_out,
        "models": grouped_models,
    }
