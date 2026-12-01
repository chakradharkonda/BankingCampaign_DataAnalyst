"""Database-backed Customer Exploration & CRUD service."""

import csv
import io
import uuid
from typing import Any, Dict, List, Optional
from sqlalchemy import exists, func, or_
from sqlalchemy.orm import Session

from app.models.customer import Customer
from app.models.dataset import DatasetVersion
from app.models.prediction import Prediction
from app.schemas.customer import CustomerCreate, CustomerUpdate
from app.services.activity_service import log_activity


def _attach_latest_predictions(db: Session, customers: List[Customer]) -> List[Dict[str, Any]]:
    """Attach each customer's latest ML prediction fields without N+1 queries."""
    if not customers:
        return []
    cids = [c.id for c in customers]
    subq = (
        db.query(Prediction.customer_id, func.max(Prediction.id).label("max_id"))
        .filter(Prediction.customer_id.in_(cids))
        .group_by(Prediction.customer_id)
        .subquery()
    )
    preds = db.query(Prediction).join(subq, Prediction.id == subq.c.max_id).all()
    pred_map = {p.customer_id: p for p in preds}

    results: List[Dict[str, Any]] = []
    for c in customers:
        p = pred_map.get(c.id)
        results.append(
            {
                "id": c.id,
                "customer_code": c.customer_code,
                "dataset_version_id": c.dataset_version_id,
                "age": c.age,
                "job": c.job,
                "marital": c.marital,
                "education": c.education,
                "credit_default": c.credit_default,
                "housing": c.housing,
                "loan": c.loan,
                "contact": c.contact,
                "month": c.month,
                "day_of_week": c.day_of_week,
                "campaign": c.campaign,
                "pdays": c.pdays,
                "previous": c.previous,
                "poutcome": c.poutcome,
                "emp_var_rate": c.emp_var_rate,
                "cons_price_idx": c.cons_price_idx,
                "cons_conf_idx": c.cons_conf_idx,
                "euribor3m": c.euribor3m,
                "nr_employed": c.nr_employed,
                "historical_y": c.historical_y,
                "contact_status": c.contact_status,
                "created_at": c.created_at,
                "updated_at": c.updated_at,
                "latest_prediction_label": p.predicted_label if p else None,
                "latest_subscription_probability": p.subscription_probability if p else None,
                "latest_subscription_percentage": p.subscription_percentage if p else None,
                "latest_priority_category": p.priority_category if p else None,
                "latest_predicted_at": p.created_at if p else None,
            }
        )
    return results


def list_customers_db(
    db: Session,
    limit: int = 50,
    offset: int = 0,
    search: Optional[str] = None,
    job: Optional[str] = None,
    education: Optional[str] = None,
    marital: Optional[str] = None,
    contact: Optional[str] = None,
    contact_status: Optional[str] = None,
    dataset_id: Optional[int] = None,
    dataset_version_id: Optional[int] = None,
    prediction_status: Optional[str] = None,
) -> Dict[str, Any]:
    """Retrieve paginated customers from MySQL with search and multi-field filters."""
    query = db.query(Customer)

    if dataset_version_id is not None:
        query = query.filter(Customer.dataset_version_id == dataset_version_id)
    elif dataset_id is not None:
        ver_ids = [r[0] for r in db.query(DatasetVersion.id).filter(DatasetVersion.dataset_id == dataset_id).all()]
        if not ver_ids:
            return {"total": 0, "limit": limit, "offset": offset, "customers": []}
        query = query.filter(Customer.dataset_version_id.in_(ver_ids))

    if prediction_status:
        ps = prediction_status.strip().lower()
        has_pred = exists().where(Prediction.customer_id == Customer.id)
        if ps == "scored":
            query = query.filter(has_pred)
        elif ps == "unscored":
            query = query.filter(~has_pred)

    if search:
        q = f"%{search.strip()}%"
        query = query.filter(
            or_(
                Customer.customer_code.ilike(q),
                Customer.job.ilike(q),
                Customer.education.ilike(q),
            )
        )
    if job:
        query = query.filter(Customer.job == job.strip())
    if education:
        query = query.filter(Customer.education == education.strip())
    if marital:
        query = query.filter(Customer.marital == marital.strip())
    if contact:
        query = query.filter(Customer.contact == contact.strip())
    if contact_status:
        query = query.filter(Customer.contact_status == contact_status.strip())

    total = query.count()
    customers = query.order_by(Customer.id.desc()).offset(offset).limit(limit).all()
    return {
        "total": total,
        "limit": limit,
        "offset": offset,
        "customers": _attach_latest_predictions(db, customers),
    }


