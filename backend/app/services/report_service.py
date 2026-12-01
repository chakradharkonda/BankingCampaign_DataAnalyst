"""Campaign Reporting service with role-based isolation, CSV export, and PDF export."""

import csv
import io
from datetime import date, datetime
from typing import Any, Dict, List, Optional, Tuple
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.pagesizes import landscape, letter
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import inch
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
from sqlalchemy import case, func
from sqlalchemy.orm import Session, joinedload

from app.core.dependencies import get_user_permissions
from app.core.permissions import ROLE_CALL_AGENT
from app.models.base import utc_now
from app.models.customer import Customer
from app.models.dataset import Dataset, DatasetVersion
from app.models.governance import ActivityLog, Backup
from app.models.ml_model import MLModel, ModelVersion
from app.models.outreach import CallNote, CustomerAssignment
from app.models.prediction import Prediction
from app.models.role import Role
from app.models.user import User
from app.services.activity_service import log_activity
from app.services.analytics_service_db import (
    _apply_customer_filters,
    _latest_prediction_subquery,
    _resolve_dataset_version_ids,
    get_analytics_overview_db,
    get_analytics_segments_db,
    normalize_dt_bound,
)
from app.services.outreach_service import VISIBLE_ASSIGNMENT_STATUSES
from app.services.prediction_service import prediction_service

REPORT_CATALOG: Dict[str, Dict[str, Any]] = {
    "campaign_summary": {
        "title": "Campaign Summary Report",
        "description": "Overall campaign KPIs, ML prediction totals, priority tiers, and historical/outreach comparison.",
        "agent_allowed": False,
        "admin_only": False,
    },
    "customer_segmentation": {
        "title": "Customer Segmentation Report",
        "description": "Customer distribution, predicted subscription rates, and historical outcomes across segments.",
        "agent_allowed": False,
        "admin_only": False,
    },
    "prediction_results": {
        "title": "ML Prediction Results Report",
        "description": "Detailed ML subscription predictions, probabilities, priority tiers, and model version metadata.",
        "agent_allowed": True,
        "admin_only": False,
    },
    "contact_prioritization": {
        "title": "Contact Prioritization Report",
        "description": "Customers ranked by latest predicted subscription probability and outreach status.",
        "agent_allowed": True,
        "admin_only": False,
    },
    "call_agent_performance": {
        "title": "Call Agent Performance Report",
        "description": "Assigned customer counts, call outcomes logged, subscriptions achieved, and follow-up tracking.",
        "agent_allowed": True,
        "admin_only": False,
    },
    "historical_outcomes": {
        "title": "Historical Campaign Outcomes Report",
        "description": "Historical ground-truth campaign subscription rates grouped by month and previous outcome.",
        "agent_allowed": False,
        "admin_only": False,
    },
    "system_summary": {
        "title": "System Governance & Operations Summary Report",
        "description": "Administrator-only operational summary of users, roles, datasets, models, backups, and security events.",
        "agent_allowed": False,
        "admin_only": True,
    },
}


def authorize_report_access(user: User, report_type: str) -> str:
    """Validate report_type and return authorized scope ('global' or 'assigned_only')."""
    if report_type not in REPORT_CATALOG:
        raise ValueError(
            f"Unsupported report_type '{report_type}'. Valid types: {', '.join(REPORT_CATALOG.keys())}"
        )

    spec = REPORT_CATALOG[report_type]
    perms = get_user_permissions(user)
    role_name = user.role.name if user.role else None

    if spec["admin_only"]:
        if "reports.export" in perms and ("monitoring.read" in perms or "logs.read" in perms):
            return "global"
        raise PermissionError("Access denied: system-level reports require System Administrator permissions.")

    if "reports.export" in perms:
        return "global"

    if role_name == ROLE_CALL_AGENT and (
        "customers.read_assigned" in perms or "prioritization.read" in perms
    ):
        if spec["agent_allowed"]:
            return "assigned_only"
        raise PermissionError(
            f"Access denied: Call Agents are not permitted to access '{report_type}' reports."
        )

    raise PermissionError("Permission denied: you are not authorized to access this report.")


def _get_model_version_info(db: Session, model_version_id: Optional[int] = None) -> Dict[str, Any]:
    """Return non-sensitive metadata for the requested or active ML model version."""
    mv = None
    if model_version_id is not None:
        mv = (
            db.query(ModelVersion)
            .options(joinedload(ModelVersion.ml_model))
            .filter(ModelVersion.id == model_version_id)
            .first()
        )
    else:
        active_model = db.query(MLModel).filter(MLModel.is_active == True).first()  # noqa: E712
        if active_model and active_model.active_version_id:
            mv = (
                db.query(ModelVersion)
                .options(joinedload(ModelVersion.ml_model))
                .filter(ModelVersion.id == active_model.active_version_id)
                .first()
            )

    if mv and mv.ml_model:
        return {
            "id": mv.id,
            "model_name": mv.ml_model.name,
            "algorithm": mv.ml_model.algorithm,
            "version_tag": mv.version_tag,
            "feature_count": mv.feature_count,
            "label": f"{mv.ml_model.name} ({mv.version_tag})",
        }
    return {
        "id": None,
        "model_name": prediction_service.model_name,
        "algorithm": "RandomForestClassifier",
        "version_tag": "startup-cached",
        "feature_count": len(prediction_service.feature_columns),
        "label": prediction_service.model_name,
    }


