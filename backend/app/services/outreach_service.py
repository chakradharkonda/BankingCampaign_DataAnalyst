"""Business logic for Call Agent outreach, follow-ups, and customer assignments."""

from datetime import datetime, timezone
from typing import Any, Dict, List, Optional
from sqlalchemy import func, or_
from sqlalchemy.orm import Session, joinedload

from app.core.permissions import ROLE_CALL_AGENT
from app.models.base import utc_now
from app.models.customer import Customer
from app.models.outreach import CallNote, CustomerAssignment
from app.models.prediction import Prediction
from app.models.role import Role
from app.models.user import User
from app.schemas.outreach import CallNoteUpdate, CallRecordCreate, FollowUpUpdate
from app.services.activity_service import log_activity

ACTIVE_ASSIGNMENT_STATUSES = ("Assigned", "In Progress")
VISIBLE_ASSIGNMENT_STATUSES = ("Assigned", "In Progress", "Completed")


def _normalize_dt(dt: Optional[datetime]) -> Optional[datetime]:
    """Convert aware datetime to naive UTC for consistent DB comparison."""
    if dt is None:
        return None
    if dt.tzinfo is not None:
        return dt.astimezone(timezone.utc).replace(tzinfo=None)
    return dt


def _latest_prediction_map(db: Session, customer_ids: List[int]) -> Dict[int, Prediction]:
    if not customer_ids:
        return {}
    subq = (
        db.query(
            Prediction.customer_id,
            func.max(Prediction.id).label("max_id"),
        )
        .filter(Prediction.customer_id.in_(customer_ids))
        .group_by(Prediction.customer_id)
        .subquery()
    )
    preds = db.query(Prediction).join(subq, Prediction.id == subq.c.max_id).all()
    return {p.customer_id: p for p in preds}


def _serialize_assignment(a: CustomerAssignment) -> Dict[str, Any]:
    return {
        "id": a.id,
        "customer_id": a.customer_id,
        "customer_code": a.customer.customer_code if a.customer else None,
        "agent_id": a.agent_id,
        "agent_name": a.agent.full_name if a.agent else None,
        "assigned_by": a.assigned_by,
        "status": a.status,
        "priority_at_assignment": a.priority_at_assignment,
        "assigned_at": a.assigned_at,
        "updated_at": a.updated_at,
    }


def _serialize_call_note(n: CallNote) -> Dict[str, Any]:
    return {
        "id": n.id,
        "customer_id": n.customer_id,
        "customer_code": n.customer.customer_code if n.customer else None,
        "agent_id": n.agent_id,
        "assignment_id": n.assignment_id,
        "contact_status": n.contact_status,
        "call_outcome": n.call_outcome,
        "notes": n.notes,
        "follow_up_date": n.follow_up_date,
        "created_at": n.created_at,
        "updated_at": n.updated_at,
    }


# --------------------------------------------------
# 1. ASSIGNMENT MANAGEMENT (Analyst / Admin)
# --------------------------------------------------
def assign_customer_to_agent(
    db: Session,
    customer_id: int,
    agent_id: int,
    assigned_by: int,
) -> Dict[str, Any]:
    customer = db.query(Customer).filter(Customer.id == customer_id).first()
    if not customer:
        raise LookupError("Customer not found.")

    agent = db.query(User).options(joinedload(User.role)).filter(User.id == agent_id).first()
    if not agent or not agent.is_active:
        raise LookupError("Target Call Agent not found or inactive.")
    if not agent.role or agent.role.name != ROLE_CALL_AGENT:
        raise ValueError("Target user must have the 'Call Agent' role.")

    existing = (
        db.query(CustomerAssignment)
        .filter(
            CustomerAssignment.customer_id == customer_id,
            CustomerAssignment.status.in_(ACTIVE_ASSIGNMENT_STATUSES),
        )
        .first()
    )
    if existing:
        raise ValueError(
            f"Customer '{customer.customer_code}' already has an active assignment (id={existing.id}). Use reassign instead."
        )

    latest_pred = _latest_prediction_map(db, [customer_id]).get(customer_id)
    assignment = CustomerAssignment(
        customer_id=customer_id,
        agent_id=agent_id,
        assigned_by=assigned_by,
        status="Assigned",
        priority_at_assignment=latest_pred.priority_category if latest_pred else None,
    )
    db.add(assignment)
    db.commit()
    db.refresh(assignment)

    log_activity(
        db,
        user_id=assigned_by,
        action="CUSTOMER_ASSIGN",
        module="assignments",
        description=f"Assigned {customer.customer_code} to agent '{agent.email}'.",
    )
    loaded = (
        db.query(CustomerAssignment)
        .options(joinedload(CustomerAssignment.customer), joinedload(CustomerAssignment.agent))
        .filter(CustomerAssignment.id == assignment.id)
        .first()
    )
    return _serialize_assignment(loaded)  # type: ignore[arg-type]