def export_customers_csv_db(
    db: Session,
    search: Optional[str] = None,
    job: Optional[str] = None,
    education: Optional[str] = None,
    marital: Optional[str] = None,
    contact: Optional[str] = None,
    contact_status: Optional[str] = None,
    dataset_id: Optional[int] = None,
    dataset_version_id: Optional[int] = None,
    prediction_status: Optional[str] = None,
) -> str:
    """Export filtered customer records with latest prediction info to CSV."""
    data = list_customers_db(
        db=db,
        limit=10000,
        offset=0,
        search=search,
        job=job,
        education=education,
        marital=marital,
        contact=contact,
        contact_status=contact_status,
        dataset_id=dataset_id,
        dataset_version_id=dataset_version_id,
        prediction_status=prediction_status,
    )
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(
        [
            "Customer_ID",
            "Customer_Code",
            "Age",
            "Job",
            "Marital",
            "Education",
            "Contact",
            "Month",
            "Previous_Outcome",
            "Contact_Status",
            "Latest_Prediction",
            "Subscription_Percentage",
            "Priority_Category",
        ]
    )
    for c in data["customers"]:
        writer.writerow(
            [
                c["id"],
                c["customer_code"],
                c["age"],
                c["job"],
                c["marital"],
                c["education"],
                c["contact"],
                c["month"],
                c["poutcome"],
                c["contact_status"],
                c["latest_prediction_label"] or "",
                c["latest_subscription_percentage"] if c["latest_subscription_percentage"] is not None else "",
                c["latest_priority_category"] or "",
            ]
        )
    return output.getvalue()


def get_customer_db(db: Session, customer_id: int) -> Optional[Dict[str, Any]]:
    """Retrieve a single customer by primary key ID with latest prediction info."""
    c = db.query(Customer).filter(Customer.id == customer_id).first()
    if not c:
        return None
    return _attach_latest_predictions(db, [c])[0]


def create_customer_db(
    db: Session,
    payload: CustomerCreate,
    user_id: int,
) -> Customer:
    """Create a new customer record in MySQL."""
    code = payload.customer_code.strip() if payload.customer_code else f"CUST-{uuid.uuid4().hex[:8].upper()}"
    if db.query(Customer).filter(Customer.customer_code == code).first():
        raise ValueError(f"Customer code '{code}' already exists.")

    customer = Customer(
        customer_code=code,
        age=payload.age,
        job=payload.job,
        marital=payload.marital,
        education=payload.education,
        credit_default=payload.credit_default,
        housing=payload.housing,
        loan=payload.loan,
        contact=payload.contact,
        month=payload.month,
        day_of_week=payload.day_of_week,
        campaign=payload.campaign,
        pdays=payload.pdays,
        previous=payload.previous,
        poutcome=payload.poutcome,
        emp_var_rate=payload.emp_var_rate,
        cons_price_idx=payload.cons_price_idx,
        cons_conf_idx=payload.cons_conf_idx,
        euribor3m=payload.euribor3m,
        nr_employed=payload.nr_employed,
        contact_status=payload.contact_status,
    )
    db.add(customer)
    db.commit()
    db.refresh(customer)

    log_activity(
        db,
        user_id=user_id,
        action="CUSTOMER_CREATE",
        module="customers",
        description=f"Created customer '{customer.customer_code}' (id={customer.id}).",
    )
    return customer


def update_customer_db(
    db: Session,
    customer_id: int,
    payload: CustomerUpdate,
    user_id: int,
) -> Optional[Customer]:
    """Update an existing customer record in MySQL."""
    customer = db.query(Customer).filter(Customer.id == customer_id).first()
    if not customer:
        return None

    updates = payload.model_dump(exclude_unset=True)
    for field, value in updates.items():
        setattr(customer, field, value)

    db.commit()
    db.refresh(customer)
    log_activity(
        db,
        user_id=user_id,
        action="CUSTOMER_UPDATE",
        module="customers",
        description=f"Updated customer '{customer.customer_code}' (fields: {', '.join(updates.keys())}).",
    )
    return customer


def delete_customer_db(db: Session, customer_id: int, user_id: int) -> bool:
    """Delete a customer record from MySQL."""
    customer = db.query(Customer).filter(Customer.id == customer_id).first()
    if not customer:
        return False

    code = customer.customer_code
    db.delete(customer)
    db.commit()
    log_activity(
        db,
        user_id=user_id,
        action="CUSTOMER_DELETE",
        module="customers",
        description=f"Deleted customer '{code}' (id={customer_id}).",
    )
    return True


def _segment_counts(db: Session, column, total: int) -> List[Dict[str, Any]]:
    rows = (
        db.query(column, func.count(Customer.id))
        .group_by(column)
        .order_by(func.count(Customer.id).desc())
        .all()
    )
    return [
        {
            "segment": str(seg),
            "count": int(cnt),
            "percentage": round((cnt / total * 100) if total else 0.0, 2),
        }
        for seg, cnt in rows
    ]


def get_customer_segments_db(db: Session) -> Dict[str, Any]:
    """Compute customer distribution segments from MySQL."""
    total = db.query(Customer).count()
    return {
        "total_customers": total,
        "by_job": _segment_counts(db, Customer.job, total),
        "by_education": _segment_counts(db, Customer.education, total),
        "by_marital": _segment_counts(db, Customer.marital, total),
        "by_contact": _segment_counts(db, Customer.contact, total),
    }