def get_report_catalog_for_user(db: Session, user: User) -> Dict[str, Any]:
    """Return only the report types authorized for the authenticated user."""
    perms = get_user_permissions(user)
    role_name = user.role.name if user.role else "Unknown"
    available: List[Dict[str, Any]] = []

    for rtype, spec in REPORT_CATALOG.items():
        try:
            scope = authorize_report_access(user, rtype)
            available.append(
                {
                    "report_type": rtype,
                    "title": spec["title"],
                    "description": spec["description"],
                    "scope": scope,
                }
            )
        except PermissionError:
            continue

    if not available and "reports.export" not in perms and role_name != ROLE_CALL_AGENT:
        raise PermissionError("Permission denied: 'reports.export' is required.")

    return {
        "status": "success",
        "role": role_name,
        "generated_at": utc_now(),
        "active_model_version": _get_model_version_info(db),
        "supported_formats": ["json", "csv", "pdf"],
        "available_reports": available,
    }


def _agent_assigned_customer_ids_subquery(db: Session, agent_id: int):
    """Subquery of customer IDs visibly assigned to a Call Agent."""
    return (
        db.query(CustomerAssignment.customer_id)
        .filter(
            CustomerAssignment.agent_id == agent_id,
            CustomerAssignment.status.in_(VISIBLE_ASSIGNMENT_STATUSES),
        )
        .distinct()
        .subquery()
    )


def _build_campaign_summary_report(
    db: Session,
    model_info: Dict[str, Any],
    dataset_id: Optional[int],
    dataset_version_id: Optional[int],
    model_version_id: Optional[int],
    date_from: Optional[datetime | date],
    date_to: Optional[datetime | date],
) -> Tuple[Dict[str, Any], List[str], List[Dict[str, Any]]]:
    ov = get_analytics_overview_db(
        db=db,
        dataset_id=dataset_id,
        dataset_version_id=dataset_version_id,
        date_from=date_from,
        date_to=date_to,
        model_version_id=model_version_id,
    )
    hist = ov["historical_outcomes"]
    camp = ov["campaign_performance"]
    columns = ["Category", "Metric", "Value"]
    rows = [
        {"Category": "Customers", "Metric": "Total Customers", "Value": ov["total_customers"]},
        {"Category": "Customers", "Metric": "Scored Customers", "Value": ov["total_scored_customers"]},
        {"Category": "ML Predictions", "Metric": "Total Predictions", "Value": ov["total_predictions"]},
        {"Category": "ML Predictions", "Metric": "Predicted Subscribers", "Value": ov["predicted_subscribers"]},
        {"Category": "ML Predictions", "Metric": "Predicted Non-Subscribers", "Value": ov["predicted_non_subscribers"]},
        {
            "Category": "ML Predictions",
            "Metric": "Predicted Subscription Rate (%)",
            "Value": ov["predicted_subscription_percentage"],
        },
        {
            "Category": "ML Predictions",
            "Metric": "Average Subscription Probability",
            "Value": ov["average_subscription_probability"] if ov["average_subscription_probability"] is not None else "N/A",
        },
        {"Category": "Prioritization", "Metric": "High Priority Customers", "Value": ov["high_priority_customers"]},
        {"Category": "Prioritization", "Metric": "Medium Priority Customers", "Value": ov["medium_priority_customers"]},
        {"Category": "Prioritization", "Metric": "Low Priority Customers", "Value": ov["low_priority_customers"]},
        {
            "Category": "Historical Dataset",
            "Metric": "Customers with Historical Label",
            "Value": hist["customers_with_historical_label"],
        },
        {"Category": "Historical Dataset", "Metric": "Historical Subscribers (y=yes)", "Value": hist["historical_subscribers"]},
        {
            "Category": "Historical Dataset",
            "Metric": "Historical Subscription Rate (%)",
            "Value": hist["historical_subscription_rate_percent"]
            if hist["historical_subscription_rate_percent"] is not None
            else "N/A",
        },
        {"Category": "Call Outreach", "Metric": "Assigned Customers", "Value": camp["assigned_customers"]},
        {"Category": "Call Outreach", "Metric": "Completed Assignments", "Value": camp["completed_assignments"]},
        {"Category": "Call Outreach", "Metric": "Total Calls Logged", "Value": camp["total_calls_logged"]},
        {"Category": "Call Outreach", "Metric": "Outreach Subscribed Count", "Value": camp["outreach_subscribed_count"]},
    ]
    summary = {
        "total_customers": ov["total_customers"],
        "total_predictions": ov["total_predictions"],
        "predicted_subscribers": ov["predicted_subscribers"],
        "predicted_subscription_percentage": ov["predicted_subscription_percentage"],
        "high_priority_customers": ov["high_priority_customers"],
        "historical_subscribers": hist["historical_subscribers"],
        "model_version": model_info["label"],
    }
    return summary, columns, rows


