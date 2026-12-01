"""Phase 2 tests: Alembic migrations, 15 SQLAlchemy models, constraints, and preserved ML assets."""

import json
import os
import subprocess
import sys
from pathlib import Path

import joblib
import pytest
from sqlalchemy import inspect
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import sessionmaker

BACKEND_DIR = Path(__file__).resolve().parent.parent
PROJECT_ROOT = BACKEND_DIR.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.database import create_db_engine  # noqa: E402
from app.models import (  # noqa: E402
    ActivityLog,
    Backup,
    CallNote,
    Customer,
    CustomerAssignment,
    Dataset,
    DatasetVersion,
    MLModel,
    ModelVersion,
    Permission,
    Prediction,
    Role,
    RolePermission,
    SystemSetting,
    User,
)

EXPECTED_TABLES = {
    "users",
    "roles",
    "permissions",
    "role_permissions",
    "datasets",
    "dataset_versions",
    "ml_models",
    "model_versions",
    "customers",
    "predictions",
    "customer_assignments",
    "call_notes",
    "activity_logs",
    "backups",
    "system_settings",
}


@pytest.fixture()
def migrated_session(tmp_path):
    """Run Alembic upgrade head on an isolated SQLite DB and yield a Session."""
    db_file = tmp_path / "phase2_test.db"
    db_url = f"sqlite:///{db_file.as_posix()}"

    env = os.environ.copy()
    env["DATABASE_URL"] = db_url

    upgrade = subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        cwd=str(BACKEND_DIR),
        env=env,
        capture_output=True,
        text=True,
        check=True,
    )
    assert "Running upgrade" in upgrade.stderr or upgrade.returncode == 0

    engine = create_db_engine(db_url)
    Session = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    session = Session()
    try:
        yield session, engine, env
    finally:
        session.close()
        engine.dispose()


def test_alembic_creates_all_15_tables_and_downgrades_cleanly(migrated_session):
    """Verify all 15 tables exist after upgrade head and are removed on downgrade base."""
    _, engine, env = migrated_session
    inspector = inspect(engine)
    tables = set(inspector.get_table_names())
    assert EXPECTED_TABLES.issubset(tables), f"Missing tables: {EXPECTED_TABLES - tables}"

    subprocess.run(
        [sys.executable, "-m", "alembic", "downgrade", "base"],
        cwd=str(BACKEND_DIR),
        env=env,
        capture_output=True,
        text=True,
        check=True,
    )
    inspector_after = inspect(engine)
    remaining = set(inspector_after.get_table_names()) - {"alembic_version"}
    assert remaining == set(), f"Tables remained after downgrade: {remaining}"


