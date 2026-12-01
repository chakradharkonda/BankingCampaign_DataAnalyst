"""Database-backed Contact Prioritization & CSV export service."""

import csv
import io
from typing import Any, Dict, Optional
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.models.customer import Customer
from app.models.prediction import Prediction
from app.services.ml_prediction_service import get_configurable_thresholds


def get_prioritized_customers_db(
    db: Session,
    limit: int = 50,
    offset: int = 0,
    priority: Optional[str] = None,
) -> Dict[str, Any]:
    """Rank customers by their latest predicted subscription probability."""
    latest_subq = (
        db.query(
            Prediction.customer_id,
            func.max(Prediction.id).label("latest_pred_id"),
        )
        .group_by(Prediction.customer_id)
        .subquery()
    )

    query = (
        db.query(Prediction, Customer)
        .join(latest_subq, Prediction.id == latest_subq.c.latest_pred_id)
        .join(Customer, Prediction.customer_id == Customer.id)
    )

    if priority:
        query = query.filter(Prediction.priority_category == priority.strip())

    total = query.count()
    rows = (
        query.order_by(Prediction.subscription_probability.desc(), Prediction.id.desc())
        .offset(offset)
        .limit(limit)
        .all()
    )

    customers = []
    for idx, (pred, cust) in enumerate(rows, start=offset + 1):
        customers.append(
            {
                "priority_rank": idx,
                "customer_id": cust.id,
                "customer_code": cust.customer_code,
                "age": cust.age,
                "job": cust.job,
                "education": cust.education,
                "contact": cust.contact,
                "contact_status": cust.contact_status,
                "subscription_probability": pred.subscription_probability,
                "subscription_percentage": pred.subscription_percentage,
                "priority_category": pred.priority_category,
                "predicted_at": pred.created_at,
            }
        )

    return {
        "total": total,
        "limit": limit,
        "offset": offset,
        "thresholds": get_configurable_thresholds(db),
        "customers": customers,
    }


def export_prioritized_csv(db: Session, priority: Optional[str] = None) -> str:
    """Export the ranked contact prioritization list to CSV text."""
    data = get_prioritized_customers_db(db, limit=10000, offset=0, priority=priority)
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(
        [
            "Priority_Rank",
            "Customer_ID",
            "Customer_Code",
            "Age",
            "Job",
            "Education",
            "Contact",
            "Contact_Status",
            "Subscription_Probability",
            "Subscription_Percentage",
            "Priority_Category",
            "Predicted_At",
        ]
    )
    for row in data["customers"]:
        writer.writerow(
            [
                row["priority_rank"],
                row["customer_id"],
                row["customer_code"],
                row["age"],
                row["job"],
                row["education"],
                row["contact"],
                row["contact_status"],
                row["subscription_probability"],
                row["subscription_percentage"],
                row["priority_category"],
                row["predicted_at"].isoformat() if row["predicted_at"] else "",
            ]
        )
    return output.getvalue()