def _build_segmentation_report(
    db: Session,
    dataset_id: Optional[int],
    dataset_version_id: Optional[int],
    date_from: Optional[datetime | date],
    date_to: Optional[datetime | date],
) -> Tuple[Dict[str, Any], List[str], List[Dict[str, Any]]]:
    seg_data = get_analytics_segments_db(
        db=db,
        dataset_id=dataset_id,
        dataset_version_id=dataset_version_id,
        date_from=date_from,
        date_to=date_to,
    )
    dimension_map = [
        ("job", seg_data["by_job"]),
        ("education", seg_data["by_education"]),
        ("marital", seg_data["by_marital"]),
        ("contact", seg_data["by_contact"]),
        ("month", seg_data["by_month"]),
        ("poutcome", seg_data["by_poutcome"]),
        ("contact_status", seg_data["by_contact_status"]),
    ]
    columns = [
        "Dimension",
        "Segment",
        "Total_Customers",
        "Customer_Share_Percent",
        "Scored_Customers",
        "Predicted_Subscribers",
        "Predicted_Rate_Percent",
        "Average_Probability",
        "High_Priority_Count",
        "Historical_Subscribers",
        "Historical_Rate_Percent",
    ]
    rows: List[Dict[str, Any]] = []
    for dim_name, items in dimension_map:
        for item in items:
            rows.append(
                {
                    "Dimension": dim_name,
                    "Segment": item["segment"],
                    "Total_Customers": item["total_customers"],
                    "Customer_Share_Percent": item["percentage_of_customers"],
                    "Scored_Customers": item["scored_customers"],
                    "Predicted_Subscribers": item["predicted_subscribers"],
                    "Predicted_Rate_Percent": item["predicted_subscription_rate_percent"],
                    "Average_Probability": item["average_probability"] if item["average_probability"] is not None else "",
                    "High_Priority_Count": item["high_priority_count"],
                    "Historical_Subscribers": item["historical_subscribers"],
                    "Historical_Rate_Percent": (
                        item["historical_subscription_rate_percent"]
                        if item["historical_subscription_rate_percent"] is not None
                        else ""
                    ),
                }
            )

    summary = {"total_customers": seg_data["total_customers"], "segment_rows": len(rows)}
    return summary, columns, rows


def _build_prediction_results_report(
    db: Session,
    scope: str,
    user_id: int,
    dataset_id: Optional[int],
    dataset_version_id: Optional[int],
    model_version_id: Optional[int],
    priority: Optional[str],
    date_from: Optional[datetime | date],
    date_to: Optional[datetime | date],
    limit: int,
) -> Tuple[Dict[str, Any], List[str], List[Dict[str, Any]]]:
    dt_from = normalize_dt_bound(date_from, end_of_day=False)
    dt_to = normalize_dt_bound(date_to, end_of_day=True)
    version_ids = _resolve_dataset_version_ids(db, dataset_id, dataset_version_id)

    q = (
        db.query(Prediction, Customer, ModelVersion, MLModel)
        .join(Customer, Prediction.customer_id == Customer.id)
        .outerjoin(ModelVersion, Prediction.model_version_id == ModelVersion.id)
        .outerjoin(MLModel, ModelVersion.ml_model_id == MLModel.id)
    )
    q = _apply_customer_filters(q, version_ids)
    if scope == "assigned_only":
        assigned_subq = _agent_assigned_customer_ids_subquery(db, user_id)
        q = q.filter(Customer.id.in_(db.query(assigned_subq.c.customer_id)))
    if dt_from is not None:
        q = q.filter(Prediction.created_at >= dt_from)
    if dt_to is not None:
        q = q.filter(Prediction.created_at <= dt_to)
    if model_version_id is not None:
        q = q.filter(Prediction.model_version_id == model_version_id)
    if priority:
        q = q.filter(Prediction.priority_category == priority.strip())

    # SQL aggregation summary across all matching rows (even if rows list is capped by limit)
    agg_q = db.query(
        func.count(Prediction.id).label("total"),
        func.sum(case((Prediction.predicted_class == 1, 1), else_=0)).label("likely"),
        func.avg(Prediction.subscription_probability).label("avg_prob"),
    ).join(Customer, Prediction.customer_id == Customer.id)
    agg_q = _apply_customer_filters(agg_q, version_ids)
    if scope == "assigned_only":
        assigned_subq = _agent_assigned_customer_ids_subquery(db, user_id)
        agg_q = agg_q.filter(Customer.id.in_(db.query(assigned_subq.c.customer_id)))
    if dt_from is not None:
        agg_q = agg_q.filter(Prediction.created_at >= dt_from)
    if dt_to is not None:
        agg_q = agg_q.filter(Prediction.created_at <= dt_to)
    if model_version_id is not None:
        agg_q = agg_q.filter(Prediction.model_version_id == model_version_id)
    if priority:
        agg_q = agg_q.filter(Prediction.priority_category == priority.strip())
    agg = agg_q.one()

    records = q.order_by(Prediction.id.desc()).limit(limit).all()
    columns = [
        "Prediction_ID",
        "Customer_Code",
        "Age",
        "Job",
        "Contact",
        "Predicted_Label",
        "Subscription_Probability",
        "Subscription_Percentage",
        "Priority_Category",
        "Model_Version",
        "Predicted_At",
    ]
    rows: List[Dict[str, Any]] = []
    for pred, cust, mv, ml in records:
        mv_label = f"{ml.name} ({mv.version_tag})" if (mv and ml) else prediction_service.model_name
        rows.append(
            {
                "Prediction_ID": pred.id,
                "Customer_Code": cust.customer_code,
                "Age": cust.age,
                "Job": cust.job,
                "Contact": cust.contact,
                "Predicted_Label": pred.predicted_label,
                "Subscription_Probability": pred.subscription_probability,
                "Subscription_Percentage": pred.subscription_percentage,
                "Priority_Category": pred.priority_category,
                "Model_Version": mv_label,
                "Predicted_At": pred.created_at.isoformat() if pred.created_at else "",
            }
        )

    total_matched = int(agg.total or 0)
    likely_matched = int(agg.likely or 0)
    summary = {
        "total_predictions": total_matched,
        "predicted_subscribers": likely_matched,
        "predicted_rate_percent": round((likely_matched / total_matched * 100), 2) if total_matched else 0.0,
        "average_probability": round(float(agg.avg_prob), 4) if agg.avg_prob is not None else None,
        "returned_rows": len(rows),
    }
    return summary, columns, rows