def test_orm_relationships_and_constraints(migrated_session):
    """Verify relational inserts across all 15 models and unique/FK constraint enforcement."""
    session, _, _ = migrated_session

    # 1. Roles & Permissions
    analyst_role = Role(name="Data Analyst", description="Primary analytical stakeholder")
    agent_role = Role(name="Call Agent", description="Outreach agent")
    perm = Permission(code="predictions.create", module="predictions", description="Run ML predictions")
    session.add_all([analyst_role, agent_role, perm])
    session.flush()

    session.add(RolePermission(role_id=analyst_role.id, permission_id=perm.id))

    # 2. Users
    analyst = User(
        full_name="Priya Sharma",
        email="priya@bankreach.ai",
        hashed_password="hashed_secret_value",
        role_id=analyst_role.id,
    )
    agent = User(
        full_name="Rahul Verma",
        email="rahul@bankreach.ai",
        hashed_password="hashed_secret_value",
        role_id=agent_role.id,
    )
    session.add_all([analyst, agent])
    session.flush()

    # 3. Dataset & DatasetVersion
    ds = Dataset(name="Bank Marketing Full", description="UCI bank-additional-full.csv", created_by=analyst.id)
    session.add(ds)
    session.flush()

    dsv = DatasetVersion(
        dataset_id=ds.id,
        version_number=1,
        original_filename="bank-additional-full.csv",
        file_path="bank-additional-full.csv",
        file_size_bytes=5834924,
        total_records=41188,
        total_columns=21,
        missing_values_count=0,
        duplicate_records_count=12,
        uploaded_by=analyst.id,
    )
    session.add(dsv)
    session.flush()
    ds.active_version_id = dsv.id

    # 4. MLModel & ModelVersion
    ml_model = MLModel(name="BankReach Random Forest", algorithm="RandomForestClassifier", created_by=analyst.id)
    session.add(ml_model)
    session.flush()

    mv = ModelVersion(
        ml_model_id=ml_model.id,
        version_tag="v1.0.0",
        file_path="bankreach_random_forest_model.joblib",
        feature_count=62,
        status="active",
        uploaded_by=analyst.id,
    )
    session.add(mv)
    session.flush()
    ml_model.active_version_id = mv.id

    # 5. Customer & Prediction
    customer = Customer(
        customer_code="CUST-00001",
        dataset_version_id=dsv.id,
        age=42,
        job="admin.",
        marital="married",
        education="university.degree",
        credit_default="no",
        housing="yes",
        loan="no",
        contact="cellular",
        month="may",
        day_of_week="mon",
        campaign=1,
        pdays=999,
        previous=0,
        poutcome="nonexistent",
        emp_var_rate=-1.8,
        cons_price_idx=92.893,
        cons_conf_idx=-46.2,
        euribor3m=1.299,
        nr_employed=5099.1,
        historical_y="no",
    )
    session.add(customer)
    session.flush()

    pred = Prediction(
        customer_id=customer.id,
        model_version_id=mv.id,
        predicted_by=analyst.id,
        predicted_class=1,
        predicted_label="Likely to Subscribe",
        subscription_probability=0.7825,
        subscription_percentage=78.25,
        priority_category="High Priority",
        threshold_used=0.50,
    )
    session.add(pred)

    # 6. Assignment & CallNote
    assignment = CustomerAssignment(
        customer_id=customer.id,
        agent_id=agent.id,
        assigned_by=analyst.id,
        priority_at_assignment="High Priority",
    )
    session.add(assignment)
    session.flush()

    note = CallNote(
        customer_id=customer.id,
        agent_id=agent.id,
        assignment_id=assignment.id,
        contact_status="Interested",
        call_outcome="Callback Requested",
        notes="Customer asked for term deposit rates next week.",
    )
    session.add(note)

    # 7. Governance tables
    session.add(ActivityLog(user_id=analyst.id, action="PREDICT", module="predictions", description="Ran prediction"))
    session.add(Backup(backup_name="backup_001.sql", file_path="storage/backups/backup_001.sql", created_by=analyst.id))
    session.add(SystemSetting(setting_key="high_priority_threshold", setting_value="0.70", value_type="float"))
    session.commit()

    # Verify relationships
    assert customer.predictions[0].priority_category == "High Priority"
    assert customer.assignments[0].agent.email == "rahul@bankreach.ai"
    assert analyst.role.role_permissions[0].permission.code == "predictions.create"

    # Verify unique email constraint
    dup_user = User(
        full_name="Duplicate",
        email="priya@bankreach.ai",
        hashed_password="x",
        role_id=analyst_role.id,
    )
    session.add(dup_user)
    with pytest.raises(IntegrityError):
        session.commit()
    session.rollback()


def test_existing_ml_artifacts_preserved():
    """Confirm existing ML model, 62 features, dataset, and notebook remain intact."""
    model_path = PROJECT_ROOT / "bankreach_random_forest_model.joblib"
    features_path = PROJECT_ROOT / "feature_columns.json"
    dataset_path = PROJECT_ROOT / "bank-additional-full.csv"
    notebook_path = PROJECT_ROOT / "BankReach_AI_reviewed.ipynb"

    assert model_path.exists()
    assert features_path.exists()
    assert dataset_path.exists()
    assert notebook_path.exists()

    with open(features_path, "r", encoding="utf-8") as f:
        feature_cols = json.load(f)
    assert len(feature_cols) == 62

    bundle = joblib.load(model_path)
    assert bundle["feature_columns"] == feature_cols
    assert bundle["excluded_features"] == ["duration"]