def reassign_customer(
    db: Session,
    assignment_id: int,
    new_agent_id: int,
    assigned_by: int,
) -> Dict[str, Any]:
    current = (
        db.query(CustomerAssignment)
        .options(joinedload(CustomerAssignment.customer))
        .filter(CustomerAssignment.id == assignment_id)
        .first()
    )
    if not current:
        raise LookupError("Assignment not found.")

    new_agent = db.query(User).options(joinedload(User.role)).filter(User.id == new_agent_id).first()
    if not new_agent or not new_agent.is_active:
        raise LookupError("Target Call Agent not found or inactive.")
    if not new_agent.role or new_agent.role.name != ROLE_CALL_AGENT:
        raise ValueError("Target user must have the 'Call Agent' role.")

    current.status = "Reassigned"
    latest_pred = _latest_prediction_map(db, [current.customer_id]).get(current.customer_id)
    new_assignment = CustomerAssignment(
        customer_id=current.customer_id,
        agent_id=new_agent_id,
        assigned_by=assigned_by,
        status="Assigned",
        priority_at_assignment=latest_pred.priority_category if latest_pred else current.priority_at_assignment,
    )
    db.add(new_assignment)
    db.commit()
    db.refresh(new_assignment)

    log_activity(
        db,
        user_id=assigned_by,
        action="CUSTOMER_REASSIGN",
        module="assignments",
        description=f"Reassigned customer id={current.customer_id} to agent '{new_agent.email}'.",
    )
    loaded = (
        db.query(CustomerAssignment)
        .options(joinedload(CustomerAssignment.customer), joinedload(CustomerAssignment.agent))
        .filter(CustomerAssignment.id == new_assignment.id)
        .first()
    )
    return _serialize_assignment(loaded)  # type: ignore[arg-type]


def list_assignments_db(
    db: Session,
    limit: int = 50,
    offset: int = 0,
    agent_id: Optional[int] = None,
    customer_id: Optional[int] = None,
    status: Optional[str] = None,
) -> Dict[str, Any]:
    query = db.query(CustomerAssignment).options(
        joinedload(CustomerAssignment.customer),
        joinedload(CustomerAssignment.agent),
    )
    if agent_id is not None:
        query = query.filter(CustomerAssignment.agent_id == agent_id)
    if customer_id is not None:
        query = query.filter(CustomerAssignment.customer_id == customer_id)
    if status:
        query = query.filter(CustomerAssignment.status == status.strip())

    total = query.count()
    items = query.order_by(CustomerAssignment.id.desc()).offset(offset).limit(limit).all()
    return {
        "total": total,
        "limit": limit,
        "offset": offset,
        "assignments": [_serialize_assignment(a) for a in items],
    }


def get_agent_workload_db(db: Session) -> List[Dict[str, Any]]:
    agent_role = db.query(Role).filter(Role.name == ROLE_CALL_AGENT).first()
    if not agent_role:
        return []
    agents = db.query(User).filter(User.role_id == agent_role.id, User.is_active == True).all()  # noqa: E712
    counts = dict(
        db.query(CustomerAssignment.agent_id, func.count(CustomerAssignment.id))
        .filter(CustomerAssignment.status.in_(ACTIVE_ASSIGNMENT_STATUSES))
        .group_by(CustomerAssignment.agent_id)
        .all()
    )
    return [
        {
            "agent_id": a.id,
            "full_name": a.full_name,
            "email": a.email,
            "active_assignments": int(counts.get(a.id, 0)),
        }
        for a in agents
    ]