def _build_prioritization_report(
    db: Session,
    scope: str,
    user_id: int,
    dataset_id: Optional[int],
    dataset_version_id: Optional[int],
    model_version_id: Optional[int],
    priority: Optional[str],
    date_from: Optional[datetime | date],
    date_to: Optional[datetime | date],
    limit: int,
) -> Tuple[Dict[str, Any], List[str], List[Dict[str, Any]]]:
    dt_from = normalize_dt_bound(date_from, end_of_day=False)
    dt_to = normalize_dt_bound(date_to, end_of_day=True)
    version_ids = _resolve_dataset_version_ids(db, dataset_id, dataset_version_id)

    latest_subq = _latest_prediction_subquery(
        db, dt_from=dt_from, dt_to=dt_to, model_version_id=model_version_id
    )
    q = (
        db.query(Prediction, Customer, ModelVersion, MLModel)
        .join(latest_subq, Prediction.id == latest_subq.c.latest_pred_id)
        .join(Customer, Prediction.customer_id == Customer.id)
        .outerjoin(ModelVersion, Prediction.model_version_id == ModelVersion.id)
        .outerjoin(MLModel, ModelVersion.ml_model_id == MLModel.id)
    )
    q = _apply_customer_filters(q, version_ids)
    if scope == "assigned_only":
        assigned_subq = _agent_assigned_customer_ids_subquery(db, user_id)
        q = q.filter(Customer.id.in_(db.query(assigned_subq.c.customer_id)))
    if priority:
        q = q.filter(Prediction.priority_category == priority.strip())

    records = (
        q.order_by(Prediction.subscription_probability.desc(), Prediction.id.desc())
        .limit(limit)
        .all()
    )

    columns = [
        "Priority_Rank",
        "Customer_Code",
        "Age",
        "Job",
        "Education",
        "Contact",
        "Contact_Status",
        "Subscription_Probability",
        "Subscription_Percentage",
        "Priority_Category",
        "Model_Version",
        "Predicted_At",
    ]
    rows: List[Dict[str, Any]] = []
    high = med = low = 0
    for rank, (pred, cust, mv, ml) in enumerate(records, start=1):
        if pred.priority_category == "High Priority":
            high += 1
        elif pred.priority_category == "Medium Priority":
            med += 1
        else:
            low += 1
        mv_label = f"{ml.name} ({mv.version_tag})" if (mv and ml) else prediction_service.model_name
        rows.append(
            {
                "Priority_Rank": rank,
                "Customer_Code": cust.customer_code,
                "Age": cust.age,
                "Job": cust.job,
                "Education": cust.education,
                "Contact": cust.contact,
                "Contact_Status": cust.contact_status,
                "Subscription_Probability": pred.subscription_probability,
                "Subscription_Percentage": pred.subscription_percentage,
                "Priority_Category": pred.priority_category,
                "Model_Version": mv_label,
                "Predicted_At": pred.created_at.isoformat() if pred.created_at else "",
            }
        )

    summary = {
        "total_prioritized": len(rows),
        "high_priority": high,
        "medium_priority": med,
        "low_priority": low,
    }
    return summary, columns, rows


