"""Canonical role names, permission definitions, and role-permission matrix."""

from typing import Dict, List, Tuple

ROLE_DATA_ANALYST = "Data Analyst"
ROLE_SYSTEM_ADMIN = "System Administrator"
ROLE_CALL_AGENT = "Call Agent"

# (code, module, description)
PERMISSION_CATALOG: List[Tuple[str, str, str]] = [
    # User & Role Management (Admin)
    ("users.create", "users", "Create new user accounts"),
    ("users.read", "users", "View user accounts"),
    ("users.update", "users", "Edit user accounts and status"),
    ("users.delete", "users", "Delete or deactivate user accounts"),
    ("roles.manage", "roles", "View and modify roles and permissions"),
    # Datasets (Primary Analyst + Admin)
    ("datasets.read", "datasets", "View datasets, schemas, and previews"),
    ("datasets.upload", "datasets", "Upload CSV datasets and versions"),
    ("datasets.activate", "datasets", "Switch or activate dataset versions"),
    ("datasets.delete", "datasets", "Delete datasets"),
    # Customers & Outreach
    ("customers.read", "customers", "Explore all customer records"),
    ("customers.create", "customers", "Add customer records"),
    ("customers.update", "customers", "Edit customer records"),
    ("customers.delete", "customers", "Delete customer records"),
    ("customers.read_assigned", "customers", "View customers assigned to the agent"),
    ("assignments.manage", "assignments", "Assign customers to Call Agents"),
    ("calls.update_status", "calls", "Update permitted customer contact status"),
    ("calls.create_note", "calls", "Record call outcomes and follow-up notes"),
    ("calls.read_followups", "calls", "View follow-up schedules"),
    # ML Models & Predictions (Primary Analyst + Admin)
    ("models.read", "models", "View ML model metadata and performance metrics"),
    ("models.manage", "models", "Upload, activate, and manage ML model versions"),
    ("predictions.create", "predictions", "Execute single and batch ML predictions"),
    ("predictions.read", "predictions", "View prediction history"),
    ("prioritization.read", "prioritization", "View and rank High/Medium/Low priority lists"),
    # Analytics & Reports (Primary Analyst + Admin)
    ("analytics.read", "analytics", "View campaign analytics and charts"),
    ("reports.export", "reports", "Generate and export CSV/PDF campaign reports"),
    # System Governance (Admin only)
    ("monitoring.read", "monitoring", "View system health and performance metrics"),
    ("logs.read", "activity_logs", "View system activity and audit logs"),
    ("backups.manage", "backups", "Create, download, and restore database backups"),
    ("settings.manage", "settings", "Configure system settings and thresholds"),
]

ROLE_DESCRIPTIONS: Dict[str, str] = {
    ROLE_DATA_ANALYST: (
        "Primary stakeholder: manages datasets, explores customers, runs ML predictions, "
        "prioritizes contacts, analyses campaigns, and exports reports."
    ),
    ROLE_SYSTEM_ADMIN: (
        "System Administrator: manages users, roles, permissions, datasets, ML models, "
        "monitoring, activity logs, and backups."
    ),
    ROLE_CALL_AGENT: (
        "Call Agent: views assigned prioritized customers, updates contact status, "
        "records call outcomes, and manages follow-ups."
    ),
}

ROLE_PERMISSION_MATRIX: Dict[str, List[str]] = {
    ROLE_DATA_ANALYST: [
        "datasets.read",
        "datasets.upload",
        "datasets.activate",
        "customers.read",
        "customers.create",
        "customers.update",
        "assignments.manage",
        "models.read",
        "predictions.create",
        "predictions.read",
        "prioritization.read",
        "analytics.read",
        "reports.export",
    ],
    ROLE_SYSTEM_ADMIN: [code for code, _, _ in PERMISSION_CATALOG],
    ROLE_CALL_AGENT: [
        "customers.read_assigned",
        "prioritization.read",
        "calls.update_status",
        "calls.create_note",
        "calls.read_followups",
    ],
}