# --------------------------------------------------
# 2. CALL AGENT DASHBOARD & ASSIGNED CUSTOMERS
# --------------------------------------------------
def get_agent_dashboard_db(db: Session, agent_id: int) -> Dict[str, Any]:
    assignments = (
        db.query(CustomerAssignment)
        .options(joinedload(CustomerAssignment.customer))
        .filter(
            CustomerAssignment.agent_id == agent_id,
            CustomerAssignment.status.in_(VISIBLE_ASSIGNMENT_STATUSES),
        )
        .all()
    )
    customer_ids = [a.customer_id for a in assignments]
    pred_map = _latest_prediction_map(db, customer_ids)

    high = med = low = pending = completed = 0
    for a in assignments:
        pred = pred_map.get(a.customer_id)
        prio = pred.priority_category if pred else a.priority_at_assignment
        if prio == "High Priority":
            high += 1
        elif prio == "Medium Priority":
            med += 1
        elif prio == "Low Priority":
            low += 1

        if a.status == "Completed" or (a.customer and a.customer.contact_status in ("Subscribed", "Not Interested")):
            completed += 1
        else:
            pending += 1

    now = utc_now()
    followup_notes = (
        db.query(CallNote)
        .options(joinedload(CallNote.customer))
        .filter(
            CallNote.agent_id == agent_id,
            CallNote.follow_up_date.isnot(None),
        )
        .all()
    )
    upcoming = 0
    overdue = 0
    for n in followup_notes:
        if n.customer and n.customer.contact_status in ("Subscribed", "Not Interested"):
            continue
        if n.follow_up_date >= now:
            upcoming += 1
        else:
            overdue += 1

    recent_notes = (
        db.query(CallNote)
        .options(joinedload(CallNote.customer))
        .filter(CallNote.agent_id == agent_id)
        .order_by(CallNote.id.desc())
        .limit(10)
        .all()
    )

    return {
        "status": "success",
        "total_assigned_customers": len(assignments),
        "high_priority_count": high,
        "medium_priority_count": med,
        "low_priority_count": low,
        "pending_contacts": pending,
        "completed_contacts": completed,
        "upcoming_followups": upcoming,
        "overdue_followups": overdue,
        "recent_activities": [_serialize_call_note(n) for n in recent_notes],
    }


def list_agent_customers_db(
    db: Session,
    agent_id: int,
    limit: int = 50,
    offset: int = 0,
    search: Optional[str] = None,
    priority: Optional[str] = None,
    contact_status: Optional[str] = None,
) -> Dict[str, Any]:
    """Return ONLY customers assigned to this Call Agent, sorted by probability DESC."""
    query = (
        db.query(CustomerAssignment, Customer)
        .join(Customer, CustomerAssignment.customer_id == Customer.id)
        .filter(
            CustomerAssignment.agent_id == agent_id,
            CustomerAssignment.status.in_(VISIBLE_ASSIGNMENT_STATUSES),
        )
    )
    if search:
        q = f"%{search.strip()}%"
        query = query.filter(
            or_(
                Customer.customer_code.ilike(q),
                Customer.job.ilike(q),
                Customer.education.ilike(q),
            )
        )
    if contact_status:
        query = query.filter(Customer.contact_status == contact_status.strip())

    rows = query.all()
    pred_map = _latest_prediction_map(db, [c.id for _, c in rows])

    combined = []
    for assign, cust in rows:
        pred = pred_map.get(cust.id)
        prio = pred.priority_category if pred else assign.priority_at_assignment
        if priority and (prio or "").lower() != priority.strip().lower():
            continue
        prob = pred.subscription_probability if pred else None
        pct = pred.subscription_percentage if pred else None
        combined.append(
            {
                "assignment_id": assign.id,
                "assignment_status": assign.status,
                "customer_id": cust.id,
                "customer_code": cust.customer_code,
                "age": cust.age,
                "job": cust.job,
                "education": cust.education,
                "contact": cust.contact,
                "contact_status": cust.contact_status,
                "subscription_probability": prob,
                "subscription_percentage": pct,
                "priority_category": prio,
                "assigned_at": assign.assigned_at,
            }
        )

    combined.sort(key=lambda x: x["subscription_probability"] if x["subscription_probability"] is not None else -1.0, reverse=True)
    total = len(combined)
    return {
        "total": total,
        "limit": limit,
        "offset": offset,
        "customers": combined[offset : offset + limit],
    }