def _build_agent_performance_report(
    db: Session,
    scope: str,
    user_id: int,
    priority: Optional[str],
    date_from: Optional[datetime | date],
    date_to: Optional[datetime | date],
) -> Tuple[Dict[str, Any], List[str], List[Dict[str, Any]]]:
    dt_from = normalize_dt_bound(date_from, end_of_day=False)
    dt_to = normalize_dt_bound(date_to, end_of_day=True)

    agent_role = db.query(Role).filter(Role.name == ROLE_CALL_AGENT).first()
    if not agent_role:
        return {"total_agents": 0, "total_calls": 0}, [
            "Agent_ID",
            "Agent_Name",
            "Assigned_Customers",
            "Completed_Assignments",
            "Total_Calls_Logged",
            "Subscribed_Outcomes",
            "Callback_Requests",
            "Scheduled_Followups",
        ], []

    agents_q = db.query(User).filter(User.role_id == agent_role.id)
    if scope == "assigned_only":
        agents_q = agents_q.filter(User.id == user_id)
    agents = agents_q.order_by(User.id.asc()).all()

    assign_q = db.query(
        CustomerAssignment.agent_id,
        func.count(CustomerAssignment.id).label("assigned_cnt"),
        func.sum(case((CustomerAssignment.status == "Completed", 1), else_=0)).label("completed_cnt"),
    ).filter(CustomerAssignment.status.in_(VISIBLE_ASSIGNMENT_STATUSES))
    if scope == "assigned_only":
        assign_q = assign_q.filter(CustomerAssignment.agent_id == user_id)
    if priority:
        assign_q = assign_q.filter(CustomerAssignment.priority_at_assignment == priority.strip())
    assign_map = {
        r.agent_id: (int(r.assigned_cnt or 0), int(r.completed_cnt or 0))
        for r in assign_q.group_by(CustomerAssignment.agent_id).all()
    }

    calls_q = db.query(
        CallNote.agent_id,
        func.count(CallNote.id).label("total_calls"),
        func.sum(case((CallNote.call_outcome == "Successfully Subscribed", 1), else_=0)).label("subscribed_calls"),
        func.sum(case((CallNote.call_outcome == "Requested Callback", 1), else_=0)).label("callbacks"),
        func.sum(case((CallNote.follow_up_date.isnot(None), 1), else_=0)).label("followups"),
    )
    if scope == "assigned_only":
        calls_q = calls_q.filter(CallNote.agent_id == user_id)
    if dt_from is not None:
        calls_q = calls_q.filter(CallNote.created_at >= dt_from)
    if dt_to is not None:
        calls_q = calls_q.filter(CallNote.created_at <= dt_to)
    calls_map = {
        r.agent_id: (
            int(r.total_calls or 0),
            int(r.subscribed_calls or 0),
            int(r.callbacks or 0),
            int(r.followups or 0),
        )
        for r in calls_q.group_by(CallNote.agent_id).all()
    }

    columns = [
        "Agent_ID",
        "Agent_Name",
        "Assigned_Customers",
        "Completed_Assignments",
        "Total_Calls_Logged",
        "Subscribed_Outcomes",
        "Callback_Requests",
        "Scheduled_Followups",
    ]
    rows: List[Dict[str, Any]] = []
    tot_calls = tot_sub = 0
    for ag in agents:
        assigned_cnt, completed_cnt = assign_map.get(ag.id, (0, 0))
        c_total, c_sub, c_cb, c_fu = calls_map.get(ag.id, (0, 0, 0, 0))
        tot_calls += c_total
        tot_sub += c_sub
        rows.append(
            {
                "Agent_ID": ag.id,
                "Agent_Name": ag.full_name,
                "Assigned_Customers": assigned_cnt,
                "Completed_Assignments": completed_cnt,
                "Total_Calls_Logged": c_total,
                "Subscribed_Outcomes": c_sub,
                "Callback_Requests": c_cb,
                "Scheduled_Followups": c_fu,
            }
        )

    summary = {
        "total_agents": len(rows),
        "total_calls_logged": tot_calls,
        "total_subscribed_outcomes": tot_sub,
    }
    return summary, columns, rows


