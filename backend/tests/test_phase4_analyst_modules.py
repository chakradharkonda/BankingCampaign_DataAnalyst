"""Phase 4 tests: Dataset management, customer exploration, ML predictions, and prioritization."""

import os
import subprocess
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

import app.services.dataset_service_db as ds_service  # noqa: E402
from app.database import create_db_engine, get_db  # noqa: E402
from app.main import app  # noqa: E402
from app.models.governance import SystemSetting  # noqa: E402
from app.models.prediction import Prediction  # noqa: E402
from app.seed import create_initial_admin, seed_roles_and_permissions  # noqa: E402

SAMPLE_CSV = (
    "age;job;marital;education;default;housing;loan;contact;month;day_of_week;"
    "duration;campaign;pdays;previous;poutcome;emp.var.rate;cons.price.idx;cons.conf.idx;euribor3m;nr.employed;y\n"
    "56;housemaid;married;basic.4y;no;no;no;telephone;may;mon;261;1;999;0;nonexistent;1.1;93.994;-36.4;4.857;5191.0;no\n"
    "70;retired;married;university.degree;no;yes;no;cellular;oct;thu;300;1;3;2;success;-1.1;94.601;-49.5;0.985;4963.6;yes\n"
    "35;technician;single;university.degree;no;yes;no;cellular;may;tue;120;2;999;0;nonexistent;-1.8;92.893;-46.2;1.299;5099.1;no\n"
    "35;technician;single;university.degree;no;yes;no;cellular;may;tue;120;2;999;0;nonexistent;-1.8;92.893;-46.2;1.299;5099.1;no\n"
)


@pytest.fixture()
def analyst_env(tmp_path, monkeypatch):
    """Isolated migrated DB + temp dataset storage + analyst/agent/admin tokens."""
    monkeypatch.setattr(ds_service, "DATASET_STORAGE_DIR", tmp_path / "datasets_storage")

    db_file = tmp_path / "phase4.db"
    db_url = f"sqlite:///{db_file.as_posix()}"
    env = os.environ.copy()
    env["DATABASE_URL"] = db_url
    subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        cwd=str(BACKEND_DIR),
        env=env,
        capture_output=True,
        text=True,
        check=True,
    )

    test_engine = create_db_engine(db_url)
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=test_engine)

    seed_db = TestingSessionLocal()
    seed_roles_and_permissions(seed_db)
    create_initial_admin(
        seed_db,
        email="admin4@bankreach.ai",
        full_name="Admin Four",
        password="AdminPassword123!",
    )
    seed_db.close()

    def override_get_db():
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as client:
        client.post(
            "/api/auth/register",
            json={
                "full_name": "Data Analyst",
                "email": "analyst4@bankreach.ai",
                "password": "AnalystPassword123!",
                "role_name": "Data Analyst",
            },
        )
        client.post(
            "/api/auth/register",
            json={
                "full_name": "Call Agent",
                "email": "agent4@bankreach.ai",
                "password": "AgentPassword123!",
                "role_name": "Call Agent",
            },
        )
        analyst_token = client.post(
            "/api/auth/login",
            json={"email": "analyst4@bankreach.ai", "password": "AnalystPassword123!"},
        ).json()["access_token"]
        agent_token = client.post(
            "/api/auth/login",
            json={"email": "agent4@bankreach.ai", "password": "AgentPassword123!"},
        ).json()["access_token"]
        admin_token = client.post(
            "/api/auth/login",
            json={"email": "admin4@bankreach.ai", "password": "AdminPassword123!"},
        ).json()["access_token"]

        yield {
            "client": client,
            "SessionMaker": TestingSessionLocal,
            "analyst_headers": {"Authorization": f"Bearer {analyst_token}"},
            "agent_headers": {"Authorization": f"Bearer {agent_token}"},
            "admin_headers": {"Authorization": f"Bearer {admin_token}"},
        }
    app.dependency_overrides.clear()
    test_engine.dispose()