def get_agent_customer_detail_db(
    db: Session,
    agent_id: int,
    customer_id: int,
) -> Dict[str, Any]:
    """Enforce agent-level ownership before returning customer details & history."""
    customer = db.query(Customer).filter(Customer.id == customer_id).first()
    if not customer:
        raise LookupError("Customer not found.")

    assignment = (
        db.query(CustomerAssignment)
        .filter(
            CustomerAssignment.customer_id == customer_id,
            CustomerAssignment.agent_id == agent_id,
            CustomerAssignment.status.in_(VISIBLE_ASSIGNMENT_STATUSES),
        )
        .first()
    )
    if not assignment:
        raise PermissionError("Access denied: customer is not assigned to you.")

    pred = _latest_prediction_map(db, [customer_id]).get(customer_id)
    notes = (
        db.query(CallNote)
        .options(joinedload(CallNote.customer))
        .filter(CallNote.customer_id == customer_id, CallNote.agent_id == agent_id)
        .order_by(CallNote.id.desc())
        .all()
    )

    return {
        "status": "success",
        "customer": {
            "id": customer.id,
            "customer_code": customer.customer_code,
            "age": customer.age,
            "job": customer.job,
            "marital": customer.marital,
            "education": customer.education,
            "contact": customer.contact,
            "month": customer.month,
            "day_of_week": customer.day_of_week,
            "campaign": customer.campaign,
            "pdays": customer.pdays,
            "previous": customer.previous,
            "poutcome": customer.poutcome,
            "contact_status": customer.contact_status,
            "assignment_id": assignment.id,
            "assignment_status": assignment.status,
        },
        "latest_prediction": (
            {
                "subscription_probability": pred.subscription_probability,
                "subscription_percentage": pred.subscription_percentage,
                "priority_category": pred.priority_category,
                "predicted_label": pred.predicted_label,
                "created_at": pred.created_at,
            }
            if pred
            else None
        ),
        "call_history": [_serialize_call_note(n) for n in notes],
    }


# --------------------------------------------------
# 3. CALL NOTES & FOLLOW-UPS
# --------------------------------------------------
def record_call_outcome_db(
    db: Session,
    agent_id: int,
    payload: CallRecordCreate,
) -> Dict[str, Any]:
    customer = db.query(Customer).filter(Customer.id == payload.customer_id).first()
    if not customer:
        raise LookupError("Customer not found.")

    assignment = (
        db.query(CustomerAssignment)
        .filter(
            CustomerAssignment.customer_id == payload.customer_id,
            CustomerAssignment.agent_id == agent_id,
            CustomerAssignment.status.in_(VISIBLE_ASSIGNMENT_STATUSES),
        )
        .first()
    )
    if not assignment:
        raise PermissionError("Access denied: you can only record calls for customers assigned to you.")

    follow_up_dt = _normalize_dt(payload.follow_up_date)
    if follow_up_dt is not None and follow_up_dt <= utc_now():
        raise ValueError("Follow-up date must be in the future.")

    note = CallNote(
        customer_id=customer.id,
        agent_id=agent_id,
        assignment_id=assignment.id,
        contact_status=payload.contact_status,
        call_outcome=payload.call_outcome,
        notes=payload.notes,
        follow_up_date=follow_up_dt,
    )
    db.add(note)

    customer.contact_status = payload.contact_status
    if payload.contact_status in ("Subscribed", "Not Interested"):
        assignment.status = "Completed"
    else:
        assignment.status = "In Progress"

    db.commit()
    db.refresh(note)

    log_activity(
        db,
        user_id=agent_id,
        action="CALL_RECORDED",
        module="calls",
        description=f"Agent recorded '{payload.call_outcome}' (status={payload.contact_status}) for {customer.customer_code}.",
    )
    loaded = (
        db.query(CallNote)
        .options(joinedload(CallNote.customer))
        .filter(CallNote.id == note.id)
        .first()
    )
    return _serialize_call_note(loaded)  # type: ignore[arg-type]