def _build_historical_outcomes_report(
    db: Session,
    dataset_id: Optional[int],
    dataset_version_id: Optional[int],
) -> Tuple[Dict[str, Any], List[str], List[Dict[str, Any]]]:
    version_ids = _resolve_dataset_version_ids(db, dataset_id, dataset_version_id)

    q = db.query(
        Customer.month.label("month"),
        Customer.poutcome.label("poutcome"),
        func.count(Customer.id).label("total_labeled"),
        func.sum(case((Customer.historical_y == "yes", 1), else_=0)).label("subscribers"),
        func.sum(case((Customer.historical_y == "no", 1), else_=0)).label("non_subscribers"),
    ).filter(Customer.historical_y.in_(["yes", "no"]))
    q = _apply_customer_filters(q, version_ids)
    grouped = (
        q.group_by(Customer.month, Customer.poutcome)
        .order_by(func.count(Customer.id).desc())
        .all()
    )

    columns = [
        "Campaign_Month",
        "Previous_Outcome",
        "Labeled_Customers",
        "Historical_Subscribers",
        "Historical_Non_Subscribers",
        "Historical_Subscription_Rate_Percent",
    ]
    rows: List[Dict[str, Any]] = []
    tot_labeled = tot_yes = 0
    for r in grouped:
        labeled = int(r.total_labeled or 0)
        yes = int(r.subscribers or 0)
        no = int(r.non_subscribers or 0)
        tot_labeled += labeled
        tot_yes += yes
        rows.append(
            {
                "Campaign_Month": str(r.month),
                "Previous_Outcome": str(r.poutcome),
                "Labeled_Customers": labeled,
                "Historical_Subscribers": yes,
                "Historical_Non_Subscribers": no,
                "Historical_Subscription_Rate_Percent": round((yes / labeled * 100), 2) if labeled else 0.0,
            }
        )

    summary = {
        "total_labeled_customers": tot_labeled,
        "historical_subscribers": tot_yes,
        "historical_subscription_rate_percent": round((tot_yes / tot_labeled * 100), 2) if tot_labeled else 0.0,
    }
    return summary, columns, rows


def _build_system_summary_report(
    db: Session,
    date_from: Optional[datetime | date],
    date_to: Optional[datetime | date],
) -> Tuple[Dict[str, Any], List[str], List[Dict[str, Any]]]:
    """Administrator-only operational summary (strictly excludes credentials/tokens/paths)."""
    dt_from = normalize_dt_bound(date_from, end_of_day=False)
    dt_to = normalize_dt_bound(date_to, end_of_day=True)

    role_counts = (
        db.query(Role.name, func.count(User.id))
        .outerjoin(User, User.role_id == Role.id)
        .group_by(Role.name)
        .all()
    )
    active_users = int(db.query(func.count(User.id)).filter(User.is_active == True).scalar() or 0)  # noqa: E712
    total_users = int(db.query(func.count(User.id)).scalar() or 0)
    total_datasets = int(db.query(func.count(Dataset.id)).scalar() or 0)
    total_dataset_versions = int(db.query(func.count(DatasetVersion.id)).scalar() or 0)
    total_models = int(db.query(func.count(MLModel.id)).scalar() or 0)
    total_model_versions = int(db.query(func.count(ModelVersion.id)).scalar() or 0)
    total_backups = int(db.query(func.count(Backup.id)).scalar() or 0)

    log_q = db.query(
        func.count(ActivityLog.id).label("total_logs"),
        func.sum(case((ActivityLog.action == "LOGIN_SUCCESS", 1), else_=0)).label("logins_ok"),
        func.sum(case((ActivityLog.action.in_(["LOGIN_FAILED", "LOGIN_BLOCKED"]), 1), else_=0)).label("logins_fail"),
    )
    if dt_from is not None:
        log_q = log_q.filter(ActivityLog.created_at >= dt_from)
    if dt_to is not None:
        log_q = log_q.filter(ActivityLog.created_at <= dt_to)
    log_row = log_q.one()

    columns = ["Section", "Metric", "Value"]
    rows: List[Dict[str, Any]] = [
        {"Section": "Users", "Metric": "Total Users", "Value": total_users},
        {"Section": "Users", "Metric": "Active Users", "Value": active_users},
    ]
    for rname, cnt in role_counts:
        rows.append({"Section": "Users by Role", "Metric": str(rname), "Value": int(cnt or 0)})

    rows.extend(
        [
            {"Section": "Datasets", "Metric": "Total Datasets", "Value": total_datasets},
            {"Section": "Datasets", "Metric": "Total Dataset Versions", "Value": total_dataset_versions},
            {"Section": "ML Models", "Metric": "Total Registered Models", "Value": total_models},
            {"Section": "ML Models", "Metric": "Total Model Versions", "Value": total_model_versions},
            {"Section": "Backups", "Metric": "Total Recorded Backups", "Value": total_backups},
            {"Section": "Audit Logs", "Metric": "Activity Events in Window", "Value": int(log_row.total_logs or 0)},
            {"Section": "Audit Logs", "Metric": "Successful Logins", "Value": int(log_row.logins_ok or 0)},
            {"Section": "Audit Logs", "Metric": "Failed/Blocked Logins", "Value": int(log_row.logins_fail or 0)},
        ]
    )

    summary = {
        "total_users": total_users,
        "active_users": active_users,
        "total_datasets": total_datasets,
        "total_models": total_models,
        "total_backups": total_backups,
        "audit_events": int(log_row.total_logs or 0),
    }
    return summary, columns, rows