def test_dataset_upload_validation_versioning_and_preview(analyst_env):
    """Verify CSV validation, upload, versioning, preview pagination, and RBAC."""
    client = analyst_env["client"]
    ah = analyst_env["analyst_headers"]
    gh = analyst_env["agent_headers"]
    adm = analyst_env["admin_headers"]

    # Call Agent cannot upload datasets
    res_forbidden = client.post(
        "/api/datasets/upload",
        headers=gh,
        data={"name": "Blocked"},
        files={"file": ("test.csv", SAMPLE_CSV.encode("utf-8"), "text/csv")},
    )
    assert res_forbidden.status_code == 403

    # Invalid file extension rejected
    res_bad_ext = client.post(
        "/api/datasets/upload",
        headers=ah,
        data={"name": "Bad Ext"},
        files={"file": ("malware.exe", b"abc", "application/octet-stream")},
    )
    assert res_bad_ext.status_code == 400

    # Missing required ML columns rejected
    res_bad_cols = client.post(
        "/api/datasets/upload",
        headers=ah,
        data={"name": "Bad Cols"},
        files={"file": ("bad.csv", b"col1,col2\n1,2\n", "text/csv")},
    )
    assert res_bad_cols.status_code == 400

    # Upload v1 as Data Analyst
    up1 = client.post(
        "/api/datasets/upload",
        headers=ah,
        data={"name": "Q4 Campaign Sample", "description": "Initial upload"},
        files={"file": ("q4_sample.csv", SAMPLE_CSV.encode("utf-8"), "text/csv")},
    )
    assert up1.status_code == 201, up1.text
    d1 = up1.json()
    ds_id = d1["id"]
    v1_id = d1["active_version_id"]
    assert d1["active_version"]["version_number"] == 1
    assert d1["active_version"]["total_records"] == 4
    assert d1["active_version"]["total_columns"] == 21
    assert d1["active_version"]["duplicate_records_count"] == 1

    # Upload v2 under same name
    up2 = client.post(
        "/api/datasets/upload",
        headers=ah,
        data={"name": "Q4 Campaign Sample", "description": "Second version"},
        files={"file": ("q4_sample_v2.csv", SAMPLE_CSV.encode("utf-8"), "text/csv")},
    )
    assert up2.status_code == 201
    d2 = up2.json()
    assert d2["active_version"]["version_number"] == 2
    assert len(d2["versions"]) == 2

    # Preview with pagination
    prev = client.get(f"/api/datasets/{ds_id}/preview?limit=2&offset=1", headers=ah)
    assert prev.status_code == 200
    assert prev.json()["total_records"] == 4
    assert len(prev.json()["rows"]) == 2

    # Switch active version back to v1
    act = client.post(f"/api/datasets/{ds_id}/activate/{v1_id}", headers=ah)
    assert act.status_code == 200
    assert act.json()["active_version_id"] == v1_id

    # Data Analyst cannot delete dataset, Admin can
    assert client.delete(f"/api/datasets/{ds_id}", headers=ah).status_code == 403
    assert client.delete(f"/api/datasets/{ds_id}", headers=adm).status_code == 200