def update_call_note_db(
    db: Session,
    agent_id: int,
    note_id: int,
    payload: CallNoteUpdate,
) -> Dict[str, Any]:
    note = db.query(CallNote).options(joinedload(CallNote.customer)).filter(CallNote.id == note_id).first()
    if not note:
        raise LookupError("Call note not found.")
    if note.agent_id != agent_id:
        raise PermissionError("Access denied: you cannot edit another agent's call note.")

    updates = payload.model_dump(exclude_unset=True)
    if "follow_up_date" in updates and updates["follow_up_date"] is not None:
        dt = _normalize_dt(updates["follow_up_date"])
        if dt is not None and dt <= utc_now():
            raise ValueError("Follow-up date must be in the future.")
        updates["follow_up_date"] = dt

    for field, val in updates.items():
        setattr(note, field, val)

    if "contact_status" in updates and updates["contact_status"] and note.customer:
        note.customer.contact_status = updates["contact_status"]

    db.commit()
    db.refresh(note)
    return _serialize_call_note(note)


def list_agent_calls_db(
    db: Session,
    agent_id: int,
    customer_id: Optional[int] = None,
    limit: int = 50,
    offset: int = 0,
) -> Dict[str, Any]:
    query = db.query(CallNote).options(joinedload(CallNote.customer)).filter(CallNote.agent_id == agent_id)
    if customer_id is not None:
        query = query.filter(CallNote.customer_id == customer_id)
    total = query.count()
    items = query.order_by(CallNote.id.desc()).offset(offset).limit(limit).all()
    return {"total": total, "limit": limit, "offset": offset, "calls": [_serialize_call_note(n) for n in items]}


def list_agent_followups_db(
    db: Session,
    agent_id: int,
    status_filter: str = "all",
    date_from: Optional[datetime] = None,
    date_to: Optional[datetime] = None,
) -> List[Dict[str, Any]]:
    query = (
        db.query(CallNote)
        .options(joinedload(CallNote.customer))
        .filter(CallNote.agent_id == agent_id, CallNote.follow_up_date.isnot(None))
    )
    if date_from:
        query = query.filter(CallNote.follow_up_date >= _normalize_dt(date_from))
    if date_to:
        query = query.filter(CallNote.follow_up_date <= _normalize_dt(date_to))

    notes = query.order_by(CallNote.follow_up_date.asc()).all()
    now = utc_now()
    results = []
    for n in notes:
        is_done = n.customer and n.customer.contact_status in ("Subscribed", "Not Interested")
        if status_filter == "upcoming" and (is_done or n.follow_up_date < now):
            continue
        if status_filter == "overdue" and (is_done or n.follow_up_date >= now):
            continue
        if status_filter == "completed" and not is_done:
            continue
        item = _serialize_call_note(n)
        item["followup_state"] = "completed" if is_done else ("overdue" if n.follow_up_date < now else "upcoming")
        results.append(item)
    return results


def update_followup_db(
    db: Session,
    agent_id: int,
    note_id: int,
    payload: FollowUpUpdate,
) -> Dict[str, Any]:
    note = db.query(CallNote).options(joinedload(CallNote.customer)).filter(CallNote.id == note_id).first()
    if not note:
        raise LookupError("Follow-up note not found.")
    if note.agent_id != agent_id:
        raise PermissionError("Access denied: you cannot update another agent's follow-up.")

    if payload.follow_up_date is not None:
        dt = _normalize_dt(payload.follow_up_date)
        if dt is not None and dt <= utc_now():
            raise ValueError("Follow-up date must be in the future.")
        note.follow_up_date = dt

    if payload.contact_status and note.customer:
        note.contact_status = payload.contact_status
        note.customer.contact_status = payload.contact_status

    if payload.mark_completed:
        if note.assignment_id:
            assign = db.query(CustomerAssignment).filter(CustomerAssignment.id == note.assignment_id).first()
            if assign:
                assign.status = "Completed"
        if note.customer and note.customer.contact_status == "Follow-up Required":
            note.customer.contact_status = "Contacted"
            note.contact_status = "Contacted"

    db.commit()
    db.refresh(note)
    return _serialize_call_note(note)