def generate_report_data(
    db: Session,
    user: User,
    report_type: str,
    date_from: Optional[datetime | date] = None,
    date_to: Optional[datetime | date] = None,
    dataset_id: Optional[int] = None,
    dataset_version_id: Optional[int] = None,
    priority: Optional[str] = None,
    model_version_id: Optional[int] = None,
    limit: int = 5000,
) -> Dict[str, Any]:
    """Authorize user and generate structured report payload."""
    scope = authorize_report_access(user, report_type)
    model_info = _get_model_version_info(db, model_version_id=model_version_id)
    generated_at = utc_now()

    if report_type == "campaign_summary":
        summary, columns, rows = _build_campaign_summary_report(
            db, model_info, dataset_id, dataset_version_id, model_version_id, date_from, date_to
        )
    elif report_type == "customer_segmentation":
        summary, columns, rows = _build_segmentation_report(
            db, dataset_id, dataset_version_id, date_from, date_to
        )
    elif report_type == "prediction_results":
        summary, columns, rows = _build_prediction_results_report(
            db, scope, user.id, dataset_id, dataset_version_id, model_version_id, priority, date_from, date_to, limit
        )
    elif report_type == "contact_prioritization":
        summary, columns, rows = _build_prioritization_report(
            db, scope, user.id, dataset_id, dataset_version_id, model_version_id, priority, date_from, date_to, limit
        )
    elif report_type == "call_agent_performance":
        summary, columns, rows = _build_agent_performance_report(
            db, scope, user.id, priority, date_from, date_to
        )
    elif report_type == "historical_outcomes":
        summary, columns, rows = _build_historical_outcomes_report(
            db, dataset_id, dataset_version_id
        )
    elif report_type == "system_summary":
        summary, columns, rows = _build_system_summary_report(db, date_from, date_to)
    else:
        raise ValueError(f"Unsupported report_type '{report_type}'.")

    dt_from = normalize_dt_bound(date_from, end_of_day=False)
    dt_to = normalize_dt_bound(date_to, end_of_day=True)

    return {
        "status": "success",
        "report_type": report_type,
        "title": REPORT_CATALOG[report_type]["title"],
        "scope": scope,
        "generated_at": generated_at,
        "generated_by": {
            "user_id": user.id,
            "full_name": user.full_name,
            "role": user.role.name if user.role else None,
        },
        "model_version": model_info,
        "filters": {
            "date_from": dt_from.isoformat() if dt_from else None,
            "date_to": dt_to.isoformat() if dt_to else None,
            "dataset_id": dataset_id,
            "dataset_version_id": dataset_version_id,
            "priority": priority,
            "model_version_id": model_version_id,
        },
        "summary": summary,
        "columns": columns,
        "rows": rows,
        "total_rows": len(rows),
    }


def render_report_csv(report: Dict[str, Any]) -> str:
    """Serialize report rows to RFC 4180 CSV text (always includes header row)."""
    output = io.StringIO()
    columns = report["columns"]
    writer = csv.DictWriter(output, fieldnames=columns, extrasaction="ignore")
    writer.writeheader()
    for row in report["rows"]:
        writer.writerow(row)
    return output.getvalue()