def test_customer_crud_exploration_and_ml_predictions_and_prioritization(analyst_env):
    """Verify CSV import, customer CRUD/filtering, 62-feature RF predictions, and prioritization."""
    client = analyst_env["client"]
    ah = analyst_env["analyst_headers"]
    adm = analyst_env["admin_headers"]
    SessionMaker = analyst_env["SessionMaker"]

    # Upload dataset & import customers into MySQL
    up = client.post(
        "/api/datasets/upload",
        headers=ah,
        data={"name": "Analyst Customers"},
        files={"file": ("cust.csv", SAMPLE_CSV.encode("utf-8"), "text/csv")},
    )
    ds_id = up.json()["id"]
    imp = client.post(f"/api/datasets/{ds_id}/import-customers", headers=ah)
    assert imp.status_code == 200
    assert imp.json()["imported_count"] == 4

    # Filter & search customers
    custs = client.get("/api/customers?job=retired&contact=cellular", headers=ah)
    assert custs.status_code == 200
    assert custs.json()["total"] == 1
    retired_id = custs.json()["customers"][0]["id"]

    # Segment stats
    segs = client.get("/api/customers/segments", headers=ah)
    assert segs.status_code == 200
    assert segs.json()["total_customers"] == 4

    # Create & update customer
    created = client.post(
        "/api/customers",
        headers=ah,
        json={
            "customer_code": "MANUAL-001",
            "age": 44,
            "job": "admin.",
            "marital": "married",
            "education": "university.degree",
            "default": "no",
            "housing": "yes",
            "loan": "no",
            "contact": "cellular",
            "month": "may",
            "day_of_week": "mon",
            "campaign": 1,
            "pdays": 999,
            "previous": 0,
            "poutcome": "nonexistent",
            "emp_var_rate": -1.8,
            "cons_price_idx": 92.893,
            "cons_conf_idx": -46.2,
            "euribor3m": 1.299,
            "nr_employed": 5099.1,
        },
    )
    assert created.status_code == 201
    manual_id = created.json()["id"]

    upd = client.put(f"/api/customers/{manual_id}", headers=ah, json={"age": 45})
    assert upd.status_code == 200
    assert upd.json()["age"] == 45

    # Model info check (62 features, duration & y excluded)
    minfo = client.get("/api/predictions/model-info", headers=ah)
    assert minfo.status_code == 200
    assert minfo.json()["feature_count"] == 62
    assert minfo.json()["excluded_features"] == ["duration", "y"]

    # Single prediction on retired customer (high propensity)
    p1 = client.post("/api/predictions/single", headers=ah, json={"customer_id": retired_id})
    assert p1.status_code == 200, p1.text
    p1_data = p1.json()
    assert p1_data["customer_id"] == retired_id
    assert 0.0 <= p1_data["subscription_probability"] <= 1.0
    assert p1_data["priority_category"] in {"High Priority", "Medium Priority", "Low Priority"}

    # Batch prediction on all 5 customers
    all_ids = [c["id"] for c in client.get("/api/customers?limit=10", headers=ah).json()["customers"]]
    batch = client.post("/api/predictions/batch", headers=ah, json={"customer_ids": all_ids})
    assert batch.status_code == 200, batch.text
    bdata = batch.json()
    assert bdata["total_predicted"] == len(all_ids)
    assert bdata["batch_id"].startswith("BATCH-")

    # Verify DB persistence & history
    hist = client.get("/api/predictions/history?limit=10", headers=ah)
    assert hist.status_code == 200
    assert hist.json()["total"] == 1 + len(all_ids)

    db = SessionMaker()
    try:
        assert db.query(Prediction).count() == 1 + len(all_ids)
        # Test configurable threshold override
        setting = db.query(SystemSetting).filter(SystemSetting.setting_key == "high_priority_threshold").first()
        setting.setting_value = "0.99"
        db.commit()
    finally:
        db.close()

    # With high threshold = 0.99, a new prediction should not be High Priority unless prob >= 0.99
    p2 = client.post("/api/predictions/single", headers=ah, json={"customer_id": manual_id})
    assert p2.status_code == 200
    assert p2.json()["priority_category"] != "High Priority"

    # Contact Prioritization ranking & CSV export
    prio = client.get("/api/prioritization?limit=10", headers=ah)
    assert prio.status_code == 200
    ranked = prio.json()["customers"]
    assert len(ranked) == len(all_ids)
    probs = [r["subscription_probability"] for r in ranked]
    assert probs == sorted(probs, reverse=True)

    csv_res = client.get("/api/prioritization/export", headers=ah)
    assert csv_res.status_code == 200
    assert "text/csv" in csv_res.headers["content-type"]
    assert "Priority_Rank,Customer_ID,Customer_Code" in csv_res.text

    # Delete customer requires Admin
    assert client.delete(f"/api/customers/{manual_id}", headers=ah).status_code == 403
    assert client.delete(f"/api/customers/{manual_id}", headers=adm).status_code == 200