def render_report_pdf(report: Dict[str, Any]) -> bytes:
    """Render report metadata, KPI summary, and tabular data into a clean PDF document."""
    buf = io.BytesIO()
    columns: List[str] = report["columns"]
    pagesize = landscape(letter) if len(columns) > 6 else letter

    doc = SimpleDocTemplate(
        buf,
        pagesize=pagesize,
        leftMargin=0.45 * inch,
        rightMargin=0.45 * inch,
        topMargin=0.5 * inch,
        bottomMargin=0.5 * inch,
        title=report["title"],
    )

    styles = getSampleStyleSheet()
    title_style = ParagraphStyle(
        "BankReachTitle",
        parent=styles["Heading1"],
        fontSize=15,
        textColor=colors.HexColor("#0F172A"),
        spaceAfter=6,
    )
    meta_style = ParagraphStyle(
        "BankReachMeta",
        parent=styles["Normal"],
        fontSize=8.5,
        leading=12,
        textColor=colors.HexColor("#334155"),
    )
    cell_style = ParagraphStyle(
        "BankReachCell",
        parent=styles["Normal"],
        fontSize=7.5,
        leading=9.5,
        textColor=colors.HexColor("#0F172A"),
    )
    header_cell_style = ParagraphStyle(
        "BankReachHeaderCell",
        parent=styles["Normal"],
        fontSize=7.5,
        leading=9.5,
        textColor=colors.white,
    )

    elements: List[Any] = []
    elements.append(Paragraph(f"BankReach AI — {escape(report['title'])}", title_style))

    gen_at_str = report["generated_at"].isoformat() if hasattr(report["generated_at"], "isoformat") else str(report["generated_at"])
    gen_by = report["generated_by"]
    mv_label = report["model_version"].get("label", "N/A")
    active_filters = {k: v for k, v in report["filters"].items() if v is not None}
    filters_str = ", ".join(f"{k}={v}" for k, v in active_filters.items()) if active_filters else "None"

    meta_lines = (
        f"<b>Report Type:</b> {escape(report['report_type'])} &nbsp;&nbsp;|&nbsp;&nbsp; "
        f"<b>Scope:</b> {escape(report['scope'])}<br/>"
        f"<b>Generated At (UTC):</b> {escape(gen_at_str)}<br/>"
        f"<b>Generated By:</b> {escape(str(gen_by.get('full_name', 'Unknown')))} "
        f"({escape(str(gen_by.get('role', 'Unknown')))})<br/>"
        f"<b>Model Version:</b> {escape(str(mv_label))}<br/>"
        f"<b>Filters:</b> {escape(filters_str)}"
    )
    elements.append(Paragraph(meta_lines, meta_style))
    elements.append(Spacer(1, 10))

    # Summary KPI table
    summary_items = list(report["summary"].items())
    if summary_items:
        elements.append(Paragraph("<b>Summary Metrics</b>", styles["Heading3"]))
        sum_rows = [["Metric", "Value"]]
        for k, v in summary_items:
            sum_rows.append([str(k).replace("_", " ").title(), str(v)])
        sum_table = Table(sum_rows, colWidths=[2.8 * inch, 3.2 * inch], hAlign="LEFT")
        sum_table.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1E3A5F")),
                    ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                    ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                    ("FONTSIZE", (0, 0), (-1, -1), 8),
                    ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#CBD5E1")),
                    ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F8FAFC")]),
                    ("PADDING", (0, 0), (-1, -1), 4),
                ]
            )
        )
        elements.append(sum_table)
        elements.append(Spacer(1, 12))

    # Data table (capped at 250 rows for readable PDF output)
    max_pdf_rows = 250
    rows = report["rows"][:max_pdf_rows]
    if not rows:
        elements.append(Paragraph("No records matched the selected report filters.", meta_style))
    else:
        avail_width = pagesize[0] - 0.9 * inch
        col_width = avail_width / max(len(columns), 1)

        table_data = [
            [Paragraph(f"<b>{escape(col.replace('_', ' '))}</b>", header_cell_style) for col in columns]
        ]
        for row in rows:
            table_data.append(
                [Paragraph(escape(str(row.get(col, ""))[:120]), cell_style) for col in columns]
            )

        data_table = Table(table_data, colWidths=[col_width] * len(columns), repeatRows=1)
        data_table.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#0F172A")),
                    ("GRID", (0, 0), (-1, -1), 0.35, colors.HexColor("#CBD5E1")),
                    ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F8FAFC")]),
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                    ("PADDING", (0, 0), (-1, -1), 3),
                ]
            )
        )
        elements.append(data_table)

        if report["total_rows"] > max_pdf_rows:
            elements.append(Spacer(1, 6))
            elements.append(
                Paragraph(
                    f"Showing first {max_pdf_rows} of {report['total_rows']} rows. Use CSV export for the complete dataset.",
                    meta_style,
                )
            )

    doc.build(elements)
    return buf.getvalue()


def log_report_export(
    db: Session,
    user: User,
    report_type: str,
    export_format: str,
    total_rows: int,
) -> None:
    """Record an audit log entry for report export."""
    log_activity(
        db,
        user_id=user.id,
        action=f"REPORT_EXPORT_{export_format.upper()}",
        module="reports",
        description=f"Exported '{report_type}' report as {export_format.upper()} ({total_rows} rows).",
    )


def list_report_history(
    db: Session,
    user: User,
    limit: int = 25,
) -> List[Dict[str, Any]]:
    """Return recent report export history from activity_logs (scoped for Call Agents)."""
    perms = get_user_permissions(user)
    role_name = user.role.name if user.role else None
    if "reports.export" not in perms and role_name != ROLE_CALL_AGENT:
        raise PermissionError("Permission denied: cannot view report history.")

    q = (
        db.query(ActivityLog)
        .options(joinedload(ActivityLog.user))
        .filter(ActivityLog.module == "reports")
    )
    if "reports.export" not in perms and role_name == ROLE_CALL_AGENT:
        q = q.filter(ActivityLog.user_id == user.id)

    items = q.order_by(ActivityLog.id.desc()).limit(limit).all()
    return [
        {
            "id": log.id,
            "user_id": log.user_id,
            "generated_by": log.user.full_name if log.user else "System",
            "action": log.action,
            "description": log.description,
            "created_at": log.created_at,
        }
        for log in items
    ]
